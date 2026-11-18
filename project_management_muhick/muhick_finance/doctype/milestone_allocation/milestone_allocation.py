# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Money a project holds, set aside for its milestones. Finance or the department prepares it, often from money just
received from the client, and the General Manager approves it; an order, a requisition or any other commitment for a
milestone is then allowed up to what the milestone has allocated and not committed yet. A line with a negative amount
takes back what a milestone has not committed, to give it to another."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, fmt_money, nowdate

from project_management_muhick.muhick_finance import milestone_funds
from project_management_muhick.muhick_projects.utils import draft_status, leaving_draft
from project_management_muhick.utils.common import FINANCE_ROLES, notify_roles, project_manager_of

NO_MILESTONE = milestone_funds.NO_MILESTONE
TOLERANCE = milestone_funds.TOLERANCE


class MilestoneAllocation(Document):
	def validate(self):
		self.company = self.company or frappe.db.get_value("Project", self.project, "company")
		self.check_receipt()
		funds = milestone_funds.position(self.project, self.company, exclude=self.name)
		self.set_lines(funds)
		self.funds_held = funds.cash
		self.set_aside = funds.set_aside
		self.unallocated = funds.unallocated
		self.total_amount = sum(flt(row.amount) for row in self.lines)
		after = self.set_aside_after(funds)
		self.unallocated_after = funds.cash - after
		if self.docstatus == 0:
			self.status = draft_status(self)
		self.check_funds(funds, after)

	def check_receipt(self):
		if not self.receipt:
			return
		payment = frappe.db.get_value("Payment Entry", self.receipt, ["payment_type", "docstatus", "project"], as_dict=True)
		if not payment or payment.docstatus != 1 or payment.payment_type != "Receive" or payment.project != self.project:
			frappe.throw(_("{0} is not money received for {1}.").format(self.receipt, self.project))

	def set_lines(self, funds):
		"""Each line on a milestone of the project (a task under one stands for it), once, with what it has before."""
		self.set("lines", [row for row in self.lines if flt(row.amount)])
		if not self.lines:
			frappe.throw(_("Enter what to allocate to at least one milestone."))
		place = milestone_funds.tops(self.project)
		seen = set()
		for idx, row in enumerate(self.lines, 1):
			row.idx = idx
			if row.milestone:
				if frappe.db.get_value("Task", row.milestone, "project") != self.project:
					frappe.throw(_("Row {0}: {1} is not a milestone of {2}.").format(idx, row.milestone, self.project))
				row.milestone = place.get(row.milestone, row.milestone)
			key = row.milestone or NO_MILESTONE
			if key in seen:
				frappe.throw(_("Row {0}: {1} is on the allocation twice.").format(idx, milestone_funds.label(key)))
			seen.add(key)
			row.milestone_name = milestone_funds.label(key)
			had = funds.milestones.get(key) or frappe._dict(budget=0.0, allocated=0.0, committed=0.0)
			row.budget, row.allocated_before, row.committed = had.budget, had.allocated, had.committed
			row.available_after = flt(had.allocated) + flt(row.amount) - flt(had.committed)
			if flt(row.amount) < 0 and row.available_after < -TOLERANCE:
				frappe.throw(
					_("Row {0}: {1} has committed {2} of the {3} allocated to it, so no more than {4} can be taken back.").format(
						idx, row.milestone_name, fmt_money(had.committed), fmt_money(had.allocated), fmt_money(max(had.allocated - had.committed, 0))
					)
				)

	def set_aside_after(self, funds) -> float:
		"""What the project's milestones would have set aside with this allocation."""
		change = {row.milestone or NO_MILESTONE: flt(row.amount) for row in self.lines}
		total = 0.0
		for key, had in funds.milestones.items():
			total += max(had.allocated + change.pop(key, 0.0) - had.paid, 0.0)
		return total + sum(max(amount, 0.0) for amount in change.values())

	def check_funds(self, funds, after):
		"""Only money the project holds is set aside. Moving funds between milestones, or covering what was spent before,
		needs none. A draft can be saved; it goes for approval, and is approved, only if the money is there."""
		if after <= funds.cash + TOLERANCE or after <= funds.set_aside + TOLERANCE:
			return
		message = _("{0} holds {1}, of which {2} is set aside for its milestones already: this would set aside {3}, {4} more than it holds.").format(
			self.project, fmt_money(funds.cash), fmt_money(funds.set_aside), fmt_money(after), fmt_money(after - funds.cash)
		)
		if leaving_draft(self):
			frappe.throw(message, title=_("Not Enough Funds"))
		frappe.msgprint(message, indicator="orange", alert=True)

	def before_submit(self):
		self.status = "Approved"

	def on_submit(self):
		given = ", ".join(f"{row.milestone_name} {fmt_money(row.amount)}" for row in self.lines)
		notify_roles(
			FINANCE_ROLES,
			_("Funds allocated to the milestones of {0}: {1}.").format(self.project, given),
			doc=self,
			extra_users=[project_manager_of(self.project)],
		)

	def on_cancel(self):
		"""Not while a milestone has committed what this allocation gave it."""
		committed = milestone_funds.commitments(self.project)
		left = milestone_funds.allocations(self.project, exclude=self.name)
		for row in self.lines:
			key = row.milestone or NO_MILESTONE
			spent = flt(committed[key].committed) if key in committed else 0.0
			if flt(row.amount) > 0 and flt(left.get(key)) < spent - TOLERANCE:
				frappe.throw(
					_("{0} has committed {1}; without this allocation it would have {2} allocated. Reduce what it has committed first.").format(
						row.milestone_name, fmt_money(spent), fmt_money(left.get(key))
					)
				)
		self.db_set("status", "Cancelled")


@frappe.whitelist()
def suggest(project: str, receipt: str | None = None) -> dict:
	"""Each milestone of the project with what it has, and what to allocate to it from the money not allocated yet (or
	the receipt, if that is less): first what milestones have committed beyond their allocation, as that holds up new
	orders, then each milestone in schedule order up to its budget."""
	frappe.get_doc("Project", project).check_permission("read")
	funds = milestone_funds.position(project)
	left = funds.unallocated
	if receipt:
		left = min(left, flt(frappe.db.get_value("Payment Entry", receipt, "base_received_amount")))
	left = max(left, 0.0)
	lines = [
		frappe._dict(milestone=key or None, budget=had.budget, allocated_before=had.allocated, committed=had.committed, amount=0.0)
		for key, had in funds.milestones.items()
	]
	for line in lines:
		give = min(max(line.committed - line.allocated_before, 0.0), left)
		line.amount += give
		left -= give
	for line in lines:
		if line.milestone:
			give = min(max(line.budget - max(line.allocated_before + line.amount, line.committed), 0.0), left)
			line.amount += give
			left -= give
	for line in lines:
		line.milestone_name = milestone_funds.label(line.milestone)
		line.available_after = line.allocated_before + line.amount - line.committed
	return {
		"cash": funds.cash,
		"set_aside": funds.set_aside,
		"unallocated": funds.unallocated,
		"lines": [line for line in lines if line.milestone or line.committed or line.allocated_before or line.amount],
	}


@frappe.whitelist()
def make_from_receipt(source_name: str):
	"""A draft allocation of money received for a project, spread as suggested."""
	payment = frappe.get_doc("Payment Entry", source_name)
	payment.check_permission("read")
	if payment.docstatus != 1 or payment.payment_type != "Receive" or not payment.get("project"):
		frappe.throw(_("Only money received for a project is allocated to its milestones."))
	doc = frappe.new_doc("Milestone Allocation")
	doc.update(
		{
			"project": payment.project,
			"company": payment.company,
			"allocation_date": nowdate(),
			"receipt": payment.name,
			"purpose": _("Money received on {0}").format(payment.name),
		}
	)
	for line in suggest(payment.project, payment.name)["lines"]:
		if flt(line.amount):
			doc.append("lines", {"milestone": line.milestone, "amount": line.amount})
	return doc
