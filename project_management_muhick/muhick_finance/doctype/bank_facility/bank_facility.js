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
	limit_amount: facility_fees,
	arrangement_fee_percent: facility_fees,
	renewal_fee_percent: facility_fees,
	instrument_fee_percent: facility_fees,
});
