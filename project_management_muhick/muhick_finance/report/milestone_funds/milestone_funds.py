# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Each project's funds and how they are allocated to its milestones: the cash it holds, what is set aside for its
milestones and what is not allocated yet; and per milestone what is budgeted, allocated, committed and free to commit,
paid and still set aside."""

import frappe
from frappe import _
from frappe.utils import flt

from project_management_muhick.muhick_finance import funds, milestone_funds


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.company = filters.company or frappe.defaults.get_user_default("Company")
	conditions = {"company": filters.company, "status": ("not in", ("Cancelled", "Completed"))}
	if filters.project:
		conditions = {"name": filters.project}
	cash = funds.positions(filters.company, pooled=True)
	rows = []
	for project in frappe.get_all("Project", filters=conditions, fields=["name", "project_name"], order_by="name asc"):
		position = milestone_funds.position(project.name, filters.company, cash=cash[project.name].available)
		rows.append(
			{
				"label": f"{project.name}: {project.project_name}" if project.project_name and project.project_name != project.name else project.name,
				"project": project.name,
				"indent": 0,
				"bold": 1,
				"budget": sum(row.budget for row in position.milestones.values()),
				"allocated": sum(row.allocated for row in position.milestones.values()),
				"committed": sum(row.committed for row in position.milestones.values()),
				"free": sum(row.free for row in position.milestones.values()),
				"paid": sum(row.paid for row in position.milestones.values()),
				"set_aside": position.set_aside,
				"cash": position.cash,
				"unallocated": position.unallocated,
				"status": _("Over-Allocated") if position.unallocated < -milestone_funds.TOLERANCE else "",
			}
		)
		for milestone, row in position.milestones.items():
			if not (row.budget or row.allocated or row.committed):
				continue
			rows.append(
				{
					"label": milestone_funds.label(milestone),
					"project": project.name,
					"milestone": milestone or None,
					"indent": 1,
					"budget": row.budget,
					"allocated": row.allocated,
					"committed": row.committed,
					"free": row.free,
					"paid": row.paid,
					"set_aside": row.set_aside,
					"status": _status(row),
				}
			)
	return _columns(), rows


def _status(row) -> str:
	if row.free < -milestone_funds.TOLERANCE:
		return _("Short")
	if row.allocated < milestone_funds.TOLERANCE:
		return _("Not Funded") if row.budget > 0 else ""
	return _("Funded") if row.allocated >= row.budget - milestone_funds.TOLERANCE else _("Part Funded")


def _columns() -> list:
	money = (
		("budget", "Budget"), ("allocated", "Allocated"), ("committed", "Committed"), ("free", "Free to Commit"), ("paid", "Paid"),
		("set_aside", "Set Aside"), ("cash", "Cash Held"), ("unallocated", "Not Yet Allocated"),
	)
	return [
		{"fieldname": "label", "label": _("Project / Milestone"), "fieldtype": "Data", "width": 280},
		*({"fieldname": field, "label": _(label), "fieldtype": "Currency", "width": 135} for field, label in money),
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 120},
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 110},
		{"fieldname": "milestone", "label": _("Milestone"), "fieldtype": "Link", "options": "Task", "width": 110},
	]
