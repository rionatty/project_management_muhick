# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Finance across the departments: the figures of the Finance Dashboard and the Finance Summary, worked out from the books
and the documents, in the company's currency. Positions are as they stand now; flows are for a period."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, add_months, flt, get_first_day, getdate, nowdate

from project_management_muhick.muhick_finance import funds, milestone_funds
from project_management_muhick.muhick_projects import budget_engine
from project_management_muhick.utils.common import COO, FM, FO, GM, user_has_any_role

# who sees the company's figures
VIEWERS = (FM, FO, GM, COO, "Accounts Manager", "System Manager")
CERTIFIED = ("Certified", "Invoiced", "Paid")
GIVEN = ("Paid", "Accountability Submitted", "Accounted", "Closed")
OPEN_PROJECT = ("not in", ("Cancelled", "Completed"))


def check_viewer():
	if not user_has_any_role(*VIEWERS):
		frappe.throw(_("Only Finance and management see these figures."), frappe.PermissionError)


def currency_of(company) -> str:
	return frappe.get_cached_value("Company", company, "default_currency")


def _owed(table, company, overdue=False) -> float:
	"""What a sales or purchase invoice still owes, kept in the currency of the party's account, in the company's."""
	condition = " and due_date < %(today)s" if overdue else ""
	return flt(
		frappe.db.sql(
			f"""
			select sum(case when party_account_currency = %(currency)s then outstanding_amount else outstanding_amount * conversion_rate end)
			from `tab{table}`
			where docstatus = 1 and company = %(company)s and outstanding_amount > 0{condition}
			""",
			{"company": company, "currency": currency_of(company), "today": nowdate()},
		)[0][0]
	)


# ------------------------------------------------------------------ positions
def cash_by_account(company) -> list:
	"""[(account, balance)] of the bank and cash accounts, in the company's currency."""
	return [
		(account, flt(balance))
		for account, balance in frappe.db.sql(
			"""
			select gle.account, sum(gle.debit - gle.credit) from `tabGL Entry` gle
			inner join `tabAccount` account on account.name = gle.account
			where gle.is_cancelled = 0 and gle.company = %(company)s and account.account_type in ('Bank', 'Cash')
			group by gle.account order by gle.account
			""",
			{"company": company},
		)
	]


def cash_and_bank(company) -> float:
	return sum(balance for _account, balance in cash_by_account(company))


def receivable(company) -> float:
	return _owed("Sales Invoice", company)


def payable(company) -> float:
	return _owed("Purchase Invoice", company)


def overdue_payable(company) -> float:
	return _owed("Purchase Invoice", company, overdue=True)


def owed_on_orders(company) -> float:
	"""What approved orders still owe and their suppliers have not invoiced yet."""
	return flt(
		frappe.db.sql(
			"""
			select sum(base_grand_total * (100 - per_billed) / 100) from `tabPurchase Order`
			where docstatus = 1 and company = %(company)s and per_billed < 100 and status not in ('Closed', 'Completed')
			""",
			{"company": company},
		)[0][0]
	)


def received_not_invoiced(company) -> float:
	return flt(
		frappe.db.sql(
			"""
			select sum(greatest(ifnull(poi.received_qty, 0) * ifnull(poi.rate, 0) - ifnull(poi.billed_amt, 0), 0) * ifnull(po.conversion_rate, 1))
			from `tabPurchase Order Item` poi inner join `tabPurchase Order` po on po.name = poi.parent
			where po.docstatus = 1 and po.company = %(company)s
			""",
			{"company": company},
		)[0][0]
	)


def staff_cash(company) -> float:
	"""What staff hold of the company's money, still to be accounted for: the balance of the staff advance account."""
	settings = frappe.get_cached_doc("Company", company)
	account = settings.get("muhick_staff_advance_account") or settings.get("default_employee_advance_account")
	if not account:
		return 0.0
	return flt(
		frappe.db.sql(
			"select sum(debit - credit) from `tabGL Entry` where is_cancelled = 0 and account = %(account)s",
			{"account": account},
		)[0][0]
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
def received_from_clients(company, start, end) -> float:
	return sum(
		flt(value)
		for value in frappe.get_all(
			"Payment Entry",
			filters={"company": company, "docstatus": 1, "payment_type": "Receive", "party_type": "Customer", "posting_date": ("between", (start, end))},
			pluck="base_received_amount",
		)
	)


def paid_out(company, start, end) -> float:
	return sum(
		flt(value)
		for value in frappe.get_all(
			"Payment Entry",
			filters={"company": company, "docstatus": 1, "payment_type": "Pay", "posting_date": ("between", (start, end))},
			pluck="base_paid_amount",
		)
	)


def invoiced(company, start, end) -> float:
	return sum(
		flt(value)
		for value in frappe.get_all(
			"Sales Invoice", filters={"company": company, "docstatus": 1, "posting_date": ("between", (start, end))}, pluck="base_net_total"
		)
	)


def certified(company, start, end) -> float:
	projects = frappe.get_all("Project", filters={"company": company}, pluck="name")
	return sum(
		flt(value)
		for value in frappe.get_all(
			"Project Claim",
			filters={"project": ("in", projects or [""]), "docstatus": 1, "status": ("in", CERTIFIED), "certificate_date": ("between", (start, end))},
			pluck="certified_amount",
		)
	)


def orders_placed(company, start, end) -> float:
	return sum(
		flt(value)
		for value in frappe.get_all(
			"Purchase Order", filters={"company": company, "docstatus": 1, "transaction_date": ("between", (start, end))}, pluck="base_grand_total"
		)
	)


def orders_won(company, start, end) -> float:
	return sum(
		flt(value)
		for value in frappe.get_all(
			"Sales Order", filters={"company": company, "docstatus": 1, "transaction_date": ("between", (start, end))}, pluck="base_net_total"
		)
	)


def bid_spending(company, start, end) -> float:
	"""Money given out for bids: what the sales requisitions issued."""
	return sum(
		flt(value)
		for value in frappe.get_all(
			"Sales Requisition",
			filters={"company": company, "docstatus": 1, "status": ("in", GIVEN), "requisition_date": ("between", (start, end))},
			pluck="amount_issued",
		)
	)


def fleet_spending(company, start, end) -> float:
	"""Fuel and vehicle servicing approved in the period."""
	fuel = frappe.get_all(
		"Fuel Requisition",
		filters={"company": company, "docstatus": 1, "status": "Approved", "requisition_date": ("between", (start, end))},
		pluck="amount",
	)
	service = frappe.get_all(
		"Vehicle Service Request",
		filters={"company": company, "docstatus": 1, "status": ("in", ("Approved", "Completed")), "request_date": ("between", (start, end))},
		pluck="estimated_cost",
	)
	return sum(flt(value) for value in [*fuel, *service])


def income_by_source(company, start, end) -> dict:
	"""{source: income}, a source being the group the income account sits in."""
	return _by(company, start, end, "Income", "parent_account")


def spending_by_department(company, start, end) -> dict:
	"""{cost centre: expense}: the company's cost centres are its departments."""
	return _by(company, start, end, "Expense", "cost_center")


def _by(company, start, end, root_type, group) -> dict:
	amount = "gle.credit - gle.debit" if root_type == "Income" else "gle.debit - gle.credit"
	column = "account.parent_account" if group == "parent_account" else "gle.cost_center"
	out = defaultdict(float)
	for key, value in frappe.db.sql(
		f"""
		select {column}, sum({amount})
		from `tabGL Entry` gle inner join `tabAccount` account on account.name = gle.account
		where gle.is_cancelled = 0 and gle.company = %(company)s and account.root_type = %(root)s
			and gle.posting_date between %(start)s and %(end)s
		group by {column}
		""",
		{"company": company, "root": root_type, "start": start, "end": end},
	):
		out[_short(key) if key else _("Not Given")] += flt(value)
	return dict(out)


def _short(name) -> str:
	"""An account or cost centre without the company's abbreviation after it."""
	return name.rsplit(" - ", 1)[0] if " - " in name else name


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
CARDS = {
	"cash_and_bank": cash_and_bank,
	"receivable": receivable,
	"payable": payable,
	"overdue_payable": overdue_payable,
	"owed_on_orders": owed_on_orders,
	"staff_cash": staff_cash,
	"funds_not_allocated": funds_not_allocated,
	"bank_facilities_available": bank_facilities_available,
	"contract_value": contract_value,
	"forecast_margin": lambda company: sum(flt(row.forecast_margin) for row in project_costs(company)),
	"bid_securities": bid_securities,
	"received_this_year": lambda company: received_from_clients(company, year_start(company), nowdate()),
	"certified_this_year": lambda company: certified(company, year_start(company), nowdate()),
	"orders_this_month": lambda company: orders_placed(company, month_start(), nowdate()),
	"bids_this_year": lambda company: bid_spending(company, year_start(company), nowdate()),
	"fleet_this_month": lambda company: fleet_spending(company, month_start(), nowdate()),
}


@frappe.whitelist()
def card(filters=None):
	"""A number card of the Finance Dashboard: filters name the measure."""
	check_viewer()
	filters = frappe._dict(frappe.parse_json(filters) or {})
	company = filters.company or frappe.defaults.get_user_default("Company")
	measure = CARDS.get(filters.measure)
	if not measure or not company:
		return {"value": 0, "fieldtype": "Currency"}
	return {"value": measure(company), "fieldtype": "Currency"}
