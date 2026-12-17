# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""A material request takes its items from one or several milestones, in a table of its own. The one milestone each
had so far becomes the first in it, its main one, which its own field keeps. The table's rows go in before its field is
added after the migration, under the field's name. Its lines need nothing: a line with no milestone of its own is for
its request's."""

import frappe

FIELD = "muhick_milestones"


def execute():
	if not frappe.db.has_column("Material Request", "muhick_phase"):
		return
	done = set(frappe.get_all("Milestone Detail", filters={"parenttype": "Material Request", "parentfield": FIELD}, pluck="parent"))
	for name, milestone in frappe.get_all(
		"Material Request", filters={"muhick_phase": ("is", "set")}, fields=["name", "muhick_phase"], as_list=True
	):
		if name in done:
			continue
		frappe.get_doc(
			doctype="Milestone Detail", parent=name, parenttype="Material Request", parentfield=FIELD, idx=1, milestone=milestone
		).db_insert()
