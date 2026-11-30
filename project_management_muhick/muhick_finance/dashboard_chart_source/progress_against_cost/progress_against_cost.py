# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

import frappe

from project_management_muhick.muhick_finance import finance_summary as figures


def _company(filters):
	filters = frappe._dict(frappe.parse_json(filters) or {})
	return filters.company or frappe.defaults.get_user_default("Company")


@frappe.whitelist()
def get(chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None, timespan=None, time_interval=None, heatmap_year=None):
	"""For each open project, how far the work has gone against how much of the budget is spent and of the time gone."""
	figures.check_viewer()
	company = _company(filters)

	def compute():
		from project_management_muhick.muhick_projects.report.project_health import project_health

		rows = project_health.rows(company)
		return {
			"labels": [row["project"] for row in rows],
			"datasets": [
				{"name": frappe._("Work Done %"), "values": [row["done"] for row in rows]},
				{"name": frappe._("Budget Spent %"), "values": [row["spent"] for row in rows]},
				{"name": frappe._("Time Gone %"), "values": [row["time"] for row in rows]},
			],
		}

	return figures.cached(f"progress_chart:{company}", compute)
