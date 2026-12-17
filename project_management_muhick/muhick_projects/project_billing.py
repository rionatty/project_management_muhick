# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""A project is billed on the standard Sales Invoice. While it is a draft, the invoice is the claim; once the client has
certified it, Finance submits it as the invoice.

Works and supply-and-install: each line is a line of the project's BOQ or of an approved variation, with this period's
quantity at its rate, and the invoice's From Date and To Date give the period. The Project Manager sends the claim to the
client (With Client). When the certificate comes back, they set the quantities the client certified and record its number,
date and signed copy (Certified). Finance then submits it. Retention is not taken off the invoice: the retained share stays
outstanding until it is released. The advance is recovered through the invoice's Advances table, up to the contract's
share of the work.

Supply only: a Delivery Note and the invoice made from it, with no claim.
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint, flt, fmt_money, strip_html

from project_management_muhick.muhick_projects.utils import check_phase, phase_done, require_stage, validate_dates
from project_management_muhick.utils import calc
from project_management_muhick.utils.common import FINANCE_ROLES, notify_roles

DRAFT, WITH_CLIENT, CERTIFIED, INVOICED = "Draft", "With Client", "Certified", "Invoiced"
# a claim's quantities count once it is with the client, and as certified once the client has certified it
SENT = (WITH_CLIENT, CERTIFIED)
# the lines a claim bills, by the source named on each invoice line
SOURCES = {"BOQ": ("Project BOQ Item", "Project BOQ"), "Variation": ("Project Variation Order Item", "Project Variation Order")}
CERTIFICATE = (
	("muhick_certificate_no", "Certificate No."), ("muhick_certificate_date", "Certificate Date"),
	("muhick_signed_certificate", "Signed Certificate"),
)
PROJECT_FIELDS = [
	"customer", "company", "project_name", "muhick_boq", "muhick_retention_percent", "muhick_advance_percent",
	"muhick_advance_amount", "muhick_opening_advance_recovered",
]
SAME = 1e-6


def claim_lines(doc) -> list:
	return [row for row in doc.get("items") or [] if row.get("muhick_boq_row")]


def state_of(doc) -> str:
	return doc.get("workflow_state") or DRAFT


def _state_before(doc) -> str:
	before = doc.get_doc_before_save()
	return (before.get("workflow_state") if before else None) or DRAFT


# ------------------------------------------------------------------ Sales Invoice events
def before_validate(doc, method=None):
	"""A BOQ or variation line is billed at its own rate (the BOQ is in the company's currency), in its own unit, to the
	company's income account and the project's cost centre unless Finance chose others."""
	lines = claim_lines(doc)
	if not lines:
		return
	sources = source_rows([row.muhick_boq_row for row in lines])
	rate = flt(doc.conversion_rate) or 1
	income = frappe.get_cached_value("Company", doc.company, "default_income_account") if doc.company else None
	cost_center = frappe.db.get_value("Project", doc.project, "cost_center") if doc.project else None
	cost_center = cost_center or (frappe.get_cached_value("Company", doc.company, "cost_center") if doc.company else None)
	for row in lines:
		source = sources.get(row.muhick_boq_row)
		if not source:
			continue  # validate says so
		row.muhick_source_type = source.source_type
		row.muhick_item_no = source.item_no
		row.muhick_contract_qty = flt(source.qty)
		row.description = row.description or source.description
		row.item_name = row.item_name or strip_html(source.description or source.item_no or "")[:140]
		row.uom = row.uom or source.uom or "Nos"
		if not row.item_code:
			# a line that is not an item is counted in its own unit
			row.stock_uom = row.uom
			row.conversion_factor = 1
		row.rate = flt(source.rate) / rate
		row.income_account = row.income_account or income
		row.cost_center = row.cost_center or cost_center
		row.project = row.project or doc.project
	unique_descriptions(doc)


def unique_descriptions(doc):
	"""The standard refuses two lines of no item with the same description, unless the Selling Settings allow the same item
	more than once; BOQ lines may share one. A BOQ line that repeats an earlier line's description takes its number after it."""
	seen = set()
	for row in doc.get("items") or []:
		key = (row.item_code or "", row.description or "", row.sales_order or row.delivery_note or "")
		if key in seen and row.get("muhick_boq_row") and not row.item_code:
			base = row.description or ""
			number = row.muhick_item_no or ""
			for ref in filter(None, (number, f"{number} #{row.idx}".strip())):
				row.description = f"{base} ({ref})"
				key = (key[0], row.description, key[2])
				if key not in seen:
					break
		seen.add(key)


def validate(doc, method=None):
	"""A claim bills no more of a line than the contract has, is numbered in its project's order, and carries the retention
	held on it and the advance it recovers."""
	lines = claim_lines(doc)
	if not lines:
		return
	if not doc.project:
		frappe.throw(_("Select the project these BOQ lines belong to."))
	project = frappe.db.get_value("Project", doc.project, PROJECT_FIELDS, as_dict=True)
	work = sum(flt(row.net_amount) for row in lines)
	doc.muhick_retention_percent = flt(project.muhick_retention_percent)
	doc.muhick_retention_amount = work * flt(project.muhick_retention_percent) / 100
	if doc.is_return:
		return
	state = state_of(doc)
	if state == DRAFT:
		require_stage(doc.project, ("Execution", "Practical Completion"), _("Raising a claim"))
	if doc.get("muhick_phase"):
		check_phase(doc.project, doc.muhick_phase)
	validate_dates(doc.from_date, doc.to_date, _("From Date"), _("To Date"))
	check_quantities(doc, lines)
	if not cint(doc.muhick_claim_no):
		doc.muhick_claim_no = next_claim_no(doc)
	recover = advance_to_recover(doc, project, work)
	doc.muhick_advance_to_recover = recover
	# the contract's recovery share caps the Advances table; with none, what Finance allocates stands
	if flt(project.muhick_advance_percent) and limit_advances(doc, recover):
		doc.calculate_taxes_and_totals()
	if state == WITH_CLIENT and _state_before(doc) == DRAFT:
		# what was sent, so the print shows what the client cut
		for row in lines:
			row.muhick_claimed_qty = flt(row.qty)
		doc.muhick_claimed_amount = work
	if state in (CERTIFIED, INVOICED):
		missing = [_(label) for field, label in CERTIFICATE if not doc.get(field)]
		if missing:
			frappe.throw(_("Record the client's certificate first: {0}.").format(", ".join(missing)))


def before_submit(doc, method=None):
	"""Whatever submits it, a claim is invoiced only on the client's certificate."""
	if doc.is_return or not claim_lines(doc):
		return
	missing = [_(label) for field, label in CERTIFICATE if not doc.get(field)]
	if missing:
		frappe.throw(_("A claim is invoiced on the client's certificate. Record its {0} first.").format(", ".join(missing)))


def on_update(doc, method=None):
	"""A claim's step changed: its milestone's billing status, the BOQ's certified quantities and the project's figures
	follow it, and Finance hears that a claim is certified."""
	if doc.is_return or not claim_lines(doc):
		return
	before = doc.get_doc_before_save()
	state, previous = state_of(doc), _state_before(doc)
	phases = {doc.get("muhick_phase"), before.get("muhick_phase") if before else None}
	if state != previous:
		for phase in filter(None, phases):
			refresh_phase_billing(phase)
	if CERTIFIED in (state, previous):
		refresh_project(doc.project)
	if state == CERTIFIED and previous != CERTIFIED:
		notify_roles(
			FINANCE_ROLES,
			_("Claim {0} of {1} is certified by the client (certificate {2}). Submit invoice {3}.").format(
				doc.muhick_claim_no, frappe.db.get_value("Project", doc.project, "project_name") or doc.project,
				doc.muhick_certificate_no, doc.name,
			),
			doc=doc,
		)


def after_change(doc, method=None):
	"""on_submit / on_cancel / after_delete: the claim counts, or stops counting."""
	if not claim_lines(doc) or not doc.project:
		return
	if doc.get("muhick_phase"):
		refresh_phase_billing(doc.muhick_phase)
	refresh_project(doc.project)


def refresh_project(project):
	from project_management_muhick.overrides import project as project_api

	update_certified_quantities(project)
	project_api.update_position(project)


# ------------------------------------------------------------------ the lines a claim bills
def source_rows(names) -> dict:
	"""{line name: the BOQ or variation line} for the lines named, with its source type and its project."""
	out = {}
	names = [name for name in set(names) if name]
	if not names:
		return out
	for source_type, (doctype, parent_doctype) in SOURCES.items():
		for row in frappe.db.sql(
			f"""
			select line.name, line.item_no, line.description, line.uom, line.qty, line.rate, line.idx,
				parent.name as parent, parent.project, parent.docstatus
			from `tab{doctype}` line inner join `tab{parent_doctype}` parent on parent.name = line.parent
			where line.name in %(names)s
			""",
			{"names": names},
			as_dict=True,
		):
			row.source_type = source_type
			out[row.name] = row
	return out


def project_lines(project) -> list:
	"""The lines a claim can bill: the project's BOQ, then each approved variation, in their order."""
	boq = frappe.db.get_value("Project", project, "muhick_boq")
	lines = []
	fields = ["name", "item_no", "description", "uom", "qty", "rate", "parent"]
	if boq:
		for row in frappe.get_all("Project BOQ Item", filters={"parent": boq}, fields=[*fields, "milestone"], order_by="idx asc"):
			lines.append(frappe._dict(row, source_type="BOQ"))
	orders = frappe.get_all(
		"Project Variation Order", filters={"project": project, "docstatus": 1}, pluck="name", order_by="creation asc"
	)
	if orders:
		for row in frappe.get_all(
			"Project Variation Order Item", filters={"parent": ("in", orders)}, fields=fields, order_by="creation asc, idx asc"
		):
			lines.append(frappe._dict(row, source_type="Variation", milestone=None))
	return lines


def _billed(project, conditions="", values=None) -> dict:
	"""{line: quantity} on the project's claims that count: submitted invoices (less credit notes) and the drafts the
	conditions allow."""
	out = defaultdict(float)
	for row, qty in frappe.db.sql(
		f"""
		select item.muhick_boq_row, sum(item.qty)
		from `tabSales Invoice Item` item
		inner join `tabSales Invoice` inv on inv.name = item.parent
		left join `tabSales Invoice` original on original.name = inv.return_against
		where inv.project = %(project)s and ifnull(item.muhick_boq_row, '') != '' {conditions}
		group by item.muhick_boq_row
		""",
		{"project": project, **(values or {})},
	):
		out[row] += flt(qty)
	return out


def previous_quantities(project, exclude=None, before_claim=None) -> dict:
	"""{line: quantity claimed so far}: what was certified before go-live, what submitted invoices billed (less credit
	notes) and what claims with the client or certified ask for. With before_claim, only the claims numbered before it."""
	previous = defaultdict(float)
	boq = frappe.db.get_value("Project", project, "muhick_boq")
	if boq:
		for row in frappe.get_all("Project BOQ Item", filters={"parent": boq}, fields=["name", "opening_certified_qty"]):
			previous[row.name] += flt(row.opening_certified_qty)
	conditions = "and inv.name != %(exclude)s and (inv.docstatus = 1 or (inv.docstatus = 0 and inv.workflow_state in %(sent)s))"
	if before_claim:
		conditions += " and ifnull(nullif(inv.muhick_claim_no, 0), original.muhick_claim_no) < %(claim_no)s"
	for row, qty in _billed(project, conditions, {"exclude": exclude or "", "sent": SENT, "claim_no": cint(before_claim)}).items():
		previous[row] += qty
	return previous


def certified_quantities(project) -> dict:
	"""{line: quantity the client has certified}: submitted invoices (less credit notes) and certified drafts."""
	return _billed(project, "and (inv.docstatus = 1 or (inv.docstatus = 0 and inv.workflow_state = %(certified)s))", {"certified": CERTIFIED})


def check_quantities(doc, lines):
	"""Each line is the project's own, and what is claimed of it to date stays within the contract: more is a variation."""
	sources = source_rows([row.muhick_boq_row for row in lines])
	boq = frappe.db.get_value("Project", doc.project, "muhick_boq")
	previous = previous_quantities(doc.project, exclude=doc.name)
	so_far = defaultdict(float)
	for row in lines:
		source = sources.get(row.muhick_boq_row)
		ours = source and source.project == doc.project and source.docstatus == 1
		if ours and source.source_type == "BOQ":
			ours = source.parent == boq
		if not ours:
			frappe.throw(
				_("Row {0}: this line is not on the BOQ or an approved variation of project {1}.").format(row.idx, doc.project)
			)
		row.muhick_previous_qty = flt(previous.get(row.muhick_boq_row))
		so_far[row.muhick_boq_row] += flt(row.qty)
		to_date = row.muhick_previous_qty + so_far[row.muhick_boq_row]
		contract = flt(source.qty)
		if contract > 0 and to_date > contract + SAME:
			frappe.throw(
				_("Row {0}: {1} claimed to date is more than the contract quantity of {2}. Raise a Variation Order for the extra.").format(
					row.idx, f"{to_date:g}", f"{contract:g}"
				)
			)
		if contract < 0 and to_date < contract - SAME:
			frappe.throw(_("Row {0}: the omission claimed is more than the variation allows.").format(row.idx))


def billed_on(rows) -> str | None:
	"""The first invoice, draft or submitted, that bills any of these BOQ or variation lines."""
	found = frappe.db.sql(
		"""
		select inv.name from `tabSales Invoice Item` item inner join `tabSales Invoice` inv on inv.name = item.parent
		where inv.docstatus < 2 and item.muhick_boq_row in %(rows)s limit 1
		""",
		{"rows": tuple(rows) or ("",)},
	)
	return found[0][0] if found else None


def next_claim_no(doc) -> int:
	last = frappe.db.sql(
		"select max(muhick_claim_no) from `tabSales Invoice` where project = %s and docstatus < 2 and name != %s",
		(doc.project, doc.name),
	)
	return cint(last[0][0] if last else 0) + 1


# ------------------------------------------------------------------ retention and the advance
def advance_to_recover(doc, project, work) -> float:
	"""The contract's share of this claim's work, but no more of the advance than is still to recover. In the invoice's
	currency."""
	rate = flt(doc.conversion_rate) or 1
	others = certified_claims("and inv.project = %(project)s and inv.name != %(name)s", {"project": doc.project, "name": doc.name})
	recovered = flt(project.muhick_opening_advance_recovered) + sum(flt(c.advance) for c in others)
	return calc.advance_recovery(work * rate, project.muhick_advance_percent, project.muhick_advance_amount, recovered) / rate


def limit_advances(doc, limit) -> bool:
	"""The Advances table recovers no more of the advance than the contract allows on this claim. The standard allocates
	what it can, up to the whole invoice; the latest allocations are cut back. Says whether anything changed."""
	rows = doc.get("advances") or []
	if doc.get("party_account_currency") and doc.party_account_currency != doc.currency:
		limit = flt(limit) * (flt(doc.conversion_rate) or 1)
	excess = sum(flt(row.allocated_amount) for row in rows) - flt(limit)
	if excess <= 0.005:
		return False
	for row in reversed(rows):
		cut = min(flt(row.allocated_amount), excess)
		row.allocated_amount = flt(row.allocated_amount) - cut
		excess -= cut
		if excess <= 0.005:
			break
	frappe.msgprint(
		_("The advance recovered on this claim is kept to {0}, the contract's share of its work.").format(
			fmt_money(limit, currency=doc.get("party_account_currency") or doc.currency)
		),
		alert=True,
	)
	return True


def certified_claims(conditions="", values=None) -> list:
	"""Claims the client has certified, each with its work, retention held and advance recovered in the company's currency:
	submitted invoices of BOQ lines (credit notes against them count less) and certified drafts waiting for Finance."""
	return frappe.db.sql(
		f"""
		select inv.name, inv.project, inv.company, inv.customer, inv.docstatus, inv.muhick_phase as phase,
			ifnull(inv.muhick_certificate_date, inv.posting_date) as certified_on,
			inv.base_net_total as work, inv.base_grand_total as grand_total,
			ifnull(inv.muhick_retention_amount, 0) * inv.conversion_rate as retention,
			case when inv.docstatus = 0 then ifnull(inv.muhick_advance_to_recover, 0) * inv.conversion_rate
				when inv.party_account_currency = company.default_currency then inv.total_advance
				else inv.total_advance * inv.conversion_rate end as advance
		from `tabSales Invoice` inv
		inner join `tabCompany` company on company.name = inv.company
		where (inv.docstatus = 1 or (inv.docstatus = 0 and inv.workflow_state = %(certified)s))
			and ifnull(inv.project, '') != ''
			and exists (
				select 1 from `tabSales Invoice Item` item where item.parent = inv.name and ifnull(item.muhick_boq_row, '') != ''
			)
			{conditions}
		""",
		{"certified": CERTIFIED, **(values or {})},
		as_dict=True,
	)


def update_certified_quantities(project):
	"""Write what the client has certified back to every BOQ and variation line of the project."""
	certified = certified_quantities(project)
	boq = frappe.db.get_value("Project", project, "muhick_boq")
	if boq:
		total = 0.0
		for row in frappe.get_all("Project BOQ Item", filters={"parent": boq}, fields=["name", "rate", "opening_certified_qty"]):
			qty = flt(row.opening_certified_qty) + certified.get(row.name, 0)
			frappe.db.set_value("Project BOQ Item", row.name, "certified_qty", qty, update_modified=False)
			total += qty * flt(row.rate)
		frappe.db.set_value("Project BOQ", boq, "certified_amount", total, update_modified=False)
	orders = frappe.get_all("Project Variation Order", filters={"project": project, "docstatus": 1}, pluck="name")
	if orders:
		for row in frappe.get_all("Project Variation Order Item", filters={"parent": ("in", orders)}, pluck="name"):
			frappe.db.set_value("Project Variation Order Item", row, "certified_qty", certified.get(row, 0), update_modified=False)


def refresh_phase_billing(phase):
	"""Claimed while a claim on the completed milestone is with the client, Certified once one is certified, cleared when
	none is left. A milestone not yet complete takes no billing status, so its completion is still announced."""
	task = frappe.db.get_value("Task", phase, ["status", "progress", "muhick_billing_status"], as_dict=True)
	if not task:
		return
	claims = frappe.get_all(
		"Sales Invoice",
		filters={"muhick_phase": phase, "docstatus": ("<", 2), "is_return": 0, "muhick_claim_no": (">", 0)},
		fields=["docstatus", "workflow_state"],
	)
	if any(c.docstatus == 1 or c.workflow_state == CERTIFIED for c in claims):
		status = "Certified"
	elif any(c.workflow_state == WITH_CLIENT for c in claims):
		status = "Claimed"
	else:
		status = ""
	current = task.muhick_billing_status or ""
	if status and not current and not phase_done(task):
		return
	if status != current:
		frappe.db.set_value("Task", phase, "muhick_billing_status", status, update_modified=False)


# ------------------------------------------------------------------ the form and the print
@frappe.whitelist()
def get_boq_lines(project: str, invoice: str | None = None) -> dict:
	"""The lines of the project's BOQ and approved variations, with what each has been claimed so far, and the income
	account and cost centre a new line takes."""
	frappe.has_permission("Sales Invoice", "write", throw=True)
	doc = frappe.get_doc("Project", project)
	doc.check_permission("read")
	previous = previous_quantities(project, exclude=invoice)
	out = []
	for row in project_lines(project):
		done = flt(previous.get(row.name))
		out.append(
			{
				"source_type": row.source_type,
				"boq_row": row.name,
				"item_no": row.item_no,
				"description": row.description,
				"uom": row.uom,
				"milestone": row.milestone,
				"contract_qty": flt(row.qty),
				"previous_qty": done,
				"remaining_qty": flt(row.qty) - done,
				"rate": flt(row.rate),
			}
		)
	return {
		"lines": out,
		"income_account": frappe.get_cached_value("Company", doc.company, "default_income_account"),
		"cost_center": doc.cost_center or frappe.get_cached_value("Company", doc.company, "cost_center"),
	}


def claim_valuation(doc) -> dict:
	"""For the print: every line of the project billed to date, with what earlier claims billed, this one and the total,
	and the figures under it. Lines of the invoice that are not the BOQ's follow."""
	as_dict = getattr(doc, "as_dict", None)
	doc = frappe._dict(as_dict() if callable(as_dict) else doc)
	items = [frappe._dict(row) for row in doc.get("items") or []]
	rate = flt(doc.conversion_rate) or 1
	here = defaultdict(float)
	for row in items:
		if row.muhick_boq_row:
			here[row.muhick_boq_row] += flt(row.qty)
	previous = (
		previous_quantities(doc.project, exclude=doc.name, before_claim=doc.muhick_claim_no or 10**9) if doc.project else {}
	)
	lines = []
	for source in project_lines(doc.project) if doc.project and here else []:
		before, now = flt(previous.get(source.name)), here.get(source.name, 0.0)
		if abs(before) < SAME and abs(now) < SAME:
			continue
		price = flt(source.rate) / rate
		lines.append(
			frappe._dict(
				item_no=source.item_no or "", description=source.description or "", uom=source.uom or "",
				variation=source.source_type == "Variation", contract=flt(source.qty), rate=price,
				previous=before, this=now, to_date=before + now,
				previous_amount=before * price, this_amount=now * price, to_date_amount=(before + now) * price,
				percent=(before + now) / flt(source.qty) * 100 if flt(source.qty) else 0,
			)
		)
	others = [row for row in items if not row.muhick_boq_row]
	this_amount = sum(row.this_amount for row in lines)
	previous_amount = sum(row.previous_amount for row in lines)
	advance = flt(doc.total_advance) if doc.docstatus == 1 or flt(doc.total_advance) else flt(doc.muhick_advance_to_recover)
	if doc.docstatus == 1 and doc.get("party_account_currency") and doc.party_account_currency != doc.currency:
		advance = advance / rate
	retention = flt(doc.muhick_retention_amount)
	return frappe._dict(
		lines=lines,
		others=others,
		previous_amount=previous_amount,
		this_amount=this_amount,
		to_date_amount=previous_amount + this_amount,
		retention=retention,
		advance=advance,
		net_due=flt(doc.rounded_total or doc.grand_total) - retention - advance,
	)
