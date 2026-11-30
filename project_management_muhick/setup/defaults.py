# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Starting values. Created once; Muhick owns and edits them afterwards."""

import frappe

from project_management_muhick.muhick_projects.estimate import DEFAULTS as ESTIMATE_DEFAULTS
from project_management_muhick.setup.custom_fields import TYPES_OF_WORK

# the mandatory handover pack
HANDOVER_CHECKLIST = [
	("Signed contract", 1),
	("Bill of Quantities (BOQ)", 1),
	("Technical specifications", 1),
	("Approved quotation", 1),
	("Supplier quotations used for the bid", 1),
	("Payment terms", 1),
	("Delivery period", 1),
	("Warranty terms", 1),
	("Securities (bid security, performance bond, advance guarantee)", 1),
	("Risks and assumptions", 1),
	("Technical data sheets and catalogues", 0),
	("Best Evaluated Bidder notice", 0),
]

# the budget is built in three parts: Materials, Works and Administrative
COST_CODES = [
	("MAT-100", "Materials - Plumbing", "Materials", "Materials"),
	("MAT-200", "Materials - Electrical", "Materials", "Materials"),
	("MAT-300", "Materials - Mechanical / HVAC", "Materials", "Materials"),
	("MAT-400", "Materials - Civil and Finishes", "Materials", "Materials"),
	("MAT-500", "Equipment for Installation (Pumps, Generators, Panels)", "Materials", "Materials"),
	# what importing adds: insurance, freight, import duty, levies and clearing
	("MAT-600", "Import Duty, Insurance, Freight and Clearing", "Materials", "Transport and Logistics"),
	("MAT-900", "Consumables", "Materials", "Materials"),
	("WRK-100", "Casual Labour", "Works", "Casual Labour"),
	("WRK-150", "Project Staff (Salaries, Allowances and Per Diem)", "Works", "Staff"),
	("WRK-200", "Subcontracted Works", "Works", "Subcontract"),
	("WRK-300", "Equipment and Tools (Hire or Purchase)", "Works", "Equipment and Tools"),
	("ADM-100", "Transport and Logistics", "Administrative", "Transport and Logistics"),
	("ADM-200", "Site Visits and Mobilization", "Administrative", "Site Expenses"),
	("ADM-300", "PPE and Site Safety", "Administrative", "Site Expenses"),
	("ADM-400", "Cost of Financing (Guarantees, LC and Bank Charges)", "Administrative", "Financing"),
	("ADM-500", "Commissions", "Administrative", "Other"),
	# a won bid's sales requisitions and bid security charges, carried to its project
	("ADM-600", "Cost of Winning the Bid", "Administrative", "Other"),
	("ADM-700", "Contingency, Rework and Miscellaneous", "Administrative", "Other"),
	("ADM-900", "Other Site Expenses", "Administrative", "Site Expenses"),
]

IMPORT_COST_CODE = "MAT-600"

# what a new supplier must provide before it can be approved
SUPPLIER_ONBOARDING = [
	("Certificate of registration / incorporation", 1),
	("Tax identification and tax clearance", 1),
	("Bank account details on the supplier's letterhead", 1),
	("Physical address verified (supplier visit)", 0),
	("Trading licence", 0),
	("References from previous clients", 0),
]

LABOUR_TRADES = ["Electrician", "Plumber", "Mason", "Welder", "Painter", "Carpenter", "Helper", "Machine Operator"]

# why a supplier is chosen on an evaluation; the Procurement Manager keeps the list
SELECTION_REASONS = [
	"Lowest price", "Best value for money", "Meets the specification", "Shortest delivery time", "Better payment terms",
	"Sole supplier", "Goods in stock", "Proven past performance", "Brand specified by the client",
]

# where leads come from (ERPNext's Source list, which bids use too) and the client's sector
LEAD_SOURCES = [
	("e-GP Portal", "Tenders on the government electronic procurement portal"),
	("Newspaper Advert", None),
	("Website Advert", "Adverts on government and company websites"),
	("Referral", "Referred by a person or organisation the company has worked with"),
	("Existing Customer", "A repeat client: pick the customer on the lead"),
	("Sent by Management", "Passed on by the Managing Director or the General Manager"),
	("Sales Team Prospecting", "Found by the sales team"),
	("Other", None),
]
SECTORS = ["Public Sector", "Private Sector"]
# what a bid can need in money, and the kind that decides where such a line goes
FINANCIAL_REQUIREMENT_TYPES = [
	("Bid Security", "Bid Security"), ("Performance Bond", "Contract Security"),
	("Advance Payment Guarantee", "Contract Security"), ("Bid Document Purchase", "Cost"),
	("Bid Security Charges", "Bid Security Expense"), ("Bank Charges", "Cost"), ("Site Visit", "Cost"), ("Transport", "Cost"),
	("Printing and Binding", "Cost"), ("Other", "Cost"),
]
# documents a bid can contain, the part each belongs to and whether every bid's checklist starts with
# it (the bid security is added to a bid that has one)
BID_DOCUMENT_TYPES = [
	("Trading Licence", "Administrative", 1), ("Certificate of Registration", "Administrative", 1),
	("Tax Clearance Certificate", "Administrative", 1), ("Books of Accounts", "Administrative", 1),
	("Bid Security", "Administrative", 0), ("Technical Proposal", "Technical", 1), ("Technical Data Sheets", "Technical", 0),
	("Financial Proposal", "Financial", 1), ("Priced BOQ", "Financial", 1), ("Other", "Administrative", 0),
]
# the bid statuses (an opportunity's sales stages), which move by themselves: a bid still going, then
# its outcomes
SALES_STAGES = [
	"Qualified", "In Preparation", "Submitted", "Under Evaluation", "Outcome Pending Approval", "Won", "Lost", "Not Pursued",
	"Cancelled",
]
# the milestones of an opportunity from the lead to the project, the weight each carries in its progress
# (together 100) and what reaches it
OPPORTUNITY_MILESTONES = [
	("Lead Qualified", 5, "Opportunity Opened"), ("Bid Funds Issued", 5, "Funds Issued"), ("Site Visit Done", 5, "Site Visit Done"),
	("Bid Security Issued", 5, "Bid Security Issued"), ("Administrative Bid Ready", 10, "Administrative Bid Ready"),
	("Technical Bid Ready", 15, "Technical Bid Ready"), ("Financial Bid Ready", 10, "Financial Bid Ready"),
	("Bid Submitted", 15, "Bid Submitted"), ("Bid Won", 10, "Bid Won"), ("Quotation Sent", 5, "Quotation Submitted"),
	("Sales Order Confirmed", 10, "Sales Order Submitted"), ("Handed Over to Projects", 5, "Project Handed Over"),
]
# ERPNext's sample values that do not fit the business; removed while nothing uses them. Opportunity
# Type "Sales" stays: ERPNext falls back to it.
SAMPLE_VALUES = {
	"Market Segment": ["Lower Income", "Middle Income", "Upper Income"],
	"Opportunity Type": ["Support", "Maintenance"],
	"Sales Stage": [
		"Prospecting", "Qualification", "Needs Analysis", "Value Proposition", "Identifying Decision Makers",
		"Perception Analysis", "Proposal/Price Quote", "Negotiation/Review",
	],
}


def setup_defaults():
	for code, name, section, category in COST_CODES:
		if not frappe.db.exists("Cost Code", code):
			frappe.get_doc(
				doctype="Cost Code", cost_code=code, cost_code_name=name, budget_section=section, cost_category=category
			).insert(ignore_permissions=True)

	for trade in LABOUR_TRADES:
		if not frappe.db.exists("Labour Trade", trade):
			frappe.get_doc(doctype="Labour Trade", trade_name=trade).insert(ignore_permissions=True)

	setup_selection_reasons()
	setup_crm_lists()

	settings = frappe.get_single("Muhick Settings")
	changed = False
	for table, rows in (("handover_checklist", HANDOVER_CHECKLIST), ("supplier_onboarding_checklist", SUPPLIER_ONBOARDING)):
		if not settings.get(table):
			for item, mandatory in rows:
				settings.append(table, {"checklist_item": item, "is_mandatory": mandatory})
			changed = True
	# the rates cost estimates work with, and where their import costs go, until Muhick sets its own
	for field, value in (*ESTIMATE_DEFAULTS.items(), ("import_cost_code", IMPORT_COST_CODE)):
		if settings.get(field) is None and (field != "import_cost_code" or frappe.db.exists("Cost Code", value)):
			settings.set(field, value)
			changed = True
	if changed:
		settings.flags.ignore_mandatory = True
		settings.save(ignore_permissions=True)


def setup_selection_reasons():
	"""The reasons for choosing a supplier, when the list is empty: a reason taken off it later stays off."""
	if not frappe.db.count("Supplier Selection Reason"):
		for reason in SELECTION_REASONS:
			frappe.get_doc(doctype="Supplier Selection Reason", selection_reason=reason).insert(ignore_permissions=True)


def setup_crm_lists():
	for name, description in LEAD_SOURCES:
		if not frappe.db.exists("UTM Source", name):
			frappe.get_doc(doctype="UTM Source", description=description).insert(set_name=name, ignore_permissions=True)
	for name in TYPES_OF_WORK:
		if not frappe.db.exists("Opportunity Type", name):
			frappe.get_doc(doctype="Opportunity Type").insert(set_name=name, ignore_permissions=True)
	for name in SECTORS:
		if not frappe.db.exists("Market Segment", name):
			frappe.get_doc(doctype="Market Segment", market_segment=name).insert(ignore_permissions=True)
	for name in SALES_STAGES:
		if not frappe.db.exists("Sales Stage", name):
			frappe.get_doc(doctype="Sales Stage", stage_name=name).insert(ignore_permissions=True)
	for name, kind in FINANCIAL_REQUIREMENT_TYPES:
		if not frappe.db.exists("Financial Requirement Type", name):
			frappe.get_doc(doctype="Financial Requirement Type", type_name=name, kind=kind).insert(ignore_permissions=True)
	for name, part, every in BID_DOCUMENT_TYPES:
		if not frappe.db.exists("Bid Document Type", name):
			frappe.get_doc(doctype="Bid Document Type", document_name=name, part=part, in_every_bid=every).insert(
				ignore_permissions=True
			)
	for order, (name, weight, reached_when) in enumerate(OPPORTUNITY_MILESTONES, 1):
		if not frappe.db.exists("Opportunity Milestone", name):
			frappe.get_doc(
				doctype="Opportunity Milestone", milestone_name=name, weight=weight, reached_when=reached_when, sequence=order * 10
			).insert(ignore_permissions=True)
	for doctype, names in SAMPLE_VALUES.items():
		for name in names:
			if frappe.db.exists(doctype, name):
				try:
					frappe.delete_doc(doctype, name, ignore_permissions=True)
				except frappe.LinkExistsError:
					pass  # in use; left for the business to replace
