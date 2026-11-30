// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.query_reports["Finance Exceptions"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
		{ fieldname: "area", label: __("Area"), fieldtype: "Select", options: ["", "Payables", "Staff cash", "Bank", "Clients", "Payment plan", "Approvals", "Funds", "Cash", "Taxes"] },
	],
};
