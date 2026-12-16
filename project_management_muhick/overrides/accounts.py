# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Payment Entry, Bank Account, Sales Invoice and Sales Order hooks."""

import frappe
from frappe import _
from frappe.utils import flt, fmt_money

from project_management_muhick.muhick_controls import matching, sod
from project_management_muhick.muhick_finance import cash_requisition, funds, milestone_funds, project_wip
from project_management_muhick.muhick_projects import budget_engine
from project_management_muhick.muhick_finance.doctype.payment_plan import payment_plan
from project_management_muhick.muhick_finance.doctype.reimbursement_claim import reimbursement_claim
from project_management_muhick.muhick_finance.doctype.resource_allocation import resource_allocation
from project_management_muhick.utils.common import (
	FINANCE_ROLES, FM, GM, PM, administration_order, get_settings, notify, notify_roles, project_manager_of,
)

BANK_DETAILS = ("bank", "account_name", "bank_account_no", "iban", "branch_code", "party_type", "party")


# ------------------------------------------------------------------ Bank Account
def bank_details_changed(doc, method=None):
	"""A change of bank details is how a payment goes astray: the General Manager and the Finance Manager hear
	of each one, and the account's history keeps what they were. A list being imported is not news."""
	if frappe.flags.in_import or not doc.get_doc_before_save():
		return
	changed = [_(doc.meta.get_label(field)) for field in BANK_DETAILS if doc.has_value_changed(field)]
	if changed:
		notify_roles(
			[GM, FM],
			_("Bank details of {0} were changed by {1}: {2}").format(doc.name, frappe.session.user, ", ".join(changed)),
			doc=doc,
		)


# ------------------------------------------------------------------ Payment Entry
def validate_payment_entry(doc, method=None):
	for ref in doc.get("references") or []:
		if ref.reference_doctype == "Purchase Invoice" and matching.is_blocked(ref.reference_name):
			frappe.throw(
				_("Supplier invoice {0} has an unresolved three-way match exception and cannot be paid.").format(ref.reference_name),
				title=_("Payment Blocked"),
			)
	sod.check_payment_entry(doc)
	_default_remarks(doc)
	_check_order_behind(doc)
	_check_supplier_invoices(doc)
	_check_payment_plan(doc)
	_attach_project(doc)
	resource_allocation.check_transfer(doc)


def _default_remarks(doc):
	"""The remarks are the user's to write about the payment; left empty, they say what was paid, as they always did."""
	if doc.get("custom_remarks") and not (doc.get("remarks") or "").strip():
		doc.custom_remarks = 0
		doc.set_remarks()


def _check_order_behind(doc):
	"""A supplier is paid against an order or an invoice: no money goes to a supplier before the purchase order is raised.
	A subcontractor's approved advance is the one payment on account, as a subcontract has no order."""
	if doc.docstatus != 1 or doc.payment_type != "Pay" or doc.party_type != "Supplier" or doc.get("muhick_subcontract_advance"):
		return
	if not any(r.reference_doctype in ("Purchase Order", "Purchase Invoice") for r in doc.get("references") or []):
		frappe.throw(
			_("Raise the purchase order before paying {0}: a supplier is paid against an order or an invoice.").format(doc.party_name or doc.party),
			title=_("No Purchase Order"),
		)


def _check_supplier_invoices(doc):
	"""A supplier is paid against their EFRIS invoice: an invoice is paid only once it carries the supplier's invoice
	number and date. Most suppliers issue it only when they are sure of payment, so it can be added to an invoice already
	booked."""
	if doc.docstatus != 1 or doc.payment_type != "Pay":
		return
	invoices = [r.reference_name for r in doc.get("references") or [] if r.reference_doctype == "Purchase Invoice" and flt(r.allocated_amount)]
	if not invoices:
		return
	missing = frappe.get_all(
		"Purchase Invoice",
		filters={"name": ("in", invoices), "is_return": 0},
		or_filters={"bill_no": ("is", "not set"), "bill_date": ("is", "not set")},
		pluck="name",
	)
	if missing:
		frappe.throw(
			_("Record the supplier's invoice number and date on {0} before paying it: suppliers are paid against their EFRIS invoice.").format(
				", ".join(sorted(missing))
			),
			title=_("Supplier Invoice Missing"),
		)


def _attach_project(doc):
	"""A payment goes with the project of what it pays, where that is one project, so the money in the bank can be told
	project by project."""
	if doc.get("project") or doc.payment_type == "Internal Transfer":
		return
	projects = {funds.document_project(ref.reference_doctype, ref.reference_name) for ref in doc.get("references") or []}
	if len(projects) == 1:
		doc.project = projects.pop()


def after_payment(doc, method=None):
	"""on_submit / on_cancel: refresh the paid figures, the payment plan and the claim status."""
	payment_plan.on_payment(doc, cancelled=doc.docstatus == 2)
	resource_allocation.on_transfer(doc, cancelled=doc.docstatus == 2)
	invoices = [r.reference_name for r in doc.get("references") or [] if r.reference_doctype == "Purchase Invoice"]
	orders = [r.reference_name for r in doc.get("references") or [] if r.reference_doctype == "Purchase Order"]
	projects = set()
	if invoices:
		projects.update(
			frappe.get_all("Purchase Invoice Item", filters={"parent": ("in", invoices)}, pluck="project", distinct=True)
		)
	if orders:
		projects.update(
			frappe.get_all("Purchase Order Item", filters={"parent": ("in", orders)}, pluck="project", distinct=True)
		)
	budget_engine.refresh_projects(projects)

	for ref in doc.get("references") or []:
		if ref.reference_doctype == "Sales Invoice":
			_sync_claim_payment(ref.reference_name)
	if doc.docstatus == 1:
		funds.tell_finance_of_receipt(doc)
		milestone_funds.tell_finance_to_allocate(doc)
		_tell_requesters(doc)


def _tell_requesters(doc):
	"""Whoever asked for what a supplier is paid for hears that it is paid: who raised the order and the material request
	behind it, the payment request, the requisition, the advance or the subcontract, and the project's manager. Staff paid
	their cash hear it from their requisition."""
	if doc.payment_type != "Pay" or doc.party_type != "Supplier":
		return
	refs = doc.get("references") or []
	invoices = [r.reference_name for r in refs if r.reference_doctype == "Purchase Invoice"]
	orders = {r.reference_name for r in refs if r.reference_doctype == "Purchase Order"}
	raised = {(r.reference_doctype, r.reference_name) for r in refs if r.reference_doctype == "Payment Request"}
	raised.update(
		(doctype, doc.get(field))
		for doctype, field in (("Procurement Requisition", "muhick_procurement_requisition"), ("Subcontract Advance", "muhick_subcontract_advance"))
		if doc.get(field)
	)
	if invoices:
		orders.update(
			frappe.get_all(
				"Purchase Invoice Item", filters={"parent": ("in", invoices), "purchase_order": ("is", "set")}, pluck="purchase_order", distinct=True
			)
		)
		raised.update(
			("Subcontract Agreement", agreement)
			for agreement in frappe.get_all(
				"Purchase Invoice", filters={"name": ("in", invoices), "muhick_subcontract_agreement": ("is", "set")}, pluck="muhick_subcontract_agreement"
			)
		)
	users = {frappe.db.get_value(doctype, name, "owner") for doctype, name in raised}
	if orders:
		users.update(frappe.get_all("Purchase Order", filters={"name": ("in", list(orders))}, pluck="owner"))
		requests = frappe.get_all(
			"Purchase Order Item", filters={"parent": ("in", list(orders)), "material_request": ("is", "set")}, pluck="material_request", distinct=True
		)
		if requests:
			users.update(frappe.get_all("Material Request", filters={"name": ("in", requests)}, pluck="owner"))
	projects = {doc.get("project")} | {funds.document_project(r.reference_doctype, r.reference_name) for r in refs}
	users.update(project_manager_of(project) for project in projects if project)
	users.discard(frappe.session.user)
	paid_for = ", ".join(sorted({r.reference_name for r in refs})) or doc.name
	notify(
		[user for user in users if user],
		_("{0} has been paid {1} for {2}.").format(doc.party_name or doc.party, fmt_money(doc.paid_amount, currency=doc.paid_from_account_currency), paid_for),
		doc=doc,
	)


def _sync_claim_payment(sales_invoice):
	claim = frappe.db.get_value("Sales Invoice", sales_invoice, "muhick_project_claim")
	if not claim:
		return
	si = frappe.db.get_value("Sales Invoice", sales_invoice, ["docstatus", "outstanding_amount"], as_dict=True)
	if si.docstatus != 1:
		return
	status = "Paid" if flt(si.outstanding_amount) <= 0.005 else "Invoiced"
	if frappe.db.get_value("Project Claim", claim, "status") in ("Invoiced", "Paid"):
		frappe.db.set_value("Project Claim", claim, "status", status)


# ------------------------------------------------------------------ Sales Invoice
def on_submit_sales_invoice(doc, method=None):
	claim = doc.get("muhick_project_claim")
	if claim:
		current = frappe.db.get_value("Project Claim", claim, ["status", "sales_invoice", "docstatus"], as_dict=True)
		if not current or current.docstatus != 1 or current.status not in ("Certified", "Invoiced"):
			frappe.throw(_("Project Claim {0} must be certified by the client before it is invoiced.").format(claim))
		if current.sales_invoice and current.sales_invoice != doc.name:
			frappe.throw(_("Project Claim {0} is already invoiced on {1}.").format(claim, current.sales_invoice))
		frappe.db.set_value("Project Claim", claim, {"status": "Invoiced", "sales_invoice": doc.name})
	if doc.get("muhick_retention_release"):
		frappe.db.set_value("Retention Release", doc.muhick_retention_release, "sales_invoice", doc.name)
	project_wip.release_on_invoice(doc)


def on_cancel_sales_invoice(doc, method=None):
	project_wip.cancel_release(doc)
	claim = doc.get("muhick_project_claim")
	if claim and frappe.db.get_value("Project Claim", claim, "sales_invoice") == doc.name:
		frappe.db.set_value("Project Claim", claim, {"status": "Certified", "sales_invoice": None})
	release = doc.get("muhick_retention_release")
	if release and frappe.db.get_value("Retention Release", release, "sales_invoice") == doc.name:
		frappe.db.set_value("Retention Release", release, "sales_invoice", None)


# ------------------------------------------------------------------ Sales Order
def on_submit_sales_order(doc, method=None):
	"""A project-based Sales Order notifies the Project Manager."""
	if doc.get("muhick_sale_type") in ("Project", "Additions"):
		notify_roles(
			PM,
			_("Sales Order {0} ({1}) is confirmed for {2}. The sales handover can start.").format(
				doc.name, _(doc.muhick_sale_type), doc.customer_name or doc.customer
			),
			doc=doc,
		)


def sale_type_changed(doc, method=None):
	"""An order made a project sale after it was submitted notifies the Project Manager too."""
	if doc.has_value_changed("muhick_sale_type"):
		on_submit_sales_order(doc)


def _check_payment_plan(doc):
	"""A supplier payment should come from an approved payment plan, for no more than the plan allows."""
	action = get_settings().payment_plan_control or "Warn"
	if action == "Off" or doc.payment_type != "Pay" or doc.party_type != "Supplier":
		return
	approved = payment_plan.approved_amount_for(doc)
	if approved is None:
		message = _("This supplier payment is not on an approved Payment Plan.")
		if action == "Block" and doc.docstatus == 1:
			frappe.throw(message, title=_("Payment Plan Required"))
		if doc.docstatus == 0:
			frappe.msgprint(message, indicator="orange", alert=True)
		return
	# the plan is in the company's currency, whichever account pays
	paid = flt(doc.base_paid_amount) or flt(doc.paid_amount)
	if paid > approved + 0.5:
		frappe.throw(
			_("The payment ({0}) is more than the amount approved on the payment plan ({1}).").format(
				frappe.format_value(paid, "Currency"), frappe.format_value(approved, "Currency")
			)
		)


# ------------------------------------------------------------------ Payment Request
def validate_payment_request(doc, method=None):
	"""A request on an administration purchase goes straight to Finance. A supplier is paid against an order or an
	invoice, so a request to pay one is raised from it."""
	if doc.payment_request_type == "Outward" and doc.party_type == "Supplier" and doc.reference_doctype not in ("Purchase Order", "Purchase Invoice"):
		frappe.throw(_("Raise the payment request from the supplier's purchase order or invoice: Create > Payment Request."))
	if doc.reference_doctype == "Purchase Order":
		doc.muhick_administration = administration_order([{"purchase_order": doc.reference_name}])
	elif doc.reference_doctype == "Purchase Invoice":
		rows = frappe.get_all("Purchase Invoice Item", filters={"parent": doc.reference_name}, fields=["purchase_order"])
		doc.muhick_administration = administration_order(rows)


def on_submit_payment_request(doc, method=None):
	"""A payment request once approved goes to Finance for the next payment plan."""
	if doc.payment_request_type == "Outward":
		notify_roles(
			FINANCE_ROLES,
			_("Payment request {0} for {1} {2} is waiting to be planned for payment.").format(
				doc.name, _(doc.reference_doctype), doc.reference_name
			),
			doc=doc,
		)


# ------------------------------------------------------------------ Journal Entry
def on_submit_journal_entry(doc, method=None):
	reimbursement_claim.on_refund(doc)
	payment_plan.on_journal_entry(doc)


def on_cancel_journal_entry(doc, method=None):
	reimbursement_claim.on_refund(doc, cancelled=True)
	payment_plan.on_journal_entry(doc, cancelled=True)
	cash_requisition.on_entry_cancelled(doc)
