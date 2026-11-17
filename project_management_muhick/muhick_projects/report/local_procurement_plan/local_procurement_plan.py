# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Local Procurement Plan: the items the activity plans buy locally, activity by activity, each with when to order it
and where it stands."""

from project_management_muhick.muhick_projects.procurement_plans import LOCAL, item_columns, item_rows


def execute(filters=None):
	return item_columns(LOCAL), item_rows(filters, LOCAL)
