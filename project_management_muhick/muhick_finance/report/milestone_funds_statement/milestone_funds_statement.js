// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.query_reports["Milestone Funds Statement"] = {
	filters: [
		{ fieldname: "project", label: __("Project"), fieldtype: "Link", options: "Project", reqd: 1 },
		{
			fieldname: "milestone",
			label: __("Milestone"),
			fieldtype: "Link",
			options: "Task",
			get_query: () => ({
				filters: { project: frappe.query_report.get_filter_value("project") || "", is_group: 1, parent_task: ["is", "not set"] },
			}),
		},
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "free" && flt(data.free) < 0) {
			value = `<span style="color: var(--red-600)">${value}</span>`;
		}
		return value;
	},
};
