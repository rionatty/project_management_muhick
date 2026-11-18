# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""The company's finances across its departments: Finance's cash and what is owed either way; the projects' contracts,
certificates, costs and margin; procurement's orders; sales' bids; administration's fleet; then income by source and
spending by department (cost centre). Flows are for the period and the fiscal year to date; positions as they stand."""

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from project_management_muhick.muhick_finance import finance_summary as figures


def execute(filters=None):
	figures.check_viewer()
	filters = frappe._dict(filters or {})
	company = filters.company or frappe.defaults.get_user_default("Company")
	end = filters.to_date or nowdate()
	start = filters.from_date or figures.month_start(end)
	year = figures.year_start(company, end)
	rows = []

	def section(title):
		rows.append({"measure": title, "indent": 0, "bold": 1})

	def flow(title, measure):
		rows.append({"measure": title, "indent": 1, "period": measure(company, start, end), "year": measure(company, year, end)})

	def stands(title, value, negative_is_bad=False):
		rows.append({"measure": title, "indent": 1, "position": flt(value), "negative_is_bad": int(negative_is_bad)})

	def breakdown(title, measure):
		section(title)
		period, to_date = measure(company, start, end), measure(company, year, end)
		for key in sorted(set(period) | set(to_date), key=lambda k: -abs(flt(to_date.get(k)))):
			rows.append({"measure": key, "indent": 1, "period": flt(period.get(key)), "year": flt(to_date.get(key))})
		rows.append({"measure": _("Total"), "indent": 1, "bold": 1, "period": sum(period.values()), "year": sum(to_date.values())})

	section(_("Finance"))
	stands(_("Cash and bank"), figures.cash_and_bank(company), negative_is_bad=True)
	flow(_("Received from clients"), figures.received_from_clients)
	flow(_("Paid out"), figures.paid_out)
	stands(_("Receivable from clients"), figures.receivable(company))
	stands(_("Payable to suppliers"), figures.payable(company))
	stands(_("Overdue to suppliers"), figures.overdue_payable(company))
	stands(_("Owed on orders not yet invoiced"), figures.owed_on_orders(company))
	stands(_("Staff cash to account for"), figures.staff_cash(company))
	stands(_("Bank facilities available"), figures.bank_facilities_available(company))
	stands(_("Funds not allocated to milestones"), figures.funds_not_allocated(company))

	section(_("Projects"))
	costs = figures.project_costs(company, refresh=True)
	stands(_("Contract value of open projects"), figures.contract_value(company))
	flow(_("Certified"), figures.certified)
	flow(_("Invoiced to clients"), figures.invoiced)
	stands(_("Budget of open projects"), sum(flt(row.total_current_budget) for row in costs))
	stands(_("Committed"), sum(flt(row.total_committed) for row in costs))
	stands(_("Actual cost"), sum(flt(row.total_actual) for row in costs))
	stands(_("Forecast margin"), sum(flt(row.forecast_margin) for row in costs), negative_is_bad=True)
	stands(_("Retention held by clients"), figures.retention_held(company))

	section(_("Procurement"))
	flow(_("Orders placed"), figures.orders_placed)
	stands(_("Goods received, not yet invoiced"), figures.received_not_invoiced(company))

	section(_("Sales"))
	flow(_("Orders won"), figures.orders_won)
	flow(_("Spent on bids"), figures.bid_spending)
	stands(_("Bid securities running"), figures.bid_securities(company))

	section(_("Administration"))
	flow(_("Fuel and vehicle servicing"), figures.fleet_spending)

	breakdown(_("Income by Source"), figures.income_by_source)
	breakdown(_("Spending by Department"), figures.spending_by_department)
	return _columns(), rows


def _columns() -> list:
	return [
		{"fieldname": "measure", "label": _("Department / Measure"), "fieldtype": "Data", "width": 320},
		{"fieldname": "period", "label": _("For the Period"), "fieldtype": "Currency", "width": 160},
		{"fieldname": "year", "label": _("Year to Date"), "fieldtype": "Currency", "width": 160},
		{"fieldname": "position", "label": _("As It Stands"), "fieldtype": "Currency", "width": 160},
	]
