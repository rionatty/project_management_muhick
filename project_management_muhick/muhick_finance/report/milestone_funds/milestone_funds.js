// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.query_reports["Milestone Funds"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
		{ fieldname: "project", label: __("Project"), fieldtype: "Link", options: "Project" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "status") {
			const colour = { [__("Short")]: "red", [__("Over-Allocated")]: "red", [__("Not Funded")]: "orange", [__("Funded")]: "green" }[data.status];
			if (colour) {
				value = `<span style="color: var(--${colour}-600)">${value}</span>`;
			}
		}
		return value;
	},
};
