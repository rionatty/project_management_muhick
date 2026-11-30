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
		if (frm.doc.docstatus === 0 && frm.doc.payment_type === "Receive") {
			frm.add_custom_button(__("Tax Withheld by Client"), () => add_client_withholding(frm));
		}
	},
});

// the tax the client withheld, as a deduction on the receipt: the client's rate on the part before VAT of what is allocated
function add_client_withholding(frm) {
	frappe
		.call({ method: "project_management_muhick.muhick_finance.withholding.withheld_by_client", args: { doc: frm.doc } })
		.then(({ message: tax }) => {
			if (!tax) return;
			let row = (frm.doc.deductions || []).find((d) => d.account === tax.account);
			if (!row) {
				row = frm.add_child("deductions");
				row.account = tax.account;
				row.cost_center = tax.cost_center;
			}
			row.amount = tax.amount;
			row.description = tax.description;
			frm.refresh_field("deductions");
			frm.events.set_unallocated_amount(frm);
		});
}
