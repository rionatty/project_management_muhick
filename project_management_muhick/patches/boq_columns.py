# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Columns saved with a table's gear go before the ones a form sets. The BOQ's sets saved on bids get its new columns
where they belong: the cost price before the bid price, the gross profit after the bid amount, and the item name after
the item code, as a line need not have an item. Each set keeps its own columns, order and widths."""

import frappe
from frappe.model.utils.user_settings import sync_user_settings

TABLE = "Opportunity Item"
# (column, the column it goes next to, after it)
NEW_COLUMNS = (("item_name", "item_code", True), ("muhick_cost_rate", "rate", False), ("muhick_gross_profit", "amount", True))


def with_boq_columns(columns) -> list:
	"""A saved set of BOQ columns with the new ones placed; at the end where the one they go by is not in it."""
	out = [dict(column) for column in columns if column.get("fieldname")]
	for fieldname, anchor, after in NEW_COLUMNS:
		names = [column["fieldname"] for column in out]
		if fieldname in names:
			continue
		at = names.index(anchor) + after if anchor in names else len(out)
		out.insert(at, {"fieldname": fieldname, "columns": 2})
	return out


def execute():
	sync_user_settings()  # what is only in the cache so far
	for row in frappe.db.sql(
		"select `user`, `doctype`, `data` from `__UserSettings` where `doctype` = 'Opportunity'", as_dict=True
	):
		data = frappe.parse_json(row.data or "{}")
		grid = data.get("GridView") or {}
		if not grid.get(TABLE):
			continue
		columns = with_boq_columns(grid[TABLE])
		if columns == grid[TABLE]:
			continue
		grid[TABLE] = columns
		frappe.db.sql(
			"update `__UserSettings` set `data` = %s where `user` = %s and `doctype` = %s",
			(frappe.as_json(data), row.user, row.doctype),
		)
		frappe.cache.hdel("_user_settings", f"{row.doctype}::{row.user}")
