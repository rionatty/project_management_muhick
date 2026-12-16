# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

import frappe

from project_management_muhick.setup.custom_fields import setup_custom_fields
from project_management_muhick.setup.defaults import setup_defaults
from project_management_muhick.setup.menus import add_to_menus, take_off_menus
from project_management_muhick.setup.roles import (
	restrict_bank_details,
	setup_report_roles,
	setup_role_profiles,
	setup_roles,
	setup_standard_permissions,
)
from project_management_muhick.setup.workflows import setup_approver_groups, setup_workflows
from project_management_muhick.overrides.buying import ensure_purchase_series

# ERPNext's own desk icon for its Projects workspace
STANDARD_PROJECTS_ICON = "Projects"

# a standard report the app answers itself: (its module here, its module in ERPNext). A report runs from the folder of its
# module, so the links to it all stay as they are
OWN_REPORTS = {"Supplier Quotation Comparison": ("Muhick Procurement", "Buying")}


def after_install():
	setup()
	setup_defaults()
	restrict_bank_details()


def after_migrate():
	setup()


def before_uninstall():
	show_standard_projects_icon(True)
	take_over_reports(False)
	take_off_menus()


def setup():
	"""Safe to run any number of times: creates what is missing and leaves the rest alone."""
	setup_roles()
	setup_custom_fields()
	setup_role_profiles()
	setup_standard_permissions()
	setup_report_roles()
	setup_workflows()
	setup_approver_groups()
	ensure_purchase_series()
	take_over_reports(True)
	show_standard_projects_icon(False)
	add_to_menus()
	frappe.clear_cache()


def take_over_reports(own):
	for report, (ours, theirs) in OWN_REPORTS.items():
		if frappe.db.exists("Report", report):
			frappe.db.set_value("Report", report, "module", ours if own else theirs, update_modified=False)


def show_standard_projects_icon(show):
	"""One projects icon on the desk. This app's sidebar carries everything ERPNext's Projects
	workspace has (timesheets, activity types, project types, settings and its reports), so
	ERPNext's Projects icon is hidden while the app is installed and shown again on uninstall."""
	hidden = 0 if show else 1
	if frappe.db.exists("Desktop Icon", STANDARD_PROJECTS_ICON):
		if frappe.db.get_value("Desktop Icon", STANDARD_PROJECTS_ICON, "hidden") != hidden:
			frappe.db.set_value("Desktop Icon", STANDARD_PROJECTS_ICON, "hidden", hidden)
