// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.query_reports["Project Health"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
		{ fieldname: "project", label: __("Project"), fieldtype: "Link", options: "Project" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "health") {
			const colour = { Red: "red", Amber: "orange", Green: "green" }[data.health];
			value = `<span style="color: var(--${colour}-600); font-weight: 600">${__(data.health)}</span>`;
		}
		return value;
	},
};
