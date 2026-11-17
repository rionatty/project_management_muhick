# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Subcontractor Plan: the activities the activity plans give to subcontractors, each with when to engage the
subcontractor and how far it has got."""

from project_management_muhick.muhick_projects.procurement_plans import subcontract_columns, subcontract_rows


def execute(filters=None):
	return subcontract_columns(), subcontract_rows(filters)
