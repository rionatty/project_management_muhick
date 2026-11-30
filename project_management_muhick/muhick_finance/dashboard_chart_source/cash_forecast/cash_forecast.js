// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Cash Forecast"] = {
	method: "project_management_muhick.muhick_finance.dashboard_chart_source.cash_forecast.cash_forecast.get",
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
	],
};
