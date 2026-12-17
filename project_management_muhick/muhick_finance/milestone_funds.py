# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""A project's funds told milestone by milestone. Money received for a project is allocated to its milestones (Milestone
Allocation, approved by the General Manager), and nothing is committed to a milestone beyond what is allocated to it and
not committed yet: an order, a cash requisition, a casual sheet, a subcontract or an expense claim is refused, or warned
of, as Muhick Settings says. What has no milestone draws on the project's allocation tied to none.

Committed counts the money that will go out: an order at its value with its taxes (a closed one, what was received or
billed), a supplier invoice with no order, a subcontract at its contract amount (once completed, what was certified), a
cash requisition at what was approved (once accounted for, what was spent), a casual sheet, an expense claim and costs
posted to the project by journal entry. Paid is what of that has gone out.

What is allocated and not yet paid out is set aside for its milestone. A project can allocate what it holds and has not
set aside yet, so allocations follow the money in the bank; and what was spent before allocations began needs no new
money to cover it, only an allocation."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, getdate

from project_management_muhick.muhick_finance import funds
from project_management_muhick.muhick_projects import budget_engine
from project_management_muhick.muhick_projects.utils import get_phases, leaving_draft
from project_management_muhick.utils import calc
from project_management_muhick.utils.common import FINANCE_ROLES, notify_roles, setting

NO_MILESTONE = ""
OFF, WARN, BLOCK = "Off", "Warn", "Block"
TOLERANCE = 0.5
# an order is not even drafted beyond its milestone's funds; the rest are checked when they go for approval
CHECKED_WHEN_DRAFTED = ("Purchase Order",)


def control() -> str:
	return setting("milestone_funds_control", BLOCK)


# ------------------------------------------------------------------ milestones
def tops(project) -> dict:
	"""{task: the milestone it sits under} for the project's tasks; a milestone is its own."""
	parent = {row.name: row.parent_task for row in frappe.get_all("Task", filters={"project": project}, fields=["name", "parent_task"])}

	def top(task):
		seen = set()
		while parent.get(task) and task not in seen:
			seen.add(task)
			task = parent[task]
		return task

	return {task: top(task) for task in parent}


def label(milestone) -> str:
	if not milestone:
		return _("no particular milestone")
	return frappe.db.get_value("Task", milestone, "subject") or milestone


def _gross(grand, net) -> float:
	"""What an amount before taxes comes to with them, as a factor of the document's totals."""
	return flt(grand) / flt(net) if flt(net) else 1.0


def _request_phases(lines) -> dict:
	"""{request line: the milestone it is for}: its own, or for a request raised before lines had one, its request's."""
	lines = tuple({line for line in lines if line})
	if not lines:
		return {}
	return dict(
		frappe.db.sql(
			"""
			select mri.name, ifnull(nullif(mri.muhick_phase, ''), mr.muhick_phase)
			from `tabMaterial Request Item` mri inner join `tabMaterial Request` mr on mr.name = mri.parent
			where mri.name in %(lines)s
			""",
			{"lines": lines},
		)
	)


# ------------------------------------------------------------------ committed and paid
def commitments(project, detail=None) -> dict:
	"""{milestone: {committed, paid}} of the project, in the company's currency. Given a list as detail, each document's
	share is added to it: {milestone, doctype, name, date, committed, paid}."""
	place = tops(project)
	out = defaultdict(lambda: frappe._dict(committed=0.0, paid=0.0))

	def add(task, committed, paid=0.0, ref=(None, None, None)):
		milestone = place.get(task, task) if task else NO_MILESTONE
		bucket = out[milestone]
		bucket.committed += flt(committed)
		bucket.paid += flt(paid)
		if detail is not None:
			doctype, name, date = ref
			detail.append(frappe._dict(milestone=milestone, doctype=doctype, name=name, date=date, committed=flt(committed), paid=flt(paid)))

	_orders(project, add)
	_direct_invoices(project, add)
	_subcontracts(project, add)
	_requisitions(project, add)
	_casual_sheets(project, add)
	_claims(project, add)
	_journal_entries(project, add)
	return out


def _orders(project, add):
	"""Approved orders, each line under the milestone of the request line it came from, with the order's taxes. Paid is the
	larger of the order's advance and what was paid on its invoices, spread over its lines."""
	lines = frappe.db.sql(
		"""
		select poi.parent as po, poi.material_request_item, poi.base_net_amount,
			greatest(ifnull(poi.billed_amt, 0), ifnull(poi.received_qty, 0) * ifnull(poi.rate, 0)) * ifnull(po.conversion_rate, 1) as used,
			po.status, po.base_grand_total, po.base_net_total, po.advance_paid, po.party_account_currency, po.company, po.conversion_rate,
			po.transaction_date
		from `tabPurchase Order Item` poi
		inner join `tabPurchase Order` po on po.name = poi.parent
		where po.docstatus = 1 and poi.project = %(project)s
		""",
		{"project": project},
		as_dict=True,
	)
	if not lines:
		return
	phases = _request_phases(line.material_request_item for line in lines)
	paid_on_invoices = _paid_on_order_invoices({line.po for line in lines})
	for line in lines:
		committed = (flt(line.used) if line.status == "Closed" else flt(line.base_net_amount)) * _gross(line.base_grand_total, line.base_net_total)
		advance = budget_engine.in_company_currency(line.advance_paid, line.party_account_currency, line.company, line.conversion_rate)
		paid = max(advance, paid_on_invoices.get(line.po, 0.0))
		share = min(paid / flt(line.base_grand_total), 1.0) if flt(line.base_grand_total) > 0 else 0.0
		add(phases.get(line.material_request_item), committed, committed * share, ("Purchase Order", line.po, line.transaction_date))


def _paid_on_order_invoices(orders) -> dict:
	"""{order: what was paid on its invoices, with taxes}."""
	paid = defaultdict(float)
	for row in frappe.db.sql(
		"""
		select pii.purchase_order as po, pii.base_net_amount, pi.base_grand_total, pi.base_net_total, pi.company,
			pi.party_account_currency, pi.grand_total, pi.rounded_total, pi.base_rounded_total, pi.outstanding_amount
		from `tabPurchase Invoice Item` pii
		inner join `tabPurchase Invoice` pi on pi.name = pii.parent
		where pi.docstatus = 1 and pi.is_return = 0 and pii.purchase_order in %(orders)s
		""",
		{"orders": tuple(orders)},
		as_dict=True,
	):
		share = calc.paid_share(budget_engine.party_total(row), row.outstanding_amount)
		paid[row.po] += flt(row.base_net_amount) * _gross(row.base_grand_total, row.base_net_total) * share
	return paid


def _direct_invoices(project, add):
	"""Supplier invoices with no order and no subcontract behind them, tied to no milestone."""
	for row in frappe.db.sql(
		"""
		select pi.name, pi.posting_date, sum(pii.base_net_amount) as net, pi.base_grand_total, pi.base_net_total, pi.company,
			pi.party_account_currency, pi.grand_total, pi.rounded_total, pi.base_rounded_total, pi.outstanding_amount
		from `tabPurchase Invoice Item` pii
		inner join `tabPurchase Invoice` pi on pi.name = pii.parent
		where pi.docstatus = 1 and pii.project = %(project)s and ifnull(pii.purchase_order, '') = ''
			and ifnull(pi.muhick_subcontract_agreement, '') = ''
		group by pi.name
		""",
		{"project": project},
		as_dict=True,
	):
		committed = flt(row.net) * _gross(row.base_grand_total, row.base_net_total)
		paid = committed * calc.paid_share(budget_engine.party_total(row), row.outstanding_amount)
		add(NO_MILESTONE, committed, paid, ("Purchase Invoice", row.name, row.posting_date))


def _subcontracts(project, add):
	"""Approved subcontracts, spread over their payment milestones (else the milestone of their request for quotation);
	paid as their invoices are, with any advance not yet recovered."""
	agreements = frappe.get_all(
		"Subcontract Agreement",
		filters={"project": project, "docstatus": 1},
		fields=["name", "status", "contract_amount", "certified_to_date", "advance_paid", "advance_recovered", "subcontract_rfq", "agreement_date"],
	)
	if not agreements:
		return
	names = [agreement.name for agreement in agreements]
	rows = defaultdict(list)
	for row in frappe.get_all("Subcontract Agreement Milestone", filters={"parent": ("in", names)}, fields=["parent", "phase", "amount"]):
		rows[row.parent].append(row)
	requests = [agreement.subcontract_rfq for agreement in agreements if agreement.subcontract_rfq]
	rfq_phase = dict(frappe.get_all("Subcontract RFQ", filters={"name": ("in", requests or [""])}, fields=["name", "phase"], as_list=True))
	paid = defaultdict(float)
	for row in frappe.get_all(
		"Purchase Invoice",
		filters={"muhick_subcontract_agreement": ("in", names), "docstatus": 1},
		fields=[
			"muhick_subcontract_agreement as agreement", "company", "party_account_currency", "grand_total", "rounded_total",
			"base_grand_total", "base_rounded_total", "outstanding_amount",
		],
	):
		total = flt(row.base_rounded_total) or flt(row.base_grand_total)
		paid[row.agreement] += total * calc.paid_share(budget_engine.party_total(row), row.outstanding_amount)
	for agreement in agreements:
		committed = flt(agreement.certified_to_date) if agreement.status == "Completed" else flt(agreement.contract_amount)
		spent = paid[agreement.name] + max(flt(agreement.advance_paid) - flt(agreement.advance_recovered), 0)
		share = min(spent / committed, 1.0) if committed > 0 else 0.0
		for phase, portion in _spread(committed, rows[agreement.name], rfq_phase.get(agreement.subcontract_rfq)):
			add(phase, portion, portion * share, ("Subcontract Agreement", agreement.name, agreement.agreement_date))


def _spread(amount, rows, fallback=None) -> list:
	"""An amount spread over payment milestones in proportion to theirs, else all on the fallback milestone."""
	parts = [(row.phase, flt(row.amount)) for row in rows if flt(row.amount)]
	if not parts:
		return [(fallback, flt(amount))]
	weight = sum(part for _phase, part in parts)
	return [(phase, flt(amount) * part / weight) for phase, part in parts]


def _requisitions(project, add):
	"""Cash requisitions at what was approved, paid as issued less returned; once accounted for, at what was spent."""
	requisitions = frappe.get_all(
		"Project Requisition",
		filters={"project": project, "docstatus": 1, "status": ("not in", ("Rejected", "Cancelled"))},
		fields=["name", "phase", "status", "total_amount", "amount_issued", "returned_amount", "requisition_date"],
	)
	accounted = [row.name for row in requisitions if row.status in ("Accounted", "Closed")]
	spent = defaultdict(float)
	if accounted:
		for row in frappe.get_all("Project Requisition Expense", filters={"parent": ("in", accounted)}, fields=["parent", "amount"]):
			spent[row.parent] += flt(row.amount)
	for row in requisitions:
		ref = ("Project Requisition", row.name, row.requisition_date)
		if row.name in accounted:
			add(row.phase, spent[row.name], spent[row.name], ref)
		else:
			add(row.phase, row.total_amount, max(flt(row.amount_issued) - flt(row.returned_amount), 0), ref)


def _casual_sheets(project, add):
	for row in frappe.get_all(
		"Casual Sheet", filters={"project": project, "docstatus": 1}, fields=["name", "phase", "status", "total_amount", "paid_amount", "period_to"]
	):
		paid = flt(row.paid_amount) or (flt(row.total_amount) if row.status == "Paid" else 0)
		add(row.phase, row.total_amount, paid, ("Casual Sheet", row.name, row.period_to))


def _claims(project, add):
	for row in frappe.get_all(
		"Reimbursement Claim", filters={"project": project, "docstatus": 1}, fields=["name", "status", "total_amount", "posting_date"]
	):
		add(NO_MILESTONE, row.total_amount, row.total_amount if row.status == "Paid" else 0, ("Reimbursement Claim", row.name, row.posting_date))


def _journal_entries(project, add):
	"""Costs posted to the project by journal entry (payroll, insurance, accruals), as the budget counts them."""
	position = defaultdict(budget_engine._empty)
	budget_engine._journal_costs(project, position)
	for bucket in position.values():
		add(NO_MILESTONE, bucket["committed"], bucket["paid"], ("Journal Entry", None, None))


# ------------------------------------------------------------------ allocated and the position
def allocations(project, exclude=None) -> dict:
	"""{milestone: allocated} by the approved Milestone Allocations of the project."""
	out = defaultdict(float)
	for milestone, amount in frappe.db.sql(
		"""
		select line.milestone, sum(line.amount) from `tabMilestone Allocation Line` line
		inner join `tabMilestone Allocation` allocation on allocation.name = line.parent
		where allocation.docstatus = 1 and allocation.project = %(project)s and allocation.name != %(exclude)s
		group by line.milestone
		""",
		{"project": project, "exclude": exclude or ""},
	):
		out[milestone or NO_MILESTONE] += flt(amount)
	return out


def statement(project, milestone=None) -> list:
	"""The project's milestone funds document by document, in each milestone's order and then by date: what each allocation
	gave and what each document committed and paid. With a milestone, that one alone."""
	detail = []
	commitments(project, detail)
	for row in frappe.db.sql(
		"""
		select line.milestone, allocation.name, allocation.allocation_date, line.amount from `tabMilestone Allocation Line` line
		inner join `tabMilestone Allocation` allocation on allocation.name = line.parent
		where allocation.docstatus = 1 and allocation.project = %(project)s
		""",
		{"project": project},
		as_dict=True,
	):
		detail.append(
			frappe._dict(milestone=row.milestone or NO_MILESTONE, doctype="Milestone Allocation", name=row.name, date=row.allocation_date, allocated=flt(row.amount))
		)
	if milestone is not None:
		detail = [row for row in detail if row.milestone == milestone]
	order = {name: idx for idx, name in enumerate(phase.name for phase in get_phases(project, ("name",)))}
	return sorted(
		(row for row in detail if row.get("allocated") or row.get("committed") or row.get("paid")),
		key=lambda row: (order.get(row.milestone, len(order) + (row.milestone == NO_MILESTONE)), getdate(row.date) if row.date else getdate("2099-12-31"), row.doctype != "Milestone Allocation"),
	)


def budgets(project) -> dict:
	"""{milestone: what the approved budget places in it}."""
	budget = budget_engine.get_approved_budget(project)
	if not budget:
		return {}
	place = budget_engine.line_places(project)
	out = defaultdict(float)
	for line in frappe.get_all("Project Budget Line", filters={"parent": budget, "parenttype": "Project Budget"}, fields=["stage", "phase", "amount"]):
		out[place(line) or NO_MILESTONE] += flt(line.amount)
	return out


def free_to_commit(project) -> dict:
	"""{milestone: allocated less committed}."""
	allocated, committed = allocations(project), commitments(project)
	return {milestone: flt(allocated.get(milestone)) - flt(committed[milestone].committed if milestone in committed else 0) for milestone in {*allocated, *committed}}


def position(project, company=None, cash=None, exclude=None) -> frappe._dict:
	"""The project's funds: the cash it holds; per milestone (in schedule order, then any other, then none) what is
	budgeted, allocated, committed, free to commit, paid and set aside; and what it holds that is not set aside yet."""
	if cash is None:
		company = company or frappe.db.get_value("Project", project, "company")
		cash = flt(funds.positions(company, pooled=True)[project].available)
	allocated, committed, budget = allocations(project, exclude), commitments(project), budgets(project)
	order = [phase.name for phase in get_phases(project, ("name",))]
	others = sorted({*allocated, *committed, *budget} - {*order, NO_MILESTONE})
	milestones = {}
	for milestone in [*order, *others, NO_MILESTONE]:
		spent = committed.get(milestone) or frappe._dict(committed=0.0, paid=0.0)
		given = flt(allocated.get(milestone))
		milestones[milestone] = frappe._dict(
			budget=flt(budget.get(milestone)),
			allocated=given,
			committed=flt(spent.committed),
			paid=flt(spent.paid),
			free=given - flt(spent.committed),
			set_aside=max(given - flt(spent.paid), 0.0),
		)
	set_aside = sum(row.set_aside for row in milestones.values())
	return frappe._dict(cash=flt(cash), milestones=milestones, set_aside=set_aside, unallocated=flt(cash) - set_aside)


# ------------------------------------------------------------------ the check
def needs(doc) -> dict:
	"""{project: {milestone: amount}} the document would commit, in the company's currency."""
	wanted = defaultdict(lambda: defaultdict(float))
	if doc.doctype == "Purchase Order":
		gross = _gross(doc.base_grand_total, doc.base_net_total)
		phases = _request_phases(row.get("material_request_item") for row in doc.get("items") or [])
		for row in doc.get("items") or []:
			if row.project:
				wanted[row.project][phases.get(row.get("material_request_item"))] += flt(row.base_net_amount) * gross
	elif doc.doctype == "Subcontract Agreement":
		fallback = frappe.db.get_value("Subcontract RFQ", doc.subcontract_rfq, "phase") if doc.get("subcontract_rfq") else None
		for phase, portion in _spread(doc.contract_amount, doc.get("milestones") or [], fallback):
			wanted[doc.project][phase] += portion
	elif doc.doctype in ("Project Requisition", "Casual Sheet"):
		wanted[doc.project][doc.get("phase")] += flt(doc.total_amount)
	elif doc.doctype == "Reimbursement Claim" and doc.get("project"):
		wanted[doc.project][None] += flt(doc.total_amount)
	out = {}
	for project, amounts in wanted.items():
		if not project:
			continue
		place = tops(project)
		out[project] = defaultdict(float)
		for task, amount in amounts.items():
			out[project][place.get(task, task) if task else NO_MILESTONE] += amount
	return out


def check(doc, method=None):
	"""validate: refuse, or warn of, a commitment beyond what its milestone has allocated and not committed yet."""
	mode = control()
	if mode == OFF or (doc.doctype not in CHECKED_WHEN_DRAFTED and not leaving_draft(doc)):
		return
	short = []
	for project, wanted in needs(doc).items():
		free = free_to_commit(project)
		for milestone, amount in wanted.items():
			have = flt(free.get(milestone))
			if amount > TOLERANCE and amount > have + TOLERANCE:
				short.append(
					_("{0} of {1}: {2} needed, {3} free").format(
						label(milestone), project, fmt_money(amount), fmt_money(max(have, 0))
					)
				)
	if not short:
		return
	message = _("Not enough funds are allocated for this: {0}. Allocate funds to the milestone first (Milestone Allocation).").format(
		"; ".join(short)
	)
	if mode == BLOCK:
		frappe.throw(message, title=_("Funds Not Allocated"))
	frappe.msgprint(message, title=_("Funds Not Allocated"), indicator="orange")


def tell_finance_to_allocate(payment):
	"""Money received for a project is to be allocated to its milestones."""
	if control() == OFF or payment.payment_type != "Receive" or not payment.get("project") or payment.docstatus != 1:
		return
	notify_roles(
		FINANCE_ROLES,
		_("{0} received {1} on {2}: allocate it to its milestones (Payment Entry > Allocate to Milestones).").format(
			payment.project, frappe.format_value(payment.base_received_amount, "Currency"), payment.name
		),
		doc=payment,
	)
