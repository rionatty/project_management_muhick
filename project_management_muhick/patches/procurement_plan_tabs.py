# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""The activity plan's procurement tabs. The items already on a plan stay on its Local Procurement tab, a date given
for one is kept and the rest follow their milestone's start, each with its order-by date; and every plan, approved or
not, gets a row for each activity its schedule gives a subcontractor."""

import frappe


def execute():
	frappe.db.sql(
		"""
		update `tabProject Activity Plan Item`
		set follows_schedule = case when required_by is null then 1 else 0 end, order_by = required_by
		where parenttype = 'Project Activity Plan'
		"""
	)
	for name in frappe.get_all("Project Activity Plan", filters={"docstatus": ("<", 2)}, pluck="name"):
		plan = frappe.get_doc("Project Activity Plan", name)
		if plan.subcontracts:
			continue
		plan.set_subcontracts()
		for row in plan.subcontracts:
			row.db_insert()
