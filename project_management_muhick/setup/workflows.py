# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Approval workflows for the project, procurement, stores and finance documents.

Each workflow is created once. After that it belongs to the site: an administrator can change
steps and roles in the Workflow screen and a later migrate will not overwrite the change.

Who decides a step is its role, and, where the role's approver group names anyone, only them: each
role that decides a step has a standard User Group, "<role> Approvers", which the step's own
condition reads. Left empty, everyone with the role decides.
"""

from functools import cache

import frappe

from project_management_muhick.utils.common import COO, FM, FO, GM, PM, PRM, PRO, SE, SK, SSK

ADM = "Administration Manager"
HOS = "Head of Sales"
FLEET = "Fleet Officer"
P_HOS, P_ADM = "Pending Head of Sales", "Pending Administration Manager"

DRAFT, APPROVED, REJECTED, CANCELLED = "Draft", "Approved", "Rejected", "Cancelled"
P_COO, P_FM, P_GM, P_PRM = "Pending COO", "Pending Finance Manager", "Pending General Manager", "Pending Procurement Manager"
# a transfer to a project's site store waits on that project's own Project Manager
P_PM = "Pending Project Manager"
SUBMIT, APPROVE, REJECT, CANCEL = "Submit for Approval", "Approve", "Reject", "Cancel"
DIRECT = "Submit"
# the roles that keep the stores: they make stock entries of every kind
STOCK_KEEPERS = ("Stock User", "Stock Manager", SK, SSK)
# a project's claim on its draft invoice
WITH_CLIENT, CERTIFIED, INVOICED = "With Client", "Certified", "Invoiced"
SEND_TO_CLIENT, RECORD_CERTIFICATE, REVISE = "Send to Client", "Record Certificate", "Revise"

# every state used below and its list-view colour
STATE_STYLES = {
	DRAFT: "",
	P_COO: "Warning",
	P_FM: "Warning",
	P_GM: "Warning",
	P_PRM: "Warning",
	P_PM: "Warning",
	P_HOS: "Warning",
	P_ADM: "Warning",
	APPROVED: "Success",
	REJECTED: "Danger",
	CANCELLED: "Inverse",
	"RFQ Issued": "Info",
	"Evaluation Returned": "Danger",
	"Pending Acceptance": "Warning",
	"Accepted": "Success",
	"Returned": "Danger",
	WITH_CLIENT: "Info",
	CERTIFIED: "Primary",
	INVOICED: "Success",
}
ACTIONS = [
	SUBMIT, DIRECT, APPROVE, REJECT, CANCEL, "Issue RFQ", "Submit Evaluation", "Submit for Acceptance",
	"Accept", "Return", "Select Supplier", SEND_TO_CLIENT, RECORD_CERTIFICATE, REVISE,
]
# a workflow that keeps the document's own status in the lists: an invoice stays Unpaid, Overdue or Paid there
KEEP_STATUS = ("Sales Invoice",)

PENDING_STATES = (P_COO, P_FM, P_GM, P_PRM, P_PM, P_HOS, P_ADM, "Pending Acceptance")


# the approval route that ends at the first approver, and at the second
ROUTE_ENDS = ("First Approver Only", "Up to Second Approver")

# what is decided at a step; only these are kept to the people an approver group names
DECISIONS = (APPROVE, REJECT, "Accept", "Return")


def approver_group(role) -> str:
	"""The standard User Group naming who decides a role's steps."""
	return f"{role} Approvers"


def named_clause(role) -> str:
	"""A decision is anyone's with the role while its approver group is empty, and only its members' once it names any.
	Someone without the role passes, so Frappe still lists the step for the role, and the Administrator keeps access."""
	group = approver_group(role)
	return (
		f'(not frappe.db.get_value("Has Role", {{"parent": frappe.session.user, "role": "{role}"}}, "name")'
		f' or not frappe.db.get_value("User Group Member", {{"parent": "{group}"}}, "name")'
		f' or frappe.db.get_value("User Group Member", {{"parent": "{group}", "user": frappe.session.user}}, "name"))'
	)


def with_named(condition, role) -> str:
	clause = named_clause(role)
	return f"({condition}) and {clause}" if condition else clause


def _state(state, doc_status, *roles):
	return [dict(state=state, doc_status=str(doc_status), allow_edit=role) for role in roles]


def _t(state, action, next_state, roles, condition=None, named=True):
	"""named: whether the role's approver group limits who decides. A step decided by the person the document itself
	names, such as the project's own Project Manager, takes no group."""
	if isinstance(roles, str):
		roles = [roles]
	# nobody approves or accepts a document they raised themselves (segregation of duties)
	self_approval = 0 if action in (APPROVE, "Accept") else 1
	return [
		dict(
			state=state,
			action=action,
			next_state=next_state,
			allowed=role,
			allow_self_approval=self_approval,
			condition=with_named(condition, role) if named and action in DECISIONS else condition,
		)
		for role in roles
	]


def _chain(originators, approvers, post_approval_editors=(), pending_editors=(), submit_action=SUBMIT, route=None):
	"""Draft -> one pending step per approver -> Approved, with a Reject at every step.

	approvers: ordered (pending_state, role) pairs.
	pending_editors: roles that may still edit while the document is under approval.
	route: the document's field that holds its approval route, when approval limits can end it early.
	"""
	states = _state(DRAFT, 0, *originators)
	transitions = []
	first = approvers[0][0]
	transitions += _t(DRAFT, submit_action, first, originators)
	for i, (pending, role) in enumerate(approvers):
		states += _state(pending, 0, role, *pending_editors)
		next_state = approvers[i + 1][0] if i + 1 < len(approvers) else APPROVED
		if route and next_state != APPROVED:
			transitions += _t(pending, APPROVE, APPROVED, role, f'doc.{route} == "{ROUTE_ENDS[i]}"')
			transitions += _t(pending, APPROVE, next_state, role, f'doc.{route} != "{ROUTE_ENDS[i]}"')
		else:
			transitions += _t(pending, APPROVE, next_state, role)
		transitions += _t(pending, REJECT, REJECTED, role)
	final_role = approvers[-1][1]
	states += _state(APPROVED, 1, final_role, *post_approval_editors)
	states += _state(REJECTED, 0, *originators)
	states += _state(CANCELLED, 2, final_role)
	transitions += _t(REJECTED, submit_action, first, originators)
	transitions += _t(APPROVED, CANCEL, CANCELLED, final_role)
	return states, transitions


FULL_CHAIN = [(P_COO, COO), (P_FM, FM), (P_GM, GM)]
# a journal entry for what was approved already: paid from an approved payment plan, a requisition's accountability or
# the return of its balance, or the refund of an approved expense claim
APPROVED_ELSEWHERE = "(doc.muhick_payment_plan or doc.muhick_requisition or doc.muhick_reimbursement_claim)"


def _journal_entry():
	"""Raised by the Finance Officer and approved by the Finance Manager. An entry for
	what was approved already posts at once, and so does the Finance Manager's own. Entries the system makes, such as
	depreciation, post as before: a workflow does not stop a document the system submits."""
	states = (
		_state(DRAFT, 0, FO, FM) + _state(P_FM, 0, FM) + _state(APPROVED, 1, FM) + _state(REJECTED, 0, FO, FM) + _state(CANCELLED, 2, FM)
	)
	transitions = (
		_t(DRAFT, DIRECT, APPROVED, FO, APPROVED_ELSEWHERE)
		+ _t(DRAFT, SUBMIT, P_FM, FO, f"not {APPROVED_ELSEWHERE}")
		+ _t(DRAFT, DIRECT, APPROVED, FM)
		+ _t(P_FM, APPROVE, APPROVED, FM)
		+ _t(P_FM, REJECT, REJECTED, FM)
		+ _t(REJECTED, SUBMIT, P_FM, FO)
		+ _t(REJECTED, DIRECT, APPROVED, FM)
		+ _t(APPROVED, CANCEL, CANCELLED, FM)
	)
	return states, transitions
# a purchase for the office, with every request behind it an administration request
IS_ADMINISTRATION = "doc.muhick_administration"


def _allocation(post_approval_editors=()):
	"""Funds allocated: prepared by Finance or the department in need, confirmed by the Finance Manager once discussed, then
	approved by the General Manager. One the Finance Manager prepares is confirmed already and goes to the General Manager."""
	makers = [FO, FM, PM, COO]
	by_finance = f'frappe.db.get_value("Has Role", {{"parent": frappe.session.user, "role": "{FM}"}}, "name")'
	states = (
		_state(DRAFT, 0, *makers)
		+ _state(P_FM, 0, FM)
		+ _state(P_GM, 0, GM)
		+ _state(APPROVED, 1, GM, *post_approval_editors)
		+ _state(REJECTED, 0, *makers)
		+ _state(CANCELLED, 2, GM)
	)
	transitions = []
	for start in (DRAFT, REJECTED):
		transitions += _t(start, SUBMIT, P_FM, makers, f"not {by_finance}")
		transitions += _t(start, SUBMIT, P_GM, FM, by_finance)
	transitions += (
		_t(P_FM, APPROVE, P_GM, FM)
		+ _t(P_FM, REJECT, REJECTED, FM)
		+ _t(P_GM, APPROVE, APPROVED, GM)
		+ _t(P_GM, REJECT, REJECTED, GM)
		+ _t(APPROVED, CANCEL, CANCELLED, GM)
	)
	return states, transitions


def _requisition():
	"""Project Requisition: PM -> COO -> Finance -> GM, shortened by the approval thresholds.
	An unbudgeted (exception) claim goes COO -> GM."""
	originators = [PM, SSK]
	states = (
		_state(DRAFT, 0, *originators)
		+ _state(P_COO, 0, COO)
		+ _state(P_FM, 0, FM)
		+ _state(P_GM, 0, GM)
		+ _state(APPROVED, 1, GM, FM, FO, *originators)
		+ _state(REJECTED, 0, *originators)
		+ _state(CANCELLED, 2, GM)
	)
	route = "doc.approval_route"
	transitions = (
		_t(DRAFT, SUBMIT, P_COO, originators)
		+ _t(P_COO, APPROVE, APPROVED, COO, f'{route} == "First Approver Only"')
		+ _t(P_COO, APPROVE, P_GM, COO, f'{route} == "Unbudgeted Exception"')
		+ _t(P_COO, APPROVE, P_FM, COO, f'{route} not in ("First Approver Only", "Unbudgeted Exception")')
		+ _t(P_COO, REJECT, REJECTED, COO)
		+ _t(P_FM, APPROVE, APPROVED, FM, f'{route} == "Up to Second Approver"')
		+ _t(P_FM, APPROVE, P_GM, FM, f'{route} != "Up to Second Approver"')
		+ _t(P_FM, REJECT, REJECTED, FM)
		+ _t(P_GM, APPROVE, APPROVED, GM)
		+ _t(P_GM, REJECT, REJECTED, GM)
		+ _t(REJECTED, SUBMIT, P_COO, originators)
		+ _t(APPROVED, CANCEL, CANCELLED, GM)
	)
	return states, transitions


def _subcontract_rfq():
	"""RFQ issued, quotations recorded, then the evaluation approved by the COO and the General Manager."""
	returned = "Evaluation Returned"
	states = (
		_state(DRAFT, 0, PM)
		+ _state("RFQ Issued", 0, PM)
		+ _state(P_COO, 0, COO)
		+ _state(P_GM, 0, GM)
		+ _state(APPROVED, 1, GM)
		+ _state(returned, 0, PM)
		+ _state(CANCELLED, 2, GM)
	)
	transitions = (
		_t(DRAFT, "Issue RFQ", "RFQ Issued", PM)
		+ _t("RFQ Issued", "Submit Evaluation", P_COO, PM)
		+ _t(P_COO, APPROVE, P_GM, COO)
		+ _t(P_COO, REJECT, returned, COO)
		+ _t(P_GM, APPROVE, APPROVED, GM)
		+ _t(P_GM, REJECT, returned, GM)
		+ _t(returned, "Submit Evaluation", P_COO, PM)
		+ _t(APPROVED, CANCEL, CANCELLED, GM)
	)
	return states, transitions


def _handover():
	"""Sales hands the won bid to the Project Manager, who accepts or returns the pack."""
	states = (
		_state(DRAFT, 0, SE)
		+ _state("Pending Acceptance", 0, PM)
		+ _state("Accepted", 1, PM)
		+ _state("Returned", 0, SE)
		+ _state(CANCELLED, 2, COO)
	)
	transitions = (
		_t(DRAFT, "Submit for Acceptance", "Pending Acceptance", SE)
		+ _t("Pending Acceptance", "Accept", "Accepted", PM)
		+ _t("Pending Acceptance", "Return", "Returned", PM)
		+ _t("Returned", "Submit for Acceptance", "Pending Acceptance", SE)
		+ _t("Accepted", CANCEL, CANCELLED, COO)
	)
	return states, transitions


# the Project Manager a request's project names
_PROJECT_MANAGER = 'frappe.db.get_value("Project", doc.muhick_project, "muhick_project_manager")'
# a project's transfer request goes to its Project Manager, unless they raised it themselves: nobody approves their own
TO_PROJECT_MANAGER = f'doc.muhick_project and {_PROJECT_MANAGER} not in (None, "", doc.owner)'
# and there only that Project Manager decides it; any Project Manager once the project names none, and the Administrator
BY_PROJECT_MANAGER = (
	f'frappe.session.user == "Administrator" or not doc.muhick_project or {_PROJECT_MANAGER} in (None, "", frappe.session.user)'
)


def _material_request():
	"""Material Request approval routes.

	Purchase or issue for a project                    : COO, then Finance and GM when over budget.
	Fixed asset                                        : COO, Finance Manager and General Manager, always.
	The company's own, with no project (Administration
	Purchase: from the Administration, or a department) : Finance Manager.
	Transfer for a project, to its site store         : the project's own Project Manager. The Procurement Manager
	                                                     when the project names none, or its Project Manager raised it.
	Any other transfer                                 : Procurement Manager.
	"""
	originators = ["Stock User", "Purchase User", PM, SK, SSK, ADM]
	is_transfer = 'doc.material_request_type == "Material Transfer"'
	is_admin = "doc.muhick_administration"
	coo_only = (
		'doc.muhick_budget_status in ("Within Budget", "Not Applicable", "", None)'
		' and doc.muhick_request_origin != "Fixed Asset"'
	)
	states = (
		_state(DRAFT, 0, *originators)
		+ _state(P_COO, 0, COO)
		+ _state(P_FM, 0, FM)
		+ _state(P_GM, 0, GM)
		+ _state(P_PM, 0, PM)
		+ _state(P_PRM, 0, PRM)
		+ _state(APPROVED, 1, PRM)
		+ _state(REJECTED, 0, *originators)
		+ _state(CANCELLED, 2, PRM)
	)
	transitions = []
	for start in (DRAFT, REJECTED):
		transitions += _t(start, SUBMIT, P_PM, originators, f"{is_transfer} and {TO_PROJECT_MANAGER}")
		transitions += _t(start, SUBMIT, P_PRM, originators, f"{is_transfer} and not ({TO_PROJECT_MANAGER})")
		transitions += _t(start, SUBMIT, P_FM, originators, f"not ({is_transfer}) and {is_admin}")
		transitions += _t(start, SUBMIT, P_COO, originators, f"not ({is_transfer}) and not ({is_admin})")
	transitions += (
		_t(P_COO, APPROVE, APPROVED, COO, coo_only)
		+ _t(P_COO, APPROVE, P_FM, COO, f"not ({coo_only})")
		+ _t(P_COO, REJECT, REJECTED, COO)
		+ _t(P_FM, APPROVE, APPROVED, FM, is_admin)
		+ _t(P_FM, APPROVE, P_GM, FM, f"not ({is_admin})")
		+ _t(P_FM, REJECT, REJECTED, FM)
		+ _t(P_GM, APPROVE, APPROVED, GM)
		+ _t(P_GM, REJECT, REJECTED, GM)
		+ _t(P_PM, APPROVE, APPROVED, PM, BY_PROJECT_MANAGER, named=False)
		+ _t(P_PM, REJECT, REJECTED, PM, BY_PROJECT_MANAGER, named=False)
		+ _t(P_PRM, APPROVE, APPROVED, PRM)
		+ _t(P_PRM, REJECT, REJECTED, PRM)
		+ _t(APPROVED, CANCEL, CANCELLED, [PRM, COO, GM])
	)
	return states, transitions


def _supplier_evaluation():
	"""The supplier selection: the officer sends the evaluation, and the Procurement Manager approves or rejects every choice on
	it at once. On an administration purchase the Administration Manager sends it and the Finance Manager decides. Quotations
	themselves are recorded and no longer go for approval one by one."""
	officers = ["Purchase User", PRO]
	select = SUBMIT
	states = (
		_state(DRAFT, 0, *officers, ADM)
		+ _state(P_PRM, 0, PRM)
		+ _state(P_FM, 0, FM)
		+ _state(APPROVED, 1, PRM, FM)
		+ _state(REJECTED, 0, *officers, ADM)
		+ _state(CANCELLED, 2, PRM, FM)
	)
	transitions = []
	for start in (DRAFT, REJECTED):
		transitions += _t(start, select, P_PRM, officers, "not doc.administration_purchase")
		transitions += _t(start, select, P_FM, [*officers, ADM], "doc.administration_purchase")
	transitions += (
		_t(P_PRM, APPROVE, APPROVED, PRM)
		+ _t(P_PRM, REJECT, REJECTED, PRM)
		+ _t(P_FM, APPROVE, APPROVED, FM)
		+ _t(P_FM, REJECT, REJECTED, FM)
		+ _t(APPROVED, CANCEL, CANCELLED, [PRM, FM])
	)
	return states, transitions


def _procurement_requisition():
	"""The COO, the Finance Manager and the General Manager, which the approval limits can end early. An administration
	purchase goes to the Finance Manager alone, whatever its value. The officer may still correct prices while it is under
	approval; the change is logged."""
	raisers = [PRO, PRM]
	route = "doc.approval_route"
	is_admin = "doc.administration_purchase"
	states = (
		_state(DRAFT, 0, *raisers)
		+ _state(P_COO, 0, COO, PRO)
		+ _state(P_FM, 0, FM, PRO)
		+ _state(P_GM, 0, GM, PRO)
		+ _state(APPROVED, 1, GM, *raisers)
		+ _state(REJECTED, 0, *raisers)
		+ _state(CANCELLED, 2, GM)
	)
	transitions = []
	for start in (DRAFT, REJECTED):
		transitions += _t(start, SUBMIT, P_COO, raisers, f"not {is_admin}")
		transitions += _t(start, SUBMIT, P_FM, raisers, is_admin)
	transitions += (
		_t(P_COO, APPROVE, APPROVED, COO, f'{route} == "{ROUTE_ENDS[0]}"')
		+ _t(P_COO, APPROVE, P_FM, COO, f'{route} != "{ROUTE_ENDS[0]}"')
		+ _t(P_COO, REJECT, REJECTED, COO)
		+ _t(P_FM, APPROVE, APPROVED, FM, f'{route} == "{ROUTE_ENDS[1]}" or {is_admin}')
		+ _t(P_FM, APPROVE, P_GM, FM, f'{route} != "{ROUTE_ENDS[1]}" and not {is_admin}')
		+ _t(P_FM, REJECT, REJECTED, FM)
		+ _t(P_GM, APPROVE, APPROVED, GM)
		+ _t(P_GM, REJECT, REJECTED, GM)
		+ _t(APPROVED, CANCEL, CANCELLED, GM)
	)
	return states, transitions


def _purchase_order():
	"""The Finance Manager, then the General Manager; the approval limits can end it at the Finance Manager. An
	administration order was approved on its requisition, so the Administration Manager issues it with no further step."""
	officers = ["Purchase User", PRO, PRM]
	route = "doc.muhick_approval_route"
	states = (
		_state(DRAFT, 0, *officers, ADM)
		+ _state(P_FM, 0, FM)
		+ _state(P_GM, 0, GM)
		+ _state(APPROVED, 1, GM, FM, "Purchase User", "Purchase Manager", ADM)
		+ _state(REJECTED, 0, *officers)
		+ _state(CANCELLED, 2, GM)
	)
	transitions = (
		_t(DRAFT, SUBMIT, P_FM, officers, f"not {IS_ADMINISTRATION}")
		+ _t(DRAFT, DIRECT, APPROVED, ADM, IS_ADMINISTRATION)
		+ _t(P_FM, APPROVE, APPROVED, FM, f'{route} == "{ROUTE_ENDS[0]}"')
		+ _t(P_FM, APPROVE, P_GM, FM, f'{route} != "{ROUTE_ENDS[0]}"')
		+ _t(P_FM, REJECT, REJECTED, FM)
		+ _t(P_GM, APPROVE, APPROVED, GM)
		+ _t(P_GM, REJECT, REJECTED, GM)
		+ _t(REJECTED, SUBMIT, P_FM, officers)
		+ _t(APPROVED, CANCEL, CANCELLED, [GM, "Purchase Manager"])
	)
	return states, transitions


def _payment_request():
	"""A request to pay a supplier: the officer asks, the Procurement Manager approves, then Finance plans it. A request
	for a client to pay has nobody to approve it, and one on an administration order goes straight to Finance."""
	makers = [PRO, PRM, FO, FM, PM, COO, HOS]
	finance = [FO, FM]
	outward = 'doc.payment_request_type == "Outward"'
	states = (
		_state(DRAFT, 0, *makers, ADM)
		+ _state(P_PRM, 0, PRM)
		+ _state(APPROVED, 1, PRM, *finance, ADM)
		+ _state(REJECTED, 0, *makers)
		+ _state(CANCELLED, 2, PRM, FM)
	)
	transitions = (
		_t(DRAFT, SUBMIT, P_PRM, makers, f"{outward} and not {IS_ADMINISTRATION}")
		+ _t(DRAFT, SUBMIT, APPROVED, finance, f"not ({outward})")
		+ _t(DRAFT, DIRECT, APPROVED, [ADM, *finance], f"{outward} and {IS_ADMINISTRATION}")
		+ _t(P_PRM, APPROVE, APPROVED, PRM)
		+ _t(P_PRM, REJECT, REJECTED, PRM)
		+ _t(REJECTED, SUBMIT, P_PRM, makers)
		+ _t(APPROVED, CANCEL, CANCELLED, [PRM, FM])
	)
	return states, transitions


def _purchase_receipt():
	"""Goods received note: raised by the storekeeper, approved by the Procurement Manager. The Administration Manager
	receives an administration purchase, with no approval after."""
	receivers = ["Stock User", "Purchase User", SK, SSK]
	states = (
		_state(DRAFT, 0, *receivers, ADM)
		+ _state(P_PRM, 0, PRM)
		+ _state(APPROVED, 1, PRM, "Stock User", ADM)
		+ _state(REJECTED, 0, *receivers)
		+ _state(CANCELLED, 2, PRM)
	)
	transitions = (
		_t(DRAFT, SUBMIT, P_PRM, receivers, f"not {IS_ADMINISTRATION}")
		+ _t(DRAFT, DIRECT, APPROVED, ADM, IS_ADMINISTRATION)
		+ _t(P_PRM, APPROVE, APPROVED, PRM)
		+ _t(P_PRM, REJECT, REJECTED, PRM)
		+ _t(REJECTED, SUBMIT, P_PRM, receivers)
		+ _t(APPROVED, CANCEL, CANCELLED, [PRM, "Stock Manager"])
	)
	return states, transitions


def _delivery_note():
	"""A delivery is approved by the Procurement Manager; a return from a customer by Finance."""
	raisers = ["Stock User", "Sales User", SK]
	is_return = "doc.is_return"
	finance = [FM, FO]
	states = (
		_state(DRAFT, 0, *raisers)
		+ _state(P_PRM, 0, PRM)
		+ _state(P_FM, 0, *finance)
		+ _state(APPROVED, 1, PRM, "Stock User")
		+ _state(REJECTED, 0, *raisers)
		+ _state(CANCELLED, 2, PRM)
	)
	transitions = []
	for start in (DRAFT, REJECTED):
		transitions += _t(start, SUBMIT, P_FM, raisers, is_return)
		transitions += _t(start, SUBMIT, P_PRM, raisers, f"not {is_return}")
	transitions += (
		_t(P_PRM, APPROVE, APPROVED, PRM)
		+ _t(P_PRM, REJECT, REJECTED, PRM)
		+ _t(P_FM, APPROVE, APPROVED, finance)
		+ _t(P_FM, REJECT, REJECTED, finance)
		+ _t(APPROVED, CANCEL, CANCELLED, [PRM, "Stock Manager"])
	)
	return states, transitions


def _sales_invoice():
	"""A project's claim is its draft invoice: the Project Manager sends it to the client, sets the quantities the client
	certified and records the certificate; Finance then submits it. Any other invoice Finance submits as before. Invoices
	the system submits itself are not stopped: a workflow does not stop a document submitted from code."""
	raisers = [PM, COO]
	finance = [FO, FM, "Accounts User", "Accounts Manager"]
	claim = "doc.muhick_claim_no"
	states = (
		_state(DRAFT, 0, *raisers, *finance)
		+ _state(WITH_CLIENT, 0, *raisers)
		+ _state(CERTIFIED, 0, *finance)
		+ _state(INVOICED, 1, *finance)
		+ _state(CANCELLED, 2, FM, "Accounts Manager")
	)
	transitions = (
		_t(DRAFT, SEND_TO_CLIENT, WITH_CLIENT, raisers, claim)
		+ _t(DRAFT, DIRECT, INVOICED, finance, f"not {claim}")
		+ _t(WITH_CLIENT, RECORD_CERTIFICATE, CERTIFIED, raisers)
		+ _t(WITH_CLIENT, REVISE, DRAFT, raisers)
		+ _t(CERTIFIED, DIRECT, INVOICED, finance)
		+ _t(CERTIFIED, REVISE, DRAFT, [*raisers, *finance])
		+ _t(INVOICED, CANCEL, CANCELLED, [FM, "Accounts Manager"])
	)
	return states, transitions


def _stock_entry():
	"""Most stock entries are submitted directly. Two need approval first: a return of materials
	from a site store (Procurement Manager) and a disposal (Finance). A Project Manager records the
	material used on a project and submits that Material Issue directly; overrides/stock.py keeps a
	Project Manager who keeps no stores to issues out of a project's site store."""
	keepers = list(STOCK_KEEPERS)
	route = "doc.muhick_approval_route"
	finance = [FM, FO]
	states = (
		_state(DRAFT, 0, *keepers, PM)
		+ _state(P_PRM, 0, PRM)
		+ _state(P_FM, 0, *finance)
		+ _state(APPROVED, 1, "Stock User", "Stock Manager")
		+ _state(REJECTED, 0, *keepers)
		+ _state(CANCELLED, 2, "Stock Manager")
	)
	transitions = []
	for start in (DRAFT, REJECTED):
		transitions += _t(start, DIRECT, APPROVED, keepers, f'{route} in ("", None)')
		transitions += _t(start, SUBMIT, P_PRM, keepers, f'{route} == "Procurement Manager"')
		transitions += _t(start, SUBMIT, P_FM, keepers, f'{route} == "Finance"')
	transitions += _t(DRAFT, DIRECT, APPROVED, PM, f'{route} in ("", None) and doc.purpose == "Material Issue"')
	transitions += (
		_t(P_PRM, APPROVE, APPROVED, PRM)
		+ _t(P_PRM, REJECT, REJECTED, PRM)
		+ _t(P_FM, APPROVE, APPROVED, finance)
		+ _t(P_FM, REJECT, REJECTED, finance)
		+ _t(APPROVED, CANCEL, CANCELLED, ["Stock Manager", PRM])
	)
	return states, transitions


def _reimbursement_claim():
	"""Expense claim: a project expense goes COO then General Manager; an administration expense
	goes to the General Manager. An emergency site purchase has one approver, the COO."""
	raisers = [ADM, PM, SSK]
	emergency = 'doc.claim_type == "Emergency Site Purchase"'
	to_coo = f"{emergency} or doc.project"
	states = (
		_state(DRAFT, 0, *raisers)
		+ _state(P_COO, 0, COO)
		+ _state(P_GM, 0, GM)
		+ _state(APPROVED, 1, GM, FM, FO)
		+ _state(REJECTED, 0, *raisers)
		+ _state(CANCELLED, 2, GM)
	)
	transitions = []
	for start in (DRAFT, REJECTED):
		transitions += _t(start, SUBMIT, P_COO, raisers, to_coo)
		transitions += _t(start, SUBMIT, P_GM, raisers, f"not ({to_coo})")
	transitions += (
		_t(P_COO, APPROVE, APPROVED, COO, emergency)
		+ _t(P_COO, APPROVE, P_GM, COO, f"not ({emergency})")
		+ _t(P_COO, REJECT, REJECTED, COO)
		+ _t(P_GM, APPROVE, APPROVED, GM)
		+ _t(P_GM, REJECT, REJECTED, GM)
		+ _t(APPROVED, CANCEL, CANCELLED, GM)
	)
	return states, transitions


def _fleet(final_step_gm):
	"""Fuel and vehicle servicing: the Administration Manager first, then Finance and (for
	servicing) the General Manager, shortened by the approval thresholds."""
	raisers = [FLEET, ADM]
	route = "doc.approval_route"
	states = (
		_state(DRAFT, 0, *raisers)
		+ _state(P_ADM, 0, ADM)
		+ _state(P_FM, 0, FM)
		+ (_state(P_GM, 0, GM) if final_step_gm else [])
		+ _state(APPROVED, 1, ADM, FLEET)
		+ _state(REJECTED, 0, *raisers)
		+ _state(CANCELLED, 2, ADM)
	)
	transitions = (
		_t(DRAFT, SUBMIT, P_ADM, raisers)
		+ _t(REJECTED, SUBMIT, P_ADM, raisers)
		+ _t(P_ADM, APPROVE, APPROVED, ADM, f'{route} == "First Approver Only"')
		+ _t(P_ADM, APPROVE, P_FM, ADM, f'{route} != "First Approver Only"')
		+ _t(P_ADM, REJECT, REJECTED, ADM)
		+ _t(P_FM, REJECT, REJECTED, FM)
		+ _t(APPROVED, CANCEL, CANCELLED, ADM)
	)
	if final_step_gm:
		transitions += (
			_t(P_FM, APPROVE, APPROVED, FM, f'{route} == "Up to Second Approver"')
			+ _t(P_FM, APPROVE, P_GM, FM, f'{route} != "Up to Second Approver"')
			+ _t(P_GM, APPROVE, APPROVED, GM)
			+ _t(P_GM, REJECT, REJECTED, GM)
		)
	else:
		transitions += _t(P_FM, APPROVE, APPROVED, FM)
	return states, transitions


def get_workflows():
	return {
		# budget: COO, Finance Manager, General Manager
		"Project Budget": _chain([PM], FULL_CHAIN, post_approval_editors=[PM, COO]),
		# cost control sheet and other budget changes
		"Project Budget Revision": _chain([PM, PRO], FULL_CHAIN),
		# activity plan: COO, Finance Manager, General Manager
		"Project Activity Plan": _chain([PM], FULL_CHAIN),
		"Project Requisition": _requisition(),
		# labour: COO, then Finance Manager
		"Labour Schedule": _chain([PM], [(P_COO, COO), (P_FM, FM)]),
		"Casual Sheet": _chain([PM], [(P_COO, COO), (P_FM, FM)], post_approval_editors=[COO]),
		"Subcontract RFQ": _subcontract_rfq(),
		# subcontract agreement: COO, then General Manager
		"Subcontract Agreement": _chain([PRO, PM], [(P_COO, COO), (P_GM, GM)], post_approval_editors=[PM, COO]),
		# its advance: Operations asks, Finance and the General Manager sign it off
		"Subcontract Advance": _chain([PM, COO], [(P_FM, FM), (P_GM, GM)], post_approval_editors=[FO, FM]),
		"Project Variation Order": _chain([PM, SE], [(P_COO, COO), (P_GM, GM)]),
		"Project Handover": _handover(),
		"Material Request": _material_request(),
		# procurement: supplier selection, requisition, order, goods received
		"Supplier Evaluation": _supplier_evaluation(),
		"Procurement Requisition": _procurement_requisition(),
		"Purchase Order": _purchase_order(),
		"Purchase Receipt": _purchase_receipt(),
		# stores
		"Delivery Note": _delivery_note(),
		"Stock Entry": _stock_entry(),
		# a project's claim, then its invoice
		"Sales Invoice": _sales_invoice(),
		# finance: weekly or monthly payment plan, expense claims
		"Payment Plan": _chain([FO, FM], [(P_FM, FM), (P_GM, GM)], post_approval_editors=[FO, FM]),
		"Reimbursement Claim": _reimbursement_claim(),
		# prepared by the Finance Manager or the department that needs the money, approved by the General Manager
		"Resource Allocation": _allocation(post_approval_editors=[FO, FM]),
		# funds set aside for a project's milestones, as a resource allocation is approved
		"Milestone Allocation": _allocation(),
		"Payment Request": _payment_request(),
		# sales: funds for a bid
		"Sales Requisition": _chain([SE], [(P_HOS, HOS), (P_GM, GM)], post_approval_editors=[FM, FO, SE]),
		# a rejected request is amended and sent again, or left closed while the bid goes on
		"Bid Security Request": _chain([SE], [(P_FM, FM)], post_approval_editors=[FO]),
		# the outcome of a bid, won or lost: the Head of Sales, then the General Manager
		"Bid Outcome": _chain([SE], [(P_HOS, HOS), (P_GM, GM)]),
		# administration
		"Fuel Requisition": _fleet(final_step_gm=False),
		"Vehicle Service Request": _fleet(final_step_gm=True),
		"Journal Entry": _journal_entry(),
	}


WORKFLOW_DOCTYPES = tuple(get_workflows())


def workflow_name(doctype):
	return f"Muhick {doctype} Approval"


@cache
def approving_roles() -> tuple:
	"""Every role that decides a step of these workflows."""
	return tuple(
		sorted({t["allowed"] for _states, transitions in get_workflows().values() for t in transitions if t["action"] in DECISIONS})
	)


def setup_approver_groups(roles=()):
	"""An approver group for each role that decides a step, made empty: everyone with the role decides until someone is
	named in it. A group already there is left as it is."""
	for role in sorted({*approving_roles(), *roles}):
		name = approver_group(role)
		if not frappe.db.exists("User Group", name):
			# the standard asks a group for a member; this one names nobody yet (the patch runs before the property
			# setter that lifts that)
			frappe.get_doc({"doctype": "User Group", "name": name}).insert(ignore_permissions=True, ignore_mandatory=True)


def setup_workflows(force=False, doctypes=None):
	for state, style in STATE_STYLES.items():
		if not frappe.db.exists("Workflow State", state):
			frappe.get_doc(doctype="Workflow State", workflow_state_name=state, style=style).insert(ignore_permissions=True)
	for action in ACTIONS:
		if not frappe.db.exists("Workflow Action Master", action):
			frappe.get_doc(doctype="Workflow Action Master", workflow_action_name=action).insert(ignore_permissions=True)

	for doctype, (states, transitions) in get_workflows().items():
		if doctypes and doctype not in doctypes:
			continue
		name = workflow_name(doctype)
		if frappe.db.exists("Workflow", name):
			if not force:
				continue
			frappe.delete_doc("Workflow", name, ignore_permissions=True, force=True)
		# only take over the document if no other workflow is already active on it
		active_elsewhere = frappe.db.exists("Workflow", {"document_type": doctype, "is_active": 1})
		frappe.get_doc(
			doctype="Workflow",
			workflow_name=name,
			document_type=doctype,
			is_active=0 if active_elsewhere else 1,
			override_status=1 if doctype in KEEP_STATUS else 0,
			# built-in workflow emails need an outgoing email account; the app sends its own alerts
			send_email_alert=0,
			workflow_state_field="workflow_state",
			states=states,
			transitions=transitions,
		).insert(ignore_permissions=True)
