app_name = "project_management_muhick"
app_title = "Project Management Muhick"
app_publisher = "CyveTech"
app_description = "Project budgeting and commitments, procurement approvals, site stores, claims, retention, payment plans and controls for ERPNext"
app_email = "info@cyvetech.com"
app_license = "Proprietary"

required_apps = ["frappe/erpnext"]

app_home = "/desk/muhick-projects"

add_to_apps_screen = [
	{
		"name": app_name,
		"logo": "/assets/project_management_muhick/images/muhick-logo.svg",
		"title": app_title,
		"route": "/desk/muhick-projects",
	}
]

# Installation
# ------------

after_install = "project_management_muhick.install.after_install"
after_migrate = "project_management_muhick.install.after_migrate"
before_uninstall = "project_management_muhick.install.before_uninstall"

# Client scripts
# --------------

# helpers shared by the Muhick forms, and one colour for the header buttons of every document; a bundle, so
# its file name changes with each version and browsers take the new one (a plain /assets file is cached
# for a year)
app_include_js = "muhick_common.bundle.js"
# every table in the desk: a bar to scroll sideways by when it has more columns than the page has room for
app_include_css = "muhick_common.bundle.css"

# scripts added to standard ERPNext forms

doctype_js = {
	"Project": ["public/js/activity_schedule.js", "public/js/project.js"],
	"Project Activity Plan": "public/js/activity_schedule.js",
	"Material Request": "public/js/material_request.js",
	"Purchase Invoice": "public/js/purchase_invoice.js",
	"Payment Entry": "public/js/payment_entry.js",
	"Purchase Order": "public/js/purchase_order.js",
	"Purchase Receipt": "public/js/purchase_receipt.js",
	"Request for Quotation": "public/js/request_for_quotation.js",
	"Supplier Quotation": "public/js/supplier_quotation.js",
	"Supplier": "public/js/supplier.js",
	"Sales Order": "public/js/sales_order.js",
	"Sales Invoice": "public/js/sales_invoice.js",
	"Stock Entry": "public/js/stock_entry.js",
	"Task": "public/js/task.js",
	"Lead": "public/js/lead.js",
	"Opportunity": "public/js/opportunity.js",
	"Quotation": "public/js/quotation.js",
}

# the opportunity list shows each bid's status; several approved supplier quotations make one requisition
doctype_list_js = {
	"Opportunity": "public/js/opportunity_list.js",
}

# for the Budget Summary print of a project budget and the Bid Budget print of an opportunity
jinja = {
	"methods": [
		"project_management_muhick.muhick_projects.estimate.budget_summary",
		"project_management_muhick.muhick_projects.estimate.bid_budget",
		"project_management_muhick.muhick_projects.project_billing.claim_valuation",
	]
}

override_doctype_dashboards = {
	"Project": "project_management_muhick.overrides.dashboards.get_project_dashboard",
	"Task": "project_management_muhick.overrides.dashboards.get_task_dashboard",
	"Opportunity": "project_management_muhick.overrides.dashboards.get_opportunity_dashboard",
	"Purchase Order": "project_management_muhick.overrides.dashboards.get_purchase_order_dashboard",
	"Material Request": "project_management_muhick.overrides.dashboards.get_material_request_dashboard",
	"Request for Quotation": "project_management_muhick.overrides.dashboards.get_request_for_quotation_dashboard",
}

# a bid's BOQ lines with no item: the quotation takes them in their own unit, supplier documents leave them out
override_whitelisted_methods = {
	"erpnext.crm.doctype.opportunity.opportunity.make_quotation": "project_management_muhick.overrides.crm.make_quotation",
	"erpnext.crm.doctype.opportunity.opportunity.make_request_for_quotation": "project_management_muhick.overrides.crm.make_request_for_quotation",
	"erpnext.crm.doctype.opportunity.opportunity.make_supplier_quotation": "project_management_muhick.overrides.crm.make_supplier_quotation",
	# a supplier's quotation from a request for quotation starts without prices
	"erpnext.buying.doctype.request_for_quotation.request_for_quotation.make_supplier_quotation_from_rfq": "project_management_muhick.overrides.buying.make_supplier_quotation_from_rfq",
	# the stock add-on starts a new landed cost voucher with a line for each landed cost of the list
	"stock_addon.stock_addon.doctype.landed_cost_voucher.landed_cost_voucher.get_landed_cost_defaults": "project_management_muhick.muhick_finance.doctype.landed_cost_expense.landed_cost_expense.get_landed_cost_defaults",
}

# goods a delivery note takes to a project post to the project's work in progress, an asset, where the standard allows
# only a profit and loss account
extend_doctype_class = {
	"Delivery Note": "project_management_muhick.muhick_finance.project_wip.DeliveryNoteWIP",
}

# Document events
# ---------------

_track = "project_management_muhick.utils.approval.track"
# nothing is committed to a milestone beyond the funds allocated to it
_funds_check = "project_management_muhick.muhick_finance.milestone_funds.check"
_approval_events = {"on_update": _track, "on_submit": _track, "on_cancel": _track}
# keeps the requested / purchased / consumed quantities on the project's BOQ lines current
_boq = "project_management_muhick.muhick_projects.doctype.project_boq.project_boq.refresh_from_document"
# a goods received note or purchase invoice says where its consignment now is
_consignment_place = "project_management_muhick.overrides.buying.update_consignment_location"

doc_events = {
	"Lead": {"validate": "project_management_muhick.overrides.crm.validate_lead"},
	"Opportunity": {
		"validate": "project_management_muhick.overrides.crm.validate_opportunity",
		"on_update": "project_management_muhick.overrides.crm.on_update_opportunity",
	},
	"Quotation": {
		"on_submit": "project_management_muhick.overrides.crm.refresh_from_sale",
		"on_cancel": "project_management_muhick.overrides.crm.quotation_cancelled",
	},
	"Project": {
		"validate": "project_management_muhick.overrides.project.validate",
		"after_insert": "project_management_muhick.overrides.project.after_insert",
	},
	"Material Request": {
		"validate": "project_management_muhick.overrides.material_request.validate",
		"on_update": _track,
		"on_submit": [_track, _boq],
		"on_cancel": [_track, _boq],
	},
	"Task": {
		"validate": "project_management_muhick.overrides.task.validate",
		"on_update": "project_management_muhick.overrides.task.on_update",
	},
	"Supplier": {
		"validate": "project_management_muhick.overrides.supplier.validate",
		"after_insert": "project_management_muhick.overrides.supplier.after_insert",
	},
	"Request for Quotation": {"validate": "project_management_muhick.overrides.buying.validate_request_for_quotation"},
	# who decides a step: a role's approver group, kept to enabled users holding the role
	"User Group": {"validate": "project_management_muhick.utils.approval.validate_approver_group"},
	"User": {
		"validate": "project_management_muhick.muhick_projects.operations.keep_viewer_role",
		"on_update": "project_management_muhick.utils.approval.leave_approver_groups",
	},
	"Supplier Quotation": {
		"validate": "project_management_muhick.overrides.buying.validate_supplier_quotation",
		"before_submit": "project_management_muhick.overrides.buying.before_submit_supplier_quotation",
	},
	"Supplier Evaluation": _approval_events,
	"Purchase Order": {
		"validate": ["project_management_muhick.overrides.buying.validate_purchase_order", _funds_check],
		"before_submit": "project_management_muhick.overrides.buying.before_submit_purchase_order",
		"on_update": _track,
		"on_submit": ["project_management_muhick.overrides.buying.on_submit_purchase_order", _track, _boq],
		"on_cancel": ["project_management_muhick.overrides.buying.on_cancel_purchase_order", _track, _boq],
		"on_update_after_submit": ["project_management_muhick.overrides.buying.refresh_budgets", _boq],
	},
	"Purchase Receipt": {
		"validate": "project_management_muhick.overrides.buying.validate_purchase_receipt",
		**_approval_events,
		"on_update": [_track, _consignment_place],
		"on_update_after_submit": _consignment_place,
		"on_submit": [_track, "project_management_muhick.muhick_controls.matching.recheck_on_receipt"],
		"on_cancel": [_track, "project_management_muhick.muhick_controls.matching.recheck_on_receipt"],
	},
	"Payment Request": {
		**_approval_events,
		"validate": "project_management_muhick.overrides.accounts.validate_payment_request",
		"on_submit": [_track, "project_management_muhick.overrides.accounts.on_submit_payment_request"],
	},
	"Bank Account": {
		"on_update": "project_management_muhick.overrides.accounts.bank_details_changed",
	},
	# a supplier's withholding tax exemption certificate
	"Lower Deduction Certificate": {"validate": "project_management_muhick.muhick_finance.withholding.validate_certificate"},
	"Journal Entry": {
		"on_update": _track,
		"on_submit": ["project_management_muhick.overrides.accounts.on_submit_journal_entry", _track],
		"on_cancel": ["project_management_muhick.overrides.accounts.on_cancel_journal_entry", _track],
		"on_trash": "project_management_muhick.muhick_finance.doctype.payment_plan.payment_plan.payment_deleted",
	},
	# every posting to the project work in progress account names its project
	"GL Entry": {"validate": "project_management_muhick.muhick_finance.project_wip.validate_gl_entry"},
	"Purchase Invoice": {
		"before_insert": "project_management_muhick.overrides.buying.before_insert_purchase_invoice",
		"before_validate": "project_management_muhick.overrides.buying.before_validate_purchase_invoice",
		"validate": "project_management_muhick.overrides.buying.validate_purchase_invoice",
		"before_submit": "project_management_muhick.overrides.buying.before_submit_purchase_invoice",
		"before_update_after_submit": "project_management_muhick.overrides.buying.before_update_after_submit_purchase_invoice",
		"on_update": _consignment_place,
		"on_update_after_submit": _consignment_place,
		"on_submit": "project_management_muhick.overrides.buying.on_submit_purchase_invoice",
		"on_cancel": "project_management_muhick.overrides.buying.on_cancel_purchase_invoice",
	},
	"Payment Entry": {
		"validate": "project_management_muhick.overrides.accounts.validate_payment_entry",
		"on_submit": "project_management_muhick.overrides.accounts.after_payment",
		"on_cancel": "project_management_muhick.overrides.accounts.after_payment",
		"on_trash": [
			"project_management_muhick.muhick_finance.doctype.payment_plan.payment_plan.payment_deleted",
			"project_management_muhick.muhick_finance.doctype.resource_allocation.resource_allocation.transfer_deleted",
		],
	},
	"Stock Entry": {
		"before_validate": "project_management_muhick.overrides.stock.before_validate_stock_entry",
		"validate": "project_management_muhick.overrides.stock.validate_stock_entry",
		"before_submit": "project_management_muhick.overrides.stock.before_submit_stock_entry",
		"on_update": _track,
		"on_submit": ["project_management_muhick.overrides.stock.refresh_budgets", _track, _boq],
		"on_cancel": ["project_management_muhick.overrides.stock.refresh_budgets", _track, _boq],
	},
	"Delivery Note": {
		"validate": "project_management_muhick.overrides.stock.validate_delivery_note",
		"before_submit": "project_management_muhick.overrides.stock.before_submit_delivery_note",
		**_approval_events,
	},
	"Warehouse": {
		"validate": "project_management_muhick.overrides.stock.validate_warehouse",
	},
	# a project's claim is its draft invoice
	"Sales Invoice": {
		"before_validate": "project_management_muhick.muhick_projects.project_billing.before_validate",
		"validate": "project_management_muhick.muhick_projects.project_billing.validate",
		"before_submit": "project_management_muhick.muhick_projects.project_billing.before_submit",
		"on_update": ["project_management_muhick.muhick_projects.project_billing.on_update", _track],
		"on_submit": ["project_management_muhick.overrides.accounts.on_submit_sales_invoice", "project_management_muhick.muhick_projects.project_billing.after_change", _track],
		"on_cancel": ["project_management_muhick.overrides.accounts.on_cancel_sales_invoice", "project_management_muhick.muhick_projects.project_billing.after_change", _track],
		"after_delete": "project_management_muhick.muhick_projects.project_billing.after_change",
	},
	"Sales Order": {
		"on_submit": [
			"project_management_muhick.overrides.accounts.on_submit_sales_order",
			"project_management_muhick.overrides.crm.refresh_from_sale",
		],
		"on_update_after_submit": "project_management_muhick.overrides.accounts.sale_type_changed",
		"on_cancel": "project_management_muhick.overrides.crm.refresh_from_sale",
	},
	# documents of this app that move through an approval workflow
	"Project Budget": _approval_events,
	"Project Budget Revision": _approval_events,
	"Project Activity Plan": _approval_events,
	"Project Requisition": {**_approval_events, "validate": _funds_check},
	"Labour Schedule": _approval_events,
	"Casual Sheet": {**_approval_events, "validate": _funds_check},
	"Subcontract RFQ": _approval_events,
	"Subcontract Agreement": {**_approval_events, "validate": _funds_check},
	"Subcontract Advance": _approval_events,
	"Project Variation Order": _approval_events,
	"Project Handover": _approval_events,
	"Procurement Requisition": _approval_events,
	"Payment Plan": _approval_events,
	"Reimbursement Claim": {**_approval_events, "validate": _funds_check},
	"Resource Allocation": _approval_events,
	"Milestone Allocation": _approval_events,
	"Sales Requisition": _approval_events,
	"Bid Security Request": _approval_events,
	"Bid Outcome": _approval_events,
	"Fuel Requisition": _approval_events,
	"Vehicle Service Request": _approval_events,
}

# Scheduled tasks
# ---------------

scheduler_events = {
	"hourly": [
		"project_management_muhick.utils.approval.send_overdue_alerts",
	],
	"daily": [
		"project_management_muhick.overrides.project.send_dlp_reminders",
		"project_management_muhick.muhick_projects.budget_engine.refresh_all_budgets",
		"project_management_muhick.utils.reminders.send_daily_reminders",
		"project_management_muhick.overrides.crm.refresh_bid_statuses",
		"project_management_muhick.muhick_projects.procurement_plans.draft_due_requests",
	],
}
