// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Cash by Account"] = {
	method: "project_management_muhick.muhick_finance.dashboard_chart_source.cash_by_account.cash_by_account.get",
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
	],
};
