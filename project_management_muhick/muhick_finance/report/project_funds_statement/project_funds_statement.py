# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Every movement of one project's money, in date order, with what it has available after each: what came into and went
out of the bank and cash accounts on the project, what was allocated to or from other projects, and what was refunded."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from project_management_muhick.muhick_finance import funds


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = [
		{"fieldname": "date", "label": _("Date"), "fieldtype": "Date", "width": 105},
		{"fieldname": "document_type", "label": _("Document Type"), "fieldtype": "Data", "width": 150},
		{"fieldname": "document", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "document_type", "width": 170},
		{"fieldname": "account", "label": _("Bank or Cash Account"), "fieldtype": "Link", "options": "Account", "width": 200},
		{"fieldname": "details", "label": _("Details"), "fieldtype": "Data", "width": 300},
		{"fieldname": "money_in", "label": _("Money In"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "money_out", "label": _("Money Out"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "balance", "label": _("Funds Available"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "expected_date", "label": _("Expected Payment Date"), "fieldtype": "Date", "width": 130},
		{"fieldname": "expected_in", "label": _("Expected In"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "expected_out", "label": _("Expected Out"), "fieldtype": "Currency", "width": 140},
	]
	if not filters.project:
		return columns, []
	entries = _entries(filters.project, filters.to_date)
	entries.sort(key=lambda entry: getdate(entry["date"]))
	start = getdate(filters.from_date) if filters.from_date else None
	balance, rows, opening = 0.0, [], None
	for entry in entries:
		balance += flt(entry.get("money_in")) - flt(entry.get("money_out"))
		if start and getdate(entry["date"]) < start:
			opening = {"date": start, "details": _("Opening balance"), "balance": balance, "bold": 1}
			continue
		rows.append({**entry, "balance": balance})
	expected = _expected(filters.project)
	if expected:
		expected = [{"details": _("Expected payments"), "bold": 1}, *expected]
	return columns, ([opening] if opening else []) + rows + expected


def _expected(project) -> list:
	"""What is still to come in or go out, by when: the client's invoices still owed, and allocations still to refund."""
	rows = [
		{
			"expected_date": invoice.due_date,
			"document_type": "Sales Invoice",
			"document": invoice.name,
			"details": _("Owed by the client"),
			"expected_in": flt(invoice.outstanding_amount) * (flt(invoice.conversion_rate) or 1)
			if invoice.party_account_currency != frappe.get_cached_value("Company", invoice.company, "default_currency")
			else flt(invoice.outstanding_amount),
		}
		for invoice in frappe.get_all(
			"Sales Invoice",
			filters={"project": project, "docstatus": 1, "outstanding_amount": (">", 0)},
			fields=["name", "due_date", "outstanding_amount", "party_account_currency", "conversion_rate", "company"],
		)
	]
	company = frappe.db.get_value("Project", project, "company")
	for allocation in funds.allocations(company):
		if allocation.base_outstanding <= 0.005 or project not in (allocation.from_project, allocation.to_project):
			continue
		lent = allocation.from_project == project
		rows.append(
			{
				"expected_date": allocation.expected_refund_date,
				"document_type": "Resource Allocation",
				"document": allocation.name,
				"details": (_("To be refunded by {0}") if lent else _("To be refunded to {0}")).format(
					allocation.to_project if lent else allocation.from_project
				),
				"expected_in": allocation.base_outstanding if lent else None,
				"expected_out": None if lent else allocation.base_outstanding,
			}
		)
	return sorted(rows, key=lambda row: getdate(row["expected_date"]) if row.get("expected_date") else getdate("2099-12-31"))


def _entries(project, upto) -> list:
	company = frappe.db.get_value("Project", project, "company")
	entries = [
		{
			"date": row.posting_date,
			"document_type": row.voucher_type,
			"document": row.voucher_no,
			"account": row.account,
			"details": ": ".join(filter(None, (row.against, row.remarks))),
			"money_in": flt(row.debit),
			"money_out": flt(row.credit),
		}
		for row in funds.movements(company, upto)
		if row.project == project
	]
	for allocation in funds.allocations(company, upto):
		if project not in (allocation.from_project, allocation.to_project):
			continue
		lent = allocation.from_project == project
		other = allocation.to_project if lent else allocation.from_project
		movement = _("Allocated to {0}") if lent else _("Allocated from {0}")
		entries.append(
			{
				"date": allocation.transfer_date,
				"document_type": "Resource Allocation",
				"document": allocation.name,
				"account": allocation.from_bank_account,
				"details": ": ".join(filter(None, (movement.format(other), allocation.purpose))),
				"money_in": 0.0 if lent else flt(allocation.base_amount),
				"money_out": flt(allocation.base_amount) if lent else 0.0,
				"expected_date": allocation.expected_refund_date if allocation.base_outstanding > 0.005 else None,
			}
		)
		for refund in allocation.refunds:
			movement = _("Refunded by {0}") if lent else _("Refunded to {0}")
			entries.append(
				{
					"date": refund.refund_date,
					"document_type": "Resource Allocation",
					"document": allocation.name,
					"account": refund.from_bank_account,
					"details": ": ".join(filter(None, (movement.format(other), refund.reference))),
					"money_in": flt(refund.base_amount) if lent else 0.0,
					"money_out": 0.0 if lent else flt(refund.base_amount),
				}
			)
	return entries
