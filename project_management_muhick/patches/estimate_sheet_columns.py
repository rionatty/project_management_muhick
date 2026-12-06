# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Columns saved with a table's gear go before the ones a form sets, for every table of their kind on the form. Sets
saved on bids and project budgets for the estimate's tables and the tax tables made every tab show the same long set,
and Import Taxes lose its Stage and its sheet's order. They go for every user, so each tab shows its sheet's own
columns; the gear can still save another."""

import frappe
from frappe.model.utils.user_settings import sync_user_settings

# the estimate's tables (one child doctype for every tab) and the Taxes tab's
SHEETS = ("Project Budget Line", "Import Tax Line", "Local Tax Line")


def execute():
	sync_user_settings()  # what is only in the cache so far
	for row in frappe.db.sql(
		"select `user`, `doctype`, `data` from `__UserSettings` where `doctype` in ('Opportunity', 'Project Budget')",
		as_dict=True,
	):
		data = frappe.parse_json(row.data or "{}")
		grid = data.get("GridView") or {}
		if not [sheet for sheet in SHEETS if grid.pop(sheet, None) is not None]:
			continue
		frappe.db.sql(
			"update `__UserSettings` set `data` = %s where `user` = %s and `doctype` = %s",
			(frappe.as_json(data), row.user, row.doctype),
		)
		frappe.cache.hdel("_user_settings", f"{row.doctype}::{row.user}")
