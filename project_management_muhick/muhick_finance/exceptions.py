# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""What needs Finance's attention, in one list: invoices held on matching or still without the supplier's invoice number,
overdue supplier invoices not on a payment plan, accountabilities overdue, guarantees running out, bid securities to
cancel, retention due back, plan lines held, approvals waiting too long, milestones short of funds, a cash shortfall
ahead, withholding tax not paid to URA, exemption certificates ending and withholding tax set-up to fix. Each says where
it is, how much, since when and what to do."""

import frappe
from frappe import _
from frappe.utils import add_days, add_to_date, date_diff, flt, get_datetime, getdate, now_datetime, nowdate

from project_management_muhick.muhick_controls.matching import HOLD_PREFIX
from project_management_muhick.muhick_finance import finance_summary as figures

# a guarantee expiring within this many days, and an approval waiting longer than this many hours
EXPIRING_DAYS = 30
WAITING_HOURS = 72
# a cash shortfall this many weeks ahead is worth acting on now
SHORTFALL_WEEKS = 4


def rows(company) -> list:
	out = []
	for source in (
		_held_on_matching,
		_supplier_number_missing,
		_overdue_not_planned,
		_accountabilities_overdue,
		_guarantees_expiring,
		_securities_to_cancel,
		_retention_due,
		_plan_lines_held,
		_approvals_waiting,
		_milestones_short,
		_cash_shortfall,
		_withholding_not_paid,
		_exemptions_ending,
		_withholding_set_up,
	):
		out.extend(source(company))
	today = getdate(nowdate())
	for row in out:
		row["days"] = date_diff(today, row["since"]) if row.get("since") else None
	return out


def _row(area, issue, doctype, name, party, amount, since, action):
	return {
		"area": area, "issue": issue, "document_type": doctype, "document": name, "party": party, "amount": flt(amount),
		"since": since, "action": action,
	}


def _owed(row) -> float:
	return flt(row.outstanding_amount) if row.party_account_currency == row.currency_now else flt(row.outstanding_amount) * flt(row.conversion_rate)


def _invoices(company, extra=None) -> list:
	filters = {"company": company, "docstatus": 1, "outstanding_amount": (">", 0), "is_return": 0, **(extra or {})}
	currency = figures.currency_of(company)
	invoices = frappe.get_all(
		"Purchase Invoice",
		filters=filters,
		fields=["name", "supplier_name", "posting_date", "due_date", "outstanding_amount", "party_account_currency", "conversion_rate", "bill_no", "on_hold", "hold_comment"],
	)
	for row in invoices:
		row.currency_now = currency
	return invoices


def _held_on_matching(company) -> list:
	return [
		_row(_("Payables"), _("Held on the three-way match"), "Purchase Invoice", row.name, row.supplier_name, _owed(row), row.posting_date,
			_("Resolve the difference with the order and the receipt, or override the hold with a reason"))
		for row in _invoices(company, {"on_hold": 1})
		if (row.hold_comment or "").startswith(HOLD_PREFIX)
	]


def _supplier_number_missing(company) -> list:
	return [
		_row(_("Payables"), _("No supplier invoice number"), "Purchase Invoice", row.name, row.supplier_name, _owed(row), row.posting_date,
			_("Record the supplier's EFRIS invoice number and date: it cannot be paid without them"))
		for row in _invoices(company)
		if not row.bill_no
	]


def _overdue_not_planned(company) -> list:
	planned = set(
		frappe.db.sql_list(
			"""
			select l.reference_name from `tabPayment Plan Line` l inner join `tabPayment Plan` p on p.name = l.parent
			where l.reference_doctype = 'Purchase Invoice' and p.docstatus < 2 and p.status in ('Draft', 'Pending Approval', 'Approved')
			"""
		)
	)
	return [
		_row(_("Payables"), _("Overdue and on no payment plan"), "Purchase Invoice", row.name, row.supplier_name, _owed(row), row.due_date,
			_("Put it on the next payment plan, or agree a new date with the supplier"))
		for row in _invoices(company, {"due_date": ("<", nowdate())})
		if row.name not in planned and not row.on_hold
	]


def _accountabilities_overdue(company) -> list:
	out = []
	for doctype in ("Project Requisition", "Sales Requisition"):
		for row in frappe.get_all(
			doctype,
			filters={"company": company, "docstatus": 1, "status": "Paid", "accountability_due_date": ("<", nowdate())},
			fields=["name", "payee", "requested_by", "amount_issued", "accountability_due_date"],
		):
			out.append(
				_row(_("Staff cash"), _("Accountability overdue"), doctype, row.name, row.payee or row.requested_by, row.amount_issued,
					row.accountability_due_date, _("Follow up: no new cash for this person until it is accounted for"))
			)
	return out


def _guarantees_expiring(company) -> list:
	return [
		_row(_("Bank"), _("Guarantee expiring"), "Bank Instrument", row.name, row.instrument_type, row.amount, row.expiry_date,
			_("Renew it with the bank, or release it if no longer needed"))
		for row in frappe.get_all(
			"Bank Instrument",
			filters={"company": company, "status": "Active", "expiry_date": ("between", (nowdate(), add_days(nowdate(), EXPIRING_DAYS)))},
			fields=["name", "instrument_type", "amount", "expiry_date"],
		)
	]


def _securities_to_cancel(company) -> list:
	return [
		_row(_("Bank"), _("Bid security to cancel"), "Bank Instrument", row.name, row.instrument_type, row.amount, getdate(row.modified),
			_("The bid is over: cancel it with the bank, so its fees stop"))
		for row in frappe.get_all(
			"Bank Instrument", filters={"company": company, "status": "Cancellation Requested"}, fields=["name", "instrument_type", "amount", "modified"]
		)
	]


def _retention_due(company) -> list:
	out = []
	for row in frappe.get_all(
		"Project",
		filters={"company": company, "muhick_dlp_end_date": ("<", nowdate())},
		fields=["name", "project_name", "muhick_dlp_end_date", "muhick_retention_held", "muhick_retention_released"],
	):
		held = flt(row.muhick_retention_held) - flt(row.muhick_retention_released)
		if held > 0.005:
			out.append(
				_row(_("Clients"), _("Retention due back"), "Project", row.name, row.project_name, held, row.muhick_dlp_end_date,
					_("The defects liability period has ended: record the release and invoice the client"))
			)
	return out


def _plan_lines_held(company) -> list:
	return [
		_row(_("Payment plan"), _("Line held: {0}").format(row.hold_reason or _("no reason given")), "Payment Plan", row.parent, row.party,
			row.approved_amount, row.period_to, _("Pay it on the next plan, or close it as not executed"))
		for row in frappe.db.sql(
			"""
			select l.parent, l.party, l.approved_amount, l.hold_reason, p.period_to from `tabPayment Plan Line` l
			inner join `tabPayment Plan` p on p.name = l.parent
			where p.company = %(company)s and p.docstatus = 1 and l.line_status = 'Held'
			""",
			{"company": company},
			as_dict=True,
		)
	]


def _approvals_waiting(company) -> list:
	cutoff = add_to_date(now_datetime(), hours=-WAITING_HOURS)
	out = []
	for row in frappe.get_all(
		"Approval Turnaround Log",
		filters={"is_open": 1, "entered_on": ("<", cutoff)},
		fields=["reference_doctype", "reference_name", "workflow_state", "entered_on"],
	):
		hours = int((now_datetime() - get_datetime(row.entered_on)).total_seconds() // 3600)
		out.append(
			_row(_("Approvals"), _("{0} for {1} hours").format(_(row.workflow_state), hours), row.reference_doctype, row.reference_name, "",
				0, getdate(row.entered_on), _("Chase the approver"))
		)
	return out


def _milestones_short(company) -> list:
	from project_management_muhick.muhick_finance import funds, milestone_funds

	cash = funds.positions(company, pooled=True)
	out = []
	for project in figures.open_projects(company):
		position = milestone_funds.position(project, company, cash=cash[project].available)
		for milestone, row in position.milestones.items():
			if row.free < -milestone_funds.TOLERANCE:
				out.append(
					_row(_("Funds"), _("{0} committed beyond its funds").format(milestone_funds.label(milestone)), "Project", project, "",
						-row.free, None, _("Allocate funds to the milestone (Milestone Allocation)"))
				)
	return out


def _cash_shortfall(company) -> list:
	from project_management_muhick.muhick_finance import cash_forecast

	ahead = cash_forecast.forecast(company, SHORTFALL_WEEKS)
	if not ahead.short_week:
		return []
	label, start, _end = ahead.short_week
	return [
		_row(_("Cash"), _("Cash runs short in the week of {0}").format(label), "", "", "", -min(ahead.closing), start,
			_("Collect what clients owe, or plan payments and funds for that week (Cash Forecast)"))
	]


def _withholding_not_paid(company) -> list:
	from project_management_muhick.muhick_finance import withholding

	position = withholding.not_paid_to_ura(company)
	if not position.amount:
		return []
	return [
		_row(_("Taxes"), _("Withholding tax not paid to URA"), "", "", "URA", position.amount, position.due,
			_("Pay it to URA and post the payment to the withholding tax account"))
	]


def _exemptions_ending(company) -> list:
	return [
		_row(_("Taxes"), _("Exemption certificate ending"), "Lower Deduction Certificate", row.name, row.supplier, 0, row.valid_upto,
			_("Ask the supplier for its renewed certificate: without one, tax is withheld again"))
		for row in frappe.get_all(
			"Lower Deduction Certificate",
			filters={"company": company, "valid_upto": ("between", (nowdate(), add_days(nowdate(), EXPIRING_DAYS)))},
			fields=["name", "supplier", "valid_upto"],
		)
	]


def _withholding_set_up(company) -> list:
	"""One line for what the Withholding Tax Check says to fix in the set-up; tax owed to URA has its own line."""
	from project_management_muhick.muhick_finance import withholding

	to_fix = [row for row in withholding.check(company) if row["status"] == withholding.FIX and row["area"] != _("URA")]
	if not to_fix:
		return []
	return [
		_row(_("Taxes"), _("Withholding tax set-up: {0} to fix").format(len(to_fix)), "", "", "", 0, None,
			_("Open the Withholding Tax Check and fix what it lists"))
	]
