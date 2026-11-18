# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

import frappe

from project_management_muhick.muhick_finance import finance_summary as figures


def _company(filters):
	filters = frappe._dict(frappe.parse_json(filters) or {})
	return filters.company or frappe.defaults.get_user_default("Company")


@frappe.whitelist()
def get(chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None, timespan=None, time_interval=None, heatmap_year=None):
	"""What is owed to suppliers by when it falls due, and what is owed on orders not yet invoiced."""
	figures.check_viewer()
	from project_management_muhick.muhick_finance.report.payables_sheet import payables_sheet

	_columns, rows, *_rest = payables_sheet.execute({"company": _company(filters)})
	buckets = {
		frappe._("Overdue"): 0.0,
		frappe._("Due This Week"): 0.0,
		frappe._("Due Later"): 0.0,
		frappe._("On Orders Not Yet Invoiced"): 0.0,
	}
	for row in rows:
		if not row.get("document"):
			continue
		if row.get("document_type") == "Purchase Order":
			key = frappe._("On Orders Not Yet Invoiced")
		elif row.get("status") in (frappe._("Overdue"), frappe._("Due This Week")):
			key = row.get("status")
		else:
			key = frappe._("Due Later")
		buckets[key] += row.get("to_pay") or 0
	return {"labels": list(buckets), "datasets": [{"name": frappe._("Still to Pay"), "values": [round(value, 2) for value in buckets.values()]}]}
