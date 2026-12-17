# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""The Project Claim is retired: a project's claim is now its draft Sales Invoice (muhick_projects.project_billing). The
invoice's links to a claim and to a retention release, the claim's print and what the site set for the claim go. The
claims already raised stay in their tables, out of sight, and nothing counts them any more."""

import frappe

FIELDS = ("Sales Invoice-muhick_project_claim", "Sales Invoice-muhick_retention_release")
PRINTS = ("Project Claim Approval Form",)
DOCTYPES = ("Project Claim", "Project Claim Item")


def execute():
	for name in FIELDS:
		if frappe.db.exists("Custom Field", name):
			# the column and what it holds stay; only the field goes
			frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
	for name in PRINTS:
		if frappe.db.exists("Print Format", name):
			frappe.delete_doc("Print Format", name, ignore_permissions=True, force=True)
	for doctype in DOCTYPES:
		frappe.db.delete("Property Setter", {"doc_type": doctype})
		frappe.db.delete("Custom DocPerm", {"parent": doctype})
	frappe.clear_cache(doctype="Sales Invoice")
