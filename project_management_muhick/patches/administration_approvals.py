# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""An administration purchase is approved by the Finance Manager, not the General Manager: the evaluation and requisition
workflows are built again with that route. An evaluation waiting on the General Manager now waits on the Finance Manager;
a requisition already there is decided there."""

import frappe

from project_management_muhick.setup.workflows import P_FM, P_GM, setup_workflows


def execute():
	waiting = frappe.get_all("Supplier Evaluation", filters={"docstatus": 0, "workflow_state": P_GM}, pluck="name")
	if waiting:
		frappe.db.set_value("Supplier Evaluation", {"name": ("in", waiting)}, "workflow_state", P_FM, update_modified=False)
		frappe.db.set_value(
			"Approval Turnaround Log",
			{"reference_doctype": "Supplier Evaluation", "reference_name": ("in", waiting), "is_open": 1},
			"workflow_state",
			P_FM,
			update_modified=False,
		)
	setup_workflows(force=True, doctypes=["Supplier Evaluation", "Procurement Requisition"])
