# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""The order's Delivery Location becomes a pick from the list of places. Frappe will not turn a text field into a link
through the Custom Field form, so the field is switched here, before the add-on's fields are set up: the column stays the
same text column, and every place already typed on an order or a requisition is in the list first."""

import frappe

from project_management_muhick.patches import delivery_locations

FIELD = "Purchase Order-muhick_delivery_location"


def execute():
	delivery_locations.execute()
	if frappe.db.get_value("Custom Field", FIELD, "fieldtype") == "Data":
		frappe.db.set_value("Custom Field", FIELD, {"fieldtype": "Link", "options": "Location"}, update_modified=False)
		frappe.clear_cache(doctype="Purchase Order")
