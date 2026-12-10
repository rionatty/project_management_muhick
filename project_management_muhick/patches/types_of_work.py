# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Type of Work takes one or several types on a lead and an opportunity, in a table of its own. The one type each had
so far becomes the first in it, the main type, which the standard field keeps and the lists and reports read. The
table's rows go in before its field is added after the migration, under the field's name."""

import frappe

FIELD = "muhick_types_of_work"


def execute():
	kinds = set(frappe.get_all("Opportunity Type", pluck="name"))
	for doctype, field in (("Lead", "request_type"), ("Opportunity", "opportunity_type")):
		done = set(frappe.get_all("Opportunity Type Detail", filters={"parenttype": doctype, "parentfield": FIELD}, pluck="parent"))
		for name, kind in frappe.get_all(doctype, filters={field: ("is", "set")}, fields=["name", field], as_list=True):
			if name in done or kind not in kinds:
				continue
			frappe.get_doc(
				doctype="Opportunity Type Detail", parent=name, parenttype=doctype, parentfield=FIELD, idx=1, opportunity_type=kind
			).db_insert()
