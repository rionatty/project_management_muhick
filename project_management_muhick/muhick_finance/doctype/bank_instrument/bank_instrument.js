// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.ui.form.on("Bank Instrument", {
	setup(frm) {
		frm.set_query("bank_facility", () => ({ filters: { disabled: 0 } }));
		frm.set_query("fee_expense_account", () => ({
			filters: { company: frm.doc.company, is_group: 0, root_type: "Expense" },
		}));
	},

	refresh(frm) {
		if (frm.doc.status === "Cancellation Requested") {
			frm.set_intro(__("Cancellation has been requested. The bank keeps charging until it is cancelled: set the status to Cancelled once the bank confirms."), "orange");
		}
		const finance = frappe.user.has_role(["Finance Manager", "Finance Officer", "System Manager"]);
		if (!frm.is_new() && finance && ["Requested", "Active", "Cancellation Requested"].includes(frm.doc.status)) {
			if (frm.doc.status !== "Cancellation Requested") {
				frm.add_custom_button(__("Request Cancellation"), () => close_instrument(frm, "Cancellation Requested"), __("Cancel"));
			}
			frm.add_custom_button(__("Cancelled by the Bank"), () => close_instrument(frm, "Cancelled"), __("Cancel"));
			frm.add_custom_button(__("Released"), () => close_instrument(frm, "Released"), __("Cancel"));
		}
	},
});

// cancelling or releasing an instrument, with the remarks
function close_instrument(frm, status) {
	const fields = [{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks"), reqd: 1 }];
	if (status !== "Cancellation Requested") {
		fields.unshift({ fieldname: "on_date", fieldtype: "Date", label: __("On"), default: frappe.datetime.get_today(), reqd: 1 });
	}
	frappe.prompt(
		fields,
		(values) =>
			frappe
				.xcall("project_management_muhick.muhick_finance.doctype.bank_instrument.bank_instrument.close_instrument", {
					name: frm.doc.name,
					status,
					remarks: values.remarks,
					on_date: values.on_date,
				})
				.then(() => frm.reload_doc()),
		__(status),
		__("Save")
	);
}
