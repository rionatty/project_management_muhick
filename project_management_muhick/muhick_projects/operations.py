# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""The Head of Operations' dashboard: how the open projects stand and what waits on operations. The Chief Operating
Officer sees it, and so does everyone named on its list in Muhick Settings, through a role kept to that list."""

import frappe
from frappe import _
from frappe.utils import add_days, getdate, nowdate

from project_management_muhick.setup.roles import OPERATIONS_VIEWER
from project_management_muhick.utils.common import COO, GM, user_has_any_role

VIEWERS = (COO, GM, OPERATIONS_VIEWER, "System Manager")
LIST_FIELD = "operations_dashboard_viewers"
OPEN_TASK = ("not in", ("Completed", "Cancelled"))
CACHE_SECONDS = 900


def check_viewer():
	if not user_has_any_role(*VIEWERS):
		frappe.throw(_("Only the Head of Operations and those named to see the Operations Dashboard see these figures."), frappe.PermissionError)


def cached(key, compute):
	"""A heavy figure kept for a quarter of an hour, so the dashboard opens quickly."""
	key = f"muhick_operations:{key}"
	value = frappe.cache.get_value(key)
	if value is None:
		value = compute()
		frappe.cache.set_value(key, value, expires_in_sec=CACHE_SECONDS)
	return value


# ------------------------------------------------------------------ who sees it
def listed() -> set:
	"""Who Muhick Settings names to see the dashboard."""
	return set(frappe.get_all("User Group Member", filters={"parenttype": "Muhick Settings", "parentfield": LIST_FIELD}, pluck="user"))


def keep_viewer_role(doc, method=None):
	"""User validate: someone on the list holds the dashboard's role and nobody else does. A user's role profiles take
	away any other role each time the user is saved, so the role is set here, after them."""
	if doc.name in ("Administrator", "Guest"):
		return
	wanted = bool(doc.enabled) and doc.user_type == "System User" and doc.name in listed()
	held = any(row.role == OPERATIONS_VIEWER for row in doc.get("roles") or [])
	if wanted and not held:
		doc.append("roles", {"role": OPERATIONS_VIEWER})
	elif held and not wanted:
		doc.set("roles", [row for row in doc.roles if row.role != OPERATIONS_VIEWER])


def sync_viewers():
	"""Muhick Settings on_update: those added to the list gain the dashboard's role, those taken off lose it."""
	holding = set(frappe.get_all("Has Role", filters={"role": OPERATIONS_VIEWER, "parenttype": "User"}, pluck="parent"))
	for user in sorted((listed() ^ holding) - {"Administrator", "Guest"}):
		if frappe.db.exists("User", user):
			doc = frappe.get_doc("User", user)
			doc.flags.ignore_permissions = True
			doc.save()


# ------------------------------------------------------------------ the number cards
def _week_start():
	today = getdate(nowdate())
	return add_days(today, -today.weekday())


def _open_projects(company) -> list:
	return frappe.get_all("Project", filters={"company": company, "status": "Open"}, pluck="name")


def _projects_in_red(company) -> int:
	from project_management_muhick.muhick_projects.report.project_health import project_health

	return cached(f"red:{company}", lambda: sum(1 for row in project_health.rows(company) if row["health"] == project_health.RED))


def _milestones_overdue(company) -> int:
	"""Milestones of the open projects past their expected end and not yet completed: a milestone is a group task with no
	parent."""
	return frappe.db.count(
		"Task",
		{
			"project": ("in", _open_projects(company) or [""]),
			"is_group": 1,
			"parent_task": ("is", "not set"),
			"exp_end_date": ("<", nowdate()),
			"status": OPEN_TASK,
		},
	)


def _awaiting(doctype):
	def value(company):
		return frappe.db.count(doctype, {"company": company, "docstatus": 0, "workflow_state": ("like", "Pending%")})

	return value


def _with_operations(company) -> int:
	return frappe.db.count("Approval Turnaround Log", {"is_open": 1, "workflow_state": "Pending COO"})


def _site_reports_this_week(company) -> int:
	return frappe.db.count("Site Report", {"company": company, "docstatus": 1, "period_to": (">=", _week_start())})


# measure: (figure, where clicking the card goes, what that opens on)
CARDS = {
	"projects_running": (lambda company: len(_open_projects(company)), ("List", "Project"), lambda: {"status": "Open"}),
	"projects_in_red": (_projects_in_red, ("query-report", "Project Health"), dict),
	"milestones_overdue": (
		_milestones_overdue,
		("List", "Task"),
		lambda: {"is_group": 1, "parent_task": ["is", "not set"], "exp_end_date": ["<", nowdate()], "status": ["not in", list(OPEN_TASK[1])]},
	),
	"requests_awaiting_approval": (_awaiting("Material Request"), ("List", "Material Request"), lambda: {"workflow_state": ["like", "Pending%"]}),
	"variations_awaiting_approval": (_awaiting("Project Variation Order"), ("List", "Project Variation Order"), lambda: {"workflow_state": ["like", "Pending%"]}),
	"waiting_on_operations": (_with_operations, ("query-report", "Pending Approvals"), lambda: {"status": "Pending"}),
	"site_reports_this_week": (_site_reports_this_week, ("List", "Site Report"), lambda: {"docstatus": 1, "period_to": [">=", str(_week_start())]}),
}


@frappe.whitelist()
def card(filters=None):
	"""A number card of the Operations Dashboard: filters name the measure; clicking the card opens where it comes from."""
	check_viewer()
	filters = frappe._dict(frappe.parse_json(filters) or {})
	company = filters.company or frappe.defaults.get_user_default("Company")
	entry = CARDS.get(filters.measure)
	if not entry or not company:
		return {"value": 0, "fieldtype": "Int"}
	measure, route, options = entry
	return {"value": measure(company), "fieldtype": "Int", "route": list(route), "route_options": options()}


# ------------------------------------------------------------------ the charts
def health_rows(company) -> list:
	from project_management_muhick.muhick_projects.report.project_health import project_health

	return cached(f"health:{company}", lambda: project_health.rows(company))


def health_mix(company) -> dict:
	"""How many open projects are Green, Amber and Red."""
	from project_management_muhick.muhick_projects.report.project_health import project_health

	levels = (project_health.GREEN, project_health.AMBER, project_health.RED)
	rows = health_rows(company)
	return {
		"labels": [_(level) for level in levels],
		"datasets": [{"name": _("Projects"), "values": [sum(1 for row in rows if row["health"] == level) for level in levels]}],
	}


def progress(company) -> dict:
	"""For each open project, how far the work has gone against the time gone and the budget spent."""
	rows = health_rows(company)
	return {
		"labels": [row["project"] for row in rows],
		"datasets": [
			{"name": _("Work Done %"), "values": [row["done"] for row in rows]},
			{"name": _("Time Gone %"), "values": [row["time"] for row in rows]},
			{"name": _("Budget Spent %"), "values": [row["spent"] for row in rows]},
		],
	}
