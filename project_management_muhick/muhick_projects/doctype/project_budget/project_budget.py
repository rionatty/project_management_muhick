# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Project budget, built and controlled inside the ERP by cost code.

A budget is laid out as the bid's cost estimate, with the same tables under the same names: Equipment (tools
and equipment with it), Installation Materials, the tax computation with Freight and Clearing, Labour,
Preliminaries and Administrative. A budget starts from all the won bid has, whether made at handover or
started by hand (once its project is picked), and one can be prepared in Excel and uploaded; the Project
Manager adjusts it before sending it for approval.
What the tax computation costs (its insurance, duty and levy) is kept as lines of its own, so budget
control and the reports read it like any other cost.
Each line has a stage from the shared milestone list and takes the project's milestone (phase) of
that name once the activity plan creates it; it is an item from the Item master, or a lump sum
described in words, with its supplier, brand and cost code. Amounts are in the company's currency without VAT: people x qty x rate at the line's exchange
rate, a rate quoted with VAT taken without it, or a share of the contract value. Lines can also be
taken from the items of the approved activity plan.

The approved figures are the Original Budget and never change. Later changes arrive only
through approved Project Budget Revisions, so Original Budget, Approved Variations, Current
Budget and Forecast Final Cost are always kept separately.
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from project_management_muhick.muhick_projects import budget_engine, estimate
from project_management_muhick.muhick_projects.utils import check_phase, get_phases, milestone_of
from project_management_muhick.utils import calc
from project_management_muhick.utils.common import COO, PM, require_roles

KEEP = ("opening_actual", "opening_paid", "etc_is_manual", "estimate_to_complete")


class ProjectBudget(Document):
	def validate(self):
		if not self.prepared_by:
			self.prepared_by = frappe.session.user
		self.check_single_budget()
		lines = estimate.estimate_lines(self)
		# the Taxes tab follows the lines, as on the bid
		estimate.sync_import_taxes(self)
		goods = self.get(estimate.TAX_TABLE) or []
		if not lines and not goods:
			frappe.throw(_("A budget needs at least one line."))
		estimate.set_import_taxes(self, goods)
		self.set("tax_lines", estimate.tax_cost_lines(goods))
		lines += self.tax_lines
		self.validate_phases(lines)
		estimate.resolve_stages(self.project, lines)
		estimate.propose_cost_codes(lines)
		self.check_cost_codes(lines)
		self.contract_value = budget_engine.revised_contract_value(self.project)
		estimate.set_amounts(self, lines, self.contract_value)
		estimate.set_local_taxes(self)
		self.build_cost_code_summary(lines)
		self.set_totals()

	def where(self, line) -> str:
		return _("{0} row {1}").format(_(self.meta.get_label(line.parentfield)), line.idx)

	def check_single_budget(self):
		other = frappe.db.get_value(
			"Project Budget",
			{"project": self.project, "docstatus": ("<", 2), "name": ("!=", self.name or "")},
			["name", "docstatus"],
			as_dict=True,
		)
		if not other:
			return
		if other.docstatus == 1:
			frappe.throw(
				_("Project {0} already has an approved budget ({1}). Change it through a Project Budget Revision.").format(
					self.project, other.name
				)
			)
		frappe.throw(_("Project {0} already has a draft budget: {1}.").format(self.project, other.name))

	def validate_phases(self, lines):
		for line in lines:
			if line.activity:
				milestone = milestone_of(line.activity)
				if line.phase and milestone != line.phase:
					frappe.throw(_("{0}: {1} is not a task of milestone {2}.").format(self.where(line), line.activity, line.phase))
				line.phase = line.phase or milestone
			if line.phase:
				check_phase(self.project, line.phase, self.where(line))

	def check_cost_codes(self, lines):
		"""A budget is controlled by cost code, so every line needs one. The draft made from a bid's estimate,
		where a cost code is optional, may still lack some for the Project Manager to give. The tax computation's
		costs can't be given one by hand, so Muhick Settings must name it."""
		if any(not line.cost_code for line in self.tax_lines):
			frappe.throw(_("Set the import cost code in Muhick Settings: the imported goods' insurance, duty and levy are budgeted under it."))
		missing = defaultdict(list)
		for line in lines:
			if not line.cost_code:
				missing[_(self.meta.get_label(line.parentfield))].append(str(line.idx))
		if missing and not self.flags.get("from_estimate"):
			places = "; ".join(_("{0} row {1}").format(label, ", ".join(rows)) for label, rows in missing.items())
			frappe.throw(_("Give a cost code on {0}.").format(places))

	def build_cost_code_summary(self, lines):
		"""One control row per cost code, rebuilt from the lines while the budget is a draft."""
		kept = {row.cost_code: {f: row.get(f) for f in KEEP} for row in self.cost_codes}
		totals, sections = defaultdict(float), {}
		for line in lines:
			if not line.cost_code:
				continue
			disabled, section = frappe.get_cached_value("Cost Code", line.cost_code, ["disabled", "budget_section"])
			if disabled:
				frappe.throw(_("{0}: cost code {1} is disabled.").format(self.where(line), line.cost_code))
			line.budget_section = section
			totals[line.cost_code] += flt(line.amount)
			sections[line.cost_code] = section
		self.set("cost_codes", [])
		order = {"Materials": 0, "Works": 1, "Administrative": 2}
		for cost_code in sorted(totals, key=lambda c: (order.get(sections[c], 9), c)):
			row = {
				"cost_code": cost_code,
				"budget_section": sections[cost_code],
				"original_budget": totals[cost_code],
				"approved_variations": 0,
				"current_budget": totals[cost_code],
				"available": totals[cost_code],
				"forecast_final_cost": totals[cost_code],
			}
			row.update(kept.get(cost_code, {}))
			self.append("cost_codes", row)

	def set_totals(self):
		self.total_original_budget = sum(flt(r.original_budget) for r in self.cost_codes)
		self.total_approved_variations = 0
		self.total_current_budget = self.total_original_budget
		self.total_available = self.total_current_budget
		self.total_forecast_final_cost = self.total_current_budget
		self.planned_margin = flt(self.contract_value) - flt(self.total_current_budget)
		self.forecast_margin = self.planned_margin
		self.planned_margin_percent = self.forecast_margin_percent = calc.margin_percent(self.contract_value, self.total_current_budget)

	def on_submit(self):
		frappe.db.set_value(
			"Project", self.project, {"muhick_budget": self.name, "estimated_costing": self.total_current_budget}
		)
		budget_engine.update_budget(self.project)

	def on_update_after_submit(self):
		# the Project Manager keeps the Estimate to Complete current; the forecast follows it
		budget_engine.update_budget(self.project)

	def on_cancel(self):
		revision = frappe.db.get_value("Project Budget Revision", {"project_budget": self.name, "docstatus": 1}, "name")
		if revision:
			frappe.throw(
				_("Budget revision {0} has been approved against this budget. Cancel the revision first.").format(revision)
			)
		if frappe.db.get_value("Project", self.project, "muhick_budget") == self.name:
			frappe.db.set_value("Project", self.project, "muhick_budget", None)


@frappe.whitelist()
def get_stage_links(budget: str) -> dict:
	"""The budget's stages, each with its lines, its goods and the milestone it sits in, and the project's milestones."""
	doc = frappe.get_doc("Project Budget", budget)
	doc.check_permission("read")
	place_of = budget_engine.line_places(doc.project)
	stages = {}
	for line in frappe.get_all(
		"Project Budget Line",
		filters={"parent": budget, "parenttype": "Project Budget", "activity": ("is", "not set")},
		fields=["stage", "phase", "section", "item_code"],
		order_by="idx asc",
	):
		row = stages.setdefault(line.stage or "", {"stage": line.stage or "", "lines": 0, "goods": 0, "milestone": place_of(line)})
		row["lines"] += 1
		row["goods"] += 1 if line.item_code and line.section in budget_engine.GOODS_SECTIONS else 0
	return {
		"stages": sorted(stages.values(), key=lambda row: (not row["stage"], row["stage"])),
		"milestones": get_phases(doc.project, ("name", "subject")),
	}


@frappe.whitelist()
def link_stages(budget: str, links):
	"""Place each stage's lines in a milestone of the project. No figure changes, so an approved budget can do it too."""
	require_roles(PM, COO)
	doc = frappe.get_doc("Project Budget", budget)
	doc.check_permission("read")
	if doc.docstatus == 2:
		frappe.throw(_("Budget {0} is cancelled.").format(budget))
	for stage, milestone in frappe.parse_json(links).items():
		if milestone:
			check_phase(doc.project, milestone)
		names = frappe.get_all(
			"Project Budget Line",
			filters={"parent": budget, "parenttype": "Project Budget", "stage": stage or ("is", "not set"), "activity": ("is", "not set")},
			pluck="name",
		)
		if names:
			frappe.db.set_value("Project Budget Line", {"name": ("in", names)}, "phase", milestone or None, update_modified=False)


@frappe.whitelist()
def get_plan_items(project: str) -> list:
	"""Budget lines for the items of the project's approved activity plan, phase by phase: one line per milestone and
	item, whatever activities need it, needed by the first of them, bought locally or imported as the plan has it. The
	rate is the item's last purchase rate (or valuation rate) and can be changed."""
	from project_management_muhick.muhick_projects.doctype.project_activity_plan.project_activity_plan import plan_items

	frappe.has_permission("Project Budget", "create", throw=True)
	frappe.get_doc("Project", project).check_permission("read")
	plan_name = frappe.db.get_value("Project Activity Plan", {"project": project, "docstatus": 1, "is_current": 1}, "name")
	if not plan_name:
		frappe.throw(_("Approve the activity plan of project {0} first; its items are the starting point of the budget.").format(project))
	plan = frappe.get_doc("Project Activity Plan", plan_name)
	phases = {r.phase_name: r.phase for r in plan.phases}
	lines = {}
	for item, source in plan_items(plan):
		line = lines.get((item.phase_name, item.item_code))
		if not line:
			info = frappe.get_cached_value(
				"Item", item.item_code, ["item_name", "stock_uom", "muhick_cost_code", "last_purchase_rate", "valuation_rate"], as_dict=True
			)
			line = lines[(item.phase_name, item.item_code)] = {
				"section": "Installation Materials",
				"stage": item.phase_name,
				"phase": phases.get(item.phase_name),
				"item_code": item.item_code,
				"description": info.item_name,
				"uom": item.uom or info.stock_uom,
				"qty": 0,
				"rate": flt(info.last_purchase_rate) or flt(info.valuation_rate),
				"cost_code": info.muhick_cost_code,
				"required_by_date": item.required_by,
				"procurement_type": source,
				"lead_time_days": item.lead_time_days,
			}
		line["qty"] += flt(item.qty)
		if item.required_by and (not line["required_by_date"] or str(item.required_by) < str(line["required_by_date"])):
			line["required_by_date"] = item.required_by
		line["lead_time_days"] = max(cint(line["lead_time_days"]), cint(item.lead_time_days)) or None
	return list(lines.values())
