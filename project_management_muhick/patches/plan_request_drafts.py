# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""How many days ahead the activity plan's requests are drafted, on a site whose settings were saved before these
existed: they start at two weeks for local items and a month for imports and subcontractors. Settings never saved take
every default as they are, so they are left."""

import frappe

DEFAULTS = {"draft_plan_requests": 1, "local_request_days": 14, "import_request_days": 30, "subcontract_rfq_days": 30}


def execute():
	stored = set(frappe.db.sql_list("select field from `tabSingles` where doctype = 'Muhick Settings'"))
	if not stored:
		return
	for field, value in DEFAULTS.items():
		if field not in stored:
			frappe.db.set_single_value("Muhick Settings", field, value)
