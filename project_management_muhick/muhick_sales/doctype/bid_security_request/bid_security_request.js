// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

// the expenses that come with the chosen facility: one the request already has takes the facility's amount and terms,
// the others are added, and those the facility chosen before brought in go while they are still as they came
const EXPENSE_FIELDS = ["expense_type", "description", "expense_account", "amount", "recurring", "frequency"];
const take_facility_expenses = (frm) => {
	const previous = frm.__facility || null;
	const chosen = frm.doc.bank_facility || null;
	frm.__facility = chosen;
	if (previous === chosen) {
		return Promise.resolve();
	}
	return frappe
		.xcall("project_management_muhick.muhick_sales.doctype.bid_security_request.bid_security_request.get_facility_expenses", {
			bank_facility: chosen,
			previous: previous,
		})
		.then((found) => {
			const as_came = (row) => found.previous.some((e) => e.expense_type === row.expense_type && flt(e.amount) === flt(row.amount));
			const rows = frm.doc.expenses || [];
			rows.filter(as_came).forEach((row) => frappe.model.clear_doc(row.doctype, row.name));
			frm.doc.expenses = rows.filter((row) => !as_came(row));
			found.expenses.forEach((e) => {
				const values = Object.fromEntries(EXPENSE_FIELDS.map((field) => [field, e[field]]));
				const row = frm.doc.expenses.find((r) => r.expense_type === e.expense_type);
				if (row) {
					Object.assign(row, values, { description: e.description || row.description, expense_account: e.expense_account || row.expense_account });
				} else {
					frm.add_child("expenses", values);
				}
			});
			frm.doc.expenses.forEach((row, i) => (row.idx = i + 1));
			frm.refresh_field("expenses");
			frm.dirty();
		});
};

frappe.ui.form.on("Bid Security Request", {
	setup(frm) {
		frm.set_query("security_type", "securities", () => ({ filters: { kind: "Bid Security" } }));
		frm.set_query("expense_type", "expenses", () => ({ filters: { kind: "Bid Security Expense" } }));
		frm.set_query("expense_account", "expenses", () => ({
			filters: { company: frm.doc.company, is_group: 0, root_type: "Expense" },
		}));
		frm.set_query("bank_facility", () => ({
			filters: { company: frm.doc.company, disabled: 0, facility_type: ["in", ["Guarantees and Bonds", "Combined"]] },
		}));
	},

	// what the chosen facility has left, before the request is approved, and the expenses that come with it
	bank_facility(frm) {
		take_facility_expenses(frm);
		if (!frm.doc.bank_facility) {
			frm.set_value("facility_available", 0);
			return;
		}
		frappe
			.xcall("project_management_muhick.muhick_sales.doctype.bid_security_request.bid_security_request.get_facility_headroom", {
				bank_facility: frm.doc.bank_facility,
				request: frm.is_new() ? null : frm.doc.name,
			})
			.then((room) => {
				frm.set_value("facility_available", room.available);
				if (flt(frm.doc.amount) > room.available) {
					frappe.show_alert({ message: __("The securities do not fit in what this facility has left."), indicator: "orange" }, 10);
				}
			});
	},

	refresh(frm) {
		// the facility whose expenses the request has, so choosing another takes its out
		frm.__facility = frm.doc.bank_facility || null;
		if (frm.doc.docstatus !== 1) {
			return;
		}
		const finance = frappe.user.has_role(["Finance Manager", "Finance Officer", "System Manager"]);
		// its funds are issued from the weekly payment plan
		if (frm.doc.status === "Approved" && flt(frm.doc.funds_required) > 0) {
			muhick.show_payment_schedule && muhick.show_payment_schedule(frm);
		}
		// once its funds are issued, or right after approval when it needs none
		const ready = frm.doc.status === "Funds Issued" || (frm.doc.status === "Approved" && !flt(frm.doc.funds_required));
		if (ready && finance && (frm.doc.securities || []).some((r) => !r.bank_instrument)) {
			frm.add_custom_button(
				__("Bid Security Issued"),
				() =>
					frappe.model.open_mapped_doc({
						method: "project_management_muhick.muhick_sales.doctype.bid_security_request.bid_security_request.make_bank_instrument",
						frm: frm,
					}),
				__("Create")
			);
		}
	},
});
