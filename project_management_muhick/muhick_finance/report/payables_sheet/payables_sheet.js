// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.query_reports["Payables Sheet"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
		{ fieldname: "supplier", label: __("Supplier"), fieldtype: "Link", options: "Supplier" },
		{ fieldname: "project", label: __("Project"), fieldtype: "Link", options: "Project" },
		{ fieldname: "due_by", label: __("Due By"), fieldtype: "Date" },
		{ fieldname: "show", label: __("Show"), fieldtype: "Select", options: ["Invoices and Orders", "Invoices", "Orders"], default: "Invoices and Orders" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "status") {
			const colour = { [__("Overdue")]: "red", [__("On Hold")]: "red", [__("Due This Week")]: "orange", [__("Paid in Advance")]: "green" }[data.status];
			if (colour) {
				value = `<span style="color: var(--${colour}-600)">${value}</span>`;
			}
		}
		return value;
	},
};
