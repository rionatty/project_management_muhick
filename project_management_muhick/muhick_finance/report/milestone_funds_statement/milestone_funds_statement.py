# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""A funds statement for each milestone of a project: every allocation to it and every document committed against it, in
date order, with what was paid and what the milestone still had free to commit after each."""

import frappe
from frappe import _
from frappe.utils import flt

from project_management_muhick.muhick_finance import milestone_funds


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = [
		{"fieldname": "date", "label": _("Date"), "fieldtype": "Date", "width": 105},
		{"fieldname": "document_type", "label": _("Document Type"), "fieldtype": "Data", "width": 160},
		{"fieldname": "document", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "document_type", "width": 170},
		{"fieldname": "allocated", "label": _("Allocated"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "committed", "label": _("Committed"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "paid", "label": _("Paid"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "free", "label": _("Free to Commit"), "fieldtype": "Currency", "width": 150},
	]
	if not filters.project:
		return columns, []
	milestone = milestone_funds.tops(filters.project).get(filters.milestone, filters.milestone) if filters.milestone else None
	rows, current, totals = [], object(), None
	for row in milestone_funds.statement(filters.project, milestone):
		if row.milestone != current:
			if totals:
				rows.append(totals)
			current = row.milestone
			rows.append({"document_type": milestone_funds.label(current), "bold": 1})
			totals = {"document_type": _("Total"), "allocated": 0.0, "committed": 0.0, "paid": 0.0, "free": 0.0, "bold": 1}
		totals["allocated"] += flt(row.get("allocated"))
		totals["committed"] += flt(row.get("committed"))
		totals["paid"] += flt(row.get("paid"))
		totals["free"] = totals["allocated"] - totals["committed"]
		rows.append(
			{
				"date": row.date,
				"document_type": row.doctype if row.name else _("Costs posted by journal entry"),
				"document": row.name,
				"allocated": row.get("allocated"),
				"committed": row.get("committed"),
				"paid": row.get("paid"),
				"free": totals["free"],
			}
		)
	if totals:
		rows.append(totals)
	return columns, rows
