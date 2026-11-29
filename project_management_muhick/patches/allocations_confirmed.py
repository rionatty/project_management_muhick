# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Resource and milestone allocations are confirmed by the Finance Manager before the General Manager approves them: their
workflows are built again with that step. One waiting on the General Manager stays where it is."""

from project_management_muhick.setup.workflows import setup_workflows


def execute():
	setup_workflows(force=True, doctypes=["Resource Allocation", "Milestone Allocation"])
