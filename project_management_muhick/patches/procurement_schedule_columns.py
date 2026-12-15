# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""The activity plan's Local and Import Procurement tabs show the procurement schedule's columns: where each item comes
from and the parts of its lead time, the legs through the port on imports only. Columns saved with a tab's gear go
before the ones the form sets, and one saved set serves both tabs, so the sets saved for them go, for every user; the
gear can still save another. Plans made before then get their rows' supplier, brand and country of origin as a draft
takes them on saving: the budget line's supplier and brand, else the item's brand, and the country from the supplier."""

import frappe
from frappe.model.utils.user_settings import sync_user_settings

from project_management_muhick.muhick_projects.doctype.project_activity_plan.project_activity_plan import (
	ITEM_TABLES,
	_budget_goods,
	_budget_lines,
	_project_budget,
	_supplier_details,
)

PLAN = "Project Activity Plan"
TABLE = "Project Activity Plan Item"


def execute():
	clear_saved_columns()
	for name in frappe.get_all(PLAN, filters={"docstatus": ("<", 2)}, pluck="name"):
		fill_where_from(frappe.get_doc(PLAN, name))


def clear_saved_columns():
	sync_user_settings()  # what is only in the cache so far
	for row in frappe.db.sql("select `user`, `data` from `__UserSettings` where `doctype` = %s", PLAN, as_dict=True):
		data = frappe.parse_json(row.data or "{}")
		if (data.get("GridView") or {}).pop(TABLE, None) is None:
			continue
		frappe.db.sql(
			"update `__UserSettings` set `data` = %s where `user` = %s and `doctype` = %s", (frappe.as_json(data), row.user, PLAN)
		)
		frappe.cache.hdel("_user_settings", f"{PLAN}::{row.user}")


def fill_where_from(plan):
	"""A plan's rows that name no supplier, brand or country of origin yet take what its project's budget gives them."""
	rows = [(table, row) for table in ITEM_TABLES for row in plan.get(table) if not (row.supplier and row.brand and row.country_of_origin)]
	if not rows:
		return
	given_by = {}
	budget = _project_budget(plan.project) if plan.project else None
	if budget:
		by_task = {p.phase: p.phase_name for p in plan.phases if p.phase}
		names = {p.phase_name for p in plan.phases}
		currency = frappe.get_cached_value("Company", budget.company, "default_currency")
		goods = _budget_goods(
			_budget_lines(budget.name), currency, lambda line: by_task.get(line.phase) or (line.stage if line.stage in names else None)
		)
		given_by = {(table, *key): row for table, found in goods.items() for key, row in found.items()}
	for table, row in rows:
		given = given_by.get((table, row.phase_name, row.item_code)) or {}
		values = {}
		if not row.supplier and given.get("supplier"):
			values.update(supplier=given["supplier"], supplier_name=given.get("supplier_name"))
		if not row.brand:
			values["brand"] = given.get("brand") or frappe.get_cached_value("Item", row.item_code, "brand")
		supplier = row.supplier or values.get("supplier")
		if not row.country_of_origin and supplier:
			values["country_of_origin"] = _supplier_details(supplier)["country_of_origin"]
		values = {field: value for field, value in values.items() if value}
		if values:
			frappe.db.set_value(TABLE, row.name, values, update_modified=False)
