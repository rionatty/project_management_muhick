# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Local and imported purchases go on in the series the business already numbers them in, not in two new ones."""

import frappe

FIRST = {"local_invoice_series": "ACC-PINV-LOC-.YYYY.-", "international_invoice_series": "ACC-PINV-INT-.YYYY.-"}


def execute():
	from project_management_muhick.overrides.buying import INTERNATIONAL_SERIES, LOCAL_SERIES

	now = {"local_invoice_series": LOCAL_SERIES, "international_invoice_series": INTERNATIONAL_SERIES}
	for fieldname, first in FIRST.items():
		if frappe.db.get_single_value("Muhick Settings", fieldname) == first:
			frappe.db.set_single_value("Muhick Settings", fieldname, now[fieldname])
	# the first two leave the invoice's list while nothing is numbered in them
	setter = frappe.db.get_value(
		"Property Setter", {"doc_type": "Purchase Invoice", "field_name": "naming_series", "property": "options"}, ["name", "value"], as_dict=True
	)
	if not setter:
		return
	options = (setter.value or "").split("\n")
	unused = {series for series in FIRST.values() if not frappe.db.exists("Purchase Invoice", {"naming_series": series})}
	kept = [option for option in options if option not in unused]
	if kept != options:
		frappe.db.set_value("Property Setter", setter.name, "value", "\n".join(kept))
		frappe.clear_cache(doctype="Purchase Invoice")
