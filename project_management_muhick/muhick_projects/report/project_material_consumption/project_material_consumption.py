# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""For one project, item by item: budgeted, requested, ordered, received, moved to site,
consumed, delivered to the client, returned and still in the site store. Answers "was everything
supplied to this project used there or handed over?" from the system instead of from memory.
"In Site Store" is the book balance: compare it with a physical count to find losses."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt

from project_management_muhick.muhick_projects import budget_engine

QUANTITIES = [
	("budget_qty", "Budgeted"),
	("requested_qty", "Requested"),
	("ordered_qty", "Ordered"),
	("received_qty", "Received"),
	("to_site_qty", "Moved to Site"),
	("consumed_qty", "Consumed"),
	("delivered_qty", "Delivered to Client"),
	("returned_qty", "Returned from Site"),
	("site_balance", "In Site Store"),
]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = [
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 160},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 220},
		{"fieldname": "stock_uom", "label": _("UOM"), "fieldtype": "Data", "width": 70},
		*[{"fieldname": f, "label": _(label), "fieldtype": "Float", "precision": 1, "width": 115} for f, label in QUANTITIES],
		{"fieldname": "consumed_value", "label": _("Consumed Value"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "deviation_remarks", "label": _("Deviation Remarks"), "fieldtype": "Small Text", "width": 320},
	]
	if not filters.project:
		return columns, []
	project = filters.project
	site = tuple(budget_engine.get_site_warehouses(project)) or ("",)
	data = defaultdict(lambda: defaultdict(float))
	params = {"project": project, "site": site}

	def add(field, query, value_field="qty"):
		for r in frappe.db.sql(query, params, as_dict=True):
			if r.item_code:
				data[r.item_code][field] += flt(r.get(value_field))

	for item, qty in budget_engine.budgeted_quantities(project)[0].items():
		data[item]["budget_qty"] = qty

	add(
		"requested_qty",
		"""select i.item_code, sum(i.stock_qty) as qty from `tabMaterial Request Item` i
		inner join `tabMaterial Request` p on p.name = i.parent
		where p.docstatus = 1 and p.status not in ('Stopped', 'Cancelled') and i.project = %(project)s
		group by i.item_code""",
	)
	add(
		"ordered_qty",
		"""select i.item_code, sum(i.stock_qty) as qty from `tabPurchase Order Item` i
		inner join `tabPurchase Order` p on p.name = i.parent
		where p.docstatus = 1 and i.project = %(project)s group by i.item_code""",
	)
	add(
		"received_qty",
		"""select i.item_code, sum(i.stock_qty) as qty from `tabPurchase Receipt Item` i
		inner join `tabPurchase Receipt` p on p.name = i.parent
		where p.docstatus = 1 and i.project = %(project)s group by i.item_code""",
	)
	stock_entry = """select d.item_code, sum(d.transfer_qty) as qty, sum(d.amount) as amount
		from `tabStock Entry Detail` d inner join `tabStock Entry` se on se.name = d.parent
		where se.docstatus = 1 and {condition} group by d.item_code"""
	add(
		"to_site_qty",
		stock_entry.format(
			condition="se.purpose = 'Material Transfer' and d.t_warehouse in %(site)s and ifnull(d.s_warehouse, '') not in %(site)s"
		),
	)
	add(
		"returned_qty",
		stock_entry.format(
			condition="se.purpose = 'Material Transfer' and d.s_warehouse in %(site)s and ifnull(d.t_warehouse, '') not in %(site)s"
		),
	)
	consumed = "se.purpose = 'Material Issue' and ifnull(nullif(d.project, ''), se.project) = %(project)s"
	add("consumed_qty", stock_entry.format(condition=consumed))
	add("consumed_value", stock_entry.format(condition=consumed), "amount")
	# what the client took on the project's delivery notes, less what came back on their returns; a delivery to a
	# company of the group moves stock, it hands nothing over
	add(
		"delivered_qty",
		"""select i.item_code, sum(i.stock_qty) as qty from `tabDelivery Note Item` i
		inner join `tabDelivery Note` dn on dn.name = i.parent
		where dn.docstatus = 1 and ifnull(dn.is_internal_customer, 0) = 0
			and ifnull(nullif(i.project, ''), dn.project) = %(project)s
		group by i.item_code""",
	)
	# the requests that went beyond the budget or outside the current phase, with why, under each item they asked for
	deviations = defaultdict(dict)
	for r in frappe.db.sql(
		"""select distinct i.item_code, p.name, p.muhick_justification from `tabMaterial Request Item` i
		inner join `tabMaterial Request` p on p.name = i.parent
		where p.docstatus = 1 and p.status not in ('Stopped', 'Cancelled') and i.project = %(project)s
			and (p.muhick_budget_status in ('Exceeds Budget', 'Not Budgeted') or p.muhick_out_of_phase = 1)
		order by p.transaction_date, p.name""",
		params,
		as_dict=True,
	):
		if r.item_code:
			deviations[r.item_code][r.name] = (r.muhick_justification or "").strip()
	add(
		"site_balance",
		"select item_code, sum(actual_qty) as qty from `tabBin` where warehouse in %(site)s group by item_code",
	)

	items = {
		i.name: i
		for i in frappe.get_all("Item", filters={"name": ("in", list(data))}, fields=["name", "item_name", "stock_uom"])
	} if data else {}
	rows = []
	for item_code in sorted(data):
		row = frappe._dict(data[item_code], item_code=item_code)
		item = items.get(item_code)
		row.item_name = item.item_name if item else None
		row.stock_uom = item.stock_uom if item else None
		row.deviation_remarks = "; ".join(f"{name}: {why}" if why else name for name, why in deviations.get(item_code, {}).items())
		rows.append(row)
	return columns, rows
