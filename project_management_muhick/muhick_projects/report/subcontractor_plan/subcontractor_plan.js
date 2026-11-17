// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.query_reports["Subcontractor Plan"] = {
	filters: [
		{ fieldname: "project", label: __("Project"), fieldtype: "Link", options: "Project" },
		{ fieldname: "only_action", label: __("Only Late and Engage Soon"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "status") {
			const colour = { [__("Late")]: "red", [__("Engage Soon")]: "orange", [__("Agreement Pending")]: "blue", [__("Agreement Signed")]: "green" }[data.status] || (String(data.status || "").startsWith(__("RFQ")) ? "blue" : null);
			if (colour) {
				value = `<span style="color: var(--${colour}-600)">${value}</span>`;
			}
		}
		return value;
	},
};
