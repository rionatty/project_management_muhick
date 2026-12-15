// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

// the fees follow the limit and the rates as they are typed
const facility_fees = (frm) => {
	const limit = flt(frm.doc.limit_amount);
	frm.set_value({
		arrangement_fee: (limit * flt(frm.doc.arrangement_fee_percent)) / 100,
		renewal_fee: (limit * flt(frm.doc.renewal_fee_percent)) / 100,
		instrument_fee_on_limit: (limit * flt(frm.doc.instrument_fee_percent)) / 100,
		instrument_fee_in_use: (flt(frm.doc.utilised) * flt(frm.doc.instrument_fee_percent)) / 100,
	});
};

frappe.ui.form.on("Bank Facility", {
	setup(frm) {
		// the expenses that come with a bid security drawn on the facility, as a bid security request has them
		frm.set_query("expense_type", "expenses", () => ({ filters: { kind: "Bid Security Expense" } }));
		frm.set_query("expense_account", "expenses", () => ({
			filters: { company: frm.doc.company, is_group: 0, root_type: "Expense" },
		}));
	},
	limit_amount: facility_fees,
	arrangement_fee_percent: facility_fees,
	renewal_fee_percent: facility_fees,
	instrument_fee_percent: facility_fees,
});
