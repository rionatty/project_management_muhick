# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Everything that needs Finance's attention, in one list, each with what to do about it."""

import frappe
from frappe import _

from project_management_muhick.muhick_finance import exceptions
from project_management_muhick.muhick_finance import finance_summary as figures


def execute(filters=None):
	figures.check_viewer()
	filters = frappe._dict(filters or {})
	company = filters.company or frappe.defaults.get_user_default("Company")
	rows = exceptions.rows(company)
	if filters.area:
		rows = [row for row in rows if row["area"] == filters.area]
	rows.sort(key=lambda row: (row["area"], -(row["days"] or 0)))
	counts = {}
	for row in rows:
		counts[row["area"]] = counts.get(row["area"], 0) + 1
	summary = [{"value": count, "label": area, "datatype": "Int", "indicator": "Orange"} for area, count in sorted(counts.items())]
	return _columns(), rows, None, None, summary


def _columns() -> list:
	return [
		{"fieldname": "area", "label": _("Area"), "fieldtype": "Data", "width": 110},
		{"fieldname": "issue", "label": _("Issue"), "fieldtype": "Data", "width": 260},
		{"fieldname": "document_type", "label": _("Type"), "fieldtype": "Link", "options": "DocType", "width": 130},
		{"fieldname": "document", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "document_type", "width": 160},
		{"fieldname": "party", "label": _("Party / Person"), "fieldtype": "Data", "width": 170},
		{"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "since", "label": _("Since"), "fieldtype": "Date", "width": 100},
		{"fieldname": "days", "label": _("Days"), "fieldtype": "Int", "width": 70},
		{"fieldname": "action", "label": _("What to Do"), "fieldtype": "Data", "width": 380},
	]
