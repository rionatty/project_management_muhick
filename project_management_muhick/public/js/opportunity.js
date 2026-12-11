// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

// the sheets of the estimate are shared with the project budget (muhick_common.bundle.js)
const { taxes_of, tax_rates, rates_of, lines_of, esc, money, cell, company_currency, total_of, grid_table, heads } = muhick.sheets;

frappe.ui.form.on("Opportunity", {
	setup(frm) {
		frm.set_query("milestone", "muhick_milestones", () => ({ filters: { disabled: 0 } }));
		muhick.sheets.setup(frm);
		setup_boq(frm);
		// "Sales" stays only as ERPNext's fallback; the types of work are the business's own, one or several
		frm.set_query("muhick_types_of_work", () => ({ filters: { name: ["!=", "Sales"] } }));
		// from a qualified lead or an existing customer, not from a prospect
		frm.set_query("opportunity_from", () => ({ filters: { name: ["in", ["Lead", "Customer"]] } }));
	},

	onload(frm) {
		if (!frm.is_new()) {
			return;
		}
		follow_milestone_list(frm);
		// instead of ERPNext's "Sales", the types of work come from the lead or are chosen: made from the lead they
		// come with it, opened on a lead they are taken from it
		if (frm.doc.opportunity_type === undefined) {
			frm.doc.opportunity_type = "";
		}
		if (frm.doc.opportunity_from === "Lead" && frm.doc.party_name && !(frm.doc.muhick_types_of_work || []).length) {
			frappe.db.get_doc("Lead", frm.doc.party_name).then((lead) => {
				const types = (lead.muhick_types_of_work || []).map((r) => ({ opportunity_type: r.opportunity_type }));
				if (types.length) {
					frm.set_value("muhick_types_of_work", types);
				}
			});
		}
	},

	refresh(frm) {
		toggle_bid_price(frm);
		setup_estimate(frm);
		setup_boq_excel(frm);
		// the milestones start from the list and are the opportunity's own: Reset to the List goes back to it
		const milestones = frm.fields_dict.muhick_milestones.grid;
		milestones.clear_custom_buttons();
		if (!frm.is_new() && frm.perm[0].write) {
			milestones.add_custom_button(__("Reset to the List"), () =>
				frappe.confirm(
					__("Replace this opportunity's milestones with those of the Opportunity Milestones list? Statuses set by hand go back to following the record."),
					() =>
						frappe
							.xcall("project_management_muhick.overrides.crm.reset_milestones", { opportunity: frm.doc.name })
							.then(() => frm.reload_doc())
				)
			);
		}
		if (frm.is_new()) {
			return;
		}
		const checklist = frm.fields_dict.muhick_checklist.grid;
		checklist.clear_custom_buttons();
		if (frm.perm[0].write && ["Qualified", "In Preparation"].includes(frm.doc.sales_stage)) {
			checklist.add_custom_button(__("Add the Usual Documents"), () => add_usual_documents(frm));
		}
		// the tag at the top shows where the sale stands; where the tender stands opens the Bid tab
		const indicator = muhick.opportunity_status_indicator && muhick.opportunity_status_indicator(frm.doc);
		if (indicator) {
			frm.page.set_indicator(indicator[0], indicator[1]);
		}
		replace_close_and_reopen(frm);
		if ((frm.doc.items || []).length) {
			frm.add_custom_button(
				__("Supplier Comparison"),
				() => frappe.set_route("query-report", "Bid Margin Comparison", { opportunity: frm.doc.name }),
				__("View")
			);
		}
		if (["Lost", "Closed"].includes(frm.doc.status)) {
			return;
		}
		const create = (label, method) => {
			frm.add_custom_button(label, () => frappe.model.open_mapped_doc({ method: method, frm: frm }), __("Create"));
		};
		create(__("Sales Requisition"), "project_management_muhick.overrides.crm.make_sales_requisition");
		if (frm.doc.muhick_bid_security_required && !frm.doc.muhick_bid_security) {
			// approved by the Finance Manager, after which Finance issues the funds for it
			create(__("Bid Security Request"), "project_management_muhick.overrides.crm.make_bid_security_request");
		}
		show_outcome(frm);
		show_preparation(frm);
	},
});

frappe.ui.form.on("Opportunity", {
	render_estimate(frm) {
		muhick.sheets.render(frm);
		render_boq(frm);
	},
	// a quotation goes out with the BOQ's prices, so they must be there, and a line with no item needs its unit there; a
	// throw here stops ERPNext's create_quotation
	create_quotation(frm) {
		const lines = frm.doc.items || [];
		const unpriced = lines.filter((r) => !flt(r.rate)).map((r) => r.idx);
		const no_unit = lines.filter((r) => !r.item_code && !r.uom).map((r) => r.idx);
		if (!lines.length) {
			frappe.throw(__("A quotation is made from the BOQ. Add its lines on the BOQ tab first."));
		}
		if (unpriced.length) {
			frappe.throw(__("BOQ row {0} has no bid price. Give it one, or use Cost Estimate > Set Bid Price.", [unpriced.join(", ")]));
		}
		if (no_unit.length) {
			frappe.throw(__("BOQ row {0} has no item and no UOM. Give it its UOM.", [no_unit.join(", ")]));
		}
	},
	// a share of the contract value follows the bid price
	opportunity_amount(frm) {
		muhick.cost_lines
			.rows(frm)
			.filter((r) => flt(r.contract_percent))
			.forEach((r) => muhick.cost_lines.set_amount(frm, r.doctype, r.name));
		frm.trigger("render_estimate");
	},
	conversion_rate: (frm) => frm.trigger("opportunity_amount"),
});

frappe.ui.form.on("Opportunity Item", {
	items_add(frm, cdt, cdn) {
		toggle_bid_price(frm);
		const row = locals[cdt][cdn];
		row.muhick_currency = row.muhick_currency || company_currency(frm);
		row.muhick_exchange_rate = row.muhick_exchange_rate || 1;
	},
	items_remove(frm) {
		toggle_bid_price(frm);
		render_boq(frm);
	},
	qty: (frm, cdt, cdn) => boq_line(frm, cdt, cdn),
	rate: (frm, cdt, cdn) => boq_line(frm, cdt, cdn, "rate"),
	muhick_currency_rate: (frm, cdt, cdn) => boq_line(frm, cdt, cdn),
	muhick_cost_rate: (frm, cdt, cdn) => boq_line(frm, cdt, cdn),
	muhick_exchange_rate(frm, cdt, cdn) {
		boq_line(frm, cdt, cdn);
		share_boq_rate(frm, cdt, cdn);
	},
	// a line in another currency takes the rate the bid already uses for it, else the day's
	muhick_currency(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.muhick_currency || row.muhick_currency === company_currency(frm)) {
			frappe.model.set_value(cdt, cdn, "muhick_exchange_rate", 1);
			return;
		}
		const used = boq_rate_in_use(frm, row.muhick_currency, row);
		if (used) {
			frappe.model.set_value(cdt, cdn, "muhick_exchange_rate", used);
			return;
		}
		frappe
			.xcall("erpnext.setup.utils.get_exchange_rate", { from_currency: row.muhick_currency, to_currency: company_currency(frm) })
			.then((rate) => rate && frappe.model.set_value(cdt, cdn, "muhick_exchange_rate", rate));
	},
});

// ---------------------------------------------------------------- the BOQ
// While the bid is prepared its BOQ follows the estimate on saving (estimate.sync_boq): a line per item of every tab,
// its quantity and cost price from there. A line typed or uploaded needs no item: the client's wording with its unit,
// and the cost price given. Each line has its own currency: its bid price and amount in it, and in the bid's at the
// exchange rate, which is the bid's one rate for that currency. Its gross profit is its bid amount less its cost.
const BOQ_COLUMNS = [
	"item_code", "item_name", "muhick_stage", "qty", "uom", "muhick_cost_rate", "rate", "amount", "muhick_gross_profit",
	"muhick_currency", "muhick_currency_rate", "muhick_currency_amount", "muhick_exchange_rate",
];

function setup_boq(frm) {
	const field = frm.get_field("items");
	if (field && frm.get_field("muhick_boq_totals")) {
		field.grid.editable_fields = BOQ_COLUMNS.map((fieldname) => ({ fieldname }));
	}
}

const boq_exchange_rate = (frm, row) =>
	row.muhick_currency && row.muhick_currency !== company_currency(frm) ? flt(row.muhick_exchange_rate) || 1 : 1;

// the rate kept in the line's currency follows into the bid's; a rate typed in the bid's currency sets it. The gross
// profit follows the bid price, quantity and cost price
function boq_line(frm, cdt, cdn, typed) {
	const row = locals[cdt][cdn];
	if (row.__converting) {
		return;
	}
	const rate = boq_exchange_rate(frm, row);
	const conversion = flt(frm.doc.conversion_rate) || 1;
	const values = typed === "rate" ? { muhick_currency_rate: (flt(row.rate) * conversion) / rate } : { rate: (flt(row.muhick_currency_rate) * rate) / conversion };
	values.muhick_currency_amount = flt(values.muhick_currency_rate ?? row.muhick_currency_rate) * flt(row.qty);
	values.muhick_gross_profit = flt(row.qty) * (flt(values.rate ?? row.rate) - flt(row.muhick_cost_rate));
	row.__converting = true;
	frappe.model.set_value(cdt, cdn, values).then(() => {
		row.__converting = false;
		render_boq(frm);
	});
}

function boq_rate_in_use(frm, currency, except) {
	const line = [...muhick.cost_lines.rows(frm), ...(frm.doc.muhick_import_taxes || [])].find((r) => r.currency === currency && flt(r.exchange_rate));
	if (line) {
		return flt(line.exchange_rate);
	}
	const other = (frm.doc.items || []).find((r) => r !== except && r.muhick_currency === currency && flt(r.muhick_exchange_rate));
	return other ? flt(other.muhick_exchange_rate) : 0;
}

// a rate changed on the BOQ is the bid's rate for that currency: the estimate's lines and the other BOQ lines take it
function share_boq_rate(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const rate = flt(row.muhick_exchange_rate);
	if (!rate || !row.muhick_currency || row.muhick_currency === company_currency(frm)) {
		return;
	}
	[...muhick.cost_lines.rows(frm), ...(frm.doc.muhick_import_taxes || [])]
		.filter((r) => r.currency === row.muhick_currency && flt(r.exchange_rate) !== rate)
		.forEach((r) => frappe.model.set_value(r.doctype, r.name, "exchange_rate", rate));
	(frm.doc.items || [])
		.filter((r) => r !== row && r.muhick_currency === row.muhick_currency && flt(r.muhick_exchange_rate) !== rate)
		.forEach((r) => frappe.model.set_value(r.doctype, r.name, "muhick_exchange_rate", rate));
}

function render_boq(frm) {
	const field = frm.fields_dict.muhick_boq_totals;
	if (!field) {
		return;
	}
	muhick.cost_lines.settings(frm).then((settings) => field.$wrapper.html(boq_totals(frm, settings)));
}

// under the BOQ, what it comes to: system by system in each currency its lines are in and in the bid's, with its cost and
// gross profit, the exchange rates, the import taxes in its prices, then the bid price without VAT, the gross margin,
// the VAT and the bid price with it
function boq_totals(frm, settings) {
	const rows = frm.doc.items || [];
	if (!rows.length) {
		return "";
	}
	const company = company_currency(frm);
	const bid = frm.doc.currency || company;
	const currency_of_line = (r) => r.muhick_currency || company;
	// a line from before lines had a currency is in the company's
	const own = (r) => (r.muhick_currency ? flt(r.muhick_currency_amount) : flt(r.base_amount));
	const currencies = [...new Set(rows.map(currency_of_line))].sort((a, b) => (a === company) - (b === company));
	const stages = [...new Set(rows.map((r) => r.muhick_stage || ""))].sort((a, b) => !a - !b);
	const cost_of = (list) => list.reduce((sum, r) => sum + flt(r.muhick_cost_rate) * flt(r.qty), 0);
	const line = (label, list, bold) =>
		`<tr${bold ? ' class="bold"' : ""}><td>${label}</td>` +
		currencies.map((c) => cell(money(list.filter((r) => currency_of_line(r) === c).reduce((sum, r) => sum + own(r), 0), c))).join("") +
		cell(money(total_of(list, "amount"), bid), true) +
		cell(money(cost_of(list), bid), true) +
		cell(money(total_of(list, "amount") - cost_of(list), bid), true) +
		`</tr>`;
	const body =
		stages.map((stage) => line(esc(stage) || __("No stage"), rows.filter((r) => (r.muhick_stage || "") === stage))).join("") +
		line(__("Total"), rows, true);
	const head = heads([
		[__("System / Stage")],
		...currencies.map((c) => [__("Amount ({0})", [esc(c)]), true]),
		[__("Bid Price ({0})", [esc(bid)]), true],
		[__("Cost ({0})", [esc(bid)]), true],
		[__("Gross Profit ({0})", [esc(bid)]), true],
	]);
	const rates = [...new Map(rows.filter((r) => currency_of_line(r) !== company).map((r) => [r.muhick_currency, flt(r.muhick_exchange_rate)])).entries()];
	const vat = flt(settings.vat_percent);
	const price = flt(frm.doc.total);
	const import_taxes = total_of(frm.doc.muhick_import_taxes || [], "cost");
	const no_item = muhick.cost_lines.rows(frm).filter((r) => !r.item_code && !flt(r.contract_percent)).length;
	const facts = [
		...(rates.length ? [[__("Exchange Rates"), rates.map(([c, rate]) => `${esc(c)} 1 = ${format_currency(rate, company)}`).join("; ")]] : []),
		...(import_taxes ? [[__("Insurance, Import Duty and Levy in the Prices ({0})", [esc(company)]), money(import_taxes, company)]] : []),
		[__("Bid Price, without VAT"), money(price, bid)],
		...(price ? [[__("Gross Margin"), `${flt(((total_of(rows, "amount") - cost_of(rows)) / price) * 100, 1)}%`]] : []),
		[__("VAT ({0}%)", [vat]), money((price * vat) / 100, bid)],
		[`<b>${__("Bid Price, VAT included")}</b>`, `<b>${money(price * (1 + vat / 100), bid)}</b>`],
		...(no_item ? [[__("Estimate Lines with No Item, Not on the BOQ"), no_item]] : []),
	];
	return (
		`<h6 class="text-muted" style="margin-top: 12px">${__("Sub Totals")}</h6>` +
		grid_table(head, body) +
		`<table class="table table-condensed" style="width: auto"><tbody>` +
		facts.map(([label, value]) => `<tr><td>${label}</td>${cell(value)}</tr>`).join("") +
		`</tbody></table>`
	);
}

// the BOQ to and from Excel, under its table where a table's own Download and Upload are: a workbook of the saved lines
// with their cost price, bid price and gross profit, and an upload of it worked on, or of the client's own bill of
// quantities, whose lines need not be items
function setup_boq_excel(frm) {
	const grid = frm.fields_dict.items && frm.fields_dict.items.grid;
	if (!grid || !grid.wrapper) {
		return;
	}
	// a bid that cannot be changed hides the table's footer; its Download is still wanted
	if ((frm.doc.items || []).length) {
		grid.wrapper.find(".grid-footer").removeClass("hidden");
	}
	grid.wrapper.find(".grid-download").removeClass("hidden").off("click").on("click", () => download_boq(frm));
	grid.wrapper.find(".grid-upload").toggleClass("hidden", !frm.perm[0].write).off("click").on("click", () => upload_boq(frm));
}

// a new bid with no lines yet gets the headings to fill in
function download_boq(frm) {
	if (frm.is_dirty() && !(frm.is_new() && !(frm.doc.items || []).length)) {
		frappe.msgprint(__("Save first, so the Excel file has the latest lines."));
		return;
	}
	const args = new URLSearchParams({ opportunity: frm.is_new() ? "" : frm.doc.name });
	window.open(`/api/method/project_management_muhick.muhick_projects.estimate.download_boq?${args}`);
}

function upload_boq(frm) {
	new frappe.ui.FileUploader({
		as_dataurl: true,
		allow_multiple: false,
		restrictions: { allowed_file_types: [".xlsx", ".xls", ".csv"] },
		on_success: (file) =>
			frappe
				.xcall("project_management_muhick.muhick_projects.estimate.read_boq", {
					opportunity: frm.is_new() ? null : frm.doc.name,
					filename: file.name,
					content: file.dataurl,
				})
				.then((result) => take_boq(frm, result)),
	});
}

// each line of the file on the BOQ line it is (by its No. and item, else its item, stage and unit, else its wording),
// else on a new line. A line from the estimate takes only its bid price: the estimate gives its quantity and cost
function take_boq(frm, result) {
	const lines = (texts) => texts.map((t) => frappe.utils.escape_html(t)).join("<br>");
	if (result.errors.length) {
		frappe.msgprint({
			title: __("Nothing was uploaded"),
			indicator: "red",
			message: __("Correct these in the Excel file and upload it again:") + "<br><br>" + lines(result.errors),
		});
		return;
	}
	const wording = (text) =>
		String(text || "")
			.replace(/<[^>]*>|&[#a-z0-9]+;/gi, " ")
			.toLowerCase()
			.replace(/[^a-z0-9]+/g, "");
	const same = (row, line) =>
		(row.item_code || "") === (line.item_code || "") &&
		(!!row.item_code || wording(row.description || row.item_name) === wording(line.description));
	const rows = frm.doc.items || [];
	const taken = new Set();
	const find = (test) => rows.find((r) => !taken.has(r) && test(r));
	const conversion = flt(frm.doc.conversion_rate) || 1;
	const notes = [...result.notes];
	let updated = 0;
	let added = 0;
	result.lines.forEach((line) => {
		let row =
			(line.no && find((r) => r.idx === line.no && same(r, line))) ||
			(line.item_code &&
				find((r) => r.item_code === line.item_code && (r.muhick_stage || "") === (line.stage || "") && (r.uom || "") === (line.uom || ""))) ||
			(!line.item_code && find((r) => !r.item_code && wording(r.description || r.item_name) === wording(line.description)));
		if (row) {
			updated += 1;
		} else {
			row = frm.add_child("items", { muhick_currency: company_currency(frm), muhick_exchange_rate: 1 });
			added += 1;
		}
		taken.add(row);
		if (!row.muhick_from_estimate) {
			Object.assign(row, {
				item_code: line.item_code,
				item_name: line.item_name,
				description: line.description,
				muhick_stage: line.stage,
				uom: line.uom,
				qty: line.qty,
			});
			if (line.cost_rate !== null) {
				row.muhick_cost_rate = line.cost_rate;
			}
		} else if (flt(line.qty) !== flt(row.qty)) {
			notes.push(__("BOQ row {0}: its quantity comes from the estimate, so {1} was not taken.", [row.idx, line.qty]));
		}
		if (line.rate !== null) {
			row.rate = line.rate;
			row.muhick_currency_rate = (flt(line.rate) * conversion) / boq_exchange_rate(frm, row);
		}
		row.amount = flt(row.rate) * flt(row.qty);
		row.base_rate = flt(row.rate) * conversion;
		row.base_amount = row.amount * conversion;
		row.muhick_currency_amount = flt(row.muhick_currency_rate) * flt(row.qty);
		row.muhick_gross_profit = row.amount - flt(row.muhick_cost_rate) * flt(row.qty);
	});
	frm.refresh_field("items");
	frm.dirty();
	frm.trigger("calculate_total");
	toggle_bid_price(frm);
	render_boq(frm);
	frappe.msgprint({
		title: __("Uploaded"),
		indicator: "green",
		message: lines([__("{0} BOQ line(s) updated and {1} added from the Excel file. Save to keep them.", [updated, added]), ...notes]),
	});
}

frappe.ui.form.on("Opportunity Milestone Line", {
	// a status chosen here is set by hand: it stays as set, reached on the day given
	status(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.reached_when !== "Ticked by Hand" && !row.set_by_hand) {
			frappe.model.set_value(cdt, cdn, "set_by_hand", 1);
		}
		frappe.model.set_value(cdt, cdn, "reached_on", row.status === "Reached" ? row.reached_on || frappe.datetime.get_today() : null);
	},
});

// a new opportunity shows the milestones of the list at once, with their weights, to be adjusted before
// it is saved
function follow_milestone_list(frm) {
	if ((frm.doc.muhick_milestones || []).some((r) => r.milestone)) {
		return;
	}
	frappe.db
		.get_list("Opportunity Milestone", {
			filters: { disabled: 0 },
			fields: ["name", "weight", "reached_when"],
			order_by: "sequence asc, name asc",
			limit: 0,
		})
		.then((milestones) => {
			frm.clear_table("muhick_milestones");
			milestones.forEach((m) =>
				frm.add_child("muhick_milestones", { milestone: m.name, weight: m.weight, reached_when: m.reached_when, status: "Pending" })
			);
			frm.refresh_field("muhick_milestones");
		});
}

// at the top of a bid still being prepared: when it is due, and the documents on its checklist overdue,
// not started or in progress
function show_preparation(frm) {
	if (!["Qualified", "In Preparation"].includes(frm.doc.sales_stage)) {
		return;
	}
	const lines = [];
	let colour = "blue";
	if (frm.doc.muhick_submission_deadline) {
		const days = frappe.datetime.get_day_diff(frm.doc.muhick_submission_deadline, frappe.datetime.now_datetime());
		if (days <= 3) {
			lines.push(__("Submission is due in {0} day(s).", [Math.max(days, 0)]));
			colour = days < 0 ? "red" : "orange";
		}
	}
	const checklist = frm.doc.muhick_checklist || [];
	const today = frappe.datetime.get_today();
	const names = (rows) => rows.map((r) => frappe.utils.escape_html(r.document_type)).join(", ");
	const waiting = checklist.filter((r) => r.status !== "Ready");
	const overdue = waiting.filter((r) => r.due_date && r.due_date < today);
	const on_time = waiting.filter((r) => !overdue.includes(r));
	const not_started = on_time.filter((r) => !r.status || r.status === "Pending");
	const in_progress = on_time.filter((r) => r.status === "In Progress");
	if (overdue.length) {
		lines.push(__("Overdue: {0}.", [names(overdue)]));
		colour = "red";
	}
	if (not_started.length) {
		lines.push(__("Not started: {0}.", [names(not_started)]));
		colour = colour === "blue" ? "orange" : colour;
	}
	if (in_progress.length) {
		lines.push(__("In progress: {0}.", [names(in_progress)]));
	}
	// what else keeps the bid from going in: a part with no document, and requirements not answered
	const parts = ["Administrative", "Technical", "Financial"].filter((part) => !checklist.some((r) => r.part === part));
	if (parts.length) {
		lines.push(__("No {0} document on the checklist.", [parts.map((p) => __(p).toLowerCase()).join(", ")]));
		colour = colour === "blue" ? "orange" : colour;
	}
	// the requirements and the site visit report the technical part also waits on (crm.technical_gaps)
	const requirements = frm.doc.muhick_requirements || [];
	const rows = (test) => requirements.filter(test).map((r) => r.idx).join(", ");
	const answered = (r) => r.compliance && r.compliance !== "Clarification Needed";
	const gaps = [
		[rows((r) => !answered(r)), __("answer Complies or Deviation")],
		[rows((r) => answered(r) && r.item_code && !r.data_sheet), __("attach the data sheet of the proposed item")],
		[rows((r) => r.compliance === "Deviation" && r.item_code && r.data_sheet && !r.deviation_sent_on), __("give the date the deviation was reported to the manufacturer")],
	]
		.filter(([idx]) => idx)
		.map(([idx, what]) => __("Requirements and Compliance, row {0}: {1}.", [idx, what]));
	if (frm.doc.muhick_site_visit_required && !frm.doc.muhick_site_visit_report) {
		gaps.push(__("Attach the site visit report."));
	}
	if (gaps.length) {
		lines.push(...gaps);
		colour = colour === "blue" ? "orange" : colour;
	}
	if (checklist.length && !waiting.length && !parts.length && !gaps.length) {
		lines.push(__("Every document on the checklist is ready."));
		colour = colour === "blue" ? "green" : colour;
	}
	if (lines.length) {
		frm.set_intro(lines.join("<br>"), colour);
	}
}

// the documents every bid needs (In Every Bid in the bid document list) that are not on the checklist, as a new
// bid starts with them
function add_usual_documents(frm) {
	frappe.db.get_list("Bid Document Type", { filters: { in_every_bid: 1 }, fields: ["name", "part"], limit: 0 }).then((types) => {
		const listed = new Set((frm.doc.muhick_checklist || []).map((r) => r.document_type));
		const missing = types.filter((t) => !listed.has(t.name));
		if (!missing.length) {
			frappe.msgprint(
				__("Every document marked In Every Bid is on the checklist already. The documents every bid needs are marked in the Bid Document Type list.")
			);
			return;
		}
		missing.forEach((t) => frm.add_child("muhick_checklist", { document_type: t.name, part: t.part, status: "Pending" }));
		frm.refresh_field("muhick_checklist");
		frm.dirty();
		frappe.show_alert({ message: __("Added {0}. Save to keep them.", [missing.map((t) => t.name).join(", ")]), indicator: "green" });
	});
}

// with BOQ lines, the bid price is their total
function toggle_bid_price(frm) {
	frm.toggle_enable("opportunity_amount", !(frm.doc.items || []).length);
}

function setup_estimate(frm) {
	if (!frm.fields_dict.muhick_equipment) {
		return; // until the site is migrated
	}
	frm.__cost_settings = null; // the rates as they are now in the settings
	frm.trigger("render_estimate");
	if (!frm.perm[0].write) {
		return;
	}
	const group = __("Cost Estimate");
	frm.add_custom_button(__("Upload from Excel"), () => muhick.cost_lines.upload(frm), group);
	frm.add_custom_button(__("Download Excel"), () => muhick.cost_lines.download(frm), group);
	if (frm.is_new()) {
		return;
	}
	frm.add_custom_button(__("Get Lines from the BOQ"), () => get_boq_lines(frm), group);
	frm.add_custom_button(__("Get Supplier Prices"), () => get_supplier_prices(frm), group);
	if (frm.doc.status === "Open" && ["Qualified", "In Preparation"].includes(frm.doc.sales_stage)) {
		frm.add_custom_button(__("Apply Current Rates"), () => apply_current_rates(frm), group);
		frm.add_custom_button(__("Set Bid Price"), () => set_bid_price(frm), group);
	}
}

function get_boq_lines(frm) {
	const present = new Set(muhick.cost_lines.rows(frm).map((r) => `${r.stage || ""}|${r.item_code || ""}`));
	const items = (frm.doc.items || [])
		.filter((r) => r.item_code && !present.has(`${r.muhick_stage || ""}|${r.item_code}`))
		.map((r) => [r.item_code, r.uom, r.qty, r.muhick_stage]);
	if (!items.length) {
		frappe.show_alert({ message: __("Every BOQ item is already in the estimate."), indicator: "orange" });
		return;
	}
	frappe.xcall("project_management_muhick.muhick_projects.estimate.get_boq_lines", { opportunity: frm.doc.name, items }).then((rows) =>
		muhick.cost_lines.add_rows(frm, rows).then(() =>
			frappe.show_alert({
				message: __("{0} line(s) added from the BOQ to Equipment and Installation Materials. Check their rates, then add labour and administration.", [
					rows.length,
				]),
				indicator: "green",
			})
		)
	);
}

// each line with an item at the lowest valid quotation for the bid, in a currency the estimate already
// uses at its rate
function get_supplier_prices(frm) {
	const lines = muhick.cost_lines.rows(frm).filter((r) => r.item_code);
	frappe
		.xcall("project_management_muhick.muhick_projects.estimate.get_supplier_prices", { opportunity: frm.doc.name, items: lines.map((r) => [r.item_code, r.uom]) })
		.then((prices) =>
			muhick.cost_lines.settings(frm).then((settings) => {
				let priced = 0;
				lines.forEach((row) => {
					const price = prices[`${row.item_code}|${row.uom || ""}`];
					if (!price) {
						return;
					}
					Object.assign(row, price, { rate_includes_vat: 0, vat_percent: 0 });
					if (muhick.cost_lines.foreign(frm, row)) {
						row.exchange_rate = muhick.cost_lines.used_rate(frm, row) || row.exchange_rate;
					}
					row.amount = muhick.cost_lines.amount(frm, row, settings);
					row.quoted_amount = muhick.cost_lines.quoted(row);
					priced += 1;
				});
				frm.dirty();
				muhick.cost_lines.tables().forEach((table) => frm.refresh_field(table));
				frm.trigger("render_estimate");
				frappe.show_alert({
					message: priced
						? __("{0} line(s) priced from the supplier quotations for this bid.", [priced])
						: __("No supplier has quoted the estimate's items for this bid yet."),
					indicator: priced ? "green" : "orange",
				});
			})
		);
}

// today's rates on an open bid: each imported good at its item's rates, each line quoted with VAT at today's VAT
function apply_current_rates(frm) {
	frappe.confirm(__("Put today's tax rates on this bid's imported goods and today's VAT rate on its lines? Rates changed by hand on this bid are replaced."), () => {
		const goods = frm.doc.muhick_import_taxes || [];
		frm.__cost_settings = null;
		Promise.all([tax_rates(frm, goods.map((r) => r.item_code)), muhick.cost_lines.settings(frm)]).then(([rates, settings]) => {
			goods.forEach((row) => {
				Object.assign(row, rates_of(rates, row.item_code, row.country_of_origin));
				Object.assign(row, taxes_of(frm, row));
			});
			muhick.cost_lines.rows(frm).forEach((row) => {
				if (row.rate_includes_vat) {
					row.vat_percent = flt(settings.vat_percent);
					row.amount = muhick.cost_lines.amount(frm, row, settings);
				}
			});
			[...muhick.cost_lines.tables(), "muhick_import_taxes"].forEach((table) => frm.refresh_field(table));
			frm.dirty();
			frm.trigger("render_estimate");
			frappe.show_alert({ message: __("Today's rates applied. Save to keep them."), indicator: "green" });
		});
	});
}

// the bid price a target margin gives on the saved estimate, shown as the margin is typed, and set on the BOQ's rates
function set_bid_price(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Save first, so the price is worked out from the latest lines."));
		return;
	}
	const method = "project_management_muhick.muhick_projects.estimate.set_bid_price";
	const company = company_currency(frm);
	const show = () => {
		const margin_percent = dialog.get_value("margin_percent");
		const place = dialog.get_field("result").$wrapper;
		if (!flt(margin_percent)) {
			place.html("");
			return;
		}
		frappe.xcall(method, { opportunity: frm.doc.name, margin_percent }).then((r) => {
			const rows = [
				[__("Total Cost, without VAT"), money(r.cost, company)],
				[`<b>${__("Bid Price, without VAT")}</b>`, r.price ? `<b>${money(r.price, company)}</b>` : __("This margin leaves nothing for the costs")],
			];
			if ((frm.doc.items || []).length) {
				rows.push([__("BOQ lines it prices"), r.priced]);
			}
			if (r.unpriced.length) {
				rows.push([__("No cost in the estimate, so left as they are"), esc(r.unpriced.join(", "))]);
			}
			place.html(
				`<table class="table table-condensed"><tbody>` +
					rows.map(([label, value]) => `<tr><td>${label}</td>${cell(value)}</tr>`).join("") +
					`</tbody></table>`
			);
		});
	};
	const dialog = new frappe.ui.Dialog({
		title: __("Set Bid Price"),
		fields: [
			{ fieldname: "margin_percent", fieldtype: "Percent", label: __("Target Margin %"), reqd: 1, default: flt(frm.doc.muhick_margin_percent, 2) || undefined, onchange: show },
			{ fieldname: "result", fieldtype: "HTML" },
		],
		primary_action_label: __("Set Bid Price"),
		primary_action(values) {
			frappe.xcall(method, { opportunity: frm.doc.name, margin_percent: values.margin_percent, apply: 1 }).then((r) => {
				dialog.hide();
				frm.reload_doc();
				frappe.show_alert({ message: __("Bid price set to {0}.", [money(r.price, company)]), indicator: "green" });
			});
		},
	});
	dialog.show();
	show();
}

// the outcome report on its way to approval or, once the bid is in, Won and Lost to raise one: the
// Head of Sales and then the General Manager approve it before the bid is marked won or lost
function show_outcome(frm) {
	if (frm.doc.muhick_bid_outcome || !frappe.model.can_read("Bid Outcome")) {
		return;
	}
	frappe.db.get_value("Bid Outcome", { opportunity: frm.doc.name, docstatus: 0 }, ["name", "outcome", "status"]).then((r) => {
		const report = r.message || {};
		if (report.name) {
			frm.set_intro(
				__("Outcome report {0} ({1}) is {2}.", [
					frappe.utils.get_form_link("Bid Outcome", report.name, true),
					__(report.outcome),
					__(report.status).toLowerCase(),
				]),
				"blue"
			);
		} else if (["Submitted", "Under Evaluation"].includes(frm.doc.sales_stage) && frappe.model.can_create("Bid Outcome")) {
			const raise = (outcome) =>
				frappe.model.open_mapped_doc({
					method: "project_management_muhick.overrides.crm.make_bid_outcome",
					frm: frm,
					args: { outcome: outcome },
				});
			frm.add_custom_button(__("Won"), () => raise("Won"), __("Outcome"));
			frm.add_custom_button(__("Lost"), () => raise("Lost"), __("Outcome"));
		}
	});
}

// ERPNext adds Close and Reopen after this script has run. An opportunity is closed with the reason (a
// won one too, when the sale falls through) and reopened as it was; a won or lost bid is otherwise
// reopened only by cancelling its outcome report
function replace_close_and_reopen(frm) {
	setTimeout(() => {
		frm.remove_custom_button(__("Close"));
		frm.remove_custom_button(__("Reopen"));
		if (!frm.perm[0].write || frm.doc.sales_stage === "Outcome Pending Approval") {
			return;
		}
		if (["Open", "Won", "Quotation"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Close"), () =>
				frappe.prompt(
					{ fieldname: "reason", fieldtype: "Small Text", label: __("Why is the bid being closed?"), reqd: 1 },
					(values) => frm.set_value({ status: "Closed", muhick_outcome_notes: values.reason }).then(() => frm.save()),
					__("Close the Bid")
				)
			);
		} else if (frm.doc.status === "Closed") {
			const reopened = frm.doc.sales_stage === "Won" ? "Won" : "Open";
			frm.add_custom_button(__("Reopen"), () => frm.set_value("status", reopened).then(() => frm.save()));
		}
	});
}
