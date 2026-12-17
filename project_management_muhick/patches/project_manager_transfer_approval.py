# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""A project's transfer request goes to its own Project Manager, no longer to the Procurement Manager. Approving it
submits it, so the Project Manager's rule on Material Request takes the right to submit that setup/roles.py now gives
it, since the migrate adds missing rules and leaves those already there alone. The Material Request workflow is built
again with the Project Manager's step; a request already waiting on the Procurement Manager stays with them."""

import frappe
from frappe.permissions import update_permission_property

from project_management_muhick.setup.roles import STANDARD_DOCTYPE_PERMISSIONS
from project_management_muhick.setup.workflows import setup_workflows
from project_management_muhick.utils.common import PM


def execute():
	if frappe.db.exists("Custom DocPerm", {"parent": "Material Request", "role": PM, "permlevel": 0}):
		for ptype in STANDARD_DOCTYPE_PERMISSIONS["Material Request"][PM]:
			update_permission_property("Material Request", PM, 0, ptype, 1, validate=False)
		frappe.clear_cache(doctype="Material Request")
	setup_workflows(force=True, doctypes=["Material Request"])
