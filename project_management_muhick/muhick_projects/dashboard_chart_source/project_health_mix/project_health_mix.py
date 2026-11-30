# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

import frappe

from project_management_muhick.muhick_projects import operations


@frappe.whitelist()
def get(chart_name=None, chart=None, no_cache=None, filters=None, from_date=None, to_date=None, timespan=None, time_interval=None, heatmap_year=None):
	"""How many open projects are Green, Amber and Red."""
	operations.check_viewer()
	filters = frappe._dict(frappe.parse_json(filters) or {})
	return operations.health_mix(filters.company or frappe.defaults.get_user_default("Company"))
