# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Cash for the weeks ahead, Monday to Sunday from this week: the cash in the bank, what is expected in (client invoices by
their due date, certified work not yet invoiced on the client's credit terms, retention due back when the defects
liability period ends) against what is to go out (supplier invoices by their due date, orders not yet invoiced by their
terms, approved requisitions, casual sheets, expense claims, advances and bid securities by the date they are needed,
certified subcontract work, bank fees, and running costs at the last three months' average). Anything already overdue
falls in the first week; anything after the last week is left out."""

from collections import OrderedDict

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, flt, get_first_day, getdate, nowdate

from project_management_muhick.muhick_finance import finance_summary as figures

WEEKS = 13
# a client with no credit terms on its record pays this many days after its certificate
DEFAULT_CREDIT_DAYS = 30
APPROVED = "Approved"


def weeks(count=WEEKS, day=None) -> list:
	"""[(label, start, end)] of the weeks ahead, Monday to Sunday, this one first."""
	day = getdate(day or nowdate())
	monday = getdate(add_days(day, -day.weekday()))
	out = []
	for index in range(count):
		start = getdate(add_days(monday, 7 * index))
		out.append((start.strftime("%d %b"), start, getdate(add_days(start, 6))))
	return out


def forecast(company, count=WEEKS, day=None) -> frappe._dict:
	"""{weeks, opening, lines_in, lines_out, money_in, money_out, closing, lowest, lowest_week, short_week}."""
	periods = weeks(count, day)
	first, last = periods[0][1], periods[-1][2]
	lines_in, lines_out = OrderedDict(), OrderedDict()

	def place(lines, label, date, amount):
		amount = flt(amount)
		if abs(amount) < 0.005:
			return
		date = getdate(date) if date else first
		if date > last:
			return
		index = 0 if date < first else (date - first).days // 7
		lines.setdefault(label, [0.0] * count)[index] += amount

	_client_invoices(company, lambda date, amount: place(lines_in, _("Client invoices"), date, amount))
	_certified_to_invoice(company, lambda date, amount: place(lines_in, _("Certified work to invoice"), date, amount))
	_retention_due_back(company, lambda date, amount: place(lines_in, _("Retention due back"), date, amount))
	_supplier_invoices(company, lambda date, amount: place(lines_out, _("Supplier invoices"), date, amount))
	_orders(company, lambda date, amount: place(lines_out, _("Orders not yet invoiced"), date, amount))
	_approved(company, lambda date, amount: place(lines_out, _("Approved requisitions, labour and claims"), date, amount))
	_subcontract_work(company, lambda date, amount: place(lines_out, _("Certified subcontract work"), date, amount))
	_bank_fees(company, lambda date, amount: place(lines_out, _("Bank fees"), date, amount))
	weekly = running_costs(company, day) * 12 / 52
	for _label, start, _end in periods:
		place(lines_out, _("Running costs (last three months' average)"), start, weekly)

	opening = figures.cash_and_bank(company)
	money_in = [sum(values[index] for values in lines_in.values()) for index in range(count)]
	money_out = [sum(values[index] for values in lines_out.values()) for index in range(count)]
	closing, balance = [], opening
	for index in range(count):
		balance += money_in[index] - money_out[index]
		closing.append(balance)
	lowest_index = min(range(count), key=lambda index: closing[index]) if count else None
	short = next((index for index, value in enumerate(closing) if value < 0), None)
	return frappe._dict(
		weeks=periods,
		opening=opening,
		lines_in=lines_in,
		lines_out=lines_out,
		money_in=money_in,
		money_out=money_out,
		closing=closing,
		lowest=closing[lowest_index] if lowest_index is not None else opening,
		lowest_week=periods[lowest_index] if lowest_index is not None else None,
		short_week=periods[short] if short is not None else None,
	)


def _owed(table, company):
	return frappe.db.sql(
		f"""
		select due_date, case when party_account_currency = %(currency)s then outstanding_amount
			else outstanding_amount * conversion_rate end
		from `tab{table}` where docstatus = 1 and company = %(company)s and outstanding_amount > 0
		""",
		{"company": company, "currency": figures.currency_of(company)},
	)


def _client_invoices(company, add):
	"""What clients owe by its due date, but the retention held on a claim: that comes back with the end of the defects
	liability period (_retention_due_back)."""
	for due_date, owed, retention in frappe.db.sql(
		"""
		select due_date, case when party_account_currency = %(currency)s then outstanding_amount
			else outstanding_amount * conversion_rate end,
			ifnull(muhick_retention_amount, 0) * conversion_rate
		from `tabSales Invoice` where docstatus = 1 and company = %(company)s and outstanding_amount > 0
		""",
		{"company": company, "currency": figures.currency_of(company)},
	):
		add(due_date, max(flt(owed) - max(flt(retention), 0), 0))


def _supplier_invoices(company, add):
	for due_date, owed in _owed("Purchase Invoice", company):
		add(due_date, owed)


def credit_days(customer) -> int:
	"""The credit days of a client's payment terms, else the usual thirty."""
	template = frappe.db.get_value("Customer", customer, "payment_terms") if customer else None
	days = frappe.get_all("Payment Terms Template Detail", filters={"parent": template}, pluck="credit_days") if template else []
	return max((cint(value) for value in days), default=0) or DEFAULT_CREDIT_DAYS


def _certified_to_invoice(company, add):
	"""Claims the client has certified and Finance has not yet invoiced: paid on the client's terms from the certificate,
	less the retention held and the advance recovered."""
	from project_management_muhick.muhick_projects.project_billing import certified_claims

	for claim in certified_claims("and inv.company = %(company)s and inv.docstatus = 0", {"company": company}):
		due = flt(claim.grand_total) - flt(claim.retention) - flt(claim.advance)
		add(add_days(claim.certified_on or nowdate(), credit_days(claim.customer)), due)


def _retention_due_back(company, add):
	"""Retention still held, paid back on the client's terms once the defects liability period ends."""
	for project in frappe.get_all(
		"Project",
		filters={"company": company, "muhick_dlp_end_date": ("is", "set")},
		fields=["customer", "muhick_dlp_end_date", "muhick_retention_held", "muhick_retention_released"],
	):
		held = flt(project.muhick_retention_held) - flt(project.muhick_retention_released)
		if held > 0:
			add(add_days(project.muhick_dlp_end_date, credit_days(project.customer)), held)


def _orders(company, add):
	"""Orders not yet invoiced, by their terms, as the payables sheet has them."""
	from project_management_muhick.muhick_finance.report.payables_sheet import payables_sheet

	_columns, rows, *_rest = payables_sheet.execute({"company": company, "show": "Orders"})
	for row in rows:
		if row.get("document") and row.get("document_type") == "Purchase Order":
			add(row.get("due_date"), row.get("to_pay"))


def _approved(company, add):
	"""What is approved and waiting to be paid, by the date it is needed (else straight away)."""
	sources = (
		("Project Requisition", "total_amount", "required_by"),
		("Sales Requisition", "total_amount", "required_by"),
		("Casual Sheet", "total_amount", "period_to"),
		("Reimbursement Claim", "total_amount", None),
		("Subcontract Advance", "amount", "request_date"),
		("Bid Security Request", "funds_required", "required_by"),
	)
	for doctype, amount, needed in sources:
		fields = [f"{amount} as amount"] + ([f"{needed} as needed"] if needed else [])
		for row in frappe.get_all(doctype, filters={"company": company, "docstatus": 1, "status": APPROVED}, fields=fields):
			add(row.get("needed"), row.amount)
	# those who spent more than they were given are refunded
	for doctype in ("Project Requisition", "Sales Requisition"):
		for row in frappe.get_all(
			doctype,
			filters={"company": company, "docstatus": 1, "status": "Accounted", "reimbursement_due": (">", 0)},
			fields=["reimbursement_due", "reimbursed_amount"],
		):
			add(None, flt(row.reimbursement_due) - flt(row.reimbursed_amount))


def _subcontract_work(company, add):
	"""Certified subcontract work not yet invoiced: what is payable on it now."""
	for note in frappe.db.sql(
		"""
		select note.net_payable from `tabService Receipt Note` note
		where note.docstatus = 1 and note.company = %(company)s
			and not exists (select 1 from `tabPurchase Invoice` pi where pi.muhick_service_receipt_note = note.name and pi.docstatus = 1)
		""",
		{"company": company},
	):
		add(None, note[0])


def _bank_fees(company, add):
	instruments = frappe.get_all("Bank Instrument", filters={"company": company}, pluck="name")
	if not instruments:
		return
	for fee in frappe.get_all(
		"Bank Instrument Fee", filters={"parent": ("in", instruments), "parenttype": "Bank Instrument", "paid": 0}, fields=["due_date", "amount"]
	):
		add(fee.due_date, fee.amount)


def running_costs(company, day=None) -> float:
	"""A month's running costs: what was spent on no project, on average over the last three whole months."""
	this_month = getdate(get_first_day(day or nowdate()))
	start, end = getdate(add_months(this_month, -3)), getdate(add_days(this_month, -1))
	total = flt(
		frappe.db.sql(
			"""
			select sum(gle.debit - gle.credit) from `tabGL Entry` gle
			inner join `tabAccount` account on account.name = gle.account
			where gle.is_cancelled = 0 and gle.company = %(company)s and account.root_type = 'Expense'
				and ifnull(account.account_type, '') not in %(types)s and ifnull(gle.project, '') = ''
				and gle.posting_date between %(start)s and %(end)s
			""",
			{"company": company, "types": figures.NOT_SPENDING, "start": start, "end": end},
		)[0][0]
	)
	return max(total / 3, 0.0)
