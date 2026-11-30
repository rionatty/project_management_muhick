# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""What is set up for withholding tax, and what is missing or wrong: the categories (rate, threshold, account), the
suppliers and the invoices they are applied to, exemption certificates, subcontract agreements, tax withheld by
clients, and what is owed to URA. Set Up creates what is missing."""

from collections import Counter

import frappe
from frappe import _

from project_management_muhick.muhick_finance import finance_summary as figures
from project_management_muhick.muhick_finance import withholding


def execute(filters=None):
	figures.check_viewer()
	filters = frappe._dict(filters or {})
	company = filters.company or frappe.defaults.get_user_default("Company")
	rows = withholding.check(company)
	counts = Counter(row["status"] for row in rows)
	if filters.status:
		rows = [row for row in rows if row["status"] == filters.status]
	summary = [
		{"value": counts.get(withholding.FIX, 0), "label": _("To Fix"), "datatype": "Int", "indicator": "Red"},
		{"value": counts.get(withholding.CHECK, 0), "label": _("To Check"), "datatype": "Int", "indicator": "Orange"},
		{"value": counts.get(withholding.OK, 0), "label": _("In Order"), "datatype": "Int", "indicator": "Green"},
	]
	return _columns(), rows, None, None, summary


def _columns() -> list:
	return [
		{"fieldname": "area", "label": _("Area"), "fieldtype": "Data", "width": 110},
		{"fieldname": "item", "label": _("Item"), "fieldtype": "Data", "width": 230},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 80},
		{"fieldname": "detail", "label": _("Found"), "fieldtype": "Data", "width": 420},
		{"fieldname": "action", "label": _("What to Do"), "fieldtype": "Data", "width": 380},
		{"fieldname": "document_type", "label": _("Type"), "fieldtype": "Link", "options": "DocType", "width": 120},
		{"fieldname": "document", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "document_type", "width": 170},
	]
