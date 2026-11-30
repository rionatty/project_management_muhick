# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Tools and equipment are kept with the equipment, on a bid's estimate and on a project budget: the lines of the tools
table join the equipment table after its own lines, and the opportunity's Tools & Equipment tab goes."""

import frappe


def execute():
	last = {}
	for row in frappe.db.sql(
		"select name, parent, parenttype from `tabProject Budget Line` where parentfield = 'muhick_tools' order by parenttype, parent, idx",
		as_dict=True,
	):
		key = (row.parenttype, row.parent)
		if key not in last:
			last[key] = frappe.db.sql(
				"select ifnull(max(idx), 0) from `tabProject Budget Line` where parenttype = %s and parent = %s and parentfield = 'muhick_equipment'",
				key,
			)[0][0]
		last[key] += 1
		frappe.db.set_value("Project Budget Line", row.name, {"parentfield": "muhick_equipment", "idx": last[key]}, update_modified=False)
	frappe.db.sql("update `tabProject Budget Line` set section = 'Equipment' where section = 'Tools and Equipment'")
	for fieldname in ("muhick_tools_tab", "muhick_tools", "muhick_tools_totals"):
		name = frappe.db.get_value("Custom Field", {"dt": "Opportunity", "fieldname": fieldname})
		if name:
			frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
	frappe.clear_cache(doctype="Opportunity")
