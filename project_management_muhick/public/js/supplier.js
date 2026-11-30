// Copyright (c) 2026, CyveTech and contributors
// For license information, please see license.txt

frappe.ui.form.on("Supplier", {
	refresh(frm) {
		if (!frm.is_new()) {
			show_expected_deliveries(frm);
		}
	},
});

// the supplier's orders still to arrive, and when each is expected
function show_expected_deliveries(frm) {
	const asked = (frm.__expected_deliveries = (frm.__expected_deliveries || 0) + 1);
	frappe.xcall("project_management_muhick.overrides.supplier.expected_deliveries", { supplier: frm.doc.name }).then((orders) => {
		if (asked !== frm.__expected_deliveries || !(orders || []).length) {
			return;
		}
		const today = frappe.datetime.get_today();
		const date = (value) => (value ? frappe.datetime.str_to_user(value) : "");
		const rows = orders.map(
			(order) => `<tr>
				<td>${frappe.utils.get_form_link("Purchase Order", order.name, true)}</td>
				<td>${date(order.transaction_date)}</td>
				<td class="${order.expected && order.expected < today ? "text-danger" : ""}">${date(order.expected)}</td>
				<td class="text-right">${format_number(order.per_received, null, 0)}%</td>
				<td>${order.consignment ? `${frappe.utils.get_form_link("Import Shipment", order.consignment, true)} ${frappe.utils.escape_html(__(order.shipment_status || ""))}` : ""}</td>
			</tr>`
		);
		const section = frm.dashboard.add_section("", __("Expected Deliveries"));
		$(`<table class="table table-sm table-bordered" style="margin: 0;">
			<thead><tr>
				<th>${__("Purchase Order")}</th><th>${__("Order Date")}</th><th>${__("Estimated Date of Arrival")}</th>
				<th class="text-right">${__("Received")}</th><th>${__("Consignment")}</th>
			</tr></thead>
			<tbody>${rows.join("")}</tbody>
		</table>`).appendTo(section);
	});
}
