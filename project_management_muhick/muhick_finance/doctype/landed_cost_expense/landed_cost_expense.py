# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""A landed cost and the account it is charged to. A new landed cost voucher starts with a line for each landed cost of
its company, named as the list names it, and a consignment's voucher charges each of its charges to the landed cost of
the same name."""

import frappe
from frappe import _
from frappe.model.document import Document


class LandedCostExpense(Document):
	def validate(self):
		if frappe.db.get_value("Account", self.expense_account, "is_group"):
			frappe.throw(_("{0} is a group account. Choose a ledger under it.").format(self.expense_account))


def landed_cost_expenses(company) -> list:
	"""The landed costs charged to the company's ledgers, in the order they were set up."""
	if not company:
		return []
	expenses = frappe.get_all("Landed Cost Expense", fields=["landed_cost_name", "expense_account"], order_by="creation")
	if not expenses:
		return []
	ledgers = set(
		frappe.get_all(
			"Account",
			filters={"company": company, "name": ("in", [e.expense_account for e in expenses]), "is_group": 0, "disabled": 0},
			pluck="name",
		)
	)
	return [e for e in expenses if e.expense_account in ledgers]


@frappe.whitelist()
def get_landed_cost_defaults(company: str | None = None) -> dict:
	"""What the stock add-on starts a new landed cost voucher with (it adds a line for each account it is given, named by
	account_name, and drops those left unpriced on saving): the company's landed costs, by their names, in place of the
	accounts ticked Landed Cost Account on the chart, which still serve while the list has none of the company's."""
	from stock_addon.stock_addon.doctype.landed_cost_voucher.landed_cost_voucher import (
		get_landed_cost_defaults as of_the_chart,
	)

	defaults = of_the_chart(company)
	expenses = landed_cost_expenses(company)
	if expenses:
		defaults["accounts"] = [{"name": e.expense_account, "account_name": e.landed_cost_name} for e in expenses]
	return defaults
