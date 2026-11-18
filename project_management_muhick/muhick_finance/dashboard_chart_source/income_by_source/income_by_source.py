# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

import frappe

from project_management_muhick.muhick_finance import finance_summary as figures


def _company(filters):
	filters = frappe._dict(frappe.parse_json(filters) or {})
	return filters.company or frappe.defaults.get_user_default("Company")


@frappe.whitelist()
def get(chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None, timespan=None, time_interval=None, heatmap_year=None):
	"""Income month by month for the last twelve months, by source: the group each income account sits in."""
	figures.check_viewer()
	company = _company(filters)
	months = figures.last_months(12)
	series = [figures.income_by_source(company, start, end) for _label, start, end in months]
	keys = sorted({key for month in series for key in month}, key=lambda key: -sum(month.get(key, 0) for month in series))
	return {
		"labels": [label for label, _start, _end in months],
		"datasets": [{"name": key, "values": [round(month.get(key, 0), 2) for month in series]} for key in keys[:8]],
	}
