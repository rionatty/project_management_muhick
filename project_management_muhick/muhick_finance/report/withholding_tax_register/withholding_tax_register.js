// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.query_reports["Withholding Tax Register"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "view",
			label: __("Show"),
			fieldtype: "Select",
			options: ["Withheld from Suppliers", "Withheld by Clients"],
			default: "Withheld from Suppliers",
			reqd: 1,
		},
		{
			fieldname: "supplier",
			label: __("Supplier"),
			fieldtype: "Link",
			options: "Supplier",
			depends_on: "eval:doc.view !== 'Withheld by Clients'",
		},
		{
			fieldname: "customer",
			label: __("Client"),
			fieldtype: "Link",
			options: "Customer",
			depends_on: "eval:doc.view === 'Withheld by Clients'",
		},
		{
			fieldname: "from_date",
			label: __("From"),
			fieldtype: "Date",
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -1),
		},
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today() },
	],
};
