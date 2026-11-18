# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

import frappe

from project_management_muhick.muhick_finance import finance_summary as figures


def _company(filters):
	filters = frappe._dict(frappe.parse_json(filters) or {})
	return filters.company or frappe.defaults.get_user_default("Company")


@frappe.whitelist()
def get(chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None, timespan=None, time_interval=None, heatmap_year=None):
	"""What each bank and cash account holds now."""
	figures.check_viewer()
	accounts = figures.cash_by_account(_company(filters))
	return {
		"labels": [figures._short(account) for account, _balance in accounts],
		"datasets": [{"name": frappe._("Balance"), "values": [round(balance, 2) for _account, balance in accounts]}],
	}
