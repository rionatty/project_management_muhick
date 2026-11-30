// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.query_reports["Withholding Tax Check"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company"), reqd: 1 },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: ["", "Fix", "Check", "OK"] },
	],
	onload(report) {
		if (frappe.user.has_role(["Finance Manager", "Accounts Manager", "System Manager"])) {
			report.page.add_inner_button(__("Set Up"), () => set_up_withholding(report));
		}
	},
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "status") {
			const colour = { Fix: "red", Check: "orange", OK: "green" }[data.status];
			value = `<span style="color: var(--${colour}-600); font-weight: 600">${__(data.status)}</span>`;
		}
		return value;
	},
};

// creates the categories that are missing and names the accounts; rates already set are shown, not changed
function set_up_withholding(report) {
	const company = report.get_filter_value("company");
	frappe
		.call({ method: "project_management_muhick.muhick_finance.withholding.set_up_defaults", args: { company } })
		.then(({ message: defaults }) => {
			const dialog = new frappe.ui.Dialog({
				title: __("Set Up Withholding Tax"),
				fields: [
					{
						fieldname: "account",
						label: __("Withholding Tax Payable Account"),
						fieldtype: "Link",
						options: "Account",
						reqd: 1,
						default: defaults.account,
						get_query: () => ({ filters: { company, is_group: 0, root_type: "Liability" } }),
					},
					{ fieldtype: "Section Break", label: __("Local Suppliers") },
					{ fieldname: "local_rate", label: __("Rate %"), fieldtype: "Percent", default: defaults.local_rate, read_only: defaults.local_exists },
					{ fieldtype: "Column Break" },
					{ fieldname: "threshold", label: __("On an Invoice Of"), fieldtype: "Currency", default: defaults.threshold, read_only: defaults.local_exists },
					{ fieldtype: "Section Break", label: __("Non-Resident Suppliers") },
					{
						fieldname: "non_resident_rate",
						label: __("Rate %"),
						fieldtype: "Percent",
						default: defaults.non_resident_rate,
						read_only: defaults.non_resident_exists,
					},
					{ fieldtype: "Section Break", label: __("Tax Withheld by Clients") },
					{
						fieldname: "client_account",
						label: __("Account"),
						fieldtype: "Link",
						options: "Account",
						default: defaults.client_account,
						get_query: () => ({ filters: { company, is_group: 0, root_type: "Asset" } }),
					},
					{ fieldtype: "Column Break" },
					{ fieldname: "client_rate", label: __("Rate %"), fieldtype: "Percent", default: defaults.client_rate },
				],
				primary_action_label: __("Set Up"),
				primary_action(values) {
					frappe
						.call({
							method: "project_management_muhick.muhick_finance.withholding.set_up",
							args: { company, ...values },
							freeze: true,
						})
						.then(({ message }) => {
							dialog.hide();
							frappe.msgprint((message || []).join("<br>") || __("Nothing was missing."));
							report.refresh();
						});
				},
			});
			dialog.show();
		});
}
