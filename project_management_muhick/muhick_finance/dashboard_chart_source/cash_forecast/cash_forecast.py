# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

import frappe

from project_management_muhick.muhick_finance import finance_summary as figures


def _company(filters):
	filters = frappe._dict(frappe.parse_json(filters) or {})
	return filters.company or frappe.defaults.get_user_default("Company")


@frappe.whitelist()
def get(chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None, timespan=None, time_interval=None, heatmap_year=None):
	"""Cash at the end of each of the next thirteen weeks, with what is expected in and what is to go out."""
	figures.check_viewer()
	company = _company(filters)

	def compute():
		from project_management_muhick.muhick_finance import cash_forecast

		ahead = cash_forecast.forecast(company)
		return {
			"labels": [label for label, _start, _end in ahead.weeks],
			"datasets": [
				{"name": frappe._("Cash at End of Week"), "values": [round(value, 2) for value in ahead.closing]},
				{"name": frappe._("Expected In"), "values": [round(value, 2) for value in ahead.money_in]},
				{"name": frappe._("To Go Out"), "values": [round(value, 2) for value in ahead.money_out]},
			],
		}

	return figures.cached(f"forecast_chart:{company}", compute)
