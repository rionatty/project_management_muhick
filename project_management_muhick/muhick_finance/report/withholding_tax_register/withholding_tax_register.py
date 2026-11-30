# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Tax withheld from suppliers and subcontractors, entry by entry. Filter to one supplier and a period and print it to
support the withholding tax certificate given to that supplier. Withheld by Clients lists the tax clients withheld
from what they paid, receipt by receipt, to match against their certificates and claim back from URA."""

import frappe
from frappe import _

from project_management_muhick.muhick_finance import withholding

FROM_SUPPLIERS, BY_CLIENTS = "Withheld from Suppliers", "Withheld by Clients"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if filters.view == BY_CLIENTS:
		return _by_clients(filters)
	columns = [
		{"fieldname": "withholding_date", "label": _("Date Withheld"), "fieldtype": "Date", "width": 115},
		{"fieldname": "party", "label": _("Supplier"), "fieldtype": "Link", "options": "Supplier", "width": 180},
		{"fieldname": "party_name", "label": _("Supplier Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "tax_id", "label": _("Tax ID"), "fieldtype": "Data", "width": 130},
		{"fieldname": "tax_withholding_category", "label": _("Category"), "fieldtype": "Link", "options": "Tax Withholding Category", "width": 170},
		{"fieldname": "taxable_doctype", "label": _("Document Type"), "fieldtype": "Data", "width": 140},
		{"fieldname": "taxable_name", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "taxable_doctype", "width": 170},
		{"fieldname": "taxable_date", "label": _("Document Date"), "fieldtype": "Date", "width": 115},
		{"fieldname": "taxable_amount", "label": _("Taxable Amount"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "tax_rate", "label": _("Rate %"), "fieldtype": "Percent", "width": 80},
		{"fieldname": "withholding_amount", "label": _("Tax Withheld"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "lower_deduction_certificate", "label": _("Exemption Certificate"), "fieldtype": "Link", "options": "Lower Deduction Certificate", "width": 150},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 120},
	]
	conditions = {"docstatus": 1, "party_type": "Supplier", "status": ("not in", ("Cancelled", "Duplicate"))}
	if filters.company:
		conditions["company"] = filters.company
	if filters.supplier:
		conditions["party"] = filters.supplier
	if filters.from_date and filters.to_date:
		conditions["withholding_date"] = ("between", [filters.from_date, filters.to_date])
	rows = frappe.get_all(
		"Tax Withholding Entry",
		filters=conditions,
		fields=[c["fieldname"] for c in columns if c["fieldname"] != "party_name"],
		order_by="withholding_date asc",
		limit=5000,
	)
	names = dict(
		frappe.get_all("Supplier", filters={"name": ("in", list({r.party for r in rows}))}, fields=["name", "supplier_name"], as_list=True)
	) if rows else {}
	for r in rows:
		r.party_name = names.get(r.party)
	return columns, rows


def _by_clients(filters):
	columns = [
		{"fieldname": "posting_date", "label": _("Date Received"), "fieldtype": "Date", "width": 115},
		{"fieldname": "customer", "label": _("Client"), "fieldtype": "Link", "options": "Customer", "width": 180},
		{"fieldname": "customer_name", "label": _("Client Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "tax_id", "label": _("Tax ID"), "fieldtype": "Data", "width": 130},
		{"fieldname": "payment_entry", "label": _("Receipt"), "fieldtype": "Link", "options": "Payment Entry", "width": 170},
		{"fieldname": "invoices", "label": _("Invoices"), "fieldtype": "Data", "width": 220},
		{"fieldname": "received", "label": _("Received"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "withheld", "label": _("Tax Withheld"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "note", "label": _("Note"), "fieldtype": "Data", "width": 260},
	]
	account = withholding.account_for_clients()
	if not account:
		return columns, []
	conditions, values = [], {"account": account}
	if filters.company:
		conditions.append("pe.company = %(company)s")
		values["company"] = filters.company
	if filters.customer:
		conditions.append("pe.party = %(customer)s")
		values["customer"] = filters.customer
	if filters.from_date and filters.to_date:
		conditions.append("pe.posting_date between %(from_date)s and %(to_date)s")
		values.update(from_date=filters.from_date, to_date=filters.to_date)
	rows = frappe.db.sql(
		f"""
		select pe.posting_date, pe.party as customer, pe.party_name as customer_name, pe.name as payment_entry,
			pe.base_received_amount as received, deduction.amount as withheld, deduction.description as note
		from `tabPayment Entry Deduction` deduction inner join `tabPayment Entry` pe on pe.name = deduction.parent
		where deduction.parenttype = 'Payment Entry' and deduction.account = %(account)s and pe.docstatus = 1
			and pe.payment_type = 'Receive' and pe.party_type = 'Customer' {"".join(" and " + c for c in conditions)}
		order by pe.posting_date, pe.name
		""",
		values,
		as_dict=True,
	)
	if not rows:
		return columns, rows
	tax_ids = dict(
		frappe.get_all("Customer", filters={"name": ("in", list({r.customer for r in rows}))}, fields=["name", "tax_id"], as_list=True)
	)
	invoices = {}
	for ref in frappe.get_all(
		"Payment Entry Reference",
		filters={"parenttype": "Payment Entry", "parent": ("in", list({r.payment_entry for r in rows})), "reference_doctype": ("in", ("Sales Invoice", "Sales Order"))},
		fields=["parent", "reference_name"],
		order_by="idx",
	):
		invoices.setdefault(ref.parent, []).append(ref.reference_name)
	for r in rows:
		r.tax_id = tax_ids.get(r.customer)
		r.invoices = ", ".join(invoices.get(r.payment_entry, []))
	return columns, rows
