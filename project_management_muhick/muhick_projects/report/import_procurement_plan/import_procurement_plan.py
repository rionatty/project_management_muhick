# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Import Procurement Plan: the items the activity plans import, activity by activity, each with when to order it,
where it stands and the consignment carrying it."""

from project_management_muhick.muhick_projects.procurement_plans import IMPORT, item_columns, item_rows


def execute(filters=None):
	return item_columns(IMPORT), item_rows(filters, IMPORT)
