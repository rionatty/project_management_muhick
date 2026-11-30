# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Each open project's health at a glance: how far the work has gone against how much of the budget is spent and how
much of the time has gone, the forecast margin, what is certified, and the funds of its milestones; with Red, Amber or
Green and the reasons."""

import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate, nowdate

from project_management_muhick.muhick_finance import funds, milestone_funds
from project_management_muhick.muhick_projects import budget_engine

RED, AMBER, GREEN = "Red", "Amber", "Green"
# spending ahead of the work by more than this many points is Red; by more than the smaller, Amber
COST_AHEAD_RED, COST_AHEAD_AMBER = 15, 5
# time gone ahead of the work by more than this many points is Amber
TIME_AHEAD = 15
CERTIFIED = ("Certified", "Invoiced", "Paid")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	company = filters.company or frappe.defaults.get_user_default("Company")
	data = rows(company, filters.project)
	chart = {
		"data": {
			"labels": [row["project"] for row in data],
			"datasets": [
				{"name": _("Work Done %"), "values": [row["done"] for row in data]},
				{"name": _("Budget Spent %"), "values": [row["spent"] for row in data]},
				{"name": _("Time Gone %"), "values": [row["time"] for row in data]},
			],
		},
		"type": "bar",
	}
	summary = [
		{"value": sum(1 for row in data if row["health"] == health), "label": _(health), "datatype": "Int", "indicator": {RED: "Red", AMBER: "Orange", GREEN: "Green"}[health]}
		for health in (RED, AMBER, GREEN)
	]
	return _columns(), data, None, chart, summary


def _percent(part, whole) -> float:
	return round(flt(part) / flt(whole) * 100, 1) if flt(whole) else 0.0


def rows(company, project=None) -> list:
	filters = {"name": project} if project else {"company": company, "status": ("not in", ("Cancelled", "Completed"))}
	projects = frappe.get_all(
		"Project",
		filters=filters,
		fields=["name", "project_name", "percent_complete", "expected_start_date", "expected_end_date", "muhick_project_manager"],
		order_by="name asc",
	)
	if not projects:
		return []
	names = [row.name for row in projects]
	budgets = {
		row.project: row
		for row in frappe.get_all(
			"Project Budget",
			filters={"docstatus": 1, "project": ("in", names)},
			fields=["project", "total_current_budget", "total_committed", "total_actual", "forecast_margin"],
		)
	}
	certified = {}
	for row in frappe.get_all(
		"Project Claim", filters={"project": ("in", names), "docstatus": 1, "status": ("in", CERTIFIED)}, fields=["project", "certified_amount"]
	):
		certified[row.project] = certified.get(row.project, 0.0) + flt(row.certified_amount)
	cash = funds.positions(company, pooled=True)
	today = getdate(nowdate())
	out = []
	for project in projects:
		budget = budgets.get(project.name) or frappe._dict()
		contract = budget_engine.revised_contract_value(project.name)
		done = round(flt(project.percent_complete), 1)
		spent = _percent(budget.total_actual, budget.total_current_budget)
		committed = _percent(budget.total_committed, budget.total_current_budget)
		time = 0.0
		if project.expected_start_date and project.expected_end_date and date_diff(project.expected_end_date, project.expected_start_date) > 0:
			time = max(_percent(date_diff(today, project.expected_start_date), date_diff(project.expected_end_date, project.expected_start_date)), 0.0)
		margin = _percent(budget.forecast_margin, contract)
		position = milestone_funds.position(project.name, company, cash=cash[project.name].available)
		short = [milestone_funds.label(name) for name, row in position.milestones.items() if row.free < -milestone_funds.TOLERANCE]
		red, amber = [], []
		if flt(budget.forecast_margin) < 0:
			red.append(_("forecast to lose money"))
		if spent - done > COST_AHEAD_RED:
			red.append(_("{0}% of the budget spent for {1}% of the work").format(spent, done))
		elif spent - done > COST_AHEAD_AMBER:
			amber.append(_("{0}% of the budget spent for {1}% of the work").format(spent, done))
		if short:
			red.append(_("committed beyond the funds of {0}").format(", ".join(short)))
		if time - done > TIME_AHEAD:
			amber.append(_("{0}% of the time gone for {1}% of the work").format(time, done))
		if committed > 100:
			amber.append(_("{0}% of the budget committed").format(committed))
		if not budget:
			amber.append(_("no approved budget"))
		out.append(
			{
				"project": project.name,
				"project_name": project.project_name,
				"project_manager": project.muhick_project_manager,
				"health": RED if red else AMBER if amber else GREEN,
				"why": "; ".join(red + amber),
				"done": done,
				"spent": spent,
				"committed": committed,
				"time": round(time, 1),
				"contract": contract,
				"certified": _percent(certified.get(project.name), contract),
				"margin": margin,
				"unallocated": position.unallocated,
			}
		)
	return out


def _columns() -> list:
	return [
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 120},
		{"fieldname": "project_name", "label": _("Project Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "health", "label": _("Health"), "fieldtype": "Data", "width": 90},
		{"fieldname": "done", "label": _("Work Done %"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "spent", "label": _("Budget Spent %"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "committed", "label": _("Budget Committed %"), "fieldtype": "Percent", "width": 140},
		{"fieldname": "time", "label": _("Time Gone %"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "certified", "label": _("Certified %"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "margin", "label": _("Forecast Margin %"), "fieldtype": "Percent", "width": 130},
		{"fieldname": "contract", "label": _("Contract Value"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "unallocated", "label": _("Funds Not Allocated"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "why", "label": _("Why"), "fieldtype": "Data", "width": 380},
		{"fieldname": "project_manager", "label": _("Project Manager"), "fieldtype": "Link", "options": "User", "width": 160},
	]
