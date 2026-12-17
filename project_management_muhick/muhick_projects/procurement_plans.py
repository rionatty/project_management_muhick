# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""The procurement plan held on each project's activity plan: the items its activities need, bought locally or
imported, and the activities given to subcontractors, each with when it is needed, how long it takes and so when to
act, beside what has been requested, ordered and engaged so far. The Local and Import Procurement Plan reports and the
Subcontractor Plan read it.

A project's plan is its current approved activity plan, or else the one awaiting approval. Each day the approved plans'
requests are drafted ahead of time for the Procurement Manager: a request per milestone for the items bought locally
and for those imported, and an RFQ for each subcontracted activity (draft_due_requests)."""

from collections import Counter, defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, escape_html, flt, formatdate, getdate, nowdate

from project_management_muhick.utils.common import PRM, notify_roles, project_manager_of, setting

LOCAL, IMPORT, SUBCONTRACT = "Local", "International", "Subcontract"
TABLES = {LOCAL: "items", IMPORT: "import_items"}
# how many days before its order-by or engage-by date a line's request is drafted, and so when it is due soon: two
# weeks for what is bought locally and a month for imports and subcontractors, unless Muhick Settings says otherwise
DRAFT_DAYS = {LOCAL: ("local_request_days", 14), IMPORT: ("import_request_days", 30), SUBCONTRACT: ("subcontract_rfq_days", 30)}


def draft_days(kind) -> int:
	field, default = DRAFT_DAYS[kind]
	return cint(setting(field, default))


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
		fields=[
			"parent", "phase_name", "activity", "item_code", "item_name", "qty", "uom", "supplier", "brand", "country_of_origin", "required_by",
			"lead_time_days", "order_by", "manufacturing_days", "to_port_days", "port_to_site_days", "remarks",
		],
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
	soon = draft_days(source)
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
		row.status = _item_status(row, needed, soon)
		shipment = shipments.get(key)
		if shipment:
			row.import_shipment, row.shipment_status = shipment.name, shipment.shipment_status
		if filters.only_action and row.status not in (_("Late"), _("Order Soon")):
			continue
		out.append(row)
	return out


def _item_status(row, needed, soon) -> str:
	if needed and flt(row.ordered_qty) >= needed - 1e-9:
		return _("Ordered")
	if needed and flt(row.requested_qty) >= needed - 1e-9:
		return _("Requested")
	if row.days_to_order is None:
		return _("Not Scheduled")
	if row.days_to_order < 0:
		return _("Late")
	return _("Order Soon") if row.days_to_order <= soon else _("Planned")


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
		"Subcontract RFQ",
		filters={"project": ("in", projects), "docstatus": ("<", 2)},
		fields=["name", "project", "phase", "title", "workflow_state"],
		order_by="creation desc",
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
	alone = Counter((row.parent, row.phase_name) for row in rows)
	today = getdate(nowdate())
	soon = draft_days(SUBCONTRACT)
	out = []
	for row in rows:
		row.project, row.plan = project_of[row.parent], row.parent
		task = tasks.get((row.parent, row.phase_name))
		row.engage_by = row.engage_by or (add_days(row.start_date, -cint(row.lead_time_days)) if row.start_date else None)
		row.days_to_engage = date_diff(row.engage_by, today) if row.engage_by else None
		found = [a for a in covering.get((row.project, task), []) if not row.subcontractor or a.supplier == row.subcontractor]
		rfq = _rfq_for(row.activity, enquiries.get((row.project, task)) or [], alone[(row.parent, row.phase_name)] == 1) if task else None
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
			row.status = _("Engage Soon") if row.days_to_engage <= soon else _("Planned")
		if filters.only_action and row.status not in (_("Late"), _("Engage Soon")):
			continue
		out.append(row)
	out.sort(key=lambda r: (r.project, getdate(r.engage_by) if r.engage_by else date.max))
	return out


def _rfq_for(activity, rfqs, alone):
	"""The request for quotation for a subcontracted activity, among its milestone's, newest first: the one named after
	it, else the milestone's newest when the activity is its only subcontracted one."""
	named = next((rfq for rfq in rfqs if _same(rfq.title, activity)), None)
	return named or (rfqs[0] if rfqs and alone else None)


def _same(one, other) -> bool:
	return " ".join((one or "").split()).lower() == " ".join((other or "").split()).lower()


def item_columns(source) -> list:
	"""In the procurement schedule's order: the item, where it comes from, its lead time and so when to order it, the days
	that make up the lead time (for an import, to make it, ship it to the port and bring it to site), when it is needed
	on site, and then where it stands."""
	columns = [
		{"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 140},
		{"fieldname": "phase_name", "label": _("Milestone / Phase"), "fieldtype": "Data", "width": 160},
		{"fieldname": "activity", "label": _("Activity"), "fieldtype": "Data", "width": 180},
		{"fieldname": "item_code", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 130},
		{"fieldname": "item_name", "label": _("Item Name"), "fieldtype": "Data", "width": 160},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 80},
		{"fieldname": "uom", "label": _("UOM"), "fieldtype": "Link", "options": "UOM", "width": 70},
		{"fieldname": "supplier", "label": _("Supplier"), "fieldtype": "Link", "options": "Supplier", "width": 150},
		{"fieldname": "brand", "label": _("Brand"), "fieldtype": "Link", "options": "Brand", "width": 100},
		{"fieldname": "country_of_origin", "label": _("Country of Origin"), "fieldtype": "Link", "options": "Country", "width": 110},
		{"fieldname": "lead_time_days", "label": _("Lead Time (Days)"), "fieldtype": "Int", "width": 90},
		{"fieldname": "order_by", "label": _("Order By"), "fieldtype": "Date", "width": 105},
		{"fieldname": "manufacturing_days", "label": _("Manufacturing (Days)"), "fieldtype": "Int", "width": 110},
	]
	if source == IMPORT:
		columns += [
			{"fieldname": "to_port_days", "label": _("Supplier to Port (Days)"), "fieldtype": "Int", "width": 115},
			{"fieldname": "port_to_site_days", "label": _("Port to Site (Days)"), "fieldtype": "Int", "width": 100},
		]
	columns += [
		{"fieldname": "required_by", "label": _("Required on Site"), "fieldtype": "Date", "width": 115},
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


# ------------------------------------------------------------------ drafted ahead of time
def draft_due_requests():
	"""Daily: what each approved activity plan needs next, drafted for the Procurement Manager ahead of time, as Muhick
	Settings has it. The items bought locally get a request per milestone some days before their order-by date, two
	weeks to start with, and the imported ones a month before; a subcontracted activity gets an RFQ a month before its
	engage-by date. Each line is drafted once, and not when requests for its milestone already ask for it or an RFQ or
	agreement covers it. What is needed on site before today is left: it is past drafting."""
	if not cint(setting("draft_plan_requests", 1)):
		return
	today = getdate(nowdate())
	for name in frappe.get_all("Project Activity Plan", filters={"docstatus": 1, "is_current": 1}, pluck="name"):
		plan = frappe.get_doc("Project Activity Plan", name)
		if frappe.db.get_value("Project", plan.project, "status") != "Open":
			continue
		try:
			items, subcontracts = _due_items(plan, today), _due_subcontracts(plan, today)
		except Exception:
			frappe.log_error(title=f"Muhick: drafting from activity plan {name} failed")
			continue
		for (task, source), lines in items.items():
			_attempt(name, lambda: _draft_request(plan, task, source, lines, today))
		for row in subcontracts:
			_attempt(name, lambda: _draft_rfq(plan, row, today))


def _attempt(plan_name, draft):
	"""One draft, kept on its own: one that fails is logged and the others still go."""
	try:
		draft()
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Muhick: drafting from activity plan {plan_name} failed")


def _due_items(plan, today) -> dict:
	"""{(milestone task, source): [(row, quantity to request)]}: the plan's items whose request is due to be drafted, less
	what requests for their milestone already ask for, which goes to the lines needed first."""
	from project_management_muhick.muhick_projects.doctype.project_activity_plan.project_activity_plan import plan_items

	tasks = {row.phase_name: row.phase for row in plan.phases}
	days = {LOCAL: draft_days(LOCAL), IMPORT: draft_days(IMPORT)}
	asked = _asked_for(plan.project)
	lines = sorted(plan_items(plan), key=lambda pair: (getdate(pair[0].required_by) if pair[0].required_by else date.max, pair[0].idx))
	due = defaultdict(list)
	for row, source in lines:
		task = tasks.get(row.phase_name)
		key = (task, row.item_code)
		needed = _in_stock_units(row)
		covered = min(asked[key], needed)
		asked[key] -= covered
		if row.get("drafted_on") or not task or not row.required_by or not row.order_by or needed - covered <= 1e-9:
			continue
		if getdate(row.required_by) >= today and getdate(add_days(row.order_by, -days[source])) <= today:
			due[(task, source)].append((row, needed - covered))
	return due


def _asked_for(project) -> defaultdict:
	"""{(milestone task, item): stock quantity} the project's requests ask for, drafts too, unless cancelled: each line
	for its own milestone, a line of a request raised before lines had one for its request's."""
	asked = defaultdict(float)
	for row in frappe.db.sql(
		"""
		select ifnull(nullif(mri.muhick_phase, ''), mr.muhick_phase) as phase, mri.item_code, sum(mri.stock_qty) as qty
		from `tabMaterial Request Item` mri inner join `tabMaterial Request` mr on mr.name = mri.parent
		where mr.docstatus < 2 and mr.muhick_project = %(project)s
		group by ifnull(nullif(mri.muhick_phase, ''), mr.muhick_phase), mri.item_code
		""",
		{"project": project},
		as_dict=True,
	):
		asked[(row.phase, row.item_code)] = flt(row.qty)
	return asked


def _draft_request(plan, task, source, lines, today):
	"""A draft purchase request for a milestone's items bought one way, for the Procurement Manager to check and send on."""
	from project_management_muhick.muhick_projects import budget_engine

	warehouse = frappe.db.get_value("Project", plan.project, "muhick_site_warehouse")
	needed_on = [max(getdate(row.required_by), today) for row, _qty in lines]
	request = frappe.new_doc("Material Request")
	request.update(
		{
			"material_request_type": "Purchase",
			"company": plan.company,
			"transaction_date": today,
			"schedule_date": min(needed_on),
			"set_warehouse": warehouse,
			"muhick_request_origin": "Project",
			"muhick_project": plan.project,
			"muhick_phase": task,
		}
	)
	for (row, qty), needed in zip(lines, needed_on):
		item = frappe.get_cached_value("Item", row.item_code, ["item_name", "stock_uom", "muhick_cost_code"], as_dict=True)
		request.append(
			"items",
			{
				"item_code": row.item_code,
				"item_name": item.item_name,
				"description": item.item_name,
				"qty": qty,
				"uom": item.stock_uom,
				"stock_uom": item.stock_uom,
				"conversion_factor": 1,
				"stock_qty": qty,
				"schedule_date": needed,
				"warehouse": warehouse,
				"project": plan.project,
				"muhick_cost_code": budget_engine.get_budget_cost_code(plan.project, row.item_code, task) or item.muhick_cost_code,
			},
		)
	# what is still missing, such as the site store, is filled in by whoever sends it on
	request.flags.ignore_mandatory = True
	request.insert(ignore_permissions=True)
	for row, _qty in lines:
		frappe.db.set_value("Project Activity Plan Item", row.name, "drafted_on", today, update_modified=False)
	order_by = min(getdate(row.order_by) for row, _qty in lines)
	notify_roles(
		PRM,
		(
			_("Draft request {0}: {1} item(s) bought locally for milestone {2} of project {3}, to be ordered by {4}. Check it and send it for approval.")
			if source == LOCAL
			else _("Draft request {0}: {1} imported item(s) for milestone {2} of project {3}, to be ordered by {4}. Check it and send it for approval.")
		).format(request.name, len(lines), lines[0][0].phase_name, plan.project, formatdate(order_by)),
		doc=request,
	)


def _due_subcontracts(plan, today) -> list:
	"""The plan's subcontracted activities whose RFQ is due to be drafted, that no RFQ or agreement covers yet."""
	tasks = {row.phase_name: row.phase for row in plan.phases}
	days = draft_days(SUBCONTRACT)
	rfqs = defaultdict(list)
	for rfq in frappe.get_all(
		"Subcontract RFQ", filters={"project": plan.project, "docstatus": ("<", 2)}, fields=["name", "phase", "title"], order_by="creation desc"
	):
		rfqs[rfq.phase].append(rfq)
	agreed = defaultdict(set)
	for row in frappe.db.sql(
		"""
		select m.phase, a.supplier from `tabSubcontract Agreement Milestone` m
		inner join `tabSubcontract Agreement` a on a.name = m.parent
		where a.project = %(project)s and a.docstatus < 2
		""",
		{"project": plan.project},
		as_dict=True,
	):
		agreed[row.phase].add(row.supplier)
	alone = Counter(row.phase_name for row in plan.subcontracts)
	due = []
	for row in plan.subcontracts:
		task = tasks.get(row.phase_name)
		if row.get("drafted_on") or not task or not row.start_date or not row.engage_by:
			continue
		if getdate(row.start_date) < today or getdate(add_days(row.engage_by, -days)) > today:
			continue
		if _rfq_for(row.activity, rfqs[task], alone[row.phase_name] == 1):
			continue
		if agreed[task] and (not row.subcontractor or row.subcontractor in agreed[task]):
			continue
		due.append(row)
	return due


def _draft_rfq(plan, row, today):
	"""A draft RFQ for a subcontracted activity, with the proposed subcontractor to ask, for the Project Manager to
	complete and issue."""
	from project_management_muhick.muhick_projects import budget_engine

	task = next(phase.phase for phase in plan.phases if phase.phase_name == row.phase_name)
	end = next((a.end_date for a in plan.activities if a.phase_name == row.phase_name and a.subject == row.activity), None) or next(
		(phase.planned_end for phase in plan.phases if phase.phase_name == row.phase_name), None
	)
	service = setting("subcontract_service_item")
	scope = escape_html(row.scope or row.activity).replace("\n", "<br>")
	rfq = frappe.new_doc("Subcontract RFQ")
	rfq.update(
		{
			"project": plan.project,
			"company": plan.company,
			"phase": task,
			"title": row.activity,
			"rfq_date": today,
			"scope_of_work": f"<p>{scope}</p>",
			"work_start": row.start_date,
			"work_end": end,
			"cost_code": budget_engine.get_budget_cost_code(plan.project, service, task) if service else None,
		}
	)
	if row.subcontractor:
		rfq.append("quotations", {"supplier": row.subcontractor})
	# the subcontractors to ask and the cost code, where still missing, are added by the Project Manager
	rfq.flags.ignore_mandatory = True
	rfq.insert(ignore_permissions=True)
	frappe.db.set_value("Project Activity Plan Subcontract", row.name, "drafted_on", today, update_modified=False)
	notify_roles(
		PRM,
		_("Draft subcontract RFQ {0}: {1}, milestone {2} of project {3}. The subcontractor is to be engaged by {4}. The Project Manager completes and issues it.").format(
			rfq.name, row.activity, row.phase_name, plan.project, formatdate(row.engage_by)
		),
		doc=rfq,
		extra_users=[project_manager_of(plan.project)],
	)
