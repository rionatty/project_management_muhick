// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.ui.form.on("Landed Cost Expense", {
	setup(frm) {
		frm.set_query("expense_account", () => ({ filters: { is_group: 0, disabled: 0 } }));
	},
});
