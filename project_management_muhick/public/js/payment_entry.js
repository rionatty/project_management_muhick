// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.ui.form.on("Payment Entry", {
	refresh(frm) {
		if (frm.doc.docstatus === 1 && frm.doc.payment_type === "Receive" && frm.doc.project && frappe.model.can_create("Milestone Allocation")) {
			frm.add_custom_button(
				__("Allocate to Milestones"),
				() =>
					frappe.model.open_mapped_doc({
						method: "project_management_muhick.muhick_finance.doctype.milestone_allocation.milestone_allocation.make_from_receipt",
						frm,
					}),
				__("Create")
			);
		}
	},
});
