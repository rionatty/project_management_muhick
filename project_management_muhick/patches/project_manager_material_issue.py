# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""A Project Manager records the material used on a project: a Material Issue out of its site store, submitted
directly. The Project Manager's rule on Stock Entry, read only so far, takes the rights setup/roles.py now gives it,
since the migrate adds missing rules and leaves those already there alone; the reads the issue needs (its type, the
store, the items, their units) are new rules, which it adds after the patches. The Stock Entry workflow is built again
with the Project Manager's step."""

import frappe
from frappe.permissions import update_permission_property

from project_management_muhick.setup.roles import STANDARD_DOCTYPE_PERMISSIONS
from project_management_muhick.setup.workflows import setup_workflows
from project_management_muhick.utils.common import PM


def execute():
	if frappe.db.exists("Custom DocPerm", {"parent": "Stock Entry", "role": PM, "permlevel": 0}):
		for ptype in STANDARD_DOCTYPE_PERMISSIONS["Stock Entry"][PM]:
			update_permission_property("Stock Entry", PM, 0, ptype, 1, validate=False)
		frappe.clear_cache(doctype="Stock Entry")
	setup_workflows(force=True, doctypes=["Stock Entry"])
