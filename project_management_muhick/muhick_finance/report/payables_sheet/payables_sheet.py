# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Finance's payables sheet: what is owed to each supplier and when it falls due. Invoices booked and not yet paid, and
orders not yet invoiced, since most suppliers issue their invoice only when they are about to be paid: an order owes
from the day it is placed, by its terms. Each line says whether it is already on a payment plan."""

from collections import defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate, nowdate

from project_management_muhick.muhick_finance import funds

INVOICE, ORDER = "Purchase Invoice", "Purchase Order"
# due within this many days is due this week
WEEK = 7
# a plan line still to be paid from
LIVE_LINE = "p.docstatus < 2 and p.status in ('Draft', 'Pending Approval', 'Approved') and l.line_status in ('Proposed', 'Approved', 'Held')"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.company = filters.company or frappe.defaults.get_user_default("Company")
	currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	rows = []
	if filters.show != "Orders":
		rows += _invoices(filters, currency)
	if filters.show != "Invoices":
		rows += _orders(filters, currency)
	if filters.project:
		rows = [row for row in rows if row.project == filters.project]
	today = getdate(nowdate())
	for row in rows:
		row.days = date_diff(row.due_date, today) if row.due_date else None
		row.status = _status(row)
	if filters.due_by:
		rows = [row for row in rows if row.due_date and getdate(row.due_date) <= getdate(filters.due_by)]
	_on_plans(rows)
	rows.sort(key=lambda r: (getdate(r.due_date) if r.due_date else date.max, r.supplier_name or "", r.document))
	return _columns(), rows + _total(rows), None, None, _summary(rows, currency)


def _invoices(filters, currency) -> list:
	conditions = {"company": filters.company, "docstatus": 1, "outstanding_amount": (">", 0)}
	if filters.supplier:
		conditions["supplier"] = filters.supplier
	rows = []
	for invoice in frappe.get_all(
		INVOICE,
		filters=conditions,
		fields=[
			"name", "supplier", "supplier_name", "bill_no", "posting_date", "due_date", "outstanding_amount",
			"party_account_currency", "conversion_rate", "on_hold", "payment_terms_template",
		],
	):
		owed = _in_company_currency(currency, invoice.party_account_currency, invoice.outstanding_amount, invoice.conversion_rate)
		rows.append(
			frappe._dict(
				supplier=invoice.supplier,
				supplier_name=invoice.supplier_name,
				document_type=INVOICE,
				document=invoice.name,
				supplier_invoice=invoice.bill_no,
				project=funds.document_project(INVOICE, invoice.name),
				terms=invoice.payment_terms_template,
				document_date=invoice.posting_date,
				due_date=invoice.due_date,
				amount=owed,
				advance_paid=0,
				to_pay=owed,
				on_hold=invoice.on_hold,
			)
		)
	return rows


def _orders(filters, currency) -> list:
	conditions = {"company": filters.company, "docstatus": 1, "per_billed": ("<", 100), "status": ("not in", ("Closed", "Completed"))}
	if filters.supplier:
		conditions["supplier"] = filters.supplier
	orders = frappe.get_all(
		ORDER,
		filters=conditions,
		fields=[
			"name", "supplier", "supplier_name", "transaction_date", "schedule_date", "base_grand_total", "base_rounded_total",
			"per_billed", "per_received", "advance_paid", "party_account_currency", "conversion_rate", "payment_terms_template",
			"muhick_procurement_requisition", "muhick_payment_type", "muhick_advance_percent", "muhick_credit_days", "muhick_estimated_arrival",
		],
	)
	if not orders:
		return []
	names = tuple(order.name for order in orders)
	received_on = dict(
		frappe.db.sql(
			"""
			select item.purchase_order, min(receipt.posting_date) from `tabPurchase Receipt Item` item
			inner join `tabPurchase Receipt` receipt on receipt.name = item.parent
			where receipt.docstatus = 1 and item.purchase_order in %(orders)s
			group by item.purchase_order
			""",
			{"orders": names},
		)
	)
	schedules = defaultdict(list)
	for row in frappe.get_all(
		"Payment Schedule",
		filters={"parenttype": ORDER, "parent": ("in", names)},
		fields=["parent", "due_date", "outstanding"],
		order_by="due_date asc",
	):
		schedules[row.parent].append(row)
	requisitions = {order.muhick_procurement_requisition for order in orders if order.muhick_procurement_requisition}
	terms = {
		(row.parent, row.supplier): row
		for row in frappe.get_all(
			"Procurement Requisition Supplier",
			filters={"parenttype": "Procurement Requisition", "parent": ("in", list(requisitions) or [""])},
			fields=["parent", "supplier", "payment_terms_type", "advance_percent", "credit_days"],
		)
	}
	rows = []
	for order in orders:
		total = flt(order.base_rounded_total) or flt(order.base_grand_total)
		not_invoiced = total * (100 - flt(order.per_billed)) / 100
		if not_invoiced < 0.01:
			continue
		advance = _in_company_currency(currency, order.party_account_currency, order.advance_paid, order.conversion_rate)
		# the order's own terms, else its supplier's on the requisition
		requisition = (
			frappe._dict(payment_terms_type=order.muhick_payment_type, advance_percent=order.muhick_advance_percent, credit_days=order.muhick_credit_days)
			if order.muhick_payment_type
			else terms.get((order.muhick_procurement_requisition, order.supplier))
		)
		rows.append(
			frappe._dict(
				supplier=order.supplier,
				supplier_name=order.supplier_name,
				document_type=ORDER,
				document=order.name,
				project=funds.document_project(ORDER, order.name),
				terms=_terms(order, requisition),
				received=_received(order),
				document_date=order.transaction_date,
				due_date=_order_due(order, requisition, received_on.get(order.name), schedules.get(order.name), advance),
				amount=not_invoiced,
				advance_paid=advance,
				# an advance comes off what the order owes until the first invoice takes it up
				to_pay=max(not_invoiced - advance, 0) if not flt(order.per_billed) else not_invoiced,
			)
		)
	return rows


def _order_due(order, requisition, received, schedule, advance):
	"""When an order is to be paid, by its payment terms: on credit, the credit days after the goods come, or are due
	to; on delivery, when they come; an advance at once, until it is paid. Otherwise by the order's payment schedule, or
	when the goods are needed."""
	arrives = received or order.get("muhick_estimated_arrival") or order.schedule_date or order.transaction_date
	kind = requisition.payment_terms_type if requisition else None
	if kind == "Credit":
		return add_days(arrives, cint(requisition.credit_days))
	if kind == "On Delivery":
		return arrives
	if kind == "Advance":
		return arrives if advance else order.transaction_date
	unpaid = [row for row in schedule or [] if flt(row.outstanding) > 0] or schedule or []
	if unpaid:
		return unpaid[0].due_date
	return order.schedule_date or order.transaction_date


def _terms(order, requisition) -> str | None:
	kind = requisition.payment_terms_type if requisition else None
	if kind == "Credit" and cint(requisition.credit_days):
		return _("Credit, {0} days").format(cint(requisition.credit_days))
	if kind == "Advance" and flt(requisition.advance_percent):
		return _("Advance, {0}%").format(f"{flt(requisition.advance_percent):g}")
	return _(kind) if kind else order.payment_terms_template


def _received(order) -> str:
	if flt(order.per_received) >= 99.99:
		return _("Received")
	return _("Part Received") if flt(order.per_received) > 0 else _("Not Received")


def _in_company_currency(currency, account_currency, amount, rate) -> float:
	"""What is kept in the currency of the supplier's account, in the company's."""
	if not account_currency or account_currency == currency:
		return flt(amount)
	return flt(amount) * (flt(rate) or 1)


def _status(row) -> str:
	if row.get("on_hold"):
		return _("On Hold")
	if flt(row.to_pay) < 0.01:
		return _("Paid in Advance")
	if row.days is None:
		return _("Not Scheduled")
	if row.days < 0:
		return _("Overdue")
	return _("Due This Week") if row.days <= WEEK else _("Due Later")


def _on_plans(rows):
	"""The payment plan each line is on, where it is still to be paid from one: an invoice by itself, an order through its
	payment request or its requisition."""
	plan_of = {}
	invoices = tuple(row.document for row in rows if row.document_type == INVOICE)
	if invoices:
		for name, plan in frappe.db.sql(
			f"""
			select l.reference_name, p.name from `tabPayment Plan Line` l inner join `tabPayment Plan` p on p.name = l.parent
			where l.reference_doctype = 'Purchase Invoice' and l.reference_name in %(names)s and {LIVE_LINE}
			order by p.creation
			""",
			{"names": invoices},
		):
			plan_of[(INVOICE, name)] = plan
	orders = tuple(row.document for row in rows if row.document_type == ORDER)
	if orders:
		for name, plan in frappe.db.sql(
			f"""
			select request.reference_name, p.name from `tabPayment Plan Line` l
			inner join `tabPayment Plan` p on p.name = l.parent
			inner join `tabPayment Request` request on request.name = l.reference_name
			where l.reference_doctype = 'Payment Request' and request.reference_doctype = 'Purchase Order'
				and request.reference_name in %(names)s and {LIVE_LINE}
			union all
			select po.name, p.name from `tabPayment Plan Line` l
			inner join `tabPayment Plan` p on p.name = l.parent
			inner join `tabPurchase Order` po on po.muhick_procurement_requisition = l.reference_name and po.supplier = l.supplier
			where l.reference_doctype = 'Procurement Requisition' and po.name in %(names)s and {LIVE_LINE}
			""",
			{"names": orders},
		):
			plan_of[(ORDER, name)] = plan
	for row in rows:
		row.payment_plan = plan_of.get((row.document_type, row.document))


def _total(rows) -> list:
	if not rows:
		return []
	return [
		{
			"supplier_name": _("Total"),
			"amount": sum(flt(row.amount) for row in rows),
			"advance_paid": sum(flt(row.advance_paid) for row in rows),
			"to_pay": sum(flt(row.to_pay) for row in rows),
			"bold": 1,
		}
	]


def _summary(rows, currency) -> list:
	def owed(test):
		return sum(flt(row.to_pay) for row in rows if test(row))

	return [
		{"value": owed(lambda r: r.status == _("Overdue")), "label": _("Overdue"), "datatype": "Currency", "currency": currency, "indicator": "Red"},
		{"value": owed(lambda r: r.status == _("Due This Week")), "label": _("Due This Week"), "datatype": "Currency", "currency": currency, "indicator": "Orange"},
		{"value": owed(lambda r: r.document_type == ORDER), "label": _("On Orders Not Yet Invoiced"), "datatype": "Currency", "currency": currency, "indicator": "Blue"},
		{"value": owed(lambda r: True), "label": _("Still to Pay"), "datatype": "Currency", "currency": currency, "indicator": "Blue"},
	]


def _columns() -> list:
	return [
		{"fieldname": "supplier", "label": _("Supplier"), "fieldtype": "Link", "options": "Supplier", "width": 120},
		{"fieldname": "supplier_name", "label": _("Supplier Name"), "fieldtype": "Data", "width": 190},
		{"fieldname": "document_type", "label": _("Owed On"), "fieldtype": "Link", "options": "DocType", "width": 130},
		{"fieldname": "document", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "document_type", "width": 160},
		{"fieldname": "supplier_invoice", "label": _("Supplier Invoice No"), "fieldtype": "Data", "width": 140},
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 120},
		{"fieldname": "terms", "label": _("Terms"), "fieldtype": "Data", "width": 130},
		{"fieldname": "received", "label": _("Goods"), "fieldtype": "Data", "width": 110},
		{"fieldname": "document_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "due_date", "label": _("Due Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "days", "label": _("Days to Due"), "fieldtype": "Int", "width": 100},
		{"fieldname": "amount", "label": _("Owed"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "advance_paid", "label": _("Advance Paid"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "to_pay", "label": _("Still to Pay"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "payment_plan", "label": _("Payment Plan"), "fieldtype": "Link", "options": "Payment Plan", "width": 140},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 120},
	]
