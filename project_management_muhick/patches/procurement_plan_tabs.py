# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""The activity plan's procurement tabs. The items already on a plan stay on its Local Procurement tab, a date given
for one is kept and the rest follow their milestone's start, each with its item's lead time and so its order-by date;
and every plan, approved or not, gets a row for each activity its schedule gives a subcontractor."""

import frappe
from frappe.utils import add_days, cint


def execute():
	lead = dict(frappe.get_all("Item", filters={"lead_time_days": (">", 0)}, fields=["name", "lead_time_days"], as_list=True))
	for row in frappe.get_all(
		"Project Activity Plan Item",
		filters={"parenttype": "Project Activity Plan"},
		fields=["name", "item_code", "required_by", "lead_time_days"],
	):
		days = cint(row.lead_time_days) or cint(lead.get(row.item_code))
		frappe.db.set_value(
			"Project Activity Plan Item",
			row.name,
			{
				"follows_schedule": 0 if row.required_by else 1,
				"lead_time_days": days,
				"order_by": add_days(row.required_by, -days) if row.required_by else None,
			},
			update_modified=False,
		)
	for name in frappe.get_all("Project Activity Plan", filters={"docstatus": ("<", 2)}, pluck="name"):
		plan = frappe.get_doc("Project Activity Plan", name)
		if plan.subcontracts:
			continue
		plan.set_subcontracts()
		for row in plan.subcontracts:
			# rows of an approved plan are approved with it
			row.docstatus = plan.docstatus
			row.db_insert()
