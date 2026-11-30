// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.query_reports["Project Accountability"] = {
	filters: [
		{ fieldname: "project", label: __("Project"), fieldtype: "Link", options: "Project", reqd: 1 },
		{ fieldname: "only_open", label: __("Only Not Yet Accounted For"), fieldtype: "Check" },
	],
	// a comment entered here goes on the document's own timeline
	onload(report) {
		$(report.page.wrapper)
			.off("click.muhick_comment")
			.on("click.muhick_comment", ".muhick-add-comment", (event) => {
				const { doctype, name } = event.currentTarget.dataset;
				frappe.prompt(
					{ fieldname: "comment", fieldtype: "Small Text", label: __("Comment"), reqd: 1 },
					({ comment }) =>
						frappe
							.xcall("frappe.desk.form.utils.add_comment", {
								reference_doctype: doctype,
								reference_name: name,
								content: frappe.utils.escape_html(comment),
								comment_email: frappe.session.user,
								comment_by: frappe.session.user_fullname,
							})
							.then(() => report.refresh()),
					__("Comment on {0}", [name])
				);
				return false;
			});
	},

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "accountability" && data && data.accountability === __("Overdue")) {
			return `<span style="color: var(--red-600)">${value}</span>`;
		}
		if (column.fieldname === "comments" && data && data.document) {
			const doctype = frappe.utils.escape_html(data.document_type);
			const name = frappe.utils.escape_html(data.document);
			return `<a class="muhick-add-comment" data-doctype="${doctype}" data-name="${name}">${__("+ Comment")}</a> ${value || ""}`;
		}
		return value;
	},
};
