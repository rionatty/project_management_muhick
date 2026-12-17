// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.ui.form.on("Project", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		show_schedule(frm);
		const stage = frm.doc.muhick_stage || "Planning";
		const project = { project: frm.doc.name };

		if (stage === "Planning") {
			frm.add_custom_button(__("Start Execution"), () => {
				frappe
					.call({
						method: "project_management_muhick.overrides.project.start_execution",
						args: project,
						freeze: true,
					})
					.then(() => frm.reload_doc());
			}).addClass("btn-primary");

			// show which activation gates are still open
			frappe.call({ method: "project_management_muhick.overrides.project.get_gates", args: project }).then((r) => {
				const gates = r.message || [];
				if (!gates.length) {
					return;
				}
				const lines = gates.map(
					(g) => `${g.met ? "&#10004;" : "&#10008;"} ${frappe.utils.escape_html(g.gate)}`
				);
				const all_met = gates.every((g) => g.met);
				frm.set_intro(
					`${__("Before execution can start:")}<br>${lines.join("<br>")}`,
					all_met ? "green" : "orange"
				);
			});
		}

		const create = (label, doctype, values) => {
			frm.add_custom_button(label, () => frappe.new_doc(doctype, values || project), __("Create"));
		};
		// the money this project needs, from a project that has some
		create(__("Resource Allocation"), "Resource Allocation", { to_project: frm.doc.name, company: frm.doc.company });
		if (stage === "Planning") {
			// the BOQ starts from the sales order's lines and their stages
			frm.add_custom_button(
				__("Bill of Quantities"),
				() =>
					frappe.model.open_mapped_doc({
						method: "project_management_muhick.muhick_projects.doctype.project_boq.project_boq.make_from_project",
						frm: frm,
					}),
				__("Create")
			);
			create(__("Project Budget"), "Project Budget");
			create(__("Activity Plan"), "Project Activity Plan");
		}
		if (stage === "Execution" || stage === "Practical Completion") {
			create(__("Material Request"), "Material Request", {
				muhick_project: frm.doc.name,
				muhick_request_origin: stage === "Execution" ? "Project" : "Defects Liability",
			});
			// material used on the project, for those who issue stock
			if (frappe.model.can_create("Stock Entry")) {
				frm.add_custom_button(__("Material Issue"), () => new_material_issue(frm.doc), __("Create"));
			}
			create(__("Cash Requisition"), "Project Requisition");
			frm.add_custom_button(__("Claim"), () => new_claim(frm.doc.name), __("Create"));
			create(__("Site Report"), "Site Report");
		}
		if (stage === "Execution") {
			create(__("Labour Schedule"), "Labour Schedule");
			create(__("Casual Sheet"), "Casual Sheet");
			create(__("Subcontract RFQ"), "Subcontract RFQ");
			create(__("Variation Order"), "Project Variation Order");
			create(__("Budget Revision"), "Project Budget Revision");
			create(__("Practical Completion Certificate"), "Project Completion Certificate", {
				project: frm.doc.name,
				certificate_type: "Practical Completion",
			});
		}
		if (stage === "Practical Completion") {
			create(__("Defect"), "Project Defect");
			create(__("Full Completion Certificate"), "Project Completion Certificate", {
				project: frm.doc.name,
				certificate_type: "Full Completion",
			});
		}

		const report = (label, name) => {
			frm.add_custom_button(label, () => frappe.set_route("query-report", name, project), __("View"));
		};
		report(__("Project Cost Report"), "Project Cost Report");
		report(__("Material Consumption"), "Project Material Consumption");
		report(__("Accountability"), "Project Accountability");
		report(__("Funds Statement"), "Project Funds Statement");
	},
});

// the approved plan's schedule, and where it stands now
function show_schedule(frm) {
	const place = frm.fields_dict.muhick_schedule_view;
	if (!place || !frm.doc.muhick_activity_plan || !frappe.model.can_read("Project Activity Plan")) {
		return;
	}
	frappe
		.xcall("project_management_muhick.muhick_projects.doctype.project_activity_plan.project_activity_plan.get_live_schedule", {
			plan: frm.doc.muhick_activity_plan,
		})
		.then((result) =>
			muhick.schedule.render(place.$wrapper, result.rows, { ...result, can_write: frappe.model.can_write("Task"), on_change: () => show_schedule(frm) })
		);
}

// a claim is the project's draft invoice, for the client of the project; its lines come from Get BOQ Lines
function new_claim(project, phase) {
	frappe.db.get_value("Project", project, ["customer", "company"]).then(({ message }) => {
		frappe.new_doc("Sales Invoice", {
			customer: message.customer,
			company: message.company,
			project: project,
			muhick_phase: phase || "",
		});
	});
}

// material used on the project: a Material Issue out of its site store. The store is put on the new entry itself: a
// value handed to a new form does not reach a field that is not copied, and the source store is one
function new_material_issue(project) {
	const values = { stock_entry_type: "Material Issue", company: project.company, project: project.name };
	frappe.new_doc("Stock Entry", values, (doc) => {
		if (project.muhick_site_warehouse) {
			doc.from_warehouse = project.muhick_site_warehouse;
		}
	});
}
