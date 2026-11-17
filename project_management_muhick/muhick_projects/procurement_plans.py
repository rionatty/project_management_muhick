# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""The procurement plan held on each project's activity plan: the items its activities need, bought locally or
imported, and the activities given to subcontractors, each with when it is needed, how long it takes and so when to
act, beside what has been requested, ordered and engaged so far. The Local and Import Procurement Plan reports and the
Subcontractor Plan read it.

A project's plan is its current approved activity plan, or else the one awaiting approval."""

from collections import defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate, nowdate

# an act due within this many days is due soon: two weeks ahead, as Procurement asked
SOON = 14
LOCAL, IMPORT = "Local", "International"
TABLES = {LOCAL: "items", IMPORT: "import_items"}


def plans(project=None) -> dict:
	"""{project: plan}: each project's current approved activity plan, or else the one awaiting approval."""
	filters = {"docstatus": ("<", 2)}
	if project:
		filters["project"] = project
	best = {}
	for plan in frappe.get_all(
		"Project Activity Plan", filters=filters, fields=["name", "project", "docstatus", "is_current"], order_by="creation desc"
	):
		rank = 2 if plan.docstatus == 1 and plan.is_current else 1 if plan.docstatus == 0 else 0
		if rank > best.get(plan.project, (0, None))[0]:
			best[plan.project] = (rank, plan.name)
	return {project: name for project, (_rank, name) in best.items()}


def _schedule_starts(chosen) -> tuple:
	"""When each activity and each milestone of these plans starts, and each milestone's task."""
	activities, milestones, tasks = {}, {}, {}
	for row in frappe.get_all(
		"Project Activity Plan Activity", filters={"parent": ("in", list(chosen.values()))}, fields=["parent", "phase_name", "subject", "start_date"]
	):
		activities.setdefault((row.parent, row.phase_name, row.subject), row.start_date)
	for row in frappe.get_all(
		"Project Activity Plan Phase", filters={"parent": ("in", list(chosen.values()))}, fields=["parent", "phase_name", "planned_start", "phase"]
	):
		milestones[(row.parent, row.phase_name)] = row.planned_start
		tasks[(row.parent, row.phase_name)] = row.phase
	return activities, milestones, tasks


def _in_stock_units(row) -> float:
	if not row.item_code or not row.uom:
		return flt(row.qty)
	from erpnext.stock.get_item_details import get_conversion_factor

	return flt(row.qty) * (flt(get_conversion_factor(row.item_code, row.uom).get("conversion_factor")) or 1)


def _taken(doctype, projects, items) -> dict:
	"""{(project, item): stock quantity} on approved requests or orders."""
	parent = "Material Request" if doctype == "Material Request Item" else "Purchase Order"
	out = defaultdict(float)
	for row in frappe.db.sql(
		f"""
		select line.project, line.item_code, sum(line.stock_qty) as qty
		from `tab{doctype}` line inner join `tab{parent}` head on head.name = line.parent
		where head.docstatus = 1 and line.project in %(projects)s and line.item_code in %(items)s
		group by line.project, line.item_code
		""",
		{"projects": tuple(projects), "items": tuple(items)},
		as_dict=True,
	):
		out[(row.project, row.item_code)] = flt(row.qty)
	return out


def _shipments(projects, items) -> dict:
	"""{(project, item): the latest consignment carrying it}, for imported items."""
	out = {}
	for row in frappe.db.sql(
		"""
		select poi.project, poi.item_code, shipment.name, shipment.shipment_status
		from `tabImport Shipment` shipment
		inner join `tabPurchase Order Item` poi on poi.parent = shipment.purchase_order
		where shipment.docstatus < 2 and poi.project in %(projects)s and poi.item_code in %(items)s
		order by shipment.creation desc
		""",
		{"projects": tuple(projects), "items": tuple(items)},
		as_dict=True,
	):
		out.setdefault((row.project, row.item_code), row)
	return out


def item_rows(filters, source) -> list:
	"""The plans' items bought one way, each with when to order it and where it stands, the soonest first."""
	filters = frappe._dict(filters or {})
	chosen = plans(filters.project)
	if not chosen:
		return []
	project_of = {plan: project for project, plan in chosen.items()}
	activities, milestones, _tasks = _schedule_starts(chosen)
	rows = frappe.get_all(
		"Project Activity Plan Item",
		filters={"parent": ("in", list(project_of)), "parentfield": TABLES[source]},
		fields=["parent", "phase_name", "activity", "item_code", "item_name", "qty", "uom", "required_by", "lead_time_days", "order_by", "remarks"],
		order_by="idx asc",
	)
	for row in rows:
		row.project, row.plan = project_of[row.parent], row.parent
		start = activities.get((row.parent, row.phase_name, row.activity)) if row.activity else None
		row.required_by = row.required_by or start or milestones.get((row.parent, row.phase_name))
		row.order_by = row.order_by or (add_days(row.required_by, -cint(row.lead_time_days)) if row.required_by else None)
	rows.sort(key=lambda r: (r.project, getdate(r.required_by) if r.required_by else date.max))
	projects = {row.project for row in rows}
	items = {row.item_code for row in rows if row.item_code}
	requested = _taken("Material Request Item", projects, items) if items else {}
	ordered = _taken("Purchase Order Item", projects, items) if items else {}
	shipments = _shipments(projects, items) if items and source == IMPORT else {}
	today = getdate(nowdate())
	out = []
	for row in rows:
		key = (row.project, row.item_code)
		needed = _in_stock_units(row)
		# what has been requested or ordered goes to the lines needed first
		row.requested_qty = min(requested.get(key, 0), needed)
		requested[key] = requested.get(key, 0) - row.requested_qty
		row.ordered_qty = min(ordered.get(key, 0), needed)
		ordered[key] = ordered.get(key, 0) - row.ordered_qty
		row.days_to_order = date_diff(row.order_by, today) if row.order_by else None
		row.status = _item_status(row, needed)
		shipment = shipments.get(key)
		if shipment:
			row.import_shipment, row.shipment_status = shipment.name, shipment.shipment_status
		if filters.only_action and row.status not in (_("Late"), _("Order Soon")):
			continue
		out.append(row)
	return out


def _item_status(row, needed) -> str:
	if needed and flt(row.ordered_qty) >= needed - 1e-9:
		return _("Ordered")
	if needed and flt(row.requested_qty) >= needed - 1e-9:
		return _("Requested")
	if row.days_to_order is None:
		return _("Not Scheduled")
	if row.days_to_order < 0:
		return _("Late")
	return _("Order Soon") if row.days_to_order <= SOON else _("Planned")


def subcontract_rows(filters) -> list:
	"""The plans' subcontracted activities, each with when to engage the subcontractor and how far it has got: a
	request for quotation for its milestone, then an agreement."""
	filters = frappe._dict(filters or {})
	chosen = plans(filters.project)
	if not chosen:
		return []
	project_of = {plan: project for project, plan in chosen.items()}
	_activities, _milestones, tasks = _schedule_starts(chosen)
	rows = frappe.get_all(
		"Project Activity Plan Subcontract",
		filters={"parent": ("in", list(project_of))},
		fields=["parent", "phase_name", "activity", "scope", "subcontractor", "subcontractor_name", "start_date", "lead_time_days", "engage_by", "remarks"],
		order_by="idx asc",
	)
	projects = tuple(set(project_of.values()))
	enquiries = defaultdict(list)
	for rfq in frappe.get_all(
		"Subcontract RFQ", filters={"project": ("in", projects), "docstatus": ("<", 2)}, fields=["name", "project", "phase", "workflow_state"], order_by="creation desc"
	):
		enquiries[(rfq.project, rfq.phase)].append(rfq)
	agreements = {
		a.name: a
		for a in frappe.get_all(
			"Subcontract Agreement", filters={"project": ("in", projects), "docstatus": ("<", 2)}, fields=["name", "project", "supplier", "status", "docstatus"], order_by="creation desc"
		)
	}
	covering = defaultdict(list)
	for row in frappe.get_all("Subcontract Agreement Milestone", filters={"parent": ("in", list(agreements) or [""])}, fields=["parent", "phase"]):
		agreement = agreements[row.parent]
		covering[(agreement.project, row.phase)].append(agreement)
	today = getdate(nowdate())
	out = []
	for row in rows:
		row.project, row.plan = project_of[row.parent], row.parent
		task = tasks.get((row.parent, row.phase_name))
		row.engage_by = row.engage_by or (add_days(row.start_date, -cint(row.lead_time_days)) if row.start_date else None)
		row.days_to_engage = date_diff(row.engage_by, today) if row.engage_by else None
		found = [a for a in covering.get((row.project, task), []) if not row.subcontractor or a.supplier == row.subcontractor]
		rfq = (enquiries.get((row.project, task)) or [None])[0] if task else None
		if found:
			row.subcontract_agreement = found[0].name
			row.status = _("Agreement Signed") if found[0].docstatus == 1 else _("Agreement Pending")
		elif rfq:
			row.subcontract_rfq = rfq.name
			row.status = _("RFQ: {0}").format(_(rfq.workflow_state or "Draft"))
		elif row.days_to_engage is None:
			row.status = _("Not Scheduled")
		elif row.days_to_engage < 0:
			row.status = _("Late")
		else:
			row.status = _("Engage Soon") if row.days_to_engage <= SOON else _("Planned")
		if filters.only_action and row.status not in (_("Late"), _("Engage Soon")):
			continue
		out.append(row)
	out.sort(key=lambda r: (r.project, getdate(r.engage_by) if r.engage_by else date.max))
	return out


def item_columns(source) -> list:
	columns = [
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 140},
		{"fieldname": "phase_name", "label": _("Milestone / Phase"), "fieldtype": "Data", "width": 160},
		{"fieldname": "activity", "label": _("Activity"), "fieldtype": "Data", "width": 180},
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 130},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 160},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 80},
		{"fieldname": "uom", "label": _("UOM"), "fieldtype": "Link", "options": "UOM", "width": 70},
		{"fieldname": "required_by", "label": _("Required on Site"), "fieldtype": "Date", "width": 115},
		{"fieldname": "lead_time_days", "label": _("Lead Time (Days)"), "fieldtype": "Int", "width": 90},
		{"fieldname": "order_by", "label": _("Order By"), "fieldtype": "Date", "width": 105},
		{"fieldname": "days_to_order", "label": _("Days to Order"), "fieldtype": "Int", "width": 90},
		{"fieldname": "requested_qty", "label": _("Requested"), "fieldtype": "Float", "width": 90},
		{"fieldname": "ordered_qty", "label": _("Ordered"), "fieldtype": "Float", "width": 90},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 110},
	]
	if source == IMPORT:
		columns += [
			{"fieldname": "import_shipment", "label": _("Consignment"), "fieldtype": "Link", "options": "Import Shipment", "width": 130},
			{"fieldname": "shipment_status", "label": _("Shipment Status"), "fieldtype": "Data", "width": 120},
		]
	return columns + [{"fieldname": "plan", "label": _("Activity Plan"), "fieldtype": "Link", "options": "Project Activity Plan", "width": 140}]


def subcontract_columns() -> list:
	return [
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 140},
		{"fieldname": "phase_name", "label": _("Milestone / Phase"), "fieldtype": "Data", "width": 160},
		{"fieldname": "activity", "label": _("Activity"), "fieldtype": "Data", "width": 180},
		{"fieldname": "scope", "label": _("Scope"), "fieldtype": "Data", "width": 200},
		{"fieldname": "subcontractor", "label": _("Proposed Subcontractor"), "fieldtype": "Link", "options": "Supplier", "width": 150},
		{"fieldname": "start_date", "label": _("Activity Start"), "fieldtype": "Date", "width": 105},
		{"fieldname": "lead_time_days", "label": _("Lead Time (Days)"), "fieldtype": "Int", "width": 90},
		{"fieldname": "engage_by", "label": _("Engage By"), "fieldtype": "Date", "width": 105},
		{"fieldname": "days_to_engage", "label": _("Days to Engage"), "fieldtype": "Int", "width": 95},
		{"fieldname": "subcontract_rfq", "label": _("Subcontract RFQ"), "fieldtype": "Link", "options": "Subcontract RFQ", "width": 130},
		{"fieldname": "subcontract_agreement", "label": _("Agreement"), "fieldtype": "Link", "options": "Subcontract Agreement", "width": 130},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 130},
		{"fieldname": "plan", "label": _("Activity Plan"), "fieldtype": "Link", "options": "Project Activity Plan", "width": 140},
	]
