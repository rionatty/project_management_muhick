# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

import frappe

from project_management_muhick.muhick_finance import finance_summary as figures


def _company(filters):
	filters = frappe._dict(frappe.parse_json(filters) or {})
	return filters.company or frappe.defaults.get_user_default("Company")


@frappe.whitelist()
def get(chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None, timespan=None, time_interval=None, heatmap_year=None):
	"""Each open project's current budget against what is committed and what it has cost so far."""
	figures.check_viewer()
	rows = figures.project_costs(_company(filters))
	return {
		"labels": [row.project for row in rows],
		"datasets": [
			{"name": frappe._("Budget"), "values": [round(row.total_current_budget or 0, 2) for row in rows]},
			{"name": frappe._("Committed"), "values": [round(row.total_committed or 0, 2) for row in rows]},
			{"name": frappe._("Actual Cost"), "values": [round(row.total_actual or 0, 2) for row in rows]},
		],
	}
