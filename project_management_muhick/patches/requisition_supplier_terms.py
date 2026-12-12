"""The Procurement Requisition no longer holds payment terms and a mode of payment of its own (11 Dec 2026): each
supplier's row under Suppliers and Payment Terms does. A requisition made before those rows (30 Nov 2026) gets a row
per supplier, and a row without terms or a mode of payment takes what the requisition held, so none loses what it
was approved with. The requisition's old columns stay in the database and are only read here."""

import frappe
from frappe.utils import flt

TERMS = ("payment_terms_type", "advance_percent", "credit_days")


def execute():
	held = [field for field in (*TERMS, "mode_of_payment") if frappe.db.has_column("Procurement Requisition", field)]
	given = [field for field in ("payment_terms_type", "mode_of_payment") if field in held]
	if not given:
		return
	for requisition in frappe.db.sql(
		"select name, {0} from `tabProcurement Requisition` where {1}".format(
			", ".join(f"`{field}`" for field in held), " or ".join(f"ifnull(`{field}`, '') != ''" for field in given)
		),
		as_dict=True,
	):
		rows = frappe.get_all(
			"Procurement Requisition Supplier",
			filters={"parent": requisition.name, "parenttype": "Procurement Requisition"},
			fields=["name", "payment_terms_type", "mode_of_payment"],
		)
		for row in rows:
			values = {}
			if not row.payment_terms_type and requisition.get("payment_terms_type"):
				values.update({field: requisition.get(field) for field in TERMS if field in held})
			if not row.mode_of_payment and requisition.get("mode_of_payment"):
				values["mode_of_payment"] = requisition.mode_of_payment
			if values:
				frappe.db.set_value("Procurement Requisition Supplier", row.name, values, update_modified=False)
		if rows:
			continue
		# made before the rows: one per supplier, as the requisition builds them
		shares = {}
		for item in frappe.get_all(
			"Procurement Requisition Item",
			filters={"parent": requisition.name, "parenttype": "Procurement Requisition"},
			fields=["supplier", "supplier_name", "base_amount"],
			order_by="idx asc",
		):
			if item.supplier:
				share = shares.setdefault(item.supplier, frappe._dict(supplier_name=item.supplier_name, lines=0, amount=0.0))
				share.lines += 1
				share.amount += flt(item.base_amount)
		for idx, (supplier, share) in enumerate(shares.items(), start=1):
			frappe.get_doc(
				{
					"doctype": "Procurement Requisition Supplier",
					"parent": requisition.name,
					"parenttype": "Procurement Requisition",
					"parentfield": "supplier_terms",
					"idx": idx,
					"supplier": supplier,
					"supplier_name": share.supplier_name,
					"lines": share.lines,
					"amount": share.amount,
					**{field: requisition.get(field) for field in held},
				}
			).db_insert()
