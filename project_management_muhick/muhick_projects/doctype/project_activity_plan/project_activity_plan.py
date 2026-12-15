# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Activity plan: the project's schedule, its milestones and its procurement plan, the items each activity needs and
the activities given to subcontractors. Approved COO -> Finance -> General Manager.

The schedule is one outline, laid out as the business's activity schedule: ID, task name, duration in working
days, start, finish and predecessors (25,28 or 6SS or 25FS+2 days), worked out as a scheduling tool does (see
calc.work_out_schedule). A row is a subtask of the row whose ID it names as its Group Task ID, and a row with
subtasks is a group task; Type on each row says which it is. Its top rows are the milestones, past a lone row
that only wraps them such as the project's name.

Milestones, group tasks and subtasks are standard ERPNext Tasks in the same tree: a milestone is a top-level group
task of the project, so the Task tree, the Gantt chart and timesheets work as usual. Milestone names come from the
shared milestone list (ERPNext's Task Type),
and each project milestone task carries its milestone in the standard Type field. The Milestones table follows
the schedule and holds what only a milestone has: its weight, valuation and claim. Standard sets of milestones
and activities come from a Project Template. Approval creates or updates the tasks. A later change to dates,
weights or valuations is a revision: a new plan that states why the schedule moved, while the first approved
dates stay on each task as its baseline.

The procurement plan has three tabs. Local Procurement and Import Procurement hold the items each activity needs, as
bought, with the supplier, brand and country they come from: each is needed on site when its activity starts unless a
date is given, and is to be ordered its lead time before that, the days to make it, ship it to the port and bring it to
site when those are given. The budget and the milestone material requests are taken from them. Subcontractors follows
the activities the schedule gives a subcontractor, with who is proposed and when to engage them. The Local and Import
Procurement Plan reports and the Subcontractor Plan read them, the Procurement Schedule print lays all three out, and
once the plan is approved each line's request, or each activity's RFQ, is drafted ahead of its order-by or engage-by
date (procurement_plans.py).
"""

import base64
import io
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, getdate, nowdate, strip_html, today, validate_email_address

from project_management_muhick.muhick_projects import budget_engine, estimate
from project_management_muhick.muhick_projects.utils import ensure_milestone
from project_management_muhick.overrides import project as project_api
from project_management_muhick.utils import calc

# plan row field -> Task field
PHASE_FIELDS = {
	"planned_start": "exp_start_date",
	"planned_end": "exp_end_date",
	"weight": "task_weight",
	"planned_valuation": "muhick_planned_valuation",
	"planned_claim_date": "muhick_planned_claim_date",
	"is_billing_milestone": "muhick_is_billing_milestone",
}
ACTIVITY_FIELDS = {"start_date": "exp_start_date", "end_date": "exp_end_date"}
# what a schedule row carries into a revision
SCHEDULE_FIELDS = (
	"row_id", "parent_row", "outline_level", "row_type", "subject", "duration", "start_date", "end_date", "predecessors", "responsibility",
	"phase_name", "is_summary", "task_weight", "description", "task",
)
RESPONSIBILITIES = ("Muhick", "Client", "Subcontractor", "Joint")
SUBCONTRACTED = RESPONSIBILITIES[2]
# the items each activity needs, by how they are bought, and the tab each is on
ITEM_TABLES = {"items": "Local Procurement", "import_items": "Import Procurement"}
ITEM_SOURCES = {"items": "Local", "import_items": "International"}
ITEM_FIELDS = (
	"phase_name", "activity", "item_code", "item_name", "qty", "uom", "required_by", "follows_schedule", "lead_time_days", "order_by", "remarks",
	"supplier", "supplier_name", "brand", "country_of_origin", "manufacturing_days", "to_port_days", "port_to_site_days",
)
SUBCONTRACT_FIELDS = (
	"phase_name", "activity", "task", "scope", "subcontractor", "subcontractor_name", "start_date", "lead_time_days", "engage_by", "drafted_on",
	"remarks",
)
EXCEL_COLUMNS = (
	("row_id", "ID"), ("parent_row", "Group Task ID"), ("subject", "Task Name"), ("duration", "Duration"), ("start_date", "Start"),
	("end_date", "Finish"), ("predecessors", "Predecessors"), ("responsibility", "Responsibility"),
)
# what the template shows, and what each row becomes
EXAMPLE_ROWS = (
	(1, None, "Mobilisation", None, date(2027, 1, 4), None, None, "Muhick", "Milestone"),
	(2, 1, "Contract signing", 7, None, None, None, "Muhick", "Subtask"),
	(3, 1, "Site set-up", None, None, None, 2, "Muhick", "Group Task"),
	(4, 3, "Site possession", 5, None, None, None, "Client", "Subtask"),
	(5, 3, "Site offices", 7, None, None, "4SS", "Muhick", "Subtask"),
	(6, None, "Substructure", None, None, None, 5, "Muhick", "Milestone"),
	(7, 6, "Excavation", 10, None, None, None, "Subcontractor", "Subtask"),
	(8, 6, "Foundations", 14, None, None, "7FS+2 days", "Muhick", "Subtask"),
)
# the headings a schedule's columns go by, here and in a scheduling tool's export
HEADINGS = {
	"id": "row_id", "grouptaskid": "parent_row", "grouptask": "parent_row", "level": "outline_level", "outlinelevel": "outline_level",
	"wbs": "wbs", "taskname": "subject", "name": "subject",
	"task": "subject", "activity": "subject", "duration": "duration", "days": "duration", "start": "start_date", "startdate": "start_date",
	"finish": "end_date", "finishdate": "end_date", "end": "end_date", "enddate": "end_date", "predecessors": "predecessors",
	"dependson": "predecessors", "responsibility": "responsibility",
}
DATE_FORMATS = (
	"%d/%m/%y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d-%m-%y", "%d-%b-%y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y", "%B %d, %Y", "%b %d, %Y",
)


class ProjectActivityPlan(Document):
	def validate(self):
		self.check_single_open_plan()
		self.work_out_schedule()
		self.validate_phases()
		if self.docstatus == 0:
			self.take_from_budget()
		self.validate_items()
		self.set_subcontracts()
		self.set_summary()
		if self.revision_of:
			if not (self.revision_reason or "").strip() or not self.change_driver:
				frappe.throw(_("A revision must state what drove the change and the reason."))
			self.check_dropped_tasks()

	def before_insert(self):
		if self.revision_of:
			self.revision_no = (frappe.db.get_value("Project Activity Plan", self.revision_of, "revision_no") or 0) + 1

	def check_single_open_plan(self):
		draft = frappe.db.get_value(
			"Project Activity Plan", {"project": self.project, "docstatus": 0, "name": ("!=", self.name or "")}, "name"
		)
		if draft:
			frappe.throw(_("Project {0} already has an activity plan awaiting approval: {1}.").format(self.project, draft))
		current = frappe.db.get_value(
			"Project Activity Plan", {"project": self.project, "docstatus": 1, "is_current": 1}, "name"
		)
		if current and self.revision_of != current:
			frappe.throw(
				_("Project {0} has an approved activity plan ({1}). Use Revise Plan on it to change the schedule.").format(
					self.project, current
				)
			)

	def work_out_schedule(self):
		"""The schedule's rows from their durations and predecessors, and the Milestones table following its
		milestones. What only that table holds stays with each milestone's name. A plan with no schedule keeps the
		milestones typed in."""
		if not self.activities:
			return
		rows = sorted(self.activities, key=lambda row: row.idx or 0)
		for row in rows:
			row.subject = (row.subject or "").strip()
			if not row.subject:
				frappe.throw(_("Schedule row {0}: give the task name.").format(row.idx))
			if row.task and frappe.db.get_value("Task", row.task, "project") != self.project:
				frappe.throw(_("Schedule row {0}: task {1} belongs to another project.").format(row.idx, row.task))
		try:
			order, worked = _work_out(rows, _first_day(self.project, self.plan_date))
		except calc.ScheduleError as error:
			frappe.throw(_schedule_message(error))
		self.activities[:] = [rows[place] for place in order]
		names, milestones = {}, []
		for position, (row, out) in enumerate(zip(self.activities, worked)):
			if out["milestone"] == position:
				names[position] = ensure_milestone(row.subject)
				if names[position] in [name for name, _row in milestones]:
					frappe.throw(_("Schedule row {0}: {1} appears twice as a milestone.").format(out["id"], names[position]))
				milestones.append((names[position], row))
			row.update(
				{
					"idx": position + 1, "row_id": out["id"], "parent_row": out["group"], "outline_level": out["level"], "row_type": out["kind"],
					"predecessors": out["predecessors"], "start_date": out["start"], "end_date": out["end"], "duration": out["duration"], "is_summary": cint(out["summary"]),
					"phase_name": names.get(out["milestone"]), "responsibility": row.responsibility or RESPONSIBILITIES[0],
				}
			)
		held = {row.phase_name: row for row in self.phases}
		phases = []
		for position, (name, row) in enumerate(milestones, 1):
			phase = held.get(name) or self.append("phases", {"phase_name": name})
			phase.update({"idx": position, "planned_start": row.start_date, "planned_end": row.end_date})
			phases.append(phase)
		self.set("phases", phases)

	def validate_phases(self):
		if not self.phases:
			frappe.throw(_("Add the schedule's rows first."))
		names = set()
		for row in self.phases:
			row.phase_name = (row.phase_name or "").strip()
			if row.phase_name in names:
				frappe.throw(_("Milestones row {0}: {1} appears twice.").format(row.idx, row.phase_name))
			names.add(row.phase_name)
			if getdate(row.planned_end) < getdate(row.planned_start):
				frappe.throw(_("Milestones row {0}: Planned End is before Planned Start.").format(row.idx))
			if row.phase:
				task = frappe.db.get_value("Task", row.phase, ["project", "is_group"], as_dict=True)
				if not task or task.project != self.project or not task.is_group:
					frappe.throw(_("Milestones row {0}: {1} is not a milestone of project {2}.").format(row.idx, row.phase, self.project))
		self.total_weight = sum(flt(r.weight) for r in self.phases)
		if self.total_weight and abs(self.total_weight - 100) > 0.01:
			frappe.throw(_("Milestone weights must total 100% (they total {0}%).").format(f"{self.total_weight:g}"))

	def activity_rows(self) -> dict:
		"""The schedule's activities, its group tasks and subtasks, by milestone and name."""
		rows = {}
		for row in sorted(self.activities, key=lambda r: r.idx or 0):
			if row.row_type in ("Group Task", "Subtask") and row.phase_name:
				rows.setdefault((row.phase_name, row.subject), row)
		return rows

	def take_from_budget(self):
		"""While the plan is a draft, what the project's budget gives each of its milestones: the goods it buys, on the
		Local or Import Procurement tab as it buys them, and its subcontracted works for the Subcontractors tab. What the
		plan does not list yet of an item under a milestone, on either tab, is added under the milestone, so the plan holds
		at least the budget's quantity; rows typed, or moved under an activity, are kept. A row naming no supplier or brand
		yet takes the budget's."""
		self.flags.budget_works = {}
		budget = _project_budget(self.project)
		if not budget:
			return
		by_task = {row.phase: row.phase_name for row in self.phases if row.phase}
		names = {row.phase_name for row in self.phases}

		def place(line):
			return by_task.get(line.phase) or (line.stage if line.stage in names else None)

		lines = _budget_lines(budget.name)
		self.flags.budget_works = _budget_works(lines, place)
		listed, on_tab = defaultdict(float), defaultdict(float)
		for table in ITEM_TABLES:
			for row in self.get(table):
				listed[(row.phase_name, row.item_code)] += flt(row.qty)
				on_tab[(table, row.phase_name, row.item_code)] += flt(row.qty)
		wanted = defaultdict(dict)
		currency = frappe.get_cached_value("Company", budget.company, "default_currency")
		for table, rows in _budget_goods(lines, currency, place).items():
			for key, row in rows.items():
				wanted[key][table] = row
		for table in ITEM_TABLES:
			for row in self.get(table):
				given = wanted.get((row.phase_name, row.item_code), {}).get(table)
				if not given:
					continue
				if not row.supplier and given.get("supplier"):
					row.update({"supplier": given["supplier"], "supplier_name": given.get("supplier_name")})
					row.country_of_origin = row.country_of_origin or given.get("country_of_origin")
				row.brand = row.brand or given.get("brand")
		added = 0
		for (milestone, item), tabs in wanted.items():
			missing = sum(row["qty"] for row in tabs.values()) - listed[(milestone, item)]
			for table, row in tabs.items():
				more = min(row["qty"] - on_tab[(table, milestone, item)], missing)
				if more <= 1e-6:
					continue
				missing -= more
				alone = next((r for r in self.get(table) if r.phase_name == milestone and r.item_code == item and not r.activity), None)
				if alone:
					alone.qty = flt(alone.qty) + more
				else:
					self.append(table, {**row, "qty": more})
				added += 1
		if added:
			frappe.msgprint(_("{0} item line(s) taken from budget {1}.").format(added, budget.name), alert=True)

	def validate_items(self):
		"""The items each activity needs, bought locally or imported, each on its own tab: under an activity of the
		schedule, or its milestone alone; needed on site when the activity starts unless a date is given, and so to be
		ordered its lead time before that: the days to make it, ship it to the port and bring it to site, when given."""
		phases = {row.phase_name: row for row in self.phases}
		named = self.activity_rows()
		anywhere = {}
		for (_milestone, subject), row in named.items():
			anywhere.setdefault(subject, row)
		seen = set()
		for table, label in ITEM_TABLES.items():
			for row in self.get(table):
				activity = None
				if row.activity:
					activity = named.get((row.phase_name, row.activity)) or (None if row.phase_name in phases else anywhere.get(row.activity))
					if not activity:
						frappe.throw(
							_("{0} row {1}: {2} is not an activity of {3}.").format(_(label), row.idx, row.activity, row.phase_name or _("the schedule"))
						)
					row.phase_name = activity.phase_name
				if row.phase_name not in phases:
					frappe.throw(_("{0} row {1}: {2} is not a milestone of this plan.").format(_(label), row.idx, row.phase_name))
				if flt(row.qty) <= 0:
					frappe.throw(_("{0} row {1}: enter the quantity of {2}.").format(_(label), row.idx, row.item_code))
				key = (table, row.phase_name, row.activity or "", row.item_code)
				if key in seen:
					frappe.throw(_("{0} row {1}: {2} is listed twice for {3}.").format(_(label), row.idx, row.item_code, row.activity or row.phase_name))
				seen.add(key)
				if cint(row.follows_schedule) or not row.required_by:
					row.required_by = activity.start_date if activity else phases[row.phase_name].planned_start
					row.follows_schedule = 1
				if table == "items":
					# bought here, so nothing comes through a port
					row.to_port_days = row.port_to_site_days = 0
				made_and_carried = cint(row.manufacturing_days) + cint(row.to_port_days) + cint(row.port_to_site_days)
				if made_and_carried:
					row.lead_time_days = made_and_carried
				row.order_by = add_days(row.required_by, -cint(row.lead_time_days)) if row.required_by else None

	def set_subcontracts(self):
		"""A row for each activity the schedule gives a subcontractor, and for each subcontracted work the project's budget
		gives a milestone of this plan that is none of those activities, starting with the milestone; each keeps what was
		planned for it: who is proposed (else whom the budget names), how long they take to bring in, and so when to
		engage them, and when its RFQ was drafted. Once the plan goes for approval, the budget's works stay as they were."""
		held = {}
		for row in self.subcontracts:
			held[(row.phase_name, _plain_name(row.activity))] = row
			if row.task:
				held[row.task] = row
		works = self.flags.budget_works
		rows, taken = [], set()
		for activity in sorted(self.activities, key=lambda r: r.idx or 0):
			if activity.responsibility != SUBCONTRACTED or cint(activity.is_summary) or activity.row_type == "Heading":
				continue
			key = (activity.phase_name, _plain_name(activity.subject))
			taken.add(key)
			before = (activity.task and held.get(activity.task)) or held.get(key) or frappe._dict()
			rows.append(_subcontract_row(before, (works or {}).get(key) or {}, activity.phase_name, activity.subject, activity.task, activity.start_date))
		if works is None:
			works = {key: row for key, row in held.items() if isinstance(key, tuple)}
		starts = {row.phase_name: row.planned_start for row in self.phases}
		new = 0
		for key, work in works.items():
			if key in taken or work.get("phase_name") not in starts:
				continue
			before = held.get(key) or frappe._dict()
			new += 0 if before else 1
			rows.append(_subcontract_row(before, work, work.get("phase_name"), work.get("activity"), None, starts[work.get("phase_name")]))
		self.set("subcontracts", rows)
		if new:
			frappe.msgprint(_("{0} subcontracted work(s) taken from the budget.").format(new), alert=True)

	def set_summary(self):
		self.plan_start = min(getdate(r.planned_start) for r in self.phases)
		self.plan_end = max(getdate(r.planned_end) for r in self.phases)
		self.total_planned_valuation = sum(flt(r.planned_valuation) for r in self.phases)
		contract = frappe.db.get_value(
			"Project", self.project, ["muhick_contract_value", "muhick_approved_variations"], as_dict=True
		)
		self.contract_value = flt(contract.muhick_contract_value) + flt(contract.muhick_approved_variations) if contract else 0
		if self.contract_value and self.total_planned_valuation > self.contract_value + 0.5:
			frappe.msgprint(
				_("Planned valuations ({0}) are more than the contract value ({1}).").format(
					frappe.format_value(self.total_planned_valuation, "Currency"),
					frappe.format_value(self.contract_value, "Currency"),
				),
				indicator="orange",
			)

	def kept_tasks(self) -> set:
		return {r.phase for r in self.phases if r.phase} | {r.task for r in self.activities if r.task}

	def dropped_tasks(self, fields=("name",)):
		"""Tasks an approved plan created that this revision leaves out."""
		return frappe.get_all(
			"Task",
			filters={
				"project": self.project,
				"muhick_activity_plan": ("is", "set"),
				"status": ("!=", "Cancelled"),
				"name": ("not in", list(self.kept_tasks()) or [""]),
			},
			fields=list(fields),
			order_by="is_group asc, lft desc",  # what is under a task before the task
		)

	def check_dropped_tasks(self):
		"""A milestone or activity left out of a revision is cancelled, which is only allowed while it is untouched."""
		for t in self.dropped_tasks(("name", "subject", "progress", "muhick_billing_status")):
			if flt(t.progress) or t.muhick_billing_status:
				frappe.throw(_("{0} has progress recorded and cannot be removed from the plan.").format(t.subject))

	# ------------------------------------------------------------------ approval
	def on_submit(self):
		self.extend_project_dates()
		frappe.flags.muhick_applying_plan = True
		try:
			if self.revision_of:
				# cancelled first, so a shortened milestone does not trip over an activity that is leaving
				cancel_tasks(self.dropped_tasks())
			phases = self.apply_phases()
			self.apply_activities(phases)
		finally:
			frappe.flags.muhick_applying_plan = False
		frappe.get_doc("Project", self.project).update_project()
		project_api.update_progress(self.project)
		# budget lines made from the bid's estimate had only a stage until now
		estimate.link_budget_phases(self.project)
		frappe.db.set_value(
			"Project Activity Plan",
			{"project": self.project, "is_current": 1, "name": ("!=", self.name)},
			"is_current",
			0,
		)
		self.db_set("is_current", 1)
		frappe.db.set_value("Project", self.project, "muhick_activity_plan", self.name)

	def extend_project_dates(self):
		"""ERPNext refuses a task dated outside its project, so the project covers the plan."""
		start, end = frappe.db.get_value("Project", self.project, ["expected_start_date", "expected_end_date"])
		dates = [getdate(self.plan_start), getdate(self.plan_end)]
		values = {}
		if not start or getdate(start) > min(dates):
			values["expected_start_date"] = min(dates)
		if not end or getdate(end) < max(dates):
			values["expected_end_date"] = max(dates)
		if values:
			frappe.db.set_value("Project", self.project, values)

	def apply_phases(self) -> dict:
		names = {}
		for row in self.phases:
			task = frappe.get_doc("Task", row.phase) if row.phase else frappe.new_doc("Task")
			task.update(
				{
					"subject": row.phase_name, "type": row.phase_name, "project": self.project, "is_group": 1,
					"muhick_activity_plan": self.name,
				}
			)
			for source, target in PHASE_FIELDS.items():
				task.set(target, row.get(source))
			if row.description:
				task.description = row.description
			save_task(task, row.planned_start, row.planned_end)
			if row.phase != task.name:
				row.db_set("phase", task.name, update_modified=False)
			names[row.phase_name] = task.name
		return names

	def apply_activities(self, phases):
		"""The schedule's rows as tasks in the same tree: a milestone is the task apply_phases made for it, a group task a
		group task under its own group task, a subtask a task; rows above the milestones only wrap them. A longer
		subtask counts for more in its group's progress unless it is given a weight. Finish-to-start predecessors become
		the task's dependencies, ERPNext reading those as "cannot be completed before"; any other kind only sets dates."""
		rows = sorted(self.activities, key=lambda row: row.idx or 0)
		levels = [cint(row.outline_level) for row in rows]
		parents = calc.outline_parents(levels)
		milestones = set(calc.outline_milestones(levels))
		tasks = {}
		for position, row in enumerate(rows):
			if not row.phase_name:
				continue
			if position in milestones:
				tasks[position] = phases[row.phase_name]
			else:
				task = frappe.get_doc("Task", row.task) if row.task else frappe.new_doc("Task")
				task.update(
					{
						"subject": row.subject, "project": self.project, "parent_task": tasks[parents[position]],
						"is_group": 1 if row.is_summary or task.is_group else 0, "muhick_activity_plan": self.name,
						"task_weight": flt(row.task_weight) or cint(row.duration),
					}
				)
				for source, target in ACTIVITY_FIELDS.items():
					task.set(target, row.get(source))
				if row.description:
					task.description = row.description
				save_task(task, row.start_date, row.end_date)
				tasks[position] = task.name
			if row.task != tasks[position]:
				row.db_set("task", tasks[position], update_modified=False)
		for position, name in tasks.items():
			needed = [
				tasks[other - 1]
				for other, kind, lag in calc.parse_predecessors(rows[position].predecessors)
				if kind == "FS" and lag >= 0 and other - 1 in tasks
			]
			task = frappe.get_doc("Task", name)
			# ERPNext has a task depend on those under it too
			under = frappe.get_all("Task", filters={"parent_task": name}, pluck="name")
			if {d.task for d in task.get("depends_on") or []} != {*needed, *under}:
				task.set("depends_on", [{"task": t} for t in dict.fromkeys([*needed, *under])])
				task.flags.from_project = True
				task.flags.ignore_permissions = True
				task.save()

	def on_cancel(self):
		if self.revision_of:
			frappe.throw(_("An approved revision cannot be cancelled. Raise a new revision to change the plan again."))
		tasks = frappe.get_all(
			"Task",
			filters={"project": self.project, "muhick_activity_plan": self.name, "status": ("!=", "Cancelled")},
			fields=["name", "progress", "muhick_billing_status"],
			order_by="is_group asc, lft desc",
		)
		if any(flt(t.progress) or t.muhick_billing_status for t in tasks):
			frappe.throw(_("Progress has been recorded against this plan. Revise the plan instead of cancelling it."))
		frappe.flags.muhick_applying_plan = True
		try:
			cancel_tasks(tasks)
		finally:
			frappe.flags.muhick_applying_plan = False
		self.db_set("is_current", 0)
		if frappe.db.get_value("Project", self.project, "muhick_activity_plan") == self.name:
			frappe.db.set_value("Project", self.project, "muhick_activity_plan", None)


def _subcontract_row(before, work, milestone, activity, task, start) -> dict:
	"""A Subcontractors row: what was planned for it (before), else what the budget gives (work)."""
	subcontractor = before.get("subcontractor") or work.get("subcontractor")
	name = before.get("subcontractor_name") if subcontractor == before.get("subcontractor") else None
	lead = cint(before.get("lead_time_days")) or cint(work.get("lead_time_days")) or None
	return {
		"phase_name": milestone,
		"activity": activity,
		"task": task,
		"start_date": start,
		"scope": before.get("scope") or work.get("scope") or activity,
		"subcontractor": subcontractor,
		"subcontractor_name": name or (frappe.get_cached_value("Supplier", subcontractor, "supplier_name") if subcontractor else None),
		"lead_time_days": lead,
		"engage_by": add_days(start, -cint(lead)) if start else None,
		"drafted_on": before.get("drafted_on"),
		"remarks": before.get("remarks"),
	}


def _plain_name(text) -> str:
	return " ".join((text or "").split()).lower()


def save_task(task, start, end):
	if task.status == "Cancelled":
		task.status = "Open"  # back in the plan
	if not task.get("muhick_baseline_start"):
		task.muhick_baseline_start, task.muhick_baseline_end = start, end
	task.flags.from_project = True  # the project is rolled up once, after all tasks are saved
	task.flags.ignore_permissions = True
	task.save()


def cancel_tasks(tasks):
	"""Cancel rather than delete: a task may already carry timesheets, requests or claims."""
	for t in tasks:
		task = frappe.get_doc("Task", t.name)
		task.status = "Cancelled"
		task.flags.from_project = True
		task.flags.ignore_permissions = True
		task.save()


# ------------------------------------------------------------------ working out a schedule
def _work_out(rows, first_day) -> tuple:
	"""Rows in the outline their Group Task IDs make, worked out: the places they come from, and what each comes to."""
	inputs = [
		{
			"id": cint(row.get("row_id")), "group": cint(row.get("parent_row")), "duration": cint(row.get("duration")),
			"start": _date(row.get("start_date")), "end": _date(row.get("end_date")), "predecessors": row.get("predecessors"),
		}
		for row in rows
	]
	order, levels = calc.outline_from_groups(inputs)
	return order, calc.work_out_schedule([{**inputs[place], "level": levels[place]} for place in order], first_day)


def _first_day(project, plan_date=None):
	"""Where a schedule row with nothing else to go on starts."""
	return getdate((frappe.db.get_value("Project", project, "expected_start_date") if project else None) or plan_date or nowdate())


def _schedule_message(error) -> str:
	if error.kind == "format":
		return _("Schedule row {0}: predecessor {1} should read like 25, 6SS or 25FS+2 days.").format(error.row, error.text)
	if error.kind == "unknown":
		return _("Schedule row {0}: predecessor {1} is not in the schedule.").format(error.row, error.text)
	if error.kind == "group":
		return _("Schedule row {0}: group task {1} is not in the schedule.").format(error.row, error.text)
	if error.kind == "group-loop":
		return _("Schedule row {0} ends up under itself through its group tasks.").format(error.row)
	return _("Schedule row {0} ends up depending on itself through its predecessors.").format(error.row)


@frappe.whitelist()
def get_worked_schedule(rows, project: str | None = None, plan_date: str | None = None) -> dict:
	"""The schedule's rows as they work out now, for the form to show before saving: {rows} in their new order, each with
	the place it comes from, or {error}."""
	frappe.has_permission("Project Activity Plan", "read", throw=True)
	try:
		order, worked = _work_out(frappe.parse_json(rows), _first_day(project, plan_date))
	except calc.ScheduleError as error:
		return {"error": _schedule_message(error)}
	return {
		"rows": [
			{
				"from": place, "row_id": out["id"], "parent_row": out["group"], "outline_level": out["level"], "row_type": out["kind"],
				"predecessors": out["predecessors"], "start_date": out["start"], "end_date": out["end"], "duration": out["duration"], "is_summary": cint(out["summary"]),
			}
			for place, out in zip(order, worked)
		]
	}


# ------------------------------------------------------------------ the approved schedule as it stands
@frappe.whitelist()
def get_live_schedule(plan: str) -> dict:
	"""An approved plan's rows, where their tasks stand now and whom to ask for a milestone's sign-off."""
	doc = frappe.get_doc("Project Activity Plan", plan)
	doc.check_permission("read")
	tasks = frappe.get_all(
		"Task",
		filters={"name": ("in", [row.task for row in doc.activities if row.task] or [""])},
		fields=["name", "status", "progress", "muhick_signoff_requested_on", "muhick_client_signed_off_on"],
	)
	customer = frappe.db.get_value("Project", doc.project, "customer")
	return {
		"rows": [row.as_dict() for row in doc.activities],
		"live": {task.name: task for task in tasks},
		"client_email": frappe.db.get_value("Customer", customer, "email_id") if customer else None,
	}


@frappe.whitelist()
def request_signoff(task: str, email: str, message: str):
	"""Email the client for a milestone's sign-off, and note when it was asked for."""
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	validate_email_address(email, throw=True)
	frappe.sendmail(
		recipients=[email], subject=_("Sign-off requested: {0}").format(doc.subject), message=message, reference_doctype="Task", reference_name=task
	)
	doc.db_set("muhick_signoff_requested_on", today())


@frappe.whitelist()
def record_signoff(task: str, signed_on: str):
	"""The date the client confirmed a milestone."""
	doc = frappe.get_doc("Task", task)
	doc.check_permission("write")
	if getdate(signed_on) > getdate(today()):
		frappe.throw(_("The sign-off date cannot be after today."))
	doc.db_set("muhick_client_signed_off_on", getdate(signed_on))


# ------------------------------------------------------------------ to and from Excel
@frappe.whitelist()
def download_schedule(name: str | None = None):
	"""A workbook of the saved schedule or, with no plan named, the template to prepare one in Excel and upload: an empty
	sheet, with an example and how to fill it in on sheets of their own, which an upload does not read."""
	from openpyxl import Workbook

	frappe.has_permission("Project Activity Plan", "read", throw=True)
	doc = frappe.get_doc("Project Activity Plan", name) if name else None
	if doc:
		doc.check_permission("read")
	book = Workbook()
	rows = sorted(doc.activities, key=lambda r: r.idx) if doc else []
	_schedule_sheet(book.active, [[row.get(field) for field, _heading in EXCEL_COLUMNS] for row in rows])
	if not doc:
		_example_sheet(book)
		_how_to_sheet(book)
	out = io.BytesIO()
	book.save(out)
	frappe.response["filename"] = f"{name or _('Activity Schedule Template')}.xlsx"
	frappe.response["filecontent"] = out.getvalue()
	frappe.response["type"] = "binary"


def _schedule_sheet(sheet, rows):
	from openpyxl.styles import Font
	from openpyxl.worksheet.datavalidation import DataValidation

	sheet.title = "Activity Schedule"
	sheet.append([heading for _field, heading in EXCEL_COLUMNS])
	for row in rows:
		sheet.append(row)
	for cell in sheet[1]:
		cell.font = Font(bold=True)
	for column, width in zip("ABCDEFGH", (6, 14, 60, 10, 12, 12, 24, 16)):
		sheet.column_dimensions[column].width = width
	sheet.freeze_panes = "A2"
	last = len(rows) + 500
	for at in range(2, last + 1):
		sheet[f"E{at}"].number_format = sheet[f"F{at}"].number_format = "DD/MM/YYYY"
	rule = DataValidation(type="list", formula1='"' + ",".join(RESPONSIBILITIES) + '"', allow_blank=True)
	rule.add(f"H2:H{last}")
	sheet.add_data_validation(rule)


def _example_sheet(book):
	from openpyxl.styles import Font

	sheet = book.create_sheet("Example")
	sheet.append([*[heading for _field, heading in EXCEL_COLUMNS], "Becomes"])
	for row in EXAMPLE_ROWS:
		sheet.append(row)
	for cell in sheet[1]:
		cell.font = Font(bold=True)
	for at in range(2, len(EXAMPLE_ROWS) + 2):
		sheet[f"E{at}"].number_format = "DD/MM/YYYY"
	for column, width in zip("ABCDEFGHI", (6, 14, 34, 10, 12, 12, 24, 16, 14)):
		sheet.column_dimensions[column].width = width
	sheet.freeze_panes = "A2"


def _how_to_sheet(book):
	from openpyxl.styles import Alignment, Font

	sheet = book.create_sheet("How to Fill")
	rows = (
		(_("Column"), _("What to enter")),
		("ID", _("A unique whole number for each row: 1, 2, 3.")),
		("Group Task ID", _("The ID of the row this one sits under. Leave it blank for a milestone.")),
		("Task Name", _("The name of the milestone, group task or subtask. A row without a name is left out.")),
		("Duration", _("Working days, Monday to Friday: 7, 7 days or 2 wks. Leave it blank on a row with others under it.")),
		("Start", _("A date, only where a row has no predecessor, usually just the first row. Without one, a row starts with the group above it, or on the project's Expected Start Date.")),
		("Finish", _("Leave it blank. The system works it out.")),
		("Predecessors", _("IDs: 6 (after 6 finishes), 6SS (starts with 6), 7FS+2 days (2 working days after 7 finishes), 25,28 (after both).")),
		("Responsibility", _("{0}. Blank or anything else becomes {1}.").format(", ".join(RESPONSIBILITIES), RESPONSIBILITIES[0])),
		(None, None),
		(_("Dates"), _("Day first, such as 21/03/2027, or real Excel dates.")),
		(_("What each row becomes"), _("A row with no Group Task ID is a milestone, a row with others under it is a group task, and the rest are subtasks. If the whole plan sits under one top row, that row is a heading and the rows under it are the milestones.")),
		(_("Uploading"), _("On a draft Activity Plan: Schedule > Upload from Excel, then Save. It replaces the plan's whole schedule. Only the Activity Schedule sheet is read.")),
	)
	for row in rows:
		sheet.append(row)
	for cell in sheet[1]:
		cell.font = Font(bold=True)
	for line in sheet.iter_rows():
		line[0].alignment = Alignment(vertical="top")
		line[1].alignment = Alignment(wrap_text=True, vertical="top")
	sheet.column_dimensions["A"].width = 24
	sheet.column_dimensions["B"].width = 100


@frappe.whitelist()
def read_schedule(filename: str, content: str) -> dict:
	"""The rows of an uploaded schedule, from the sheet whose heading row names the task and its duration or start:
	the workbook given out here, or a scheduling tool's export. A row's level is its Level or Outline Level column, else
	the depth of its WBS, else how far its name is indented. A task's dates and predecessors are read as such tools
	write them: 7 days, Fri 21/03/25, 25FS+2 days."""
	frappe.has_permission("Project Activity Plan", "create", throw=True)
	for _sheet, rows in estimate._read_sheets(filename, base64.b64decode(content.split(",", 1)[-1])):
		for at, row in enumerate(rows):
			columns = {HEADINGS[_heading_key(value)]: i for i, value in reversed(list(enumerate(row))) if _heading_key(value) in HEADINGS}
			if "subject" in columns and ("duration" in columns or "start_date" in columns):
				found = _schedule_rows(rows[at + 1 :], columns)
				return {"rows": found, "errors": [] if found else [_("The file's heading row has no rows of tasks under it.")]}
	return {"rows": [], "errors": [_("No schedule found. A sheet needs a heading row naming Task Name and Duration or Start, as in the Excel file downloaded from here.")]}


def _schedule_rows(rows, columns) -> list:
	def cell(row, field):
		at = columns.get(field)
		return row[at] if at is not None and at < len(row) else None

	out = []
	for row in rows:
		name = cell(row, "subject")
		subject = str(name).strip() if name not in (None, "") else ""
		if not subject:
			continue
		out.append(
			{
				"row_id": cint(_number_text(cell(row, "row_id"))), "subject": subject, "outline_level": _level(row, name, cell),
				"duration": _duration(cell(row, "duration")), "start_date": _schedule_date(cell(row, "start_date")),
				"end_date": _schedule_date(cell(row, "end_date")), "predecessors": _number_text(cell(row, "predecessors")),
				"responsibility": next((r for r in RESPONSIBILITIES if r.lower() == str(cell(row, "responsibility") or "").strip().lower()), RESPONSIBILITIES[0]),
			}
		)
	# an export says a row's level, not its group task: the row above it at a lesser level
	for place, row in enumerate(out):
		row["row_id"] = row["row_id"] or place + 1
	if "parent_row" in columns:
		for row, raw in zip(out, (r for r in rows if str(cell(r, "subject") or "").strip())):
			row["parent_row"] = cint(_number_text(cell(raw, "parent_row")))
	else:
		lowest = min((row["outline_level"] for row in out), default=0)
		for row, parent in zip(out, calc.outline_parents([row["outline_level"] for row in out])):
			row["outline_level"] -= lowest
			row["parent_row"] = out[parent]["row_id"] if parent is not None else 0
	return out


def _level(row, name, cell) -> int:
	level = cell(row, "outline_level")
	if level not in (None, ""):
		return cint(_number_text(level))
	wbs = str(cell(row, "wbs") or "").strip().strip(".")
	if wbs:
		return wbs.count(".")
	return (len(str(name)) - len(str(name).lstrip())) // 3


def _heading_key(value) -> str:
	return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def _number_text(value) -> str:
	"""A cell as text, a number as Excel holds one (25.0) as 25."""
	if isinstance(value, float) and value == int(value):
		value = int(value)
	return str(value).strip() if value not in (None, "") else ""


def _duration(value) -> int:
	"""Working days from a cell as scheduling tools write it: 7 days, 1 day, 14d, 2 wks, 7."""
	found = re.match(r"\s*(\d+(?:\.\d+)?)\s*(w)?", str(value or "").lower())
	return round(float(found.group(1)) * (5 if found.group(2) else 1)) if found else 0


def _schedule_date(value):
	"""A date from a cell: a date, an Excel number, or text such as Fri 21/03/25. None when it reads as neither."""
	if isinstance(value, (datetime, date)):
		return getdate(value)
	if isinstance(value, (int, float)):
		return (datetime(1899, 12, 30) + timedelta(days=value)).date() if value else None
	text = re.sub(r"\s+\d{1,2}:\d{2}.*$", "", re.sub(r"^[A-Za-z]{3,9},?\s+(?=\d)", "", str(value or "").strip()))
	for pattern in DATE_FORMATS:
		try:
			return datetime.strptime(text, pattern).date()
		except ValueError:
			continue
	return None


# ------------------------------------------------------------------ loading a schedule into a plan
@frappe.whitelist()
def load_phases(project: str, project_template: str | None = None) -> dict:
	"""A schedule for a new plan: from a Project Template when one is picked, else from the project's budget, a milestone
	for each of its stages with the goods each buys. A project whose budget names no stage yet takes its own tasks (for
	example those ERPNext created from the project's template), else the stages in its BOQ. source: where it came from."""
	frappe.has_permission("Project Activity Plan", "create", throw=True)
	frappe.get_doc("Project", project).check_permission("read")
	if project_template:
		return _from_template(project, project_template)
	for source in (_from_budget, _from_project, _from_boq):
		loaded = source(project)
		if loaded["phases"]:
			break
	return loaded


@frappe.whitelist()
def unplaced_budget_stages(project: str, milestones=None) -> list:
	"""The budget stages a request per milestone would not reach, given this plan's milestones."""
	frappe.has_permission("Project Activity Plan", "read", throw=True)
	frappe.get_doc("Project", project).check_permission("read")
	return budget_engine.unplaced_stages(project, set(frappe.parse_json(milestones) or []))


def _outline(tasks, depends) -> list:
	"""Schedule rows for tasks ({name, parent, ...the row's fields}) in their tree, each naming its group task; a
	task's predecessors are those it depends on other than the tasks under it."""
	by_name = {t["name"]: t for t in tasks}
	under = {}
	for t in tasks:
		under.setdefault(t["parent"] if t["parent"] in by_name else None, []).append(t)
	rows, ids = [], {}

	def walk(parent, level):
		for t in under.get(parent, []):
			ids[t["name"]] = len(rows) + 1
			rows.append({"row_id": ids[t["name"]], "parent_row": ids.get(parent, 0), "outline_level": level, **{k: v for k, v in t.items() if k not in ("name", "parent")}})
			rows[-1]["_name"] = t["name"]
			walk(t["name"], level + 1)

	walk(None, 0)
	for row in rows:
		name = row.pop("_name")
		row["predecessors"] = ",".join(str(ids[d]) for d in depends.get(name, []) if d in ids and by_name[d]["parent"] != name)
	return rows


def _from_template(project, template):
	start = getdate(frappe.db.get_value("Project", project, "expected_start_date") or nowdate())
	tasks = [frappe.get_doc("Task", row.task) for row in frappe.get_doc("Project Template", template).tasks]
	by_name = {t.name: t for t in tasks}
	phases, rows = [], []
	for t in tasks:
		begin = add_days(start, int(t.start or 0))
		end = add_days(begin, max(int(t.duration or 0), 0))
		top = t.parent_task not in by_name
		name = ensure_milestone(t.type or t.subject) if top else t.subject
		if top:
			phases.append({"phase_name": name, "planned_start": begin, "planned_end": end, "weight": t.task_weight})
		rows.append(
			{"name": t.name, "parent": t.parent_task, "subject": name, "start_date": begin, "end_date": end, "task_weight": None if top else t.task_weight}
		)
	activities = _outline(rows, {t.name: [d.task for d in t.depends_on] for t in tasks})
	_fit_phases(phases, activities)
	return {"phases": phases, "activities": activities, "source": _("Project Template {0}").format(template)}


def _from_project(project, stages=None):
	"""The schedule as the project's own tasks have it: its milestones, the top-level group tasks, with all under them.
	stages: the milestones to have instead, in their order, each the project's task of that milestone with all under it
	where it has one, else a new one."""
	tasks = frappe.get_all(
		"Task",
		filters={"project": project, "status": ("!=", "Cancelled")},
		fields=["name", "subject", "type", "parent_task", "is_group", "exp_start_date", "exp_end_date", "task_weight", "description"],
		order_by="exp_start_date asc, lft asc",
	)
	tasks = [t for t in tasks if t.parent_task or t.is_group]
	if stages is not None:
		tasks = _of_stages(tasks, stages)
	phases, rows = [], []
	for t in tasks:
		top = not t.parent_task
		task = None if t.new else t.name
		name = ensure_milestone(t.type or t.subject) if top else t.subject
		if top:
			phases.append(
				{
					"phase": task, "phase_name": name, "planned_start": _date(t.exp_start_date), "planned_end": _date(t.exp_end_date),
					"weight": t.task_weight, "description": strip_html(t.description or ""),
				}
			)
		rows.append(
			{
				"name": t.name, "parent": t.parent_task, "task": task, "subject": name, "start_date": _date(t.exp_start_date),
				"end_date": _date(t.exp_end_date), "task_weight": None if top else t.task_weight,
			}
		)
	depends = {}
	known = [t.name for t in tasks if not t.new]
	for d in frappe.get_all("Task Depends On", filters={"parent": ("in", known or [""])}, fields=["parent", "task"]):
		depends.setdefault(d.parent, []).append(d.task)
	activities = _outline(rows, depends)
	_fit_phases(phases, activities)
	return {"phases": phases, "activities": activities, "source": _("the project's tasks")}


def _of_stages(tasks, stages) -> list:
	"""The tasks for the given milestones, in their order: for each, the project's milestone task of that name and all
	under it, or a new milestone where the project has none. Its other milestones are left out."""
	milestones, under = {}, defaultdict(list)
	for t in tasks:
		if t.parent_task:
			under[t.parent_task].append(t)
		else:
			milestones.setdefault(t.type or t.subject, t)
	chosen, below = [], []

	def take(name):
		for t in under.get(name, []):
			below.append(t)
			take(t.name)

	for stage in stages:
		t = milestones.get(stage)
		if t:
			take(t.name)
		chosen.append(t or frappe._dict(name=f"new:{stage}", new=1, subject=stage, type=stage, is_group=1))
	return chosen + below


def _from_boq(project):
	"""One milestone per stage in the BOQ, in the order the stages first appear, and per stage the
	BOQ items with their quantities added up."""
	boq = frappe.db.get_value("Project", project, "muhick_boq") or frappe.db.get_value(
		"Project BOQ", {"project": project, "docstatus": ("<", 2)}, "name", order_by="creation desc"
	)
	needs = {}
	for row in frappe.get_all(
		"Project BOQ Item",
		filters={"parent": boq or "", "milestone": ("is", "set"), "item_code": ("is", "set")},
		fields=["milestone", "item_code", "qty"],
		order_by="idx asc",
	):
		needs[(row.milestone, row.item_code)] = needs.get((row.milestone, row.item_code), 0) + flt(row.qty)
	stages = list(dict.fromkeys(stage for stage, _item in needs))
	phases = [{"phase_name": stage} for stage in stages]
	activities = [{"row_id": i, "outline_level": 0, "subject": stage} for i, stage in enumerate(stages, 1)]
	_fit_phases(phases, activities)
	items = [{"phase_name": stage, "item_code": item, "qty": qty} for (stage, item), qty in needs.items()]
	return {"phases": phases, "activities": activities, "items": items, "source": _("BOQ {0}").format(boq)}


def _from_budget(project):
	"""A milestone for each stage the project's budget names, in the order its tabs and their lines first name them, with
	the project's task of that milestone and all under it where it has one; and the goods each stage buys, on the Local
	or the Import Procurement tab as the budget buys them."""
	budget = _project_budget(project)
	lines = _budget_lines(budget.name) if budget else []
	stages = list(dict.fromkeys(line.stage for line in lines))
	if not stages:
		return {"phases": [], "activities": []}
	loaded = _from_project(project, stages)
	currency = frappe.get_cached_value("Company", budget.company, "default_currency")
	for table, rows in _budget_goods(lines, currency, lambda line: line.stage).items():
		loaded[table] = sorted(rows.values(), key=lambda row: stages.index(row["phase_name"]))
	loaded["source"] = _("budget {0}").format(budget.name)
	return loaded


def _project_budget(project):
	"""The project's budget: the approved one, else the draft."""
	return frappe.db.get_value(
		"Project Budget", {"project": project, "docstatus": ("<", 2)}, ["name", "company"], as_dict=True, order_by="docstatus desc, creation desc"
	)


def _budget_lines(budget) -> list:
	"""A budget's lines that name a stage, in the order of its tabs and their lines."""
	tables = [*estimate.ESTIMATE_TABLES, "tax_lines"]
	lines = frappe.get_all(
		"Project Budget Line",
		filters={"parent": budget, "parenttype": "Project Budget", "parentfield": ("in", tables), "stage": ("is", "set")},
		fields=[
			"parentfield", "idx", "stage", "phase", "item_code", "description", "qty", "people", "uom", "contract_percent", "currency",
			"procurement_type", "supplier", "brand", "cost_code", "required_by_date", "lead_time_days",
		],
	)
	lines.sort(key=lambda line: (tables.index(line.parentfield), line.idx))
	return lines


def _budget_works(lines, place) -> dict:
	"""{(milestone, name): work} for the subcontracted works of a budget's lines, those under a cost code of the Subcontract
	category, in the milestone place(line) gives (none: left out): named by the first line of the description, with the
	supplier a line names as the proposed subcontractor and the longest lead time a line gives."""
	codes = set(frappe.get_all("Cost Code", filters={"cost_category": "Subcontract"}, pluck="name"))
	works = {}
	for line in lines:
		milestone = place(line)
		if not milestone or line.cost_code not in codes:
			continue
		scope = strip_html(line.description or "").strip()
		name = (scope.splitlines() or [""])[0].strip()[:140] or _("Subcontracted Works")
		work = works.setdefault(
			(milestone, _plain_name(name)), {"phase_name": milestone, "activity": name, "scope": scope or name, "subcontractor": None, "lead_time_days": 0}
		)
		work["subcontractor"] = work["subcontractor"] or line.supplier
		work["lead_time_days"] = max(work["lead_time_days"], cint(line.lead_time_days))
	return works


def _budget_goods(lines, currency, place) -> dict:
	"""{tab: {(milestone, item): row}} for the goods a budget's lines buy, in the milestone place(line) gives (none: left
	out): imported when the budget buys them abroad, in the item's stock unit, needed on site by the first date a line
	gives (else when the milestone starts) and ordered the longest lead time a line gives ahead, else the item's own; from
	the supplier the first line naming one gives, which is where it comes from, and of the brand the first line naming one
	gives, else the item's. What comes from stock, or is no purchase, is left out."""
	tabs = {table: {} for table in ITEM_TABLES}
	for line in lines:
		milestone = place(line)
		if not milestone or line.parentfield not in estimate.GOODS_TABLES or not line.item_code or line.procurement_type in ("From Stock", "Not Applicable"):
			continue
		qty = budget_engine.in_stock_unit(line.item_code, calc.budget_line_quantity(line.qty, line.people, line.contract_percent), line.uom)
		if qty <= 0:
			continue
		table = "import_items" if estimate.is_imported(line, currency) else "items"
		row = tabs[table].get((milestone, line.item_code))
		if not row:
			item = frappe.get_cached_value("Item", line.item_code, ["item_name", "stock_uom", "lead_time_days", "brand"], as_dict=True) or frappe._dict()
			row = tabs[table][(milestone, line.item_code)] = {
				"phase_name": milestone, "item_code": line.item_code, "item_name": item.item_name, "uom": item.stock_uom, "qty": 0,
				"required_by": None, "lead_time_days": 0, "own_lead_time": cint(item.lead_time_days), "supplier": None, "brand": None,
				"own_brand": item.brand,
			}
		row["qty"] += qty
		row["supplier"] = row["supplier"] or line.supplier
		row["brand"] = row["brand"] or line.brand
		if line.required_by_date and (not row["required_by"] or getdate(line.required_by_date) < getdate(row["required_by"])):
			row["required_by"] = getdate(line.required_by_date)
		row["lead_time_days"] = max(row["lead_time_days"], cint(line.lead_time_days))
	for rows in tabs.values():
		for row in rows.values():
			row["follows_schedule"] = 0 if row["required_by"] else 1
			own = row.pop("own_lead_time")
			row["lead_time_days"] = row["lead_time_days"] or own or None
			own_brand = row.pop("own_brand")
			row["brand"] = row["brand"] or own_brand
			row.update(_supplier_details(row["supplier"]))
	return tabs


def _supplier_details(supplier) -> dict:
	"""A plan row's supplier name, and its country as where the goods come from (set here for rows added on saving,
	which come after the form's own fetching)."""
	found = (frappe.get_cached_value("Supplier", supplier, ["supplier_name", "country"], as_dict=True) if supplier else None) or frappe._dict()
	return {"supplier_name": found.supplier_name, "country_of_origin": found.country}


def _fit_phases(phases, activities):
	"""Give undated rows a date, until the schedule is worked out on saving."""
	today_date = getdate(nowdate())
	for a in activities:
		a["start_date"] = a.get("start_date") or today_date
		a["end_date"] = a.get("end_date") or a["start_date"]
	for p in phases:
		p["planned_start"] = p.get("planned_start") or today_date
		p["planned_end"] = p.get("planned_end") or p["planned_start"]


def _date(value):
	return getdate(value) if value else None


@frappe.whitelist()
def make_revision(source_name: str):
	"""A new draft plan with the approved schedule, milestones and items, ready to be changed. Tasks added by hand under
	its milestones since come in under them."""
	source = frappe.get_doc("Project Activity Plan", source_name)
	source.check_permission("read")
	if source.docstatus != 1 or not source.is_current:
		frappe.throw(_("Only the current approved plan can be revised."))
	doc = frappe.new_doc("Project Activity Plan")
	doc.update({"project": source.project, "company": source.company, "revision_of": source.name})
	for p in source.phases:
		doc.append(
			"phases",
			{
				**{f: p.get(f) for f in ("phase", "phase_name", "planned_start", "planned_end", "weight", "planned_valuation", "planned_claim_date", "is_billing_milestone", "description")},
				"previous_start": p.planned_start,
				"previous_end": p.planned_end,
			},
		)
	rows = [{f: row.get(f) for f in SCHEDULE_FIELDS} for row in sorted(source.activities, key=lambda r: r.idx)]
	milestones = {p.phase: p.phase_name for p in source.phases if p.phase}
	others = frappe.get_all(
		"Task",
		filters={
			"project": source.project, "parent_task": ("in", list(milestones) or [""]), "status": ("!=", "Cancelled"),
			"name": ("not in", [row["task"] for row in rows if row["task"]] or [""]),
		},
		fields=["name", "subject", "parent_task", "exp_start_date", "exp_end_date", "task_weight"],
		order_by="exp_start_date asc, lft asc",
	)
	for t in others:
		name = milestones[t.parent_task]
		last = max(i for i, row in enumerate(rows) if row["phase_name"] == name)
		group = next(row for row in rows if row["phase_name"] == name)
		rows.insert(
			last + 1,
			{
				"task": t.name, "subject": t.subject, "parent_row": group["row_id"], "phase_name": name, "start_date": _date(t.exp_start_date),
				"end_date": _date(t.exp_end_date), "task_weight": t.task_weight, "responsibility": RESPONSIBILITIES[0],
			},
		)
	for row in rows:
		doc.append("activities", row)
	for table in ITEM_TABLES:
		for item in source.get(table):
			doc.append(table, {f: item.get(f) for f in ITEM_FIELDS})
	for row in source.subcontracts:
		doc.append("subcontracts", {f: row.get(f) for f in SUBCONTRACT_FIELDS})
	return doc


def plan_items(plan):
	"""Every item an activity plan lists, local and imported, each with how it is bought."""
	for table, source in ITEM_SOURCES.items():
		for row in plan.get(table) or []:
			yield row, source
