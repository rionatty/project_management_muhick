// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.query_reports["Finance Summary"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.month_start(), reqd: 1 },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) {
			return value;
		}
		if (column.fieldname === "measure" && data.route) {
			// each line opens the report or list it comes from; a part after "?" is the filters it opens with
			const parts = data.route.split("|").map((part) => (part.startsWith("?") ? JSON.parse(part.slice(1)) : part));
			const route = JSON.stringify(parts).replace(/"/g, "&quot;");
			value = `<a href="#" onclick="frappe.set_route(...${route}); return false;">${value}</a>`;
		}
		if (column.fieldname === "change" && data.good && flt(data.change)) {
			const better = data.good === "up" ? flt(data.change) > 0 : flt(data.change) < 0;
			value = `<span style="color: var(--${better ? "green" : "red"}-600)">${value}</span>`;
		}
		if (data.bold) {
			value = `<b>${value}</b>`;
		}
		return value;
	},
};
