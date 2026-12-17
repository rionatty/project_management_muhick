# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Finance across the departments: the figures of the Finance Dashboard and the Finance Summary, in the company's currency.
Balances (cash, what clients owe, what is owed to suppliers, staff cash, tax) are told from the ledgers as at any date;
what documents still owe (orders not invoiced, facilities, contracts) is as it stands now."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, add_months, date_diff, flt, get_first_day, getdate, nowdate

from project_management_muhick.muhick_finance import funds, milestone_funds
from project_management_muhick.muhick_projects import budget_engine
from project_management_muhick.utils.common import COO, FM, FO, GM, user_has_any_role

# who sees the company's figures
VIEWERS = (FM, FO, GM, COO, "Accounts Manager", "System Manager")
GIVEN = ("Paid", "Accountability Submitted", "Accounted", "Closed")
OPEN_PROJECT = ("not in", ("Cancelled", "Completed"))
# expense postings that are nobody's spending: depreciation (equipment is charged by its hire) and stock revalued
NOT_SPENDING = ("Depreciation", "Stock Adjustment")
CACHE_SECONDS = 900


def check_viewer():
	if not user_has_any_role(*VIEWERS):
		frappe.throw(_("Only Finance and management see these figures."), frappe.PermissionError)


def cached(key, compute, seconds=CACHE_SECONDS):
	"""A heavy figure kept for a quarter of an hour, so the dashboard opens quickly."""
	key = f"muhick_finance:{key}"
	value = frappe.cache.get_value(key)
	if value is None:
		value = compute()
		frappe.cache.set_value(key, value, expires_in_sec=seconds)
	return value


def currency_of(company) -> str:
	return frappe.get_cached_value("Company", company, "default_currency")


def _scalar(query, values) -> float:
	return flt(frappe.db.sql(query, values)[0][0])


# ------------------------------------------------------------------ balances, as at a date
def cash_by_account(company, upto=None) -> list:
	"""[(account, balance)] of the bank and cash accounts as at a date, in the company's currency."""
	return [
		(account, flt(balance))
		for account, balance in frappe.db.sql(
			"""
			select gle.account, sum(gle.debit - gle.credit) from `tabGL Entry` gle
			inner join `tabAccount` account on account.name = gle.account
			where gle.is_cancelled = 0 and gle.company = %(company)s and account.account_type in ('Bank', 'Cash')
				and gle.posting_date <= %(upto)s
			group by gle.account order by gle.account
			""",
			{"company": company, "upto": upto or nowdate()},
		)
	]


def cash_and_bank(company, upto=None) -> float:
	return sum(balance for _account, balance in cash_by_account(company, upto))


def _ledger_owed(company, account_type, upto=None, overdue=False) -> float:
	"""What clients owe (Receivable) or is owed to suppliers (Payable) as at a date, from the payment ledger: each invoice
	less what was paid or set against it by then. An advance not yet set against an invoice is left out."""
	upto = getdate(upto or nowdate())
	sign = 1 if account_type == "Receivable" else -1
	total = 0.0
	for row in frappe.db.sql(
		"""
		select ple.against_voucher_no, sum(ple.amount) as owed,
			max(case when ple.voucher_no = ple.against_voucher_no then ple.due_date end) as due_date
		from `tabPayment Ledger Entry` ple
		where ple.company = %(company)s and ple.account_type = %(type)s and ple.delinked = 0 and ple.posting_date <= %(upto)s
		group by ple.against_voucher_type, ple.against_voucher_no
		""",
		{"company": company, "type": account_type, "upto": upto},
		as_dict=True,
	):
		owed = sign * flt(row.owed)
		if owed <= 0.005 or (overdue and not (row.due_date and getdate(row.due_date) < upto)):
			continue
		total += owed
	return total


def receivable(company, upto=None) -> float:
	return _ledger_owed(company, "Receivable", upto)


def payable(company, upto=None) -> float:
	return _ledger_owed(company, "Payable", upto)


def overdue_payable(company, upto=None) -> float:
	return _ledger_owed(company, "Payable", upto, overdue=True)


def staff_cash(company, upto=None) -> float:
	"""What staff hold of the company's money, still to be accounted for: the balance of the staff advance account."""
	settings = frappe.get_cached_doc("Company", company)
	account = settings.get("muhick_staff_advance_account") or settings.get("default_employee_advance_account")
	if not account:
		return 0.0
	return _scalar(
		"select sum(debit - credit) from `tabGL Entry` where is_cancelled = 0 and account = %(account)s and posting_date <= %(upto)s",
		{"account": account, "upto": upto or nowdate()},
	)


# ------------------------------------------------------------------ as documents stand now
def owed_on_orders(company) -> float:
	"""What approved orders still owe and their suppliers have not invoiced yet."""
	return _scalar(
		"""
		select sum(base_grand_total * (100 - per_billed) / 100) from `tabPurchase Order`
		where docstatus = 1 and company = %(company)s and per_billed < 100 and status not in ('Closed', 'Completed')
		""",
		{"company": company},
	)


def received_not_invoiced(company) -> float:
	return _scalar(
		"""
		select sum(greatest(ifnull(poi.received_qty, 0) * ifnull(poi.rate, 0) - ifnull(poi.billed_amt, 0), 0) * ifnull(po.conversion_rate, 1))
		from `tabPurchase Order Item` poi inner join `tabPurchase Order` po on po.name = poi.parent
		where po.docstatus = 1 and po.company = %(company)s
		""",
		{"company": company},
	)


def bank_facilities_available(company) -> float:
	return sum(flt(value) for value in frappe.get_all("Bank Facility", filters={"company": company}, pluck="available"))


def bid_securities(company) -> float:
	return sum(
		flt(value)
		for value in frappe.get_all(
			"Bank Instrument", filters={"company": company, "instrument_type": "Bid Security", "status": "Active"}, pluck="amount"
		)
	)


def open_projects(company) -> list:
	return frappe.get_all("Project", filters={"company": company, "status": OPEN_PROJECT}, pluck="name")


def funds_not_allocated(company) -> float:
	"""Money the open projects hold and have not allocated to their milestones yet."""
	cash = funds.positions(company, pooled=True)
	return sum(
		max(milestone_funds.position(project, company, cash=cash[project].available).unallocated, 0.0) for project in open_projects(company)
	)


def contract_value(company) -> float:
	return sum(budget_engine.revised_contract_value(project) for project in open_projects(company))


def retention_held(company) -> float:
	return sum(
		flt(row.muhick_retention_held) - flt(row.muhick_retention_released)
		for row in frappe.get_all(
			"Project", filters={"company": company}, fields=["muhick_retention_held", "muhick_retention_released"]
		)
	)


def project_costs(company, refresh=False) -> list:
	"""The approved budgets of the open projects with their position; worked out afresh when asked."""
	projects = open_projects(company)
	budgets = frappe.get_all("Project Budget", filters={"docstatus": 1, "project": ("in", projects or [""])}, pluck="project")
	if refresh:
		for project in budgets:
			budget_engine.update_budget(project)
	return frappe.get_all(
		"Project Budget",
		filters={"docstatus": 1, "project": ("in", budgets or [""])},
		fields=["project", "total_current_budget", "total_committed", "total_actual", "forecast_margin", "contract_value"],
		order_by="project asc",
	)


# ------------------------------------------------------------------ flows over a period
def _sum_of(doctype, field, filters) -> float:
	return sum(flt(value) for value in frappe.get_all(doctype, filters=filters, pluck=field))


def received_from_clients(company, start, end) -> float:
	return _sum_of(
		"Payment Entry",
		"base_received_amount",
		{"company": company, "docstatus": 1, "payment_type": "Receive", "party_type": "Customer", "posting_date": ("between", (start, end))},
	)


def paid_out(company, start, end) -> float:
	return _sum_of("Payment Entry", "base_paid_amount", {"company": company, "docstatus": 1, "payment_type": "Pay", "posting_date": ("between", (start, end))})


def invoiced(company, start, end) -> float:
	return _sum_of("Sales Invoice", "base_net_total", {"company": company, "docstatus": 1, "posting_date": ("between", (start, end))})


def certified(company, start, end) -> float:
	"""Work the clients certified, by the certificate's date: the claims certified, invoiced or not, less credit notes."""
	from project_management_muhick.muhick_projects.project_billing import certified_claims

	claims = certified_claims(
		"and inv.company = %(company)s and ifnull(inv.muhick_certificate_date, inv.posting_date) between %(start)s and %(end)s",
		{"company": company, "start": start, "end": end},
	)
	return sum(flt(claim.work) for claim in claims)


def orders_placed(company, start, end) -> float:
	return _sum_of("Purchase Order", "base_grand_total", {"company": company, "docstatus": 1, "transaction_date": ("between", (start, end))})


def orders_won(company, start, end) -> float:
	return _sum_of("Sales Order", "base_net_total", {"company": company, "docstatus": 1, "transaction_date": ("between", (start, end))})


def bid_spending(company, start, end) -> float:
	"""Money given out for bids: what the sales requisitions issued."""
	return _sum_of(
		"Sales Requisition",
		"amount_issued",
		{"company": company, "docstatus": 1, "status": ("in", GIVEN), "requisition_date": ("between", (start, end))},
	)


def fleet_spending(company, start, end) -> float:
	"""Fuel and vehicle servicing approved in the period."""
	fuel = _sum_of("Fuel Requisition", "amount", {"company": company, "docstatus": 1, "status": "Approved", "requisition_date": ("between", (start, end))})
	service = _sum_of(
		"Vehicle Service Request",
		"estimated_cost",
		{"company": company, "docstatus": 1, "status": ("in", ("Approved", "Completed")), "request_date": ("between", (start, end))},
	)
	return fuel + service


def income_by_source(company, start, end) -> dict:
	"""{income account: income}: each income account is a source (construction, supplies, consultancy, car hire...)."""
	out = defaultdict(float)
	for account, value in frappe.db.sql(
		"""
		select gle.account, sum(gle.credit - gle.debit) from `tabGL Entry` gle
		inner join `tabAccount` account on account.name = gle.account
		where gle.is_cancelled = 0 and gle.company = %(company)s and account.root_type = 'Income'
			and gle.posting_date between %(start)s and %(end)s
		group by gle.account
		""",
		{"company": company, "start": start, "end": end},
	):
		out[_short(account)] += flt(value)
	return dict(out)


def _expenses(company, start, end, spending=True) -> list:
	"""[(cost centre, account type, amount)] of the expenses in a period: what was spent, or else what nobody spent."""
	condition = "not in" if spending else "in"
	return frappe.db.sql(
		f"""
		select gle.cost_center, account.account_type, sum(gle.debit - gle.credit) from `tabGL Entry` gle
		inner join `tabAccount` account on account.name = gle.account
		where gle.is_cancelled = 0 and gle.company = %(company)s and account.root_type = 'Expense'
			and ifnull(account.account_type, '') {condition} %(types)s and gle.posting_date between %(start)s and %(end)s
		group by gle.cost_center, account.account_type
		""",
		{"company": company, "start": start, "end": end, "types": NOT_SPENDING},
	)


def spending_by_department(company, start, end) -> dict:
	"""{cost centre: what it spent}: the company's cost centres are its departments. Depreciation and stock revaluation
	are told apart, as nobody spent them."""
	out = defaultdict(float)
	for cost_center, _type, value in _expenses(company, start, end):
		out[_short(cost_center) if cost_center else _("Not Given")] += flt(value)
	return dict(out)


def non_cash_costs(company, start, end) -> dict:
	labels = {"Depreciation": _("Depreciation"), "Stock Adjustment": _("Stock revalued")}
	out = defaultdict(float)
	for _cost_center, account_type, value in _expenses(company, start, end, spending=False):
		out[labels.get(account_type, account_type)] += flt(value)
	return dict(out)


def department_groups(company) -> dict:
	"""{cost centre: the group it sits in}, both without the company's abbreviation."""
	return {
		_short(row.name): _short(row.parent_cost_center) if row.parent_cost_center else ""
		for row in frappe.get_all("Cost Center", filters={"company": company, "is_group": 0}, fields=["name", "parent_cost_center"])
	}


def _short(name) -> str:
	"""An account or cost centre without the company's abbreviation after it."""
	return name.rsplit(" - ", 1)[0] if name and " - " in name else name


# ------------------------------------------------------------------ taxes due to URA
def tax_period(day=None) -> tuple:
	"""The month whose withholding tax and VAT fall due on the next 15th, and that 15th."""
	day = getdate(day or nowdate())
	month = getdate(add_months(get_first_day(day), -1)) if day.day <= 15 else getdate(get_first_day(day))
	following = getdate(add_months(month, 1))
	return str(month), str(add_days(following, -1)), str(add_days(following, 14))


def withholding_accounts(company) -> list:
	return sorted(set(frappe.get_all("Tax Withholding Account", filters={"company": company}, pluck="account")))


def withholding_deducted(company, start, end) -> float:
	"""Withholding tax deducted from suppliers in a period: what is to be paid over to URA."""
	accounts = withholding_accounts(company)
	if not accounts:
		return 0.0
	return _scalar(
		"""
		select sum(credit - debit) from `tabGL Entry`
		where is_cancelled = 0 and company = %(company)s and account in %(accounts)s and posting_date between %(start)s and %(end)s
			and voucher_type in ('Purchase Invoice', 'Payment Entry')
		""",
		{"company": company, "accounts": tuple(accounts), "start": start, "end": end},
	)


def vat_accounts(company) -> list:
	"""The VAT accounts: tax accounts the sales and purchase tax templates post to, other than withholding tax (withheld
	from suppliers, or by clients)."""
	from project_management_muhick.muhick_finance.withholding import account_for_clients

	heads = set(frappe.get_all("Sales Taxes and Charges", filters={"parenttype": "Sales Taxes and Charges Template"}, pluck="account_head"))
	heads |= set(frappe.get_all("Purchase Taxes and Charges", filters={"parenttype": "Purchase Taxes and Charges Template"}, pluck="account_head"))
	accounts = frappe.get_all("Account", filters={"name": ("in", list(heads) or [""]), "company": company, "account_type": "Tax"}, pluck="name")
	return sorted(set(accounts) - set(withholding_accounts(company)) - {account_for_clients()})


def vat_position(company, start, end) -> frappe._dict:
	"""VAT charged on sales, VAT paid on purchases, and the difference due to URA, for a period."""
	accounts = vat_accounts(company)
	by_type = defaultdict(float)
	if accounts:
		for voucher_type, value in frappe.db.sql(
			"""
			select voucher_type, sum(credit - debit) from `tabGL Entry`
			where is_cancelled = 0 and company = %(company)s and account in %(accounts)s and posting_date between %(start)s and %(end)s
			group by voucher_type
			""",
			{"company": company, "accounts": tuple(accounts), "start": start, "end": end},
		):
			by_type[voucher_type] += flt(value)
	output = by_type["Sales Invoice"] + by_type["POS Invoice"]
	paid_in = -by_type["Purchase Invoice"]
	return frappe._dict(output=output, input=paid_in, net=output - paid_in)


# ------------------------------------------------------------------ periods
def year_start(company, day=None) -> str:
	"""The start of the company's fiscal year, else of the calendar year."""
	day = getdate(day or nowdate())
	try:
		from erpnext.accounts.utils import get_fiscal_year

		return str(get_fiscal_year(day, company=company)[1])
	except Exception:
		return f"{day.year}-01-01"


def month_start(day=None) -> str:
	return str(get_first_day(day or nowdate()))


def previous_period(start, end) -> tuple:
	"""The period of the same length just before."""
	days = date_diff(end, start)
	before = getdate(add_days(start, -1))
	return str(add_days(before, -days)), str(before)


def last_months(count=12, day=None) -> list:
	"""[(label, start, end)] of the last months up to this one."""
	first = getdate(get_first_day(day or nowdate()))
	months = []
	for back in range(count - 1, -1, -1):
		start = getdate(add_months(first, -back))
		end = getdate(add_months(start, 1))
		months.append((start.strftime("%b %Y"), str(start), str(add_days(end, -1))))
	return months


# ------------------------------------------------------------------ the dashboard's number cards
def _due(measure):
	def value(company):
		start, end, _due_on = tax_period()
		return measure(company, start, end)

	return value


def _lowest_cash(company):
	from project_management_muhick.muhick_finance import cash_forecast

	return cached(f"lowest_cash:{company}", lambda: cash_forecast.forecast(company).lowest)


def _exceptions(company):
	from project_management_muhick.muhick_finance import exceptions

	return cached(f"exceptions:{company}", lambda: len(exceptions.rows(company)))


def _projects_at_risk(company):
	from project_management_muhick.muhick_projects.report.project_health import project_health

	return cached(f"at_risk:{company}", lambda: sum(1 for row in project_health.rows(company) if row["health"] == project_health.RED))


# measure: (figure, fieldtype, where clicking the card goes)
CARDS = {
	"cash_and_bank": (cash_and_bank, "Currency", ("query-report", "Resource Envelope")),
	"receivable": (receivable, "Currency", ("query-report", "Accounts Receivable")),
	"payable": (payable, "Currency", ("query-report", "Payables Sheet")),
	"overdue_payable": (overdue_payable, "Currency", ("query-report", "Payables Sheet")),
	"owed_on_orders": (owed_on_orders, "Currency", ("query-report", "Payables Sheet")),
	"staff_cash": (staff_cash, "Currency", ("query-report", "Staff Cash Held")),
	"funds_not_allocated": (lambda company: cached(f"unallocated:{company}", lambda: funds_not_allocated(company)), "Currency", ("query-report", "Milestone Funds")),
	"bank_facilities_available": (bank_facilities_available, "Currency", ("query-report", "Bank Facility Utilisation")),
	"contract_value": (contract_value, "Currency", ("query-report", "Project Cost Report")),
	"forecast_margin": (lambda company: sum(flt(row.forecast_margin) for row in project_costs(company)), "Currency", ("query-report", "Project Cost Report")),
	"bid_securities": (bid_securities, "Currency", ("List", "Bank Instrument")),
	"received_this_year": (lambda company: received_from_clients(company, year_start(company), nowdate()), "Currency", ("List", "Payment Entry")),
	"certified_this_year": (lambda company: certified(company, year_start(company), nowdate()), "Currency", ("List", "Sales Invoice")),
	"orders_this_month": (lambda company: orders_placed(company, month_start(), nowdate()), "Currency", ("List", "Purchase Order")),
	"bids_this_year": (lambda company: bid_spending(company, year_start(company), nowdate()), "Currency", ("List", "Sales Requisition")),
	"fleet_this_month": (lambda company: fleet_spending(company, month_start(), nowdate()), "Currency", ("query-report", "Fuel Consumption")),
	"wht_due": (_due(withholding_deducted), "Currency", ("query-report", "Withholding Tax Register")),
	"vat_due": (_due(lambda company, start, end: vat_position(company, start, end).net), "Currency", ("query-report", "Finance Summary")),
	"lowest_cash": (_lowest_cash, "Currency", ("query-report", "Cash Forecast")),
	"exceptions": (_exceptions, "Int", ("query-report", "Finance Exceptions")),
	"projects_at_risk": (_projects_at_risk, "Int", ("query-report", "Project Health")),
}
# what the card's report or list opens on
ROUTE_OPTIONS = {
	"payable": {"show": "Invoices"},
	"overdue_payable": {"show": "Invoices", "due_by": "yesterday"},
	"owed_on_orders": {"show": "Orders"},
	"bid_securities": {"instrument_type": "Bid Security", "status": "Active"},
	"received_this_year": {"payment_type": "Receive", "party_type": "Customer"},
	"certified_this_year": {"muhick_claim_no": [">", 0]},
}


@frappe.whitelist()
def card(filters=None):
	"""A number card of the Finance Dashboard: filters name the measure; clicking the card opens where it comes from."""
	check_viewer()
	filters = frappe._dict(frappe.parse_json(filters) or {})
	company = filters.company or frappe.defaults.get_user_default("Company")
	entry = CARDS.get(filters.measure)
	if not entry or not company:
		return {"value": 0, "fieldtype": "Currency"}
	measure, fieldtype, route = entry
	options = dict(ROUTE_OPTIONS.get(filters.measure) or {})
	if options.get("due_by") == "yesterday":
		options["due_by"] = str(add_days(nowdate(), -1))
	return {"value": measure(company), "fieldtype": fieldtype, "route": list(route), "route_options": options}
