# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Fields the app adds to standard ERPNext documents. All are prefixed muhick_."""

import json

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

BUDGET_STATUS = "\nWithin Budget\nExceeds Budget\nNot Budgeted\nNot Applicable"
# the kinds of work the business takes on: Type of Work on leads, opportunities and bids
TYPES_OF_WORK = ["Works", "Supply and Install", "Supply Only", "Maintenance / Service", "Consultancy", "Car Hire"]
# tables on the lead and the opportunity under the same names, so ERPNext copies their lines from one
# to the other
REQUIREMENTS = dict(
	fieldname="muhick_requirements", label="Requirements", fieldtype="Table", options="Client Requirement",
)
# the types of work of a lead or an opportunity, one or several, under the same name on both so ERPNext copies them
# from the lead; the first one chosen goes in the standard field (the Main Type of Work, hidden), which the lists,
# filters and standard reports read
TYPES_OF_WORK_FIELD = dict(
	fieldname="muhick_types_of_work", label="Type of Work", fieldtype="Table MultiSelect", options="Opportunity Type Detail",
)
# the stage (milestone) of a priced line; the same field on the opportunity, quotation and sales order
# lines, so ERPNext carries it from one to the next, and the project's BOQ takes it as its milestone
STAGE = dict(
	fieldname="muhick_stage", label="Stage", fieldtype="Link", options="Task Type", insert_after="item_code",
)
FINANCIAL_REQUIREMENTS = dict(
	fieldname="muhick_financial_requirements", label="Financial Requirements", fieldtype="Table", options="Financial Requirement",
)
COST_CODE = dict(fieldname="muhick_cost_code", label="Cost Code", fieldtype="Link", options="Cost Code", insert_after="project")
# the opportunity's tables of cost estimate lines, one per sheet of the budget workbook, and the tax computation
ESTIMATE_LINES = dict(fieldtype="Table", options="Project Budget Line")
ESTIMATE_TABLES = [
	"muhick_equipment", "muhick_materials", "muhick_import_taxes", "muhick_freight", "muhick_labour",
	"muhick_preliminaries", "muhick_administrative",
]


# set from the requests behind a document: an administration purchase follows its own approval route
ADMINISTRATION = dict(
	fieldname="muhick_administration", label="Administration Purchase", fieldtype="Check", read_only=1, no_copy=1,
	depends_on="muhick_administration",
)


def _chain(after, fields):
	"""Place each field after the previous one, starting after an existing field."""
	out = []
	for f in fields:
		f = dict(f, insert_after=after)
		out.append(f)
		after = f["fieldname"]
	return out


def _sec(name, label=None, **kw):
	field = dict(fieldname=name, fieldtype="Section Break", **kw)
	if label:
		field["label"] = label
	return field


def _col(name):
	return dict(fieldname=name, fieldtype="Column Break")


def _ro(fieldname, label, fieldtype="Currency", **kw):
	return dict(fieldname=fieldname, label=label, fieldtype=fieldtype, read_only=1, no_copy=1, **kw)


PROJECT = _chain(
	"notes",
	[
		dict(fieldname="muhick_contract_tab", fieldtype="Tab Break", label="Contract and Lifecycle"),
		_sec("muhick_lifecycle_section", "Lifecycle"),
		dict(fieldname="muhick_stage", label="Stage", fieldtype="Select", options="Planning\nExecution\nPractical Completion\nFull Completion", default="Planning", read_only=1, no_copy=1, in_standard_filter=1, in_list_view=1),
		dict(fieldname="muhick_project_category", label="Project Category", fieldtype="Select", options="\nSupply and Install\nSupply Only\nWorks\nConsultancy\nOther"),
		dict(fieldname="muhick_project_manager", label="Project Manager", fieldtype="Link", options="User", in_standard_filter=1),
		dict(fieldname="muhick_sales_engineer", label="Sales Engineer (Result Support)", fieldtype="Link", options="User"),
		_col("muhick_lifecycle_column"),
		_ro("muhick_bid", "Won Bid", "Link", options="Opportunity"),
		_ro("muhick_quotation", "Quotation", "Link", options="Quotation"),
		_ro("muhick_handover", "Sales Handover", "Link", options="Project Handover"),
		_ro("muhick_boq", "Bill of Quantities", "Link", options="Project BOQ"),
		_ro("muhick_budget", "Approved Budget", "Link", options="Project Budget"),
		_ro("muhick_activity_plan", "Approved Activity Plan", "Link", options="Project Activity Plan"),
		_sec("muhick_contract_section", "Contract"),
		dict(fieldname="muhick_contract_no", label="Contract No.", fieldtype="Data"),
		dict(fieldname="muhick_contract_date", label="Contract Date", fieldtype="Date"),
		dict(fieldname="muhick_contract_value", label="Original Contract Value", fieldtype="Currency"),
		_ro("muhick_approved_variations", "Approved Variations"),
		_ro("muhick_revised_contract_value", "Revised Contract Value", bold=1),
		_col("muhick_contract_column"),
		dict(fieldname="muhick_contract_start", label="Contract Start", fieldtype="Date"),
		dict(fieldname="muhick_contract_end", label="Contract End", fieldtype="Date"),
		dict(fieldname="muhick_client_representative", label="Client Representative", fieldtype="Data"),
		dict(fieldname="muhick_site_location", label="Site Location", fieldtype="Data"),
		_sec("muhick_billing_section", "Billing Terms"),
		dict(fieldname="muhick_billing_method", label="Billing Method", fieldtype="Select", options="\nMilestone\nMonthly Valuation\nOne-off at Completion"),
		dict(fieldname="muhick_advance_percent", label="Advance Payment %", fieldtype="Percent"),
		dict(fieldname="muhick_advance_amount", label="Advance Payment Amount", fieldtype="Currency"),
		_col("muhick_billing_column"),
		dict(fieldname="muhick_retention_percent", label="Retention %", fieldtype="Percent"),
		dict(fieldname="muhick_dlp_months", label="Defects Liability Period (Months)", fieldtype="Int"),
		_sec("muhick_site_store_section", "Site Store"),
		_ro("muhick_site_warehouse", "Site Store", "Link", options="Warehouse"),
		_col("muhick_site_store_column"),
		dict(fieldname="muhick_site_store_type", label="Store Run By", fieldtype="Select", options="Company\nClient", default="Company"),
		_sec("muhick_completion_section", "Completion"),
		_ro("muhick_practical_completion_date", "Practical Completion Date", "Date"),
		_ro("muhick_dlp_end_date", "Defects Liability Ends On", "Date"),
		_col("muhick_completion_column"),
		_ro("muhick_final_completion_date", "Full Completion Date", "Date"),
		_ro("muhick_last_dlp_reminder", "Last DLP Reminder", "Date", hidden=1),
		_sec("muhick_position_section", "Certified Position"),
		_ro("muhick_certified_to_date", "Certified to Date"),
		_ro("muhick_retention_held", "Retention Held by Client"),
		_col("muhick_position_column"),
		_ro("muhick_retention_released", "Retention Released"),
		_ro("muhick_advance_recovered", "Advance Recovered"),
		_sec("muhick_opening_section", "Position Before Go-Live", collapsible=1),
		dict(fieldname="muhick_opening_certified", label="Certified Before Go-Live", fieldtype="Currency"),
		dict(fieldname="muhick_opening_retention_held", label="Retention Held Before Go-Live", fieldtype="Currency"),
		_col("muhick_opening_column"),
		dict(fieldname="muhick_opening_retention_released", label="Retention Released Before Go-Live", fieldtype="Currency"),
		dict(fieldname="muhick_opening_advance_recovered", label="Advance Recovered Before Go-Live", fieldtype="Currency"),
		_sec("muhick_brands_section", "Client-Approved Brands and Specifications"),
		dict(fieldname="muhick_approved_brands", label="Approved Brands", fieldtype="Table", options="Project Approved Brand"),
		dict(fieldname="muhick_schedule_tab", fieldtype="Tab Break", label="Activity Schedule"),
		dict(fieldname="muhick_schedule_view", label="Activity Schedule", fieldtype="HTML"),
	],
)

# never on a print: orders and requests for quotation go to suppliers
BUDGET_CHECK = [
	_sec("muhick_budget_section", "Budget Check", print_hide=1),
	dict(fieldname="muhick_budget_status", label="Budget Status", fieldtype="Select", options=BUDGET_STATUS, read_only=1, no_copy=1, in_standard_filter=1, print_hide=1),
	_col("muhick_budget_column"),
	dict(fieldname="muhick_budget_remarks", label="Budget Check", fieldtype="Small Text", read_only=1, no_copy=1, print_hide=1),
]

# where the goods are, from a list anyone handling them can add to, and the consignment that tells
CONSIGNMENT_PLACE = [
	dict(fieldname="muhick_location", label="Location", fieldtype="Link", options="Location", in_standard_filter=1, allow_on_submit=1, no_copy=1, print_hide=1),
	dict(fieldname="muhick_import_shipment", label="Consignment", fieldtype="Link", options="Import Shipment", in_standard_filter=1, allow_on_submit=1, no_copy=1, print_hide=1),
]

MATERIAL_REQUEST = _chain(
	"amended_from",
	[
		_sec("muhick_project_section", "Project and Budget"),
		dict(fieldname="muhick_request_origin", label="Request From", fieldtype="Select", options="\nProject\nDefects Liability\nSite Store\nUser Department\nAdministration\nFixed Asset", in_standard_filter=1),
		ADMINISTRATION,
		dict(fieldname="muhick_project", label="Project", fieldtype="Link", options="Project", in_standard_filter=1),
		# the milestones a request takes its items from, one or several; each line keeps the one it is for, and the
		# first one chosen stays in the Main Milestone (hidden), which the lists and the milestone's own page read
		dict(fieldname="muhick_milestones", label="Milestones", fieldtype="Table MultiSelect", options="Milestone Detail", mandatory_depends_on="eval:doc.muhick_project && doc.muhick_request_origin=='Project'"),
		dict(fieldname="muhick_phase", label="Main Milestone", fieldtype="Link", options="Task", mandatory_depends_on="", hidden=1, read_only=1),
		_col("muhick_project_column"),
		dict(fieldname="muhick_budget_status", label="Budget Status", fieldtype="Select", options=BUDGET_STATUS, read_only=1, no_copy=1, in_standard_filter=1, allow_on_submit=1),
		dict(fieldname="muhick_budget_remarks", label="Budget Check", fieldtype="Small Text", read_only=1, no_copy=1, allow_on_submit=1),
		dict(fieldname="muhick_out_of_phase", label="Outside the Current Phase", fieldtype="Check", read_only=1, no_copy=1),
		dict(fieldname="muhick_justification", label="Justification", fieldtype="Small Text"),
		_col("muhick_urgency_column"),
		dict(fieldname="muhick_priority", label="Priority", fieldtype="Select", options="Normal\nHigh\nUrgent", default="Normal", in_standard_filter=1),
		dict(fieldname="muhick_priority_reason", label="Reason for the Priority", fieldtype="Small Text", depends_on="eval:doc.muhick_priority!='Normal'", mandatory_depends_on="eval:doc.muhick_priority=='Urgent'"),
		dict(fieldname="muhick_stock_status", label="Stock Check", fieldtype="Select", options="\nIn Stock\nInsufficient Stock\nNot Applicable", read_only=1, no_copy=1),
		dict(fieldname="muhick_spec_exception", label="Brand / Specification Check", fieldtype="Small Text", read_only=1, no_copy=1),
		dict(fieldname="muhick_stock_note", label="Already Held in Stock", fieldtype="Small Text", read_only=1, no_copy=1),
	],
)

PURCHASE_INVOICE = _chain(
	"hold_comment",
	[
		_sec("muhick_match_section", "Three-Way Match"),
		dict(fieldname="muhick_match_status", label="Match Status", fieldtype="Select", options="\nNot Applicable\nMatched\nAwaiting Goods\nException\nOverridden", read_only=1, no_copy=1, in_standard_filter=1, allow_on_submit=1),
		_ro("muhick_match_overridden_by", "Override By", "Link", options="User", allow_on_submit=1),
		_col("muhick_match_column"),
		dict(fieldname="muhick_match_remarks", label="Match Exceptions", fieldtype="Small Text", read_only=1, no_copy=1, allow_on_submit=1),
	],
) + _chain(
	"project",
	[
		dict(fieldname="muhick_subcontract_agreement", label="Subcontract Agreement", fieldtype="Link", options="Subcontract Agreement", no_copy=1),
		dict(fieldname="muhick_service_receipt_note", label="Service Receipt Note", fieldtype="Link", options="Service Receipt Note", no_copy=1),
		*BUDGET_CHECK,
	],
) + _chain("company", CONSIGNMENT_PLACE)

CUSTOM_FIELDS = {
	"Project": PROJECT,
	"Material Request": MATERIAL_REQUEST,
	"Material Request Item": [
		dict(COST_CODE),
		# the milestone a line is for, among those of its request; the column shows when the request has several
		dict(fieldname="muhick_phase", label="Milestone", fieldtype="Link", options="Task", insert_after="item_name", in_list_view=1, columns=2, print_hide=1),
	],
	"Purchase Order Item": [dict(COST_CODE)],
	"Purchase Receipt Item": [dict(COST_CODE)],
	"Supplier Quotation Item": [
		dict(COST_CODE, print_hide=1),
		*_chain(
			"amount",
			[
				_ro("muhick_budget_qty", "Budget Qty", "Float", in_list_view=1, columns=1, print_hide=1),
				_ro("muhick_budget_rate", "Budget Rate", "Currency", options="Company:company:default_currency", in_list_view=1, columns=1, print_hide=1),
				# chosen on an approved Supplier Evaluation: only such a line goes on a requisition
				_ro("muhick_selected", "Chosen", "Check", allow_on_submit=1, print_hide=1),
				_ro("muhick_supplier_evaluation", "Supplier Evaluation", "Link", options="Supplier Evaluation", allow_on_submit=1, print_hide=1),
			],
		),
	],
	"Purchase Invoice Item": [dict(COST_CODE)],
	"Purchase Invoice": PURCHASE_INVOICE,
	"Stock Entry": _chain(
		"project",
		[
			dict(fieldname="muhick_phase", label="Milestone / Phase", fieldtype="Link", options="Task"),
			_ro("muhick_purchase_order", "Delivery of Purchase Order", "Link", options="Purchase Order"),
			dict(fieldname="muhick_is_disposal", label="Disposal / Write-Off", fieldtype="Check", depends_on="eval:doc.purpose=='Material Issue'"),
			dict(fieldname="muhick_disposal_reason", label="Reason for Disposal", fieldtype="Small Text", depends_on="eval:doc.muhick_is_disposal", mandatory_depends_on="eval:doc.muhick_is_disposal"),
			dict(fieldname="muhick_approval_route", label="Approval Needed From", fieldtype="Select", options="\nProcurement Manager\nFinance", read_only=1, no_copy=1),
		],
	),
	"Stock Entry Detail": _chain(
		"project",
		[
			dict(COST_CODE),
			dict(fieldname="muhick_charge_to_project", label="Charge to Project Budget", fieldtype="Check"),
		],
	),
	# a project's claim is its draft invoice: the milestone it bills, its number, the client's certificate, and the retention
	# and advance recovery under it
	"Sales Invoice": _chain(
		"project",
		[
			_sec("muhick_claim_section", "Claim and Certificate", depends_on="eval:doc.project"),
			dict(fieldname="muhick_phase", label="Milestone / Phase", fieldtype="Link", options="Task"),
			_ro("muhick_claim_no", "Claim No.", "Int", depends_on="eval:doc.muhick_claim_no"),
			_ro("muhick_claimed_amount", "Amount Claimed", options="currency", depends_on="eval:doc.muhick_claimed_amount"),
			_col("muhick_claim_column"),
			dict(fieldname="muhick_certificate_no", label="Certificate No.", fieldtype="Data", no_copy=1, depends_on="eval:doc.muhick_claim_no"),
			dict(fieldname="muhick_certificate_date", label="Certificate Date", fieldtype="Date", no_copy=1, depends_on="eval:doc.muhick_claim_no"),
			dict(fieldname="muhick_signed_certificate", label="Signed Certificate", fieldtype="Attach", no_copy=1, depends_on="eval:doc.muhick_claim_no"),
			_col("muhick_deductions_column"),
			_ro("muhick_retention_percent", "Retention %", "Percent", depends_on="eval:doc.muhick_retention_percent"),
			_ro("muhick_retention_amount", "Retention Held", options="currency", depends_on="eval:doc.muhick_retention_amount"),
			_ro("muhick_advance_to_recover", "Advance to Recover", options="currency", depends_on="eval:doc.muhick_advance_to_recover"),
		],
	),
	# the BOQ or variation line an invoice line bills, and what was claimed of it before
	"Sales Invoice Item": _chain(
		"item_name",
		[
			dict(fieldname="muhick_boq_row", label="BOQ Line", fieldtype="Data", read_only=1, hidden=1),
			dict(fieldname="muhick_source_type", label="Billed From", fieldtype="Select", options="\nBOQ\nVariation", read_only=1, depends_on="eval:doc.muhick_boq_row"),
			dict(fieldname="muhick_item_no", label="BOQ Item No.", fieldtype="Data", read_only=1, depends_on="eval:doc.muhick_boq_row"),
			dict(fieldname="muhick_contract_qty", label="Contract Qty", fieldtype="Float", read_only=1, depends_on="eval:doc.muhick_boq_row"),
			dict(fieldname="muhick_previous_qty", label="Claimed Before (Qty)", fieldtype="Float", read_only=1, depends_on="eval:doc.muhick_boq_row"),
			dict(fieldname="muhick_claimed_qty", label="Qty Sent to the Client", fieldtype="Float", read_only=1, no_copy=1, depends_on="eval:doc.muhick_claimed_qty"),
		],
	),
	"Sales Order": [
		dict(fieldname="muhick_sale_type", label="Sale Type", fieldtype="Select", options="\nStock\nProject\nAdditions", insert_after="order_type", reqd=1, allow_on_submit=1),
	],
	# a milestone (phase) is a group task, its activities are child tasks; these hold what the approved plan sets
	"Task": _chain(
		"is_milestone",
		[
			_sec("muhick_overview_section", "Milestone Overview", depends_on="eval:doc.is_group && !doc.__islocal"),
			dict(fieldname="muhick_milestone_overview", label="Milestone Overview", fieldtype="HTML"),
			_sec("muhick_plan_section", "Milestone Plan and Billing", collapsible=1),
			_ro("muhick_activity_plan", "Activity Plan", "Link", options="Project Activity Plan"),
			_ro("muhick_baseline_start", "Baseline Start", "Date"),
			_ro("muhick_baseline_end", "Baseline End", "Date"),
			_col("muhick_plan_column"),
			_ro("muhick_is_billing_milestone", "Billing Milestone", "Check", depends_on="eval:doc.is_group"),
			_ro("muhick_planned_valuation", "Planned Valuation", depends_on="eval:doc.is_group"),
			_ro("muhick_planned_claim_date", "Planned Claim Date", "Date", depends_on="eval:doc.is_group"),
			_ro("muhick_billing_status", "Billing Status", "Select", options="\nClaimed\nCertified", depends_on="eval:doc.is_group"),
			_ro("muhick_signoff_requested_on", "Client Sign-off Requested On", "Date", depends_on="eval:doc.is_group"),
			_ro("muhick_client_signed_off_on", "Client Signed Off On", "Date", depends_on="eval:doc.is_group"),
		],
	),
	"Item": [
		dict(fieldname="muhick_cost_code", label="Default Cost Code", fieldtype="Link", options="Cost Code", insert_after="item_group"),
	],
	"Warehouse": _chain(
		"warehouse_type",
		[
			dict(fieldname="muhick_store_type", label="Store Type", fieldtype="Select", options="\nCentral Store\nSite Store\nClient Store\nGoods In Transit\nQuarantine", in_standard_filter=1),
			dict(fieldname="muhick_project", label="Project", fieldtype="Link", options="Project", depends_on="eval:in_list(['Site Store','Client Store'], doc.muhick_store_type)"),
			dict(fieldname="muhick_stock_ownership", label="Stock Owned By", fieldtype="Select", options="\nCompany\nProject\nClient"),
		],
	),
	"Supplier": [
		dict(fieldname="muhick_is_subcontractor", label="Is Subcontractor", fieldtype="Check", insert_after="is_transporter"),
		*_chain(
			"customer_numbers",
			[
				dict(fieldname="muhick_onboarding_tab", fieldtype="Tab Break", label="Onboarding"),
				dict(fieldname="muhick_onboarding_status", label="Onboarding Status", fieldtype="Select", options="\nNot Required\nPending\nApproved\nRejected", in_standard_filter=1, no_copy=1),
				_ro("muhick_onboarding_approved_by", "Approved By", "Link", options="User"),
				dict(fieldname="muhick_onboarding_checklist", label="Onboarding Requirements", fieldtype="Table", options="Supplier Onboarding Item"),
			],
		),
	],
	"Request for Quotation": _chain("suppliers", BUDGET_CHECK),
	"Supplier Quotation": _chain("company", [ADMINISTRATION]) + _chain("project", BUDGET_CHECK),
	"Purchase Receipt": _chain(
		"company",
		[
			ADMINISTRATION,
			dict(fieldname="muhick_price_change_reason", label="Reason for the Price Change", fieldtype="Small Text", depends_on="muhick_administration"),
		],
	)
	+ _chain("project", BUDGET_CHECK)
	+ _chain(
		"supplier_delivery_note",
		[_ro("muhick_estimated_arrival", "Estimated Date of Arrival", "Date"), *CONSIGNMENT_PLACE],
	),
	"Payment Request": _chain("company", [ADMINISTRATION]),
	"Landed Cost Voucher": _chain("company", [_ro("muhick_import_shipment", "Consignment", "Link", options="Import Shipment")]),
	"Purchase Order": _chain(
		"project",
		[
			_ro("muhick_procurement_requisition", "Procurement Requisition", "Link", options="Procurement Requisition"),
			dict(fieldname="muhick_procurement_type", label="Procurement Type", fieldtype="Select", options="\nLocal\nInternational", read_only_depends_on="muhick_procurement_requisition"),
			ADMINISTRATION,
			dict(fieldname="muhick_payment_type", label="Payment Terms Type", fieldtype="Select", options="\nAdvance\nOn Delivery\nCredit\nLetter of Credit"),
			dict(fieldname="muhick_advance_percent", label="Advance %", fieldtype="Percent", depends_on="eval:doc.muhick_payment_type=='Advance'"),
			dict(fieldname="muhick_credit_days", label="Credit Days", fieldtype="Int", depends_on="eval:doc.muhick_payment_type=='Credit'"),
			dict(fieldname="muhick_mode_of_payment", label="Mode of Payment", fieldtype="Link", options="Mode of Payment"),
			_ro("muhick_paid_on_requisition", "Paid on the Requisition", "Currency", options="Company:company:default_currency", depends_on="muhick_paid_on_requisition"),
			dict(fieldname="muhick_delivery_location", label="Delivery Location", fieldtype="Link", options="Location"),
			dict(fieldname="muhick_delivery_period", label="Delivery Period / Lead Time", fieldtype="Data"),
			dict(fieldname="muhick_estimated_arrival", label="Estimated Date of Arrival", fieldtype="Date", allow_on_submit=1),
			dict(fieldname="muhick_acceptance_criteria", label="Acceptance Criteria", fieldtype="Small Text"),
			_ro("muhick_risk_class", "Risk Class", "Select", options="\nLow\nMedium\nHigh"),
			_ro("muhick_approval_route", "Approval Route", "Select", options="\nFirst Approver Only\nUp to Second Approver\nFull Route"),
			*BUDGET_CHECK,
		],
	),
	"Payment Entry": _chain(
		"project",
		[
			dict(fieldname="muhick_payment_plan", label="Payment Plan", fieldtype="Link", options="Payment Plan", no_copy=1),
			dict(fieldname="muhick_payment_plan_line", label="Payment Plan Line", fieldtype="Data", hidden=1, no_copy=1),
			_ro("muhick_procurement_requisition", "Procurement Requisition", "Link", options="Procurement Requisition"),
			_ro("muhick_subcontract_advance", "Subcontract Advance", "Link", options="Subcontract Advance"),
			_ro("muhick_resource_allocation", "Resource Allocation", "Link", options="Resource Allocation"),
			dict(fieldname="muhick_allocation_refund", label="Resource Allocation Refund", fieldtype="Data", hidden=1, no_copy=1),
		],
	),
	# a BOQ line keeps the currency it is quoted in: its bid price and amount in it, converted to the bid's at the exchange
	# rate the estimate has for that currency; one from the estimate takes its item, unit, quantity and cost price from
	# there. Its gross profit is its bid amount less its cost, in the bid's currency
	"Opportunity Item": [
		dict(STAGE, in_list_view=1, columns=2, read_only_depends_on="eval:doc.muhick_from_estimate"),
		*_chain(
			"amount",
			[
				dict(
					fieldname="muhick_cost_rate", label="Cost Price", fieldtype="Currency", options="currency", columns=2,
					read_only_depends_on="eval:doc.muhick_from_estimate",
				),
				_ro("muhick_gross_profit", "Gross Profit", "Currency", options="currency", columns=2),
			],
		),
		*_chain(
			"base_amount",
			[
				dict(fieldname="muhick_currency", label="Currency", fieldtype="Link", options="Currency", read_only_depends_on="eval:doc.muhick_from_estimate"),
				dict(fieldname="muhick_currency_rate", label="Bid Price (Line Currency)", fieldtype="Currency", options="muhick_currency"),
				_ro("muhick_currency_amount", "Bid Amount (Line Currency)", "Currency", options="muhick_currency"),
				dict(fieldname="muhick_exchange_rate", label="Exchange Rate", fieldtype="Float", default="1", precision="9"),
				dict(fieldname="muhick_from_estimate", label="From the Estimate", fieldtype="Check", hidden=1, read_only=1, no_copy=1),
			],
		),
	],
	"Quotation Item": [dict(STAGE)],
	"Sales Order Item": [dict(STAGE)],
	"Journal Entry": [
		_ro("muhick_reimbursement_claim", "Reimbursement Claim", "Link", options="Reimbursement Claim", insert_after="user_remark"),
		_ro("muhick_payment_plan", "Payment Plan", "Link", options="Payment Plan", insert_after="muhick_reimbursement_claim"),
		dict(fieldname="muhick_payment_plan_line", label="Payment Plan Line", fieldtype="Data", hidden=1, no_copy=1, insert_after="muhick_payment_plan"),
		dict(fieldname="muhick_requisition_type", label="Requisition Type", fieldtype="Link", options="DocType", hidden=1, read_only=1, no_copy=1, insert_after="muhick_payment_plan_line"),
		dict(fieldname="muhick_requisition", label="Requisition", fieldtype="Dynamic Link", options="muhick_requisition_type", read_only=1, no_copy=1, depends_on="muhick_requisition", insert_after="muhick_requisition_type"),
		dict(fieldname="muhick_requisition_step", label="Requisition Step", fieldtype="Data", read_only=1, no_copy=1, depends_on="muhick_requisition", insert_after="muhick_requisition"),
		# the invoice whose project's work in progress this entry took to cost of sales
		_ro("muhick_sales_invoice", "Sales Invoice", "Link", options="Sales Invoice", depends_on="muhick_sales_invoice", insert_after="muhick_requisition_step"),
	],
	# the account people's cash is held on until they account for it, each under their own name as its party
	"Company": [
		dict(fieldname="muhick_staff_advance_account", label="Staff Advance Account", fieldtype="Link", options="Account", insert_after="default_payable_account"),
		# what is issued or delivered to a project, held until the project is invoiced
		dict(
			fieldname="muhick_project_wip_account",
			label="Project WIP Account",
			fieldtype="Link",
			options="Account",
			insert_after="default_expense_account",
			link_filters=json.dumps([["Account", "company", "=", "eval:doc.name"], ["Account", "root_type", "=", "Asset"], ["Account", "is_group", "=", 0]]),
		),
	],
	"Lead": [
		# the lead's own Email belongs to its contact person; the organisation has its own
		dict(fieldname="muhick_company_email", label="Company Email", fieldtype="Data", options="Email", insert_after="company_name"),
	]
	+ _chain(
		"request_type",
		[
			dict(TYPES_OF_WORK_FIELD),
			_sec("muhick_requirement_section"),
			dict(REQUIREMENTS),
			_sec("muhick_financial_section"),
			dict(FINANCIAL_REQUIREMENTS),
		],
	)
	# what the go / no-go rests on; the opportunity takes it over under the same field names
	+ _chain(
		"qualified_on",
		[
			dict(fieldname="muhick_submission_deadline", label="Submission Deadline", fieldtype="Datetime"),
			dict(fieldname="muhick_site_visit_required", label="Site Visit Required", fieldtype="Check"),
			dict(fieldname="muhick_site_visit_date", label="Site Visit Date", fieldtype="Date", depends_on="eval:doc.muhick_site_visit_required"),
			dict(fieldname="muhick_qualification_notes", label="Why Pursue / Not Pursue", fieldtype="Small Text", mandatory_depends_on="eval:doc.qualification_status=='Not Pursued'"),
		],
	),
	# the bid itself, from the tender to the outcome. The tender details come over from the lead,
	# whose fields have the same names; a loss is recorded with ERPNext's lost reasons and competitors.
	"Opportunity": [
		_ro("muhick_stage_since", "In This Status Since", "Date", insert_after="sales_stage"),
		dict(TYPES_OF_WORK_FIELD, reqd=1, insert_after="opportunity_type"),
	]
	# the opportunity's milestones from the lead to the project, each carrying a weight, and its progress
	+ _chain(
		"probability",
		[
			_ro(
				"muhick_progress", "Progress %", "Percent", in_list_view=1,
			),
			_sec("muhick_milestones_section", "Opportunity Milestones"),
			dict(
				fieldname="muhick_milestones", label="Milestones", fieldtype="Table", options="Opportunity Milestone Line",
			),
		],
	)
	+ _chain(
		"competitors",
		[
			dict(fieldname="muhick_bid_tab", fieldtype="Tab Break", label="Bid"),
			# the bid status and the expected award date (standard fields) sit here
			_sec("muhick_status_section", "Bid Status"),
			_col("muhick_status_column"),
			_sec("muhick_tender_section", "Tender"),
			dict(fieldname="muhick_tender_reference", label="Tender Reference", fieldtype="Data"),
			dict(fieldname="muhick_advert", label="Advert / Invitation", fieldtype="Attach"),
			_col("muhick_tender_column"),
			dict(fieldname="muhick_submission_deadline", label="Submission Deadline", fieldtype="Datetime", in_list_view=1),
			dict(fieldname="muhick_site_visit_required", label="Site Visit Required", fieldtype="Check"),
			dict(fieldname="muhick_site_visit_date", label="Site Visit Date", fieldtype="Date", depends_on="eval:doc.muhick_site_visit_required"),
			dict(
				fieldname="muhick_site_visit_report", label="Site Visit Report", fieldtype="Attach",
				depends_on="eval:doc.muhick_site_visit_required",
			),
			dict(
				fieldname="muhick_site_visit_findings", label="Site Visit Findings", fieldtype="Small Text",
				depends_on="eval:doc.muhick_site_visit_required",
			),
			_col("muhick_tender_column_2"),
			dict(fieldname="muhick_qualification_notes", label="Why Pursue", fieldtype="Small Text"),
			_sec("muhick_compliance_section"),
			dict(
				REQUIREMENTS, label="Requirements and Compliance",
			),
			_sec("muhick_financial_section"),
			dict(FINANCIAL_REQUIREMENTS),
			_sec("muhick_preparation_section", "Bid Preparation"),
			dict(
				fieldname="muhick_estimated_cost", label="Estimated Cost", fieldtype="Currency", options="currency",
				read_only_depends_on=f"eval:{json.dumps(ESTIMATE_TABLES)}.some((table) => (doc[table] || []).length)",
			),
			_ro("muhick_margin_percent", "Margin %", "Percent", in_list_view=1),
			_col("muhick_preparation_column"),
			_ro(
				"muhick_administrative_bid_ready", "Administrative Bid Ready", "Check",
			),
			_ro(
				"muhick_technical_bid_ready", "Technical Bid Ready", "Check",
			),
			_ro(
				"muhick_financial_bid_ready", "Financial Bid Ready", "Check",
			),
			_sec(
				"muhick_documents_section", "Bid Documents",
			),
			dict(
				fieldname="muhick_checklist", label="Document Checklist", fieldtype="Table", options="Bid Checklist Item",
			),
			_sec(
				"muhick_submission_section", "Submission",
			),
			dict(fieldname="muhick_submitted_at", label="Submitted On", fieldtype="Datetime"),
			dict(fieldname="muhick_submission_mode", label="Submission Mode", fieldtype="Select", options="\nPhysical\nEmail\nFlash Disk\nPortal"),
			dict(fieldname="muhick_copies", label="Copies", fieldtype="Int"),
			_col("muhick_submission_column"),
			dict(fieldname="muhick_delivered_by", label="Delivered By", fieldtype="Link", options="User"),
			dict(fieldname="muhick_received_by", label="Received By", fieldtype="Data"),
			dict(
				fieldname="muhick_acknowledgement", label="Acknowledgement", fieldtype="Attach",
			),
			_sec(
				"muhick_follow_up_section", "Follow-up After Submission", depends_on="eval:doc.muhick_submitted_at",
			),
			_ro("muhick_next_follow_up", "Next Follow-up On", "Date"),
			dict(fieldname="muhick_follow_ups", label="Follow-ups", fieldtype="Table", options="Bid Follow-up"),
			_sec("muhick_security_section", "Bid Security"),
			dict(fieldname="muhick_bid_security_required", label="Bid Security Required", fieldtype="Check", read_only=1),
			dict(fieldname="muhick_bid_security_amount", label="Bid Security Amount", fieldtype="Currency", options="currency", read_only=1, depends_on="eval:doc.muhick_bid_security_required"),
			_col("muhick_security_column"),
			dict(fieldname="muhick_bid_security", label="Bid Security", fieldtype="Link", options="Bank Instrument", depends_on="eval:doc.muhick_bid_security_required"),
			_sec(
				"muhick_outcome_section", "Outcome",
			),
			_ro("muhick_bid_outcome", "Outcome Report", "Link", options="Bid Outcome"),
			_ro("muhick_award_notice", "Best Evaluated Bidder Notice", "Attach"),
			_ro("muhick_outcome_date", "Outcome Date", "Date"),
			_col("muhick_outcome_column"),
			_ro(
				"muhick_outcome_notes", "Why It Was Won, Lost or Closed, and the Lessons", "Small Text",
				mandatory_depends_on="", 
			),
		],
	)
	# what the works will cost, sheet by sheet as the business's budget workbook: a table of lines per section (the
	# lines of the project budget it becomes at handover), the tax computation, the budget summary and the
	# profitability
	+ _chain(
		"total",
		[
			# under the BOQ, what it comes to in each currency and in the bid's, the exchange rates and the taxes
			_sec("muhick_boq_totals_section"),
			dict(fieldname="muhick_boq_totals", label="BOQ Totals", fieldtype="HTML"),
			# tools and equipment are kept with the equipment
			dict(fieldname="muhick_equipment_tab", fieldtype="Tab Break", label="Equipment"),
			dict(
				ESTIMATE_LINES, fieldname="muhick_equipment", label="Equipment and Tools",
			),
			dict(fieldname="muhick_equipment_totals", label="Equipment Totals", fieldtype="HTML"),
			dict(fieldname="muhick_materials_tab", fieldtype="Tab Break", label="Installation Materials"),
			dict(
				ESTIMATE_LINES, fieldname="muhick_materials", label="Installation Materials",
			),
			dict(fieldname="muhick_materials_totals", label="Installation Materials Totals", fieldtype="HTML"),
			dict(fieldname="muhick_taxes_tab", fieldtype="Tab Break", label="Taxes"),
			dict(
				fieldname="muhick_import_taxes", label="Import Taxes", fieldtype="Table", options="Import Tax Line",
			),
			# the VAT on the local purchases, worked out from the lines. read_only=0 is named on purpose: the field was
			# read only once, which hides an empty table, and migrate only changes what a field's dict names
			dict(
				fieldname="muhick_local_taxes", label="Local Taxes", fieldtype="Table", options="Local Tax Line",
				read_only=0,
			),
			dict(
				ESTIMATE_LINES, fieldname="muhick_freight", label="Freight and Clearing",
			),
			dict(fieldname="muhick_taxes_totals", label="Taxes and Freight Totals", fieldtype="HTML"),
			dict(fieldname="muhick_labour_tab", fieldtype="Tab Break", label="Labour"),
			dict(
				ESTIMATE_LINES, fieldname="muhick_labour", label="Labour Requirements"			),
			dict(fieldname="muhick_labour_totals", label="Labour Totals", fieldtype="HTML"),
			dict(fieldname="muhick_overheads_tab", fieldtype="Tab Break", label="Administrative"),
			dict(
				ESTIMATE_LINES, fieldname="muhick_preliminaries", label="Preliminaries",
			),
			dict(
				ESTIMATE_LINES, fieldname="muhick_administrative", label="Administrative Costs",
			),
			dict(fieldname="muhick_overheads_totals", label="Preliminaries and Administrative Totals", fieldtype="HTML"),
			dict(fieldname="muhick_summary_tab", fieldtype="Tab Break", label="Budget Summary"),
			dict(fieldname="muhick_budget_summary", label="Budget Summary", fieldtype="HTML"),
			dict(fieldname="muhick_profitability_tab", fieldtype="Tab Break", label="Profitability"),
			dict(fieldname="muhick_profitability", label="Profitability", fieldtype="HTML"),
		],
	),
}

# the lead screen: every lead is an organisation (a company or a public body). Who it is, what it
# wants and where it came from come first, then its contact person and the go / no-go; fields the
# business does not use are hidden further down
LEAD_ORDER = [
	"naming_series", "company_name", "type", "market_segment",
	"column_break_1", "muhick_company_email", "phone", "website", "city",
	"col_break123", "muhick_types_of_work", "request_type", "utm_source", "customer", "lead_owner", "status",
	"muhick_requirement_section", "muhick_requirements", "muhick_financial_section", "muhick_financial_requirements",
	"contact_info_tab", "salutation", "first_name", "middle_name", "last_name", "job_title", "gender",
	"column_break_20", "mobile_no", "whatsapp_no", "phone_ext",
	"column_break_16", "email_id", "lead_name",
	"qualification_tab", "muhick_submission_deadline", "muhick_site_visit_required", "muhick_site_visit_date",
	"column_break_64", "qualification_status", "muhick_qualification_notes",
	"qualified_by", "qualified_on",
	"address_section", "address_html", "column_break_38", "state", "country", "territory", "column_break2", "contact_html",
	"organization_section", "no_of_employees", "column_break_28", "annual_revenue", "industry", "column_break_31", "fax",
	"utm_analytics_section", "utm_medium", "column_break_gkxo", "utm_campaign", "utm_content",
	"other_info_tab", "company", "column_break_22", "language", "image", "title", "column_break_50", "disabled",
	"unsubscribed", "blog_subscriber",
	"activities_tab", "open_activities_html", "all_activities_section", "all_activities_html",
	"notes_tab", "notes_html", "notes",
	"dashboard_tab",
]
# the opportunity reads like its lead: the organisation, what it wants, where it came from and who
# runs it, then its progress and milestones, and its contact person and addresses at the bottom of the
# Details tab (the Contacts tab, left empty, does not show); the bid's status (its sales stage) opens the
# Bid tab
OPPORTUNITY_ORDER = [
	"naming_series", "opportunity_from", "party_name", "customer_name", "status",
	"column_break0", "muhick_types_of_work", "opportunity_type", "utm_source", "opportunity_owner",
	"column_break_10", "transaction_date", "muhick_progress", "probability",
	"muhick_milestones_section", "muhick_milestones",
	"organization_details_section", "no_of_employees", "annual_revenue", "customer_group",
	"column_break_23", "industry", "market_segment", "website",
	"column_break_31", "city", "state", "country", "territory",
	"section_break_14", "currency", "column_break_36", "conversion_rate", "column_break_17", "opportunity_amount",
	"base_opportunity_amount",
	"utm_analytics_section", "utm_medium", "column_break_emai", "utm_campaign", "utm_content",
	"more_info", "company", "column_break1", "language", "amended_from", "title", "first_response_time",
	"lost_detail_section", "lost_reasons", "order_lost_reason", "column_break_56", "competitors",
	"primary_contact_section", "contact_person", "job_title", "column_break_54", "contact_email",
	"contact_mobile", "column_break_22", "whatsapp", "phone", "phone_ext",
	"address_contact_section", "address_html", "customer_address", "address_display", "column_break3", "contact_html",
	"contact_display",
	"muhick_bid_tab", "muhick_status_section", "sales_stage", "muhick_stage_since", "muhick_status_column", "expected_closing",
	"muhick_tender_section", "muhick_tender_reference", "muhick_advert", "muhick_tender_column",
	"muhick_submission_deadline", "muhick_site_visit_required", "muhick_site_visit_date", "muhick_site_visit_report",
	"muhick_site_visit_findings", "muhick_tender_column_2",
	"muhick_qualification_notes", "muhick_compliance_section", "muhick_requirements", "muhick_financial_section",
	"muhick_financial_requirements",
	"muhick_preparation_section", "muhick_estimated_cost", "muhick_margin_percent", "muhick_preparation_column",
	"muhick_administrative_bid_ready", "muhick_technical_bid_ready", "muhick_financial_bid_ready",
	"muhick_documents_section", "muhick_checklist",
	"muhick_submission_section", "muhick_submitted_at", "muhick_submission_mode", "muhick_copies", "muhick_submission_column",
	"muhick_delivered_by", "muhick_received_by", "muhick_acknowledgement",
	"muhick_follow_up_section", "muhick_next_follow_up", "muhick_follow_ups",
	"muhick_security_section", "muhick_bid_security_required", "muhick_bid_security_amount", "muhick_security_column",
	"muhick_bid_security",
	"muhick_outcome_section", "muhick_bid_outcome", "muhick_award_notice", "muhick_outcome_date", "muhick_outcome_column",
	"muhick_outcome_notes",
	"contact_info",
	"items_section", "items", "section_break_32", "base_total", "column_break_33", "total",
	"muhick_boq_totals_section", "muhick_boq_totals",
	"muhick_equipment_tab", "muhick_equipment", "muhick_equipment_totals",
	"muhick_materials_tab", "muhick_materials", "muhick_materials_totals",
	"muhick_taxes_tab", "muhick_import_taxes", "muhick_local_taxes", "muhick_freight", "muhick_taxes_totals",
	"muhick_labour_tab", "muhick_labour", "muhick_labour_totals",
	"muhick_overheads_tab", "muhick_preliminaries", "muhick_administrative", "muhick_overheads_totals",
	"muhick_summary_tab", "muhick_budget_summary", "muhick_profitability_tab", "muhick_profitability",
	"activities_tab", "open_activities_html", "all_activities_section", "all_activities_html",
	"notes_tab", "notes_html", "notes",
	"dashboard_tab",
]
OPPORTUNITY_HIDDEN = (
	"probability", "no_of_employees", "annual_revenue", "industry", "utm_medium", "utm_campaign", "utm_content",
	"language", "phone_ext",
)
LEAD_HIDDEN = (
	"lead_name", "middle_name", "gender", "phone_ext", "no_of_employees", "annual_revenue", "industry", "fax",
	"utm_medium", "utm_campaign", "utm_content", "language", "unsubscribed", "blog_subscriber",
)


# standard fields shown the way this app uses them: (doctype, field or None for the doctype, property, value, type)
PROPERTY_SETTERS = (
	("Task", "parent_task", "label", "Milestone / Phase", "Data"),
	("Task", "parent_task", "description", "", "Text"),
	("Task", "parent_task", "in_list_view", "1", "Check"),
	("Task", "parent_task", "in_standard_filter", "1", "Check"),
	# links to a task show its name (subject), not TASK-2026-00012
	("Task", None, "show_title_field_in_link", "1", "Check"),
	("Lead", None, "field_order", json.dumps(LEAD_ORDER), "Data"),
	("Lead", "company_name", "label", "Organisation", "Data"),
	("Lead", "company_name", "reqd", "1", "Check"),
	("Lead", "company_name", "description", "", "Text"),
	("Lead", "type", "options", "\nClient\nMain Contractor\nConsultant", "Text"),
	("Lead", "type", "description", "", "Text"),
	("Lead", "market_segment", "label", "Sector", "Data"),
	# the types of work are chosen in their own table, one or several; this keeps the first, which the list shows
	("Lead", "request_type", "label", "Main Type of Work", "Data"),
	("Lead", "request_type", "hidden", "1", "Check"),
	("Lead", "request_type", "options", "\n" + "\n".join(TYPES_OF_WORK), "Text"),
	# ERPNext's own condition looks at a field that no longer exists
	("Lead", "customer", "depends_on", "eval:doc.utm_source=='Existing Customer'", "Code"),
	("Lead", "lead_owner", "label", "Sales Engineer", "Data"),
	("Lead", "lead_owner", "description", "", "Text"),
	("Lead", "contact_info_tab", "label", "Contact Person", "Data"),
	("Lead", "job_title", "label", "Position", "Data"),
	("Lead", "phone", "label", "Office Phone", "Data"),
	("Lead", "city", "label", "City / Town", "Data"),
	("Lead", "mobile_no", "label", "Mobile", "Data"),
	("Lead", "email_id", "description", "", "Text"),
	("Lead", "qualification_tab", "label", "Qualification (Go / No-Go)", "Data"),
	("Lead", "qualification_tab", "collapsible", "0", "Check"),
	("Lead", "qualification_status", "options", "Unqualified\nIn Process\nQualified\nNot Pursued", "Text"),
	("Lead", "qualification_status", "description", "", "Text"),
	("Lead", "qualification_status", "in_standard_filter", "1", "Check"),
	# filled in when the decision is made
	("Lead", "qualified_by", "label", "Decided By", "Data"),
	("Lead", "qualified_by", "read_only", "1", "Check"),
	("Lead", "qualified_on", "label", "Decided On", "Data"),
	("Lead", "qualified_on", "read_only", "1", "Check"),
	*(("Lead", f, "hidden", "1", "Check") for f in LEAD_HIDDEN),
	# the list: the organisation is the title, then what it wants and who runs it, filterable by source
	("Lead", "company_name", "in_list_view", "0", "Check"),
	("Lead", "job_title", "in_list_view", "0", "Check"),
	("Lead", "job_title", "in_standard_filter", "0", "Check"),
	("Lead", "territory", "in_list_view", "0", "Check"),
	("Lead", "request_type", "in_list_view", "1", "Check"),
	("Lead", "request_type", "in_standard_filter", "1", "Check"),
	("Lead", "lead_owner", "in_list_view", "1", "Check"),
	("Lead", "lead_owner", "in_standard_filter", "1", "Check"),
	("Lead", "utm_source", "in_standard_filter", "1", "Check"),
	("Opportunity", None, "field_order", json.dumps(OPPORTUNITY_ORDER), "Data"),
	("Opportunity", "customer_name", "hidden", "0", "Check"),
	("Opportunity", "customer_name", "label", "Organisation", "Data"),
	# the types of work are chosen in their own table, one or several, which is mandatory; this keeps the first,
	# which the list and the standard reports read
	("Opportunity", "opportunity_type", "label", "Main Type of Work", "Data"),
	("Opportunity", "opportunity_type", "reqd", "0", "Check"),
	("Opportunity", "opportunity_type", "hidden", "1", "Check"),
	("Opportunity", "opportunity_owner", "label", "Sales Engineer", "Data"),
	("Opportunity", "sales_stage", "default", "Qualified", "Text"),
	# two statuses, each moving by itself: the bid status (the sales stage) follows the tender, the
	# opportunity status (the standard status) follows the sale
	("Opportunity", "sales_stage", "label", "Bid Status", "Data"),
	("Opportunity", "sales_stage", "read_only", "1", "Check"),
	("Opportunity", "sales_stage", "description", "", "Text"),
	("Opportunity", "status", "label", "Opportunity Status", "Data"),
	("Opportunity", "status", "hidden", "0", "Check"),
	("Opportunity", "status", "read_only", "1", "Check"),
	("Opportunity", "status", "in_list_view", "0", "Check"),
	("Opportunity", "status", "in_standard_filter", "1", "Check"),
	("Opportunity", "status", "description", "", "Text"),
	# no "Replied": a replied opportunity closes itself after some days, in the middle of an evaluation
	("Opportunity", "status", "options", "Open\nWon\nQuotation\nConverted\nLost\nClosed", "Text"),
	# every change, the bid status's included, on the timeline
	("Opportunity", None, "track_changes", "1", "Check"),
	("Opportunity", "expected_closing", "label", "Expected Award Date", "Data"),
	("Opportunity", "expected_closing", "description", "", "Text"),
	("Opportunity", "section_break_14", "label", "Bid Value", "Data"),
	# the items are the bid's BOQ, each line with its stage: an item of the Item master, or the client's own wording with
	# its unit (uploaded or typed), which needs no item
	("Opportunity", "items_section", "label", "BOQ", "Data"),
	("Opportunity", "items", "label", "BOQ Items", "Data"),
	("Opportunity", "items", "description", "", "Text"),
	("Opportunity", "opportunity_amount", "description", "", "Text"),
	("Opportunity Item", "item_code", "reqd", "0", "Check"),
	("Opportunity Item", "rate", "label", "Bid Price", "Data"),
	("Opportunity Item", "amount", "label", "Bid Amount", "Data"),
	("Opportunity Item", "item_code", "read_only_depends_on", "eval:doc.muhick_from_estimate", "Code"),
	("Opportunity Item", "uom", "read_only_depends_on", "eval:doc.muhick_from_estimate", "Code"),
	("Opportunity Item", "qty", "read_only_depends_on", "eval:doc.muhick_from_estimate", "Code"),
	("Opportunity Item", "item_code", "columns", "3", "Int"),
	("Opportunity Item", "qty", "columns", "1", "Int"),
	("Opportunity Item", "rate", "columns", "2", "Int"),
	("Opportunity Item", "amount", "columns", "2", "Int"),
	("Opportunity", "opportunity_amount", "label", "Bid Price", "Data"),
	("Opportunity", "opportunity_amount", "in_list_view", "1", "Check"),
	("Quotation", None, "default_print_format", "Muhick Quotation", "Data"),
	("Purchase Order", None, "default_print_format", "Muhick LPO", "Data"),
	("Request for Quotation", None, "default_print_format", "Muhick RFQ", "Data"),
	("Delivery Note", None, "default_print_format", "Muhick Delivery Note", "Data"),
	("Opportunity", "base_opportunity_amount", "label", "Bid Price (Company Currency)", "Data"),
	("Opportunity", "organization_details_section", "label", "Organisation", "Data"),
	("Opportunity", "market_segment", "label", "Sector", "Data"),
	("Opportunity", "job_title", "label", "Position", "Data"),
	*(("Opportunity", f, "hidden", "1", "Check") for f in OPPORTUNITY_HIDDEN),
	("Opportunity", "naming_series", "in_list_view", "0", "Check"),
	("Opportunity", "opportunity_from", "in_list_view", "0", "Check"),
	("Opportunity", "sales_stage", "in_list_view", "1", "Check"),
	("Opportunity", "sales_stage", "in_standard_filter", "1", "Check"),
	("Opportunity", "opportunity_owner", "in_list_view", "1", "Check"),
	("Opportunity", "opportunity_owner", "in_standard_filter", "1", "Check"),
	("Opportunity", "utm_source", "in_standard_filter", "1", "Check"),
	# an approver group with nobody in it means everyone with its role decides, so it can be saved empty
	("User Group", "user_group_members", "reqd", "0", "Check"),
	# suppliers issue their EFRIS invoice when they are about to be paid, often after the invoice is booked
	("Purchase Invoice", "bill_no", "allow_on_submit", "1", "Check"),
	("Purchase Invoice", "bill_date", "allow_on_submit", "1", "Check"),
	# the user writes the payment's remarks; left empty, they say what was paid
	("Payment Entry", "custom_remarks", "default", "1", "Text"),
	# a supplier's withholding tax exemption certificate from URA: found by the supplier's TIN (the standard reads an
	# Indian PAN field the site does not have), at rate 0 when exempt, for any amount in its period
	("Lower Deduction Certificate", "pan_no", "label", "TIN", "Data"),
	("Lower Deduction Certificate", "pan_no", "fetch_from", "supplier.tax_id", "Small Text"),
	("Lower Deduction Certificate", "pan_no", "read_only", "1", "Check"),
	("Lower Deduction Certificate", "pan_no", "reqd", "0", "Check"),
	("Lower Deduction Certificate", "section_break_3", "label", "Supplier", "Data"),
	("Lower Deduction Certificate", "rate", "label", "Withholding Rate %", "Data"),
	("Lower Deduction Certificate", "rate", "default", "0", "Text"),
	("Lower Deduction Certificate", "certificate_limit", "reqd", "0", "Check"),
	("Lower Deduction Certificate", "certificate_limit", "hidden", "1", "Check"),
	("Lower Deduction Certificate", "tax_withholding_category", "fetch_from", "supplier.tax_withholding_category", "Small Text"),
	("Lower Deduction Certificate", "tax_withholding_category", "fetch_if_empty", "1", "Check"),
)


# descriptions that other apps on the site put on their fields and that do not belong on this business's
# screens, such as notes about a mobile app it does not use
FOREIGN_DESCRIPTIONS = ("Sales Pro",)


def setup_custom_fields():
	# no help text under the fields: a description left from an earlier version is cleared too
	create_custom_fields({doctypes: [dict(df, description="") for df in fields] for doctypes, fields in CUSTOM_FIELDS.items()}, update=True)
	for doctype, fieldname, prop, value, prop_type in PROPERTY_SETTERS:
		filters = {"doc_type": doctype, "property": prop, "field_name": fieldname or ("is", "not set")}
		if frappe.db.get_value("Property Setter", filters, "value") != value:
			make_property_setter(doctype, fieldname, prop, value, prop_type, for_doctype=not fieldname, validate_fields_for_doctype=False)
	clear_foreign_descriptions()


def clear_foreign_descriptions():
	"""Blank the descriptions other apps' fields carry about things the business does not use; a
	property setter keeps them blank when those apps put their fields back."""
	for text in FOREIGN_DESCRIPTIONS:
		for field in frappe.get_all("Custom Field", filters={"description": ("like", f"%{text}%")}, fields=["dt", "fieldname"]):
			filters = {"doc_type": field.dt, "field_name": field.fieldname, "property": "description"}
			if frappe.db.get_value("Property Setter", filters, "value") != "":
				make_property_setter(field.dt, field.fieldname, "description", "", "Text", validate_fields_for_doctype=False)
