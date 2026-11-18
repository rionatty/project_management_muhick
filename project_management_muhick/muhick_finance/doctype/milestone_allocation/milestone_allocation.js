// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.ui.form.on("Milestone Allocation", {
	setup(frm) {
		frm.set_query("project", () => ({ filters: { status: ["!=", "Cancelled"] } }));
		frm.set_query("receipt", () => ({ filters: { payment_type: "Receive", docstatus: 1, project: frm.doc.project || "" } }));
		frm.set_query("milestone", "lines", () => ({
			filters: { project: frm.doc.project || "", is_group: 1, parent_task: ["is", "not set"], status: ["!=", "Cancelled"] },
		}));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.project) {
			frm.add_custom_button(__("Get Milestones"), () => get_milestones(frm));
		}
	},

	project(frm) {
		if (frm.doc.project && !(frm.doc.lines || []).length) {
			get_milestones(frm);
		}
	},

	receipt(frm) {
		if (frm.doc.project && frm.doc.receipt) {
			get_milestones(frm);
		}
	},
});

frappe.ui.form.on("Milestone Allocation Line", {
	amount(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "available_after", flt(row.allocated_before) + flt(row.amount) - flt(row.committed));
		frm.set_value("total_amount", (frm.doc.lines || []).reduce((sum, line) => sum + flt(line.amount), 0));
	},
});

function get_milestones(frm) {
	frappe.xcall("project_management_muhick.muhick_finance.doctype.milestone_allocation.milestone_allocation.suggest", { project: frm.doc.project, receipt: frm.doc.receipt || null }).then((r) => {
		frm.clear_table("lines");
		r.lines.forEach((line) => frm.add_child("lines", line));
		frm.refresh_field("lines");
		frm.set_value({
			funds_held: r.cash,
			set_aside: r.set_aside,
			unallocated: r.unallocated,
			total_amount: r.lines.reduce((sum, line) => sum + flt(line.amount), 0),
		});
	});
}
