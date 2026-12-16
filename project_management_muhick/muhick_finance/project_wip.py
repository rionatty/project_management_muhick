# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""A project's work in progress. Material issued to a project (a Stock Entry, Material Issue) and goods delivered for it
(a Delivery Note) are not a cost yet: they are held on the company's Project WIP Account until the project is invoiced.
Each invoice of the project then takes to cost of sales what the project holds there, on the invoice's date, but for
goods on delivery notes not billed yet, which wait for their own invoice. Every posting to that account names its
project."""

import frappe
from frappe import _
from frappe.utils import flt

from project_management_muhick.utils import calc

WIP_FIELD = "muhick_project_wip_account"
# what the work in progress account cannot be: stock is valued by its warehouses, money and parties are not a cost, and
# capital work in progress belongs to fixed assets
NOT_WIP_TYPES = ("Stock", "Bank", "Cash", "Receivable", "Payable", "Capital Work in Progress")
# delivery notes with something still to bill (the standard statuses)
TO_BILL = ("To Bill", "Partially Billed")


def configured_account(company) -> str | None:
	return frappe.get_cached_value("Company", company, WIP_FIELD) if company else None


def wip_account(company) -> str:
	"""The company's Project WIP Account, checked: an asset ledger of the company that is not stock, money or a party."""
	account = configured_account(company)
	if not account:
		frappe.throw(
			_("Set the Project WIP Account of company {0}. What is issued or delivered to a project is held there until the project is invoiced.").format(company),
			title=_("Project WIP Account"),
		)
	details = frappe.get_cached_value("Account", account, ["company", "root_type", "account_type", "is_group", "disabled"], as_dict=True)
	if (
		not details
		or details.company != company
		or details.root_type != "Asset"
		or details.is_group
		or details.disabled
		or details.account_type in NOT_WIP_TYPES
	):
		frappe.throw(
			_("The Project WIP Account of company {0}, {1}, must be an asset account of that company: not a group, and not a stock, bank, cash, receivable, payable or capital work in progress account.").format(company, account),
			title=_("Project WIP Account"),
		)
	return account


# ------------------------------------------------------------------ issued and delivered: held
def hold_issues(doc):
	"""Stock Entry, on submit: material issued to a project is held in its work in progress, not spent. A disposal is a
	loss and keeps its own account."""
	issue = doc.purpose == "Material Issue" and not doc.get("muhick_is_disposal")
	_hold(doc, lambda row: issue, "stock_adjustment_account")


def hold_deliveries(doc):
	"""Delivery Note, on submit: goods delivered for a project are held in its work in progress until they are invoiced.
	Goods invoiced already (a delivery made from the invoice) are a cost at once, as the standard posts them."""
	_hold(doc, lambda row: not row.get("against_sales_invoice"), "default_expense_account")


def _hold(doc, holds, standard_field):
	"""Lines for a project post to the work in progress account, each with its project. Set on submit, after every
	validation, so no other setting of the line's account comes after it. A line that came with that account from
	another document (an amendment or a copy) and is not for a project goes back to the company's standard account."""
	account = None
	for row in doc.get("items") or []:
		project = row.get("project") or doc.get("project")
		if project and holds(row):
			account = account or wip_account(doc.company)
			row.project = project
			row.expense_account = account
		elif row.get("expense_account") and row.expense_account == configured_account(doc.company):
			row.expense_account = frappe.get_cached_value("Company", doc.company, standard_field)


class DeliveryNoteWIP:
	"""Delivery Note: the standard allows only a profit and loss account on a delivered line; a line for a project posts
	to the work in progress account, an asset, instead."""

	def check_expense_account(self, item):
		account = item.get("expense_account")
		if account and (item.get("project") or self.get("project")) and account == configured_account(self.company):
			return None
		return super().check_expense_account(item)


def validate_gl_entry(doc, method=None):
	"""GL Entry: every posting to the work in progress account names its project. Reversals and reposts keep what the
	posting they repeat had."""
	if doc.get("project") or doc.get("is_cancelled") or doc.flags.get("from_repost"):
		return
	if doc.account and doc.account == configured_account(doc.company):
		frappe.throw(
			_("{0} {1} posts to the Project WIP Account {2} with no project. Give the line its project.").format(_(doc.voucher_type), doc.voucher_no, doc.account),
			title=_("Project WIP Account"),
		)


# ------------------------------------------------------------------ invoiced: to cost of sales
def release_on_invoice(invoice):
	"""Sales Invoice submitted: each project it bills moves its work in progress to cost of sales on the invoice's date."""
	if invoice.get("is_return") or invoice.get("is_opening") == "Yes":
		return
	account = configured_account(invoice.company)
	if not account:
		return
	for project in _projects(invoice):
		amount = release_amount(invoice.company, project, account, invoice.posting_date)
		if amount > 0:
			_post(invoice, project, account, amount)


def cancel_release(invoice):
	"""Sales Invoice cancelled: the cost of sales it took out of work in progress goes back there."""
	for name in frappe.get_all("Journal Entry", filters={"muhick_sales_invoice": invoice.name, "docstatus": 1}, pluck="name"):
		entry = frappe.get_doc("Journal Entry", name)
		entry.flags.ignore_permissions = True
		entry.cancel()


def _projects(invoice) -> list:
	named = [invoice.get("project")] + [row.get("project") for row in invoice.get("items") or []]
	return list(dict.fromkeys(project for project in named if project))


def release_amount(company, project, account, upto) -> float:
	"""What the project holds in work in progress on the day, less the cost of goods delivered to it and not billed yet."""
	held = frappe.db.sql(
		"""
		select ifnull(sum(debit - credit), 0) from `tabGL Entry`
		where is_cancelled = 0 and company = %(company)s and account = %(account)s and project = %(project)s
			and posting_date <= %(upto)s
		""",
		{"company": company, "account": account, "project": project, "upto": upto},
	)[0][0]
	waiting = sum(
		calc.unbilled_delivery_cost(-flt(line.value_out), line.amount, line.billed_amt, line.stock_qty, line.returned_qty)
		for line in _deliveries_to_bill(company, project, account, upto)
	)
	return flt(max(flt(held) - waiting, 0), 2)


def _deliveries_to_bill(company, project, account, upto) -> list:
	"""The project's delivered lines held in work in progress on delivery notes with something still to bill, each with
	the value its goods left the stores at."""
	return frappe.db.sql(
		"""
		select dni.amount, dni.billed_amt, dni.stock_qty, dni.returned_qty,
			(select ifnull(sum(sle.stock_value_difference), 0) from `tabStock Ledger Entry` sle
				where sle.voucher_type = 'Delivery Note' and sle.voucher_no = dn.name and sle.voucher_detail_no = dni.name
					and sle.is_cancelled = 0) as value_out
		from `tabDelivery Note Item` dni
		inner join `tabDelivery Note` dn on dn.name = dni.parent
		where dn.docstatus = 1 and dn.is_return = 0 and dn.status in %(to_bill)s and dn.company = %(company)s
			and dn.posting_date <= %(upto)s and dni.expense_account = %(account)s
			and coalesce(nullif(dni.project, ''), dn.project) = %(project)s
		""",
		{"company": company, "project": project, "account": account, "upto": upto, "to_bill": TO_BILL},
		as_dict=True,
	)


def _post(invoice, project, account, amount):
	cost_of_sales = frappe.get_cached_value("Company", invoice.company, "default_expense_account")
	if not cost_of_sales:
		frappe.throw(
			_("Set the Default Cost of Goods Sold Account of company {0}: a project's work in progress goes there when the project is invoiced.").format(invoice.company),
			title=_("Project WIP Account"),
		)
	cost_center = frappe.db.get_value("Project", project, "cost_center") or frappe.get_cached_value("Company", invoice.company, "cost_center")
	entry = frappe.new_doc("Journal Entry")
	entry.update(
		{
			"voucher_type": "Journal Entry",
			"company": invoice.company,
			"posting_date": invoice.posting_date,
			"user_remark": _("Cost of sales of project {0} out of its work in progress, invoiced on {1}").format(project, invoice.name),
			"muhick_sales_invoice": invoice.name,
		}
	)
	for row_account, side in ((cost_of_sales, "debit_in_account_currency"), (account, "credit_in_account_currency")):
		entry.append("accounts", {"account": row_account, side: amount, "project": project, "cost_center": cost_center})
	entry.flags.ignore_permissions = True
	entry.insert()
	entry.submit()
