# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Every document and report the app adds is also on the desk menu of the module whose work it belongs to, beside that
work's own entries: from the supplier's quotation to the order on Buying, the funds and payment plans on Payments, the
fleet on Expenses, and so on. The documents of the projects module are on the app's own Muhick Projects menu, which
lists everything. The rows go straight into the menus' tables after every migrate, since a menu is rewritten whenever
its app updates it and saving a standard menu would also write it into that app's files on a developer site. Copies of a
menu that users made their own get them too. Uninstalling takes them off again."""

from collections import namedtuple

import frappe

Entry = namedtuple("Entry", "link_type label link_to icon")


def doc(label, to=None, icon=None):
	return Entry("DocType", label, to or label, icon)


def report(label, to=None, icon=None):
	return Entry("Report", label, to or label, icon)


# each standard menu: after which of its entries (by what that entry opens) the app's own come, inside its section when
# that entry is in one; an entry outside a section has an icon
MENU_ITEMS = {
	"Buying": {
		"Supplier Quotation": (
			doc("Supplier Evaluation", icon="scale"),
			doc("Procurement Report", icon="file-check"),
			doc("Procurement Requisition", icon="clipboard-check"),
		),
		"Purchase Order": (
			doc("Consignment Tracking", "Import Shipment", icon="ship"),
			doc("Specification Change Request", icon="file-diff"),
		),
		"Supplier Group": (doc("Supplier Selection Reasons", "Supplier Selection Reason"),),
		"Supplier Quotation Comparison": (
			report("Project Procurement Status"),
			report("Procurement Plan"),
			report("Local Procurement Plan"),
			report("Import Procurement Plan"),
			report("Subcontractor Plan"),
			report("Item Price Trend"),
			report("Freight Forwarder Performance"),
		),
	},
	"Invoicing": {
		"Accounts Payable": (report("Payables Sheet"), report("Three Way Match Exceptions")),
	},
	"Payments": {
		"Payment Request": (doc("Payment Plan"), doc("Resource Allocation"), doc("Milestone Allocation")),
		"Accounts Payable": (
			report("Payment Plan Execution"),
			report("Cash Forecast"),
			report("Funds Needed by Project"),
			report("Project Funds Statement"),
			report("Resource Allocation Register"),
			report("Resource Envelope"),
			report("Milestone Funds"),
			report("Milestone Funds Statement"),
			report("Staff Cash Held"),
		),
	},
	"Financial Reports": {
		"Custom Financial Statement": (report("Finance Summary"), report("Finance Exceptions")),
	},
	"Banking": {
		"Bank Reconciliation Statement": (report("Bank Facility Utilisation", icon="gauge"),),
		"Bank Guarantee": (doc("Bank Facility"), doc("Bank Instrument")),
	},
	"Taxes": {
		"Tax Withholding Details": (report("Withholding Tax Register"), report("Withholding Tax Check")),
	},
	"Stock": {
		"Pick List": (doc("Stationery Issue", icon="notebook-pen"),),
		"Landed Cost Voucher": (doc("Landed Cost Expenses", "Landed Cost Expense"),),
	},
	"Expenses": {
		"Expense Claim": (doc("Reimbursement Claim", icon="hand-coins"),),
		"Vehicle Log": (doc("Fuel Requisition"), doc("Vehicle Service Request")),
		"Vehicle Expenses": (report("Fuel Consumption"), report("Vehicle Maintenance")),
	},
	"Assets": {
		"Asset Repair": (
			doc("Facility Maintenance", "Facility Maintenance Schedule"),
			doc("Service Contracts", "Service Contract"),
		),
	},
	# where the sales team works
	"CRM": {
		"Opportunity": (
			doc("Sales Requisition", icon="file-text"),
			doc("Bid Security Request", icon="shield-check"),
			doc("Bid Outcome", icon="trophy"),
		),
		"Opportunity Summary by Sales Stage": (report("Bid Register"), report("Bid Margin Comparison")),
		"Sales Stage": (
			doc("Opportunity Milestones", "Opportunity Milestone"),
			doc("Bid Document Types", "Bid Document Type"),
			doc("Financial Requirement Types", "Financial Requirement Type"),
		),
	},
	"Users": {
		"Permission Inspector": (report("Role Permission Matrix"),),
	},
	"ERPNext Settings": {
		"Projects Settings": (doc("Muhick Settings", icon="settings"),),
	},
}
# taken off a menu while the app is installed and put back on uninstall: a lead is already one organisation
TAKEN_OFF = {"CRM": {"Contact": (doc("Prospect"),)}}
# entries of documents the app had once
GONE = {"CRM": ("Bid", "Bid Document")}
# an entry outside a section with no icon of its own
ICONS = {"DocType": "file-text", "Report": "table"}


def add_to_menus():
	for menu, groups in MENU_ITEMS.items():
		for name in copies_of(menu):
			place(name, groups)
	for menu, groups in TAKEN_OFF.items():
		for name in copies_of(menu):
			take_off(name, groups)
	for menu, targets in GONE.items():
		for name in copies_of(menu):
			frappe.db.delete("Workspace Sidebar Item", {"parent": name, "parenttype": "Workspace Sidebar", "link_to": ("in", targets)})


def take_off_menus():
	for menu, groups in MENU_ITEMS.items():
		for name in copies_of(menu):
			take_off(name, groups)
	for menu, groups in TAKEN_OFF.items():
		for name in copies_of(menu):
			place(name, groups)


def copies_of(menu):
	"""The standard menu where its app is on the site, and the copies of it users made their own."""
	if not frappe.db.exists("Workspace Sidebar", menu):
		return []
	own = frappe.get_all("Workspace Sidebar", filters={"name": ("like", f"{menu}-%"), "for_user": ("is", "set")}, pluck="name")
	return [menu, *own]


def place(menu, groups):
	"""Adds the entries a menu does not list yet, each after the one before it, and renumbers the menu once."""
	rows = frappe.get_all(
		"Workspace Sidebar Item",
		filters={"parent": menu, "parenttype": "Workspace Sidebar"},
		fields=["name", "idx", "type", "link_type", "link_to", "child"],
		order_by="idx asc",
	)

	def find(link_to, link_type=None):
		return next(
			(i for i, row in enumerate(rows) if row.type == "Link" and row.link_to == link_to and link_type in (None, row.link_type)),
			None,
		)

	added = False
	for after, entries in groups.items():
		at = find(after)
		for entry in entries:
			listed = find(entry.link_to, entry.link_type)
			if listed is not None:
				# the ones after it follow it where it is
				at = listed
				continue
			child = rows[at].child if at is not None else 0
			if at is None:
				at = len(rows)
			else:
				at += 1
				# not between an entry and the ones shown under it
				while not child and at < len(rows) and rows[at].type == "Link" and rows[at].child:
					at += 1
			rows.insert(at, frappe._dict(
				name=None, type="Link", label=entry.label, link_type=entry.link_type, link_to=entry.link_to, child=child,
				icon=None if child else entry.icon or ICONS[entry.link_type],
			))
			added = True
	if not added:
		return
	for idx, row in enumerate(rows, 1):
		if not row.name:
			frappe.get_doc({
				"doctype": "Workspace Sidebar Item", "parent": menu, "parenttype": "Workspace Sidebar", "parentfield": "items",
				"idx": idx, "type": "Link", "label": row.label, "link_type": row.link_type, "link_to": row.link_to,
				"child": row.child, "icon": row.icon,
			}).db_insert()
		elif row.idx != idx:
			frappe.db.set_value("Workspace Sidebar Item", row.name, "idx", idx, update_modified=False)


def take_off(menu, groups):
	for link_type in ("DocType", "Report"):
		targets = [entry.link_to for entries in groups.values() for entry in entries if entry.link_type == link_type]
		if targets:
			frappe.db.delete(
				"Workspace Sidebar Item",
				{"parent": menu, "parenttype": "Workspace Sidebar", "link_type": link_type, "link_to": ("in", targets)},
			)
