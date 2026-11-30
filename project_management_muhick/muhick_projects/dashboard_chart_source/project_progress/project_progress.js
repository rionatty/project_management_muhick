// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Project Progress"] = {
	method: "project_management_muhick.muhick_projects.dashboard_chart_source.project_progress.project_progress.get",
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
	],
};
