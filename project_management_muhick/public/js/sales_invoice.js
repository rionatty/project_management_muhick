// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

// A project's claim is its draft invoice. Its lines are the lines of the project's BOQ and approved variations, with this
// period's quantities. The Project Manager sends it to the client, sets the quantities the client certified and records the
// certificate; Finance then submits it.
const MUHICK_CLAIM_PRINT = "Muhick Claim and Invoice";

frappe.ui.form.on("Sales Invoice", {
	setup(frm) {
		frm.set_query("muhick_phase", () => ({
			filters: { project: frm.doc.project || "", is_group: 1, parent_task: ["is", "not set"] },
		}));
	},

	refresh(frm) {
		const claim = (frm.doc.items || []).some((row) => row.muhick_boq_row);
		const state = frm.doc.workflow_state || "Draft";
		const editable = frm.is_new() || !frappe.workflow.is_read_only(frm.doctype, frm.doc.name);
		if (frm.doc.docstatus === 0 && frm.doc.project && !frm.doc.is_return && editable && ["Draft", "With Client"].includes(state)) {
			frm.add_custom_button(__("Get BOQ Lines"), () => muhick_get_boq_lines(frm));
		}
		if (!claim || frm.doc.is_return) {
			return;
		}
		if (!frm.is_new()) {
			const label = frm.doc.docstatus === 1 ? __("Print Invoice") : __("Print Claim");
			frm.add_custom_button(label, () =>
				frappe.utils.print(frm.doctype, frm.doc.name, MUHICK_CLAIM_PRINT, frm.doc.letter_head, frm.doc.language)
			);
		}
		const intro = {
			Draft: __("This draft is the claim. Print it with Print Claim, then send it with Send to Client."),
			"With Client": __(
				"With the client. When the certificate comes back, set each line to the quantity certified, record the certificate number, date and signed copy and save, then use Record Certificate."
			),
			Certified: __("Certified by the client. Finance checks the taxes and the advance to recover, then submits it."),
		}[state];
		if (frm.doc.docstatus === 0 && intro) {
			frm.set_intro(intro, "blue");
		}
	},
});

// a dialog of every BOQ and variation line with what has been claimed of it, where this period's quantities are typed
function muhick_get_boq_lines(frm) {
	frappe
		.xcall("project_management_muhick.muhick_projects.project_billing.get_boq_lines", { project: frm.doc.project, invoice: frm.is_new() ? null : frm.doc.name })
		.then((r) => {
			if (!r.lines.length) {
				frappe.msgprint(__("Project {0} has no approved BOQ or variation to claim against.", [frm.doc.project]));
				return;
			}
			const here = {};
			(frm.doc.items || []).forEach((row) => {
				if (row.muhick_boq_row) {
					here[row.muhick_boq_row] = flt(here[row.muhick_boq_row]) + flt(row.qty);
				}
			});
			const data = r.lines.map((line) => ({ ...line, this_qty: flt(here[line.boq_row]) }));
			const dialog = new frappe.ui.Dialog({
				title: __("Claim This Period"),
				size: "extra-large",
				fields: [
					{ fieldtype: "Date", fieldname: "from_date", label: __("Work Done From"), default: frm.doc.from_date },
					{ fieldtype: "Column Break" },
					{ fieldtype: "Date", fieldname: "to_date", label: __("Work Done To"), default: frm.doc.to_date || frappe.datetime.get_today() },
					{ fieldtype: "Section Break" },
					{
						fieldtype: "Table",
						fieldname: "lines",
						label: __("Lines of the BOQ and Approved Variations"),
						cannot_add_rows: true,
						cannot_delete_rows: true,
						in_place_edit: true,
						data: data,
						fields: [
							{ fieldtype: "Data", fieldname: "item_no", label: __("No."), read_only: 1, in_list_view: 1, columns: 1 },
							{ fieldtype: "Data", fieldname: "description", label: __("Description"), read_only: 1, in_list_view: 1, columns: 3 },
							{ fieldtype: "Data", fieldname: "uom", label: __("Unit"), read_only: 1, in_list_view: 1, columns: 1 },
							{ fieldtype: "Float", fieldname: "contract_qty", label: __("Contract"), read_only: 1, in_list_view: 1, columns: 1 },
							{ fieldtype: "Float", fieldname: "previous_qty", label: __("Claimed Before"), read_only: 1, in_list_view: 1, columns: 1 },
							{ fieldtype: "Float", fieldname: "remaining_qty", label: __("Remaining"), read_only: 1, in_list_view: 1, columns: 1 },
							{ fieldtype: "Float", fieldname: "this_qty", label: __("This Period"), in_list_view: 1, columns: 2 },
							{ fieldtype: "Data", fieldname: "boq_row", label: __("BOQ Line"), hidden: 1 },
							{ fieldtype: "Data", fieldname: "source_type", label: __("Billed From"), read_only: 1 },
							{ fieldtype: "Currency", fieldname: "rate", label: __("Rate"), read_only: 1 },
						],
					},
				],
				primary_action_label: __("Set the Lines"),
				primary_action(values) {
					muhick_set_boq_lines(frm, r, values);
					dialog.hide();
				},
			});
			dialog.show();
		});
}

// lines already on the invoice keep their place and take the quantity typed; a line set to nothing goes
function muhick_set_boq_lines(frm, r, values) {
	const wanted = {};
	(values.lines || []).forEach((line) => (wanted[line.boq_row] = flt(line.this_qty)));
	const placed = new Set();
	frm.doc.items = (frm.doc.items || []).filter((row) => {
		if (!row.muhick_boq_row) {
			return true;
		}
		if (!wanted[row.muhick_boq_row] || placed.has(row.muhick_boq_row)) {
			return false;
		}
		row.qty = wanted[row.muhick_boq_row];
		placed.add(row.muhick_boq_row);
		return true;
	});
	// an empty first row left by a new invoice goes too
	frm.doc.items = frm.doc.items.filter((row) => row.muhick_boq_row || row.item_code || row.item_name || flt(row.rate));
	const rate = flt(frm.doc.conversion_rate) || 1;
	r.lines.forEach((line) => {
		if (!wanted[line.boq_row] || placed.has(line.boq_row)) {
			return;
		}
		const name = $("<div>").html(line.description || line.item_no || "").text().slice(0, 140);
		frm.add_child("items", {
			muhick_boq_row: line.boq_row,
			muhick_source_type: line.source_type,
			muhick_item_no: line.item_no,
			muhick_contract_qty: line.contract_qty,
			muhick_previous_qty: line.previous_qty,
			item_name: name,
			description: line.description || name,
			uom: line.uom || "Nos",
			stock_uom: line.uom || "Nos",
			conversion_factor: 1,
			qty: wanted[line.boq_row],
			rate: flt(line.rate) / rate,
			income_account: r.income_account,
			cost_center: r.cost_center,
			project: frm.doc.project,
		});
	});
	frm.doc.items.forEach((row, index) => (row.idx = index + 1));
	if (values.from_date) {
		frm.set_value("from_date", values.from_date);
	}
	if (values.to_date) {
		frm.set_value("to_date", values.to_date);
	}
	frm.cscript.calculate_taxes_and_totals();
	frm.refresh_field("items");
	frm.dirty();
}
