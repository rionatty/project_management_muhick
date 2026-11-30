# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""The company's finances across its departments for a period. Each flow is shown for the period, the period before and
the fiscal year to date; each balance at the start and the end of the period; what documents still owe as it stands
today. Then the taxes due to URA, income by source, spending by department and the costs nobody spent. Each line opens
the report it comes from."""

import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, flt, nowdate

from project_management_muhick.muhick_finance import finance_summary as figures
from project_management_muhick.muhick_finance import withholding

UP, DOWN, NEUTRAL = "up", "down", ""


def execute(filters=None):
	figures.check_viewer()
	filters = frappe._dict(filters or {})
	company = filters.company or frappe.defaults.get_user_default("Company")
	end = filters.to_date or nowdate()
	start = filters.from_date or figures.month_start(end)
	before_start, before_end = figures.previous_period(start, end)
	year = figures.year_start(company, end)
	day_before = add_days(start, -1)
	rows = []

	def section(title):
		rows.append({"measure": title, "indent": 0, "bold": 1})

	def link(route):
		# a part that is a dict is the filters the report opens with
		return {"route": "|".join(part if isinstance(part, str) else "?" + json.dumps(part) for part in route)} if route else {}

	def flow(title, measure, good=UP, route=None):
		period, previous = flt(measure(company, start, end)), flt(measure(company, before_start, before_end))
		rows.append(
			{"measure": title, "indent": 1, "period": period, "previous": previous, "change": period - previous,
				"year": flt(measure(company, year, end)), "good": good, **link(route)}
		)

	def balance(title, measure, good=UP, route=None):
		closing, opening = flt(measure(company, end)), flt(measure(company, day_before))
		rows.append(
			{"measure": title, "indent": 1, "opening": opening, "closing": closing, "change": closing - opening, "good": good, **link(route)}
		)

	def today(title, value, good=NEUTRAL, route=None):
		rows.append({"measure": _("{0} (today)").format(title), "indent": 1, "closing": flt(value), "good": good, **link(route)})

	def breakdown(title, measure, good=NEUTRAL, groups=None):
		section(title)
		period, previous, to_date = measure(company, start, end), measure(company, before_start, before_end), measure(company, year, end)
		keys = sorted(set(period) | set(previous) | set(to_date), key=lambda key: -abs(flt(to_date.get(key))))
		by_group = defaultdict(list)
		for key in keys:
			by_group[(groups or {}).get(key, "")].append(key)
		for group in sorted(by_group):
			members = by_group[group]
			if group:
				totals = [sum(flt(values.get(key)) for key in members) for values in (period, previous, to_date)]
				rows.append({"measure": group, "indent": 1, "bold": 1, "period": totals[0], "previous": totals[1], "change": totals[0] - totals[1], "year": totals[2], "good": good})
			for key in members:
				rows.append(
					{"measure": key, "indent": 2 if group else 1, "period": flt(period.get(key)), "previous": flt(previous.get(key)),
						"change": flt(period.get(key)) - flt(previous.get(key)), "year": flt(to_date.get(key)), "good": good}
				)
		totals = [sum(values.values()) for values in (period, previous, to_date)]
		rows.append({"measure": _("Total"), "indent": 1, "bold": 1, "period": totals[0], "previous": totals[1], "change": totals[0] - totals[1], "year": totals[2], "good": good})

	section(_("Finance"))
	balance(_("Cash and bank"), figures.cash_and_bank, UP, ("query-report", "Resource Envelope"))
	flow(_("Received from clients"), figures.received_from_clients, UP, ("List", "Payment Entry"))
	flow(_("Paid out"), figures.paid_out, NEUTRAL, ("List", "Payment Entry"))
	balance(_("Receivable from clients"), figures.receivable, DOWN, ("query-report", "Accounts Receivable"))
	balance(_("Payable to suppliers"), figures.payable, DOWN, ("query-report", "Payables Sheet"))
	balance(_("Overdue to suppliers"), figures.overdue_payable, DOWN, ("query-report", "Payables Sheet"))
	balance(_("Staff cash to account for"), figures.staff_cash, DOWN, ("query-report", "Staff Cash Held"))
	today(_("Owed on orders not yet invoiced"), figures.owed_on_orders(company), DOWN, ("query-report", "Payables Sheet"))
	today(_("Bank facilities available"), figures.bank_facilities_available(company), UP, ("query-report", "Bank Facility Utilisation"))
	today(_("Funds not allocated to milestones"), figures.funds_not_allocated(company), NEUTRAL, ("query-report", "Milestone Funds"))

	section(_("Taxes Due to URA"))
	flow(_("Withholding tax deducted"), figures.withholding_deducted, NEUTRAL, ("query-report", "Withholding Tax Register"))
	flow(_("Tax withheld by clients (to claim back)"), withholding.withheld_by_clients, NEUTRAL,
		("query-report", "Withholding Tax Register", {"view": "Withheld by Clients"}))
	flow(_("VAT on sales"), lambda c, s, e: figures.vat_position(c, s, e).output, NEUTRAL)
	flow(_("VAT on purchases"), lambda c, s, e: figures.vat_position(c, s, e).input, NEUTRAL)
	flow(_("Net VAT"), lambda c, s, e: figures.vat_position(c, s, e).net, NEUTRAL)

	section(_("Projects"))
	costs = figures.project_costs(company, refresh=True)
	today(_("Contract value of open projects"), figures.contract_value(company), UP, ("query-report", "Project Cost Report"))
	flow(_("Certified"), figures.certified, UP, ("List", "Project Claim"))
	flow(_("Invoiced to clients"), figures.invoiced, UP, ("List", "Sales Invoice"))
	today(_("Budget of open projects"), sum(flt(row.total_current_budget) for row in costs), NEUTRAL, ("query-report", "Project Cost Report"))
	today(_("Committed"), sum(flt(row.total_committed) for row in costs), NEUTRAL, ("query-report", "Project Cost Report"))
	today(_("Actual cost"), sum(flt(row.total_actual) for row in costs), NEUTRAL, ("query-report", "Project Cost Report"))
	today(_("Forecast margin"), sum(flt(row.forecast_margin) for row in costs), UP, ("query-report", "Project Health"))
	today(_("Retention held by clients"), figures.retention_held(company), DOWN, ("query-report", "Retention Register"))

	section(_("Procurement"))
	flow(_("Orders placed"), figures.orders_placed, NEUTRAL, ("List", "Purchase Order"))
	today(_("Goods received, not yet invoiced"), figures.received_not_invoiced(company), DOWN, ("query-report", "Payables Sheet"))

	section(_("Sales"))
	flow(_("Orders won"), figures.orders_won, UP, ("List", "Sales Order"))
	flow(_("Spent on bids"), figures.bid_spending, DOWN, ("List", "Sales Requisition"))
	today(_("Bid securities running"), figures.bid_securities(company), NEUTRAL, ("List", "Bank Instrument"))

	section(_("Administration"))
	flow(_("Fuel and vehicle servicing"), figures.fleet_spending, DOWN, ("query-report", "Fuel Consumption"))

	breakdown(_("Income by Source"), figures.income_by_source, UP)
	breakdown(_("Spending by Department"), figures.spending_by_department, DOWN, figures.department_groups(company))
	breakdown(_("Costs Nobody Spent"), figures.non_cash_costs)
	return _columns(), rows


def _columns() -> list:
	return [
		{"fieldname": "measure", "label": _("Department / Measure"), "fieldtype": "Data", "width": 320},
		{"fieldname": "period", "label": _("For the Period"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "previous", "label": _("Period Before"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "year", "label": _("Year to Date"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "opening", "label": _("At the Start"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "closing", "label": _("At the End"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "change", "label": _("Change"), "fieldtype": "Currency", "width": 150},
	]
