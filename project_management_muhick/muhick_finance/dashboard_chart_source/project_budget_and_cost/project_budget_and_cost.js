// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Project Budget and Cost"] = {
	method: "project_management_muhick.muhick_finance.dashboard_chart_source.project_budget_and_cost.project_budget_and_cost.get",
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
	],
};
