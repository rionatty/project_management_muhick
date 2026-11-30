# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Delivery Location is picked from the list of places: each place already typed on a requisition or an order joins the
list, so nothing typed before is lost."""

import frappe


def execute():
	places = set()
	if frappe.db.has_column("Procurement Requisition", "delivery_location"):
		places.update(frappe.db.sql_list("select distinct delivery_location from `tabProcurement Requisition` where ifnull(delivery_location, '') != ''"))
	if frappe.db.has_column("Purchase Order", "muhick_delivery_location"):
		places.update(frappe.db.sql_list("select distinct muhick_delivery_location from `tabPurchase Order` where ifnull(muhick_delivery_location, '') != ''"))
	for place in sorted({place.strip() for place in places} - {""}):
		if frappe.db.exists("Location", place):
			continue
		try:
			frappe.get_doc({"doctype": "Location", "location_name": place}).insert(ignore_permissions=True)
		except frappe.ValidationError:
			# a place that cannot be a name is picked again on the document when it is next changed
			frappe.log_error(f"Delivery location not added: {place}", "Delivery locations")
