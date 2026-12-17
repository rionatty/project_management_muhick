// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.ui.form.on("Retention Release", {
	setup(frm) {
		frm.set_query("subcontract_agreement", () => ({ filters: { project: frm.doc.project || "", docstatus: 1 } }));
		frm.set_query("completion_certificate", () => ({ filters: { project: frm.doc.project || "", docstatus: 1 } }));
	},
});
