// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

// A milestone (phase) is a group task of the project; its activities are the tasks under it.
frappe.ui.form.on("Task", {
	refresh(frm) {
		stop_completed_on_at_today(frm);
		if (!frm.doc.is_group || frm.is_new() || !frm.doc.project) {
			return;
		}
		show_milestone_overview(frm);
		frm.add_custom_button(
			__("Material Request"),
			() =>
				frappe.xcall("project_management_muhick.overrides.task.get_milestone", { task: frm.doc.name }).then((milestone) =>
					frappe.new_doc("Material Request", {
						material_request_type: "Purchase",
						muhick_request_origin: "Project",
						muhick_project: frm.doc.project,
						muhick_phase: milestone,
					})
				),
			__("Create")
		);
		// material used on the milestone, for those who issue stock
		if (frappe.model.can_create("Stock Entry") && frm.doc.status !== "Cancelled") {
			frm.add_custom_button(__("Material Issue"), () => new_material_issue(frm.doc.project, frm.doc.name), __("Create"));
		}
		// a claim is the project's draft invoice of the milestone's BOQ lines; a section is no milestone
		if (frm.doc.parent_task) {
			return;
		}
		const done = frm.doc.status === "Completed" || flt(frm.doc.progress) >= 100;
		const claim = () => new_claim(frm.doc.project, frm.doc.name);
		if (frm.doc.muhick_is_billing_milestone && done && !frm.doc.muhick_billing_status) {
			frm.add_custom_button(__("Create Claim"), claim).addClass("btn-primary");
		} else {
			frm.add_custom_button(__("Claim"), claim, __("Create"));
		}
	},

	// a date typed by hand; the calendar already stops at today
	completed_on(frm) {
		if (frm.doc.completed_on > frappe.datetime.get_today()) {
			frm.set_value("completed_on", null);
			frappe.msgprint(__("Completed On cannot be after today."));
		}
	},
});

// the field shows only once the task is Completed, so its calendar may not exist yet: it then takes the limit from the field
function stop_completed_on_at_today(frm) {
	const today = frappe.datetime.str_to_obj(frappe.datetime.get_today());
	frm.set_df_property("completed_on", "max_date", today);
	frm.fields_dict.completed_on.datepicker?.update({ maxDate: today });
}

// the milestone's activities, the items the approved plan needs for it, and its budget
function show_milestone_overview(frm) {
	const field = frm.get_field("muhick_milestone_overview");
	if (!field) {
		return;
	}
	frappe
		.xcall("project_management_muhick.overrides.task.get_milestone_overview", { task: frm.doc.name })
		.then((r) => {
			const esc = frappe.utils.escape_html;
			const table = (head, rows) =>
				`<table class="table table-bordered table-condensed"><thead><tr>${head
					.map((h) => `<th>${h}</th>`)
					.join("")}</tr></thead><tbody>${rows.join("")}</tbody></table>`;
			const activities = r.activities.map(
				(a) => `<tr><td>${frappe.utils.get_form_link("Task", a.name, true, esc(a.subject))}</td>
					<td>${esc(__(a.status))}</td><td class="text-right">${flt(a.progress)}%</td></tr>`
			);
			const items = r.items.map((i) => {
				const short = flt(i.requested) + 1e-9 < flt(i.qty);
				return `<tr><td>${esc(i.item_code)}</td><td>${esc(i.item_name || "")}</td>
					<td class="text-right">${flt(i.qty)} ${esc(i.uom || "")}</td>
					<td class="text-right ${short ? "text-warning" : ""}">${flt(i.requested)}</td></tr>`;
			});
			let html = `<p><b>${__("Budget")}:</b> ${format_currency(r.budget)}</p>`;
			html += `<h6>${__("Activities (Tasks)")}</h6>`;
			html += activities.length
				? table([__("Activity"), __("Status"), __("Progress")], activities)
				: `<p class="text-muted">${__("No tasks under this milestone yet.")}</p>`;
			html += `<h6>${__("Items Required")}</h6>`;
			html += items.length
				? table([__("Item"), __("Name"), __("Required"), __("Requested")], items)
				: `<p class="text-muted">${__("The approved activity plan lists no items for this milestone.")}</p>`;
			field.$wrapper.html(html);
		});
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

// material used on the milestone the task sits under: a Material Issue out of the project's site store. The store is put
// on the new entry itself: a value handed to a new form does not reach a field that is not copied, and the source store
// is one
function new_material_issue(project, task) {
	Promise.all([
		frappe.db.get_value("Project", project, ["company", "muhick_site_warehouse"]),
		frappe.xcall("project_management_muhick.overrides.task.get_milestone", { task: task }),
	]).then(([{ message }, milestone]) => {
		const values = { stock_entry_type: "Material Issue", company: message.company, project: project, muhick_phase: milestone };
		frappe.new_doc("Stock Entry", values, (doc) => {
			if (message.muhick_site_warehouse) {
				doc.from_warehouse = message.muhick_site_warehouse;
			}
		});
	});
}
