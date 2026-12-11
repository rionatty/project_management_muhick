# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""A bid's cost estimate, and the project budget it becomes.

The estimate is built on the opportunity sheet by sheet, as the business's budget workbook: a table for
each of Equipment (tools and equipment with it), Installation Materials, Freight and Clearing, Labour,
Preliminaries and Administrative, with the very lines of a project budget (Project Budget Line), and
the tax computation of the imported goods (Import Tax Line). Each line has a stage from the shared
milestone list (the system or phase it is for), an item or a description, its supplier and brand, its
cost code, its amount as quoted and its amount in the company's currency without VAT: people x qty x
rate at the line's exchange rate (a rate quoted with VAT taken without it), or a share of the contract
value. The budget summary and profitability read like the workbook's. A project budget is laid out the
same way, with the same tables under the same names, so what is here reads both. When the project is
handed over, the estimate becomes the project's draft budget, and the Project Manager adjusts it before
sending it for approval. A budget line takes the project's milestone (phase) of its stage once the
activity plan has created it."""

import base64
import difflib
import html
import io
import re
from collections import Counter, defaultdict

import frappe
from frappe import _
from frappe.utils import cint, flt, formatdate, getdate, strip_html, today

from project_management_muhick.muhick_projects import budget_engine
from project_management_muhick.muhick_projects.utils import ensure_milestone, get_phases
from project_management_muhick.muhick_sales.bids import boq_factor, boq_quotes, last_purchase_rate, latest_by_supplier, lowest, project_bid
from project_management_muhick.utils import calc
from project_management_muhick.utils.common import get_settings, setting

# what a line carries from the estimate to the budget
LINE_FIELDS = (
	"section", "stage", "item_code", "description", "uom", "brand", "supplier", "people", "qty", "rate", "currency",
	"exchange_rate", "rate_includes_vat", "vat_percent", "contract_percent", "cost_code", "procurement_type", "remarks",
)
SECTIONS = calc.COST_SECTIONS
# the settings a cost estimate works with, and their values until Muhick sets its own
DEFAULTS = {"vat_percent": 18, "import_insurance_percent": 1.5, "import_duty_percent": 10, "import_levy_percent": 1.5}
# the cost code a line given none takes: its item's default, else one its description points to (for labour
# and overheads), else its section's own; only codes the business has and uses are taken
SECTION_CODES = {
	"Equipment": "MAT-500", "Installation Materials": "MAT-100", "Taxes and Freight": "MAT-600", "Labour": "WRK-150",
	"Preliminaries": "ADM-100", "Administrative": "ADM-900",
}
DESCRIPTION_CODES = (
	(r"sub[ -]?contract", "WRK-200"), (r"casual|food", "WRK-100"), (r"\bcommissions?\b", "ADM-500"),
	(r"contingen|miscell|correction of works|rework", "ADM-700"), (r"helmet|gumboot|glove|mask|jacket|safety|ppe", "ADM-300"),
	(r"per diem|site visit|relocation|handover", "ADM-200"), (r"fuel|transport|loading|car service", "ADM-100"),
)
# the tables of lines of an opportunity's estimate and of a project budget, one per section as the sheets of the
# budget workbook, and their tax computation
ESTIMATE_TABLES = {
	"muhick_equipment": "Equipment", "muhick_materials": "Installation Materials", "muhick_freight": "Taxes and Freight",
	"muhick_labour": "Labour", "muhick_preliminaries": "Preliminaries",
	"muhick_administrative": "Administrative",
}
TAX_TABLE = "muhick_import_taxes"
# the VAT on the local purchases, line by line (see set_local_taxes)
LOCAL_TAX_TABLE = "muhick_local_taxes"
# the tables whose goods can be imported: services, and the freight itself, pay no import duty
GOODS_TABLES = ("muhick_equipment", "muhick_materials")
# the tabs every line of which is on the Local Taxes, but the imported goods (on the Import Taxes); a line of another
# tab is there when quoted with VAT
LOCAL_TAX_TABLES = (*GOODS_TABLES, "muhick_preliminaries", "muhick_administrative")
# goods made in the East African Community pay VAT only (the names of the country list)
EAC = ("Burundi", "Congo, The Democratic Republic of the", "Kenya", "Rwanda", "Somalia", "South Sudan", "Tanzania", "Uganda")
TAX_FIELDS = (
	"stage", "item_code", "description", "supplier", "country_of_origin", "mode_of_shipment", "qty", "uom", "rate", "currency",
	"exchange_rate", "insurance_percent", "duty_percent", "vat_percent", "levy_percent",
)
TAX_AMOUNTS = ("value", "insurance", "customs_value", "duty", "vat", "levy", "total_tax", "cost")
# an imported good's rates: the setting with the usual rate, and the one naming the tax's account on an item's
# Item Tax Template
TAX_RATES = {
	"insurance_percent": ("import_insurance_percent", None),
	"duty_percent": ("import_duty_percent", "import_duty_account"),
	"vat_percent": ("vat_percent", "import_vat_account"),
	"levy_percent": ("import_levy_percent", "import_levy_account"),
}


def estimate_lines(doc) -> list:
	"""An estimate's or budget's lines, table by table, each in its table's section."""
	lines = []
	for field, section in ESTIMATE_TABLES.items():
		for line in doc.get(field) or []:
			line.section = section
			lines.append(line)
	return lines


def propose_cost_code(section, description, item_code, enabled) -> str | None:
	"""The cost code for a line given none (see SECTION_CODES), among the enabled codes; None when nothing points
	to one. A budget's line must have one (ProjectBudget.check_cost_codes), an estimate's need not."""
	code = frappe.get_cached_value("Item", item_code, "muhick_cost_code") if item_code else None
	if code in enabled:
		return code
	if section in ("Labour", "Preliminaries", "Administrative"):
		text = (description or "").lower()
		code = next((c for pattern, c in DESCRIPTION_CODES if re.search(pattern, text)), None)
		if code in enabled:
			return code
	code = (setting("import_cost_code") if section == "Taxes and Freight" else None) or SECTION_CODES.get(section)
	return code if code in enabled else None


def propose_cost_codes(lines):
	"""A line given no cost code takes the one its item, description or section points to (see SECTION_CODES)."""
	missing = [line for line in lines if not line.cost_code]
	if missing:
		enabled = set(frappe.get_all("Cost Code", filters={"disabled": 0}, pluck="name"))
		for line in missing:
			line.cost_code = propose_cost_code(line.section, line.description, line.item_code, enabled)


def set_amounts(doc, lines, contract_value) -> float:
	"""Each line's amount as quoted and in the company's currency without VAT; returns the total of the
	latter. A line priced as a share of the contract value reads as one lot at that amount."""
	vat = flt(setting("vat_percent", DEFAULTS["vat_percent"]))
	total = 0.0
	for line in lines:
		company_currency = _check_currency(doc, line)
		line.people = line.people or 1
		# a line quoted with VAT keeps the rate it was first worked out at, so a later change of the rate leaves it be
		line.vat_percent = (flt(line.vat_percent) or vat) if line.rate_includes_vat else 0
		line.amount = calc.line_amount(
			line.qty, line.rate, line.people, line.exchange_rate, line.rate_includes_vat, line.vat_percent, line.contract_percent, contract_value
		)
		if flt(line.contract_percent):
			line.update(
				{"qty": 1, "rate": line.amount, "people": 1, "currency": company_currency, "exchange_rate": 1, "rate_includes_vat": 0, "vat_percent": 0}
			)
		line.quoted_amount = flt(line.qty) * flt(line.rate) * line.people
		total += flt(line.amount)
	return total


def set_import_taxes(doc, rows) -> float:
	"""Each imported good's taxes in its currency, as the business's tax computation works them out (see
	calc.import_taxes); returns what they cost the budget in the company's currency."""
	total = 0.0
	for row in rows:
		_check_currency(doc, row)
		row.value = flt(row.qty) * flt(row.rate)
		taxes = calc.import_taxes(row.value, row.insurance_percent, row.duty_percent, row.vat_percent, row.levy_percent)
		row.update({field: taxes[field] for field in ("insurance", "customs_value", "duty", "vat", "levy", "total_tax")})
		row.cost = taxes["cost"] * flt(row.exchange_rate)
		total += row.cost
	return total


def is_imported(line, company_currency) -> bool:
	"""A line bought abroad: marked International, or priced in another currency unless marked Local."""
	if line.get("procurement_type") == "International":
		return True
	return bool(line.get("currency") and line.currency != company_currency and line.get("procurement_type") != "Local")


def starting_rates(item_code, company) -> dict:
	"""An imported good's first rates and origin: its item's rates (else the usual ones) and its item's country of
	origin; goods made in the East African Community pay VAT only."""
	rates = item_tax_rates(item_code, company) if item_code else usual_tax_rates()
	country = frappe.get_cached_value("Item", item_code, "country_of_origin") if item_code else None
	if country in EAC:
		rates.update(duty_percent=0, levy_percent=0)
	return {**rates, "country_of_origin": country}


def sync_import_taxes(doc):
	"""The tax computation follows the estimate: a row for each imported good of Equipment and Installation Materials,
	its item, quantity, price and currency kept to its line's. What is set on a row stays: the origin, the shipment and
	the rates; a new row starts at starting_rates. A row from a line no longer imported, or gone, goes; a row typed on the
	table stays. A row from before rows were tied to their lines, or copied from the bid, is taken up by stage and item."""
	company_currency = frappe.get_cached_value("Company", doc.company, "default_currency") if doc.get("company") else None
	goods = [
		line
		for table in GOODS_TABLES
		for line in doc.get(table) or []
		if is_imported(line, company_currency) and not flt(line.contract_percent) and (line.item_code or line.description)
		# a line in another currency with no exchange rate yet waits: the line itself is asked for it
		and not (line.currency and line.currency != company_currency and not flt(line.exchange_rate))
	]
	rows = list(doc.get(TAX_TABLE) or [])
	tied = {row.source_line: row for row in rows if row.get("source_line")}
	untied = [row for row in rows if not row.get("source_line")]

	def same(row, line):
		if (row.get("stage") or "") != (line.stage or ""):
			return False
		if line.item_code:
			return row.get("item_code") == line.item_code
		return (row.get("description") or "").strip().lower() == (line.description or "").strip().lower()

	kept = set()
	for line in goods:
		row = tied.get(line.name) or next((r for r in untied if id(r) not in kept and same(r, line)), None)
		if row is None:
			row = doc.append(TAX_TABLE, starting_rates(line.item_code, doc.get("company")))
		row.update(
			{
				"source_line": line.name, "stage": line.stage, "item_code": line.item_code, "description": line.description,
				"supplier": line.supplier, "uom": line.uom, "qty": flt(line.qty) * (cint(line.people) or 1), "rate": flt(line.rate),
				"currency": line.currency or company_currency, "exchange_rate": flt(line.exchange_rate),
			}
		)
		kept.add(id(row))
	doc.set(TAX_TABLE, [row for row in doc.get(TAX_TABLE) or [] if id(row) in kept or not row.get("source_line")])
	for idx, row in enumerate(doc.get(TAX_TABLE) or [], start=1):
		row.idx = idx


def set_local_taxes(doc) -> float:
	"""The VAT on the estimate's local purchases, line by line: every line of Equipment, Installation Materials,
	Preliminaries and Administrative but the imported goods (on the Import Taxes), and a line of another tab bought
	locally and quoted with VAT. A price that includes VAT (as local quotations for goods do) carries it at the line's
	rate, worked out of the price: 18 of every 118 at 18%. A price without VAT, or a share of the contract value, has it
	added at its item's rate (none for an item that pays none, see item_tax_rates), else at the usual one (see
	calc.local_vat). The table is worked out, never typed, after set_amounts. Returns the VAT in the company's currency,
	which is claimed back, so not a cost."""
	company = doc.get("company")
	company_currency = frappe.get_cached_value("Company", company, "default_currency") if company else None
	usual = flt(setting("vat_percent", DEFAULTS["vat_percent"]))
	item_rates = {}

	def rate_of(item_code):
		if not item_code:
			return usual
		if item_code not in item_rates:
			item_rates[item_code] = flt(item_tax_rates(item_code, company).get("vat_percent"))
		return item_rates[item_code]

	rows, total = [], 0.0
	for table, section in ESTIMATE_TABLES.items():
		for line in doc.get(table) or []:
			amount = flt(line.quoted_amount)
			includes_vat = bool(line.rate_includes_vat) and not flt(line.contract_percent)
			if table in LOCAL_TAX_TABLES:
				if not amount or (table in GOODS_TABLES and is_imported(line, company_currency)):
					continue
				percent = flt(line.vat_percent) if includes_vat else rate_of(line.item_code)
			else:
				percent = flt(line.vat_percent)
				if not (amount and includes_vat and percent) or is_imported(line, company_currency):
					continue
			figures = calc.local_vat(amount, percent, includes_vat)
			exchange_rate = flt(line.exchange_rate) or 1
			rows.append(
				{
					"section": section, "stage": line.stage, "item_code": line.item_code, "description": line.description,
					"supplier": line.supplier, "qty": flt(line.qty) * (cint(line.people) or 1), "uom": line.uom,
					"rate_includes_vat": 1 if includes_vat else 0, "rate": flt(line.rate) * (1 if includes_vat else 1 + percent / 100),
					"currency": line.currency or company_currency, "exchange_rate": exchange_rate, "vat_percent": percent, **figures,
				}
			)
			total += figures["vat"] * exchange_rate
	doc.set(LOCAL_TAX_TABLE, rows)
	return total


def _check_currency(doc, row) -> str | None:
	"""A row in another currency has its exchange rate; any other is in the company's currency, named so its
	amounts show in it, at one. Returns the company's currency."""
	company_currency = frappe.get_cached_value("Company", doc.company, "default_currency") if doc.get("company") else None
	if row.currency and row.currency != company_currency:
		if not flt(row.exchange_rate):
			label = _(doc.meta.get_label(row.parentfield)) if row.get("parentfield") else ""
			frappe.throw(_("{0} row {1}: give the exchange rate of {2}.").format(label, row.idx, row.currency))
	else:
		row.currency, row.exchange_rate = company_currency, 1
	return company_currency


def usual_tax_rates() -> dict:
	"""The rates an imported good starts at, from Muhick Settings."""
	return {field: flt(setting(usual, DEFAULTS[usual])) for field, (usual, _account) in TAX_RATES.items()}


def item_tax_rates(item_code, company) -> dict:
	"""The rates an imported item pays: the usual ones, unless the Item Tax Template on the item or its item group,
	the one valid today, gives its own rate for a tax or marks it not applicable. The accounts in Muhick Settings
	say which line of a template is which tax."""
	rates = usual_tax_rates()
	accounts = {field: setting(account) for field, (_usual, account) in TAX_RATES.items() if account and setting(account)}
	if not (item_code and company and accounts):
		return rates
	from erpnext.stock.get_item_details import NOT_APPLICABLE_TAX, get_item_tax_map, get_item_tax_template

	template = get_item_tax_template(frappe._dict(item_code=item_code, company=company, transaction_date=today()))
	lines = get_item_tax_map(doc={"company": company}, tax_template=template, as_json=False) if template else {}
	for field, account in accounts.items():
		if account in lines:
			rates[field] = 0 if lines[account] == NOT_APPLICABLE_TAX else flt(lines[account])
	return rates


@frappe.whitelist()
def get_tax_rates(items, company: str | None = None) -> dict:
	"""{usual: the usual rates, items: {item: its rates}, countries: {item: its Country of Origin}} for imported goods."""
	frappe.has_permission("Item", "read", throw=True)
	codes = [code for code in frappe.parse_json(items) if code]
	return {
		"usual": usual_tax_rates(),
		"items": {code: item_tax_rates(code, company) for code in codes},
		"countries": dict(frappe.get_all("Item", filters={"name": ("in", codes)}, fields=["name", "country_of_origin"], as_list=True)) if codes else {},
	}


def tax_cost_lines(rows) -> list:
	"""The budget lines a tax computation comes to: its insurance, import duty and infrastructure levy,
	stage by stage, in the company's currency (the VAT is claimed back)."""
	sums = defaultdict(float)
	for row in rows:
		for kind in ("insurance", "duty", "levy"):
			sums[(row.get("stage") or "", kind)] += flt(row.get(kind)) * (flt(row.get("exchange_rate")) or 1)
	enabled = set(frappe.get_all("Cost Code", filters={"disabled": 0}, pluck="name"))
	code = propose_cost_code("Taxes and Freight", "", None, enabled)
	labels = {"insurance": _("Insurance of the imported goods"), "duty": _("Import duty"), "levy": _("Infrastructure levy")}
	return [
		{
			"section": "Taxes and Freight", "stage": stage or None, "description": labels[kind], "qty": 1, "rate": flt(amount, 2),
			"people": 1, "exchange_rate": 1, "rate_includes_vat": 0, "cost_code": code, "procurement_type": "Not Applicable",
		}
		for (stage, kind), amount in sums.items()
		if flt(amount, 2)
	]


def resolve_stages(project, lines):
	"""A line with only a milestone takes its stage from it, and a line with only a stage takes the project's milestone
	of that name once it exists. A line with both keeps them: the budget's stages need not be the schedule's milestones."""
	if not project:
		return
	phases = {}
	for phase in get_phases(project, ("name", "type")):
		if phase.type:
			phases.setdefault(phase.type, phase.name)
	for line in lines:
		if line.phase:
			line.stage = line.stage or frappe.get_cached_value("Task", line.phase, "type")
		elif line.stage:
			line.phase = phases.get(line.stage)


def link_budget_phases(project):
	"""Once the activity plan has created the project's milestones, the budget lines that only had a
	stage take the milestone of that name."""
	frappe.db.sql(
		"""
		update `tabProject Budget Line` line
		inner join `tabProject Budget` budget on budget.name = line.parent
		inner join `tabTask` task on task.project = budget.project and task.type = line.stage
		set line.phase = task.name
		where line.parenttype = 'Project Budget' and budget.project = %(project)s and budget.docstatus < 2
			and ifnull(line.phase, '') = '' and ifnull(line.stage, '') != ''
			and task.is_group = 1 and ifnull(task.parent_task, '') = '' and task.status != 'Cancelled'
		""",
		{"project": project},
	)


# ------------------------------------------------------------------ building the estimate on the opportunity
@frappe.whitelist()
def get_estimate_settings() -> dict:
	"""The VAT rate taken out of rates quoted with it, and the rates and cost code of import costs."""
	values = {field: flt(setting(field, default)) for field, default in DEFAULTS.items()}
	values["import_cost_code"] = get_settings().get("import_cost_code")
	return values


def supplier_price(quotes, item_code, uom, company_currency) -> dict | None:
	"""The lowest valid quotation among an item's quotes, per unit of uom, in the quotation's own
	currency and at its exchange rate; None when no supplier has quoted it."""
	best = lowest(list(latest_by_supplier(quotes).values()))
	if not best:
		return None
	foreign = best.currency and best.currency != company_currency
	return {
		"supplier": best.supplier,
		"currency": best.currency if foreign else None,
		"exchange_rate": flt(best.conversion_rate) if foreign else 1,
		"rate": best.price * boq_factor(item_code, uom),
	}


@frappe.whitelist()
def get_boq_lines(opportunity: str, items) -> list:
	"""Estimate lines for BOQ items ([item_code, uom, qty, stage] each), see boq_rows."""
	bid = frappe.get_doc("Opportunity", opportunity)
	bid.check_permission("write")
	return boq_rows(bid, frappe.parse_json(items))


def boq_rows(bid, items) -> list:
	"""Lines for BOQ items: the item at the lowest valid supplier quotation for the bid, or else at its last
	purchase price, with its brand and cost code, in the section its cost code gives (equipment for MAT-500 and the
	tools of WRK-300, else installation materials)."""
	company_currency = frappe.get_cached_value("Company", bid.company, "default_currency")
	quotes = boq_quotes(bid.name)
	rows = []
	for item_code, uom, qty, stage in items:
		info = frappe.get_cached_value("Item", item_code, ["item_name", "stock_uom", "brand", "muhick_cost_code"], as_dict=True)
		if not info:
			continue
		uom = uom or info.stock_uom
		section = calc.section_of_cost_code(info.muhick_cost_code) if info.muhick_cost_code else None
		row = {
			"section": section if section == "Equipment" else "Installation Materials",
			"stage": stage, "item_code": item_code, "description": info.item_name, "uom": uom, "qty": flt(qty) or 1,
			"brand": info.brand, "cost_code": info.muhick_cost_code, "people": 1, "exchange_rate": 1,
		}
		row.update(
			supplier_price(quotes.get(item_code, []), item_code, uom, company_currency)
			or {"rate": last_purchase_rate(item_code) * boq_factor(item_code, uom)}
		)
		rows.append(row)
	return rows


@frappe.whitelist()
def get_item_details(item_code: str, uom: str | None = None, opportunity: str | None = None, company: str | None = None) -> dict:
	"""What a line of an item from the item master takes from it: its description (the item's, else its
	name), unit, brand, default cost code, country of origin and tax rates, and the price it starts at per
	unit of uom (the item's unit when none is given): the lowest valid supplier quotation for the bid, else
	the item's last purchase price. {} for an item not in the item master."""
	frappe.has_permission("Item", "read", throw=True)
	item = frappe.db.get_value(
		"Item", item_code, ["item_name", "description", "stock_uom", "brand", "muhick_cost_code", "country_of_origin"], as_dict=True
	)
	if not item:
		return {}
	if opportunity:
		bid = frappe.get_doc("Opportunity", opportunity)
		bid.check_permission("read")
		company = bid.company
	company_currency = frappe.get_cached_value("Company", company, "default_currency") if company else None
	uom = uom or item.stock_uom
	price = supplier_price(boq_quotes(opportunity).get(item_code, []), item_code, uom, company_currency) if opportunity else None
	if price:
		price["currency"] = price["currency"] or company_currency
	else:
		rate = flt(last_purchase_rate(item_code)) * boq_factor(item_code, uom)
		price = {"rate": rate, "currency": company_currency, "exchange_rate": 1} if rate else None
	return {
		"description": strip_html(item.description or "").strip() or item.item_name, "uom": item.stock_uom,
		"brand": item.brand, "cost_code": item.muhick_cost_code, "price": price, "country_of_origin": item.country_of_origin,
		"tax_rates": item_tax_rates(item_code, company),
	}


@frappe.whitelist()
def set_bid_price(opportunity: str, margin_percent: float, apply: int = 0) -> dict:
	"""The bid price a target margin gives on the saved estimate, all in the company's currency: {cost, price,
	priced: BOQ lines it prices, unpriced: those with no cost in the estimate}. With apply it is set: on the
	BOQ's rates (see calc.price_boq), or as the bid price when there is no BOQ. Rates are without VAT."""
	doc = frappe.get_doc("Opportunity", opportunity)
	doc.check_permission("write")
	lines, goods, boq = estimate_lines(doc), doc.get(TAX_TABLE) or [], doc.get("items") or []
	fixed = [line for line in lines if not flt(line.contract_percent)]
	cost = sum(flt(line.amount) for line in fixed) + sum(flt(good.cost) for good in goods)
	shares = sum(flt(line.contract_percent) for line in lines)
	price = calc.price_for_margin(cost, margin_percent, shares) if cost else None
	own = estimate_costs(doc)
	amounts = calc.price_boq([(i.item_code, i.get("muhick_stage"), flt(i.qty), flt(i.base_amount)) for i in boq], own, price) if price else [None] * len(boq)
	result = {
		"cost": cost + (price or 0) * shares / 100, "price": price,
		"priced": sum(1 for amount in amounts if amount is not None),
		"unpriced": [i.item_code or i.item_name or _("row {0}").format(i.idx) for i, amount in zip(boq, amounts) if amount is None],
	}
	if not cint(apply):
		return result
	if doc.status != "Open" or doc.sales_stage not in ("Qualified", "In Preparation"):
		frappe.throw(_("The price of a bid is set while it is being prepared."))
	if not cost:
		frappe.throw(_("The estimate has no costs yet."))
	if not price:
		frappe.throw(_("A margin of {0}% leaves nothing for the costs.").format(flt(margin_percent)))
	if boq and not result["priced"]:
		frappe.throw(_("None of the BOQ items has a cost in the estimate. Pick the same items on the estimate's lines, or use Get Lines from the Estimate on the BOQ tab."))
	rate = flt(doc.conversion_rate) or 1
	for item, amount in zip(boq, amounts):
		if amount is not None:
			item.rate = amount / flt(item.qty) / rate
			# and in the line's own currency, which it keeps (see set_boq_amounts)
			item.muhick_currency_rate = amount / flt(item.qty) / (flt(item.get("muhick_exchange_rate")) or 1)
	if not boq:
		doc.opportunity_amount = price / rate
	doc.save()
	return result


@frappe.whitelist()
def get_supplier_prices(opportunity: str, items) -> dict:
	"""{"item_code|uom": price} at the lowest valid supplier quotation for the bid, for the items
	([item_code, uom] each) a supplier has quoted."""
	bid = frappe.get_doc("Opportunity", opportunity)
	bid.check_permission("write")
	company_currency = frappe.get_cached_value("Company", bid.company, "default_currency")
	quotes = boq_quotes(opportunity)
	prices = {}
	for item_code, uom in frappe.parse_json(items):
		price = supplier_price(quotes.get(item_code, []), item_code, uom, company_currency)
		if price:
			prices[f"{item_code}|{uom or ''}"] = price
	return prices


def estimated_rates(bid) -> dict:
	"""{(item, stage): what the bid's estimate has one unit of a BOQ line costing}, in the company's currency without
	VAT, with the tax computation's cost of an imported good. Lines the estimate has no cost for are left out."""
	costs = [(line.item_code, line.stage, flt(line.amount)) for line in estimate_lines(bid) if line.item_code]
	costs += [(good.item_code, good.stage, flt(good.cost)) for good in bid.get(TAX_TABLE) or [] if good.item_code]
	boq = bid.get("items") or []
	own = calc.boq_line_costs([(i.item_code, i.get("muhick_stage"), flt(i.qty), flt(i.base_amount)) for i in boq], costs)
	return {(i.item_code, i.get("muhick_stage")): cost / flt(i.qty) for i, cost in zip(boq, own) if cost and flt(i.qty)}


# ------------------------------------------------------------------ the BOQ, from the estimate
# while the bid is prepared (until it is submitted), its BOQ follows the estimate
BOQ_FOLLOWS = ("", "Qualified", "In Preparation")


def boq_follows_estimate(doc) -> bool:
	return doc.get("status") == "Open" and (doc.get("sales_stage") or "") in BOQ_FOLLOWS and bool(
		estimate_lines(doc) or doc.get(TAX_TABLE)
	)


def currency_rates(doc) -> dict:
	"""{currency: its exchange rate to the company's} as the estimate's lines and tax computation have it."""
	company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
	rates = {}
	for row in [*estimate_lines(doc), *(doc.get(TAX_TABLE) or [])]:
		if row.currency and row.currency != company_currency and flt(row.exchange_rate):
			rates.setdefault(row.currency, flt(row.exchange_rate))
	return rates


def boq_from_estimate(doc) -> list:
	"""What the estimate puts in the BOQ, in its order: a line per stage, item, unit and currency of every table (tools
	with the equipment, freight, labour and overheads included), its quantity the lines' (people x qty) added up, at the
	currency's exchange rate, and its cost in the company's currency without VAT, an imported good's insurance, duty
	and levy included. A line with no item, or priced as a share of the contract value, is not on the BOQ."""
	company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
	rates = currency_rates(doc)
	wanted = {}
	for line in estimate_lines(doc):
		if not line.item_code or flt(line.contract_percent):
			continue
		currency = line.currency or company_currency
		key = (line.stage or "", line.item_code, line.uom or "", currency)
		entry = wanted.setdefault(
			key,
			frappe._dict(
				stage=line.stage, item_code=line.item_code, uom=line.uom, currency=currency, description=line.description,
				exchange_rate=1.0 if currency == company_currency else rates.get(currency) or 1.0, qty=0.0, cost=0.0,
			),
		)
		entry.qty += flt(line.qty) * (cint(line.people) or 1)
		entry.cost += flt(line.amount)
	for good in doc.get(TAX_TABLE) or []:
		entry = next((e for e in wanted.values() if e.item_code == good.item_code and (e.stage or "") == (good.stage or "")), None)
		if entry:
			entry.cost += flt(good.cost)
	return [entry for entry in wanted.values() if entry.qty > 0]


def sync_boq(doc):
	"""The BOQ follows the estimate: a line for each of boq_from_estimate, its quantity and exchange rate kept up to
	date and its price kept; a new line starts at its cost, until Set Bid Price prices the BOQ. A line that came from the
	estimate and is no longer in it goes; a line typed on the BOQ stays."""
	company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
	rows = list(doc.get("items") or [])

	def key(row, currency=True):
		own = (row.get("muhick_stage") or "", row.item_code, row.uom or "")
		return (*own, row.get("muhick_currency") or company_currency) if currency else own

	kept = set()
	for entry in boq_from_estimate(doc):
		wanted = (entry.stage or "", entry.item_code, entry.uom or "", entry.currency)
		# a line of its own, else one made before lines had a currency
		row = next((r for r in rows if id(r) not in kept and key(r) == wanted), None) or next(
			(r for r in rows if id(r) not in kept and not r.get("muhick_currency") and key(r, False) == wanted[:3]), None
		)
		if row is None:
			unit_cost = entry.cost / entry.qty
			row = doc.append(
				"items",
				{
					"item_code": entry.item_code, "item_name": frappe.get_cached_value("Item", entry.item_code, "item_name"),
					"description": entry.description, "uom": entry.uom, "muhick_stage": entry.stage,
					"muhick_currency_rate": unit_cost / entry.exchange_rate,
				},
			)
		row.update({"qty": entry.qty, "muhick_currency": entry.currency, "muhick_exchange_rate": entry.exchange_rate, "muhick_from_estimate": 1})
		kept.add(id(row))
	doc.set("items", [row for row in doc.get("items") if id(row) in kept or not row.get("muhick_from_estimate")])
	for idx, row in enumerate(doc.items, start=1):
		row.idx = idx


def set_boq_amounts(doc):
	"""Each BOQ line in its own currency and in the bid's. A line keeps its rate in its own currency and converts at its
	exchange rate, the estimate's for that currency; a rate typed in the bid's currency sets it. Then the BOQ's totals,
	which make the bid price."""
	company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
	conversion = flt(doc.conversion_rate) or 1
	rates = currency_rates(doc)
	before = doc.get_doc_before_save()
	old = {row.name: row for row in (before.get("items") or []) if row.name} if before else {}
	total = base_total = 0.0
	for row in doc.get("items") or []:
		currency = row.get("muhick_currency") or company_currency
		exchange_rate = 1.0 if currency == company_currency else rates.get(currency) or flt(row.get("muhick_exchange_rate")) or 1.0
		row.update({"muhick_currency": currency, "muhick_exchange_rate": exchange_rate})
		was = old.get(row.name) if row.name else None
		typed = was is not None and flt(was.rate) != flt(row.rate) and flt(was.get("muhick_currency_rate")) == flt(row.get("muhick_currency_rate"))
		if typed or not flt(row.get("muhick_currency_rate")):
			row.muhick_currency_rate = flt(row.rate) * conversion / exchange_rate
		row.rate = flt(row.muhick_currency_rate) * exchange_rate / conversion
		row.amount = flt(row.rate) * flt(row.qty)
		row.base_rate = flt(row.rate) * conversion
		row.base_amount = flt(row.amount) * conversion
		row.muhick_currency_amount = flt(row.muhick_currency_rate) * flt(row.qty)
		total += row.amount
		base_total += row.base_amount
	doc.total, doc.base_total = total, base_total


def estimate_costs(doc) -> list:
	"""[(item, stage, cost)] of the bid's estimate in the company's currency without VAT, as its BOQ lines share them
	(calc.boq_line_costs): its lines with an item, not those priced as a share of the contract value, and each imported
	good's insurance, duty and levy."""
	costs = [(line.item_code, line.stage, flt(line.amount)) for line in estimate_lines(doc) if line.item_code and not flt(line.contract_percent)]
	return costs + [(good.item_code, good.stage, flt(good.cost)) for good in doc.get(TAX_TABLE) or [] if good.item_code]


def set_boq_costs(doc):
	"""Each BOQ line's cost price and gross profit, in the bid's currency. A line the estimate costs is at its own cost
	there, as Set Bid Price shares the price out; one from the estimate that it does not cost is at none; any other keeps
	the cost price typed or uploaded on it. A line with no item is the client's wording: it needs a description, and
	takes its name from it, as a quotation needs one."""
	boq = doc.get("items") or []
	conversion = flt(doc.conversion_rate) or 1
	own = calc.boq_line_costs([(i.item_code, i.get("muhick_stage"), flt(i.qty), flt(i.base_amount)) for i in boq], estimate_costs(doc))
	for row, cost in zip(boq, own):
		if not row.item_code:
			wording = _plain(row.get("description"))
			if not (row.get("item_name") or wording):
				frappe.throw(_("BOQ row {0}: pick an item or give its description.").format(row.idx))
			row.item_name = row.get("item_name") or wording[:140]
			row.description = row.get("description") or row.item_name
		if cost and flt(row.qty):
			row.muhick_cost_rate = cost / flt(row.qty) / conversion
		elif row.get("muhick_from_estimate"):
			row.muhick_cost_rate = 0
		row.muhick_gross_profit = flt(row.amount) - flt(row.get("muhick_cost_rate")) * flt(row.qty)


# ------------------------------------------------------------------ from the estimate to the budget
def estimate_rows(opportunity) -> list:
	"""The bid's cost estimate, sheet by sheet and line by line, ready to become budget lines."""
	lines = frappe.get_all(
		"Project Budget Line",
		filters={"parent": opportunity, "parenttype": "Opportunity", "parentfield": ("in", list(ESTIMATE_TABLES))},
		fields=["parentfield", "idx", *LINE_FIELDS],
	)
	order = {field: i for i, field in enumerate(ESTIMATE_TABLES)}
	lines.sort(key=lambda line: (order[line.parentfield], line.idx))
	return [{**{f: line.get(f) for f in LINE_FIELDS}, "section": ESTIMATE_TABLES[line.parentfield]} for line in lines]


def estimate_goods(opportunity) -> list:
	"""The bid's tax computation, good by good, ready for the budget's."""
	return frappe.get_all(
		"Import Tax Line",
		filters={"parent": opportunity, "parenttype": "Opportunity", "parentfield": TAX_TABLE},
		fields=[*TAX_FIELDS, *TAX_AMOUNTS],
		order_by="idx asc",
	)


def bid_rows(opportunity) -> tuple:
	"""What a budget takes from a bid: the lines of its cost estimate and its tax computation. A bid with no
	estimate gives its BOQ's items, at what they cost."""
	rows, goods = estimate_rows(opportunity), estimate_goods(opportunity)
	if not rows and not goods:
		bid = frappe.get_doc("Opportunity", opportunity)
		rows = boq_rows(bid, [[i.item_code, i.uom, i.qty, i.get("muhick_stage")] for i in bid.get("items") or [] if i.item_code])
	return rows, goods


@frappe.whitelist()
def get_estimate_lines(project: str, quiet: int = 0) -> dict:
	"""All the bid a project came from has for its budget: {bid, lines: budget lines placed in the project's
	milestones where it has them, goods: its tax computation, boq: the project's, contract_value}. A project from
	no bid is an error, or quietly nothing for a new budget looking for what to start from."""
	frappe.has_permission("Project Budget", "write", throw=True)
	frappe.get_doc("Project", project).check_permission("read")
	opportunity = project_bid(project)
	rows, goods = bid_rows(opportunity) if opportunity else ([], [])
	if not rows and not goods:
		if cint(quiet):
			return {"lines": [], "goods": []}
		frappe.throw(_("Project {0} did not come from a bid with a cost estimate.").format(project))
	lines = [frappe._dict(row) for row in rows]
	resolve_stages(project, lines)
	propose_cost_codes(lines)
	return {
		"bid": opportunity, "lines": lines, "goods": goods, "boq": frappe.db.get_value("Project", project, "muhick_boq"),
		"contract_value": budget_engine.revised_contract_value(project),
	}


def make_budget(handover):
	"""At an accepted handover, the bid's cost estimate becomes the project's draft budget, assigned
	to the receiving Project Manager to adjust and send for approval. Nothing is made for a project
	that already has a budget, or from a bid with neither an estimate nor a BOQ."""
	project = handover.project
	if not handover.opportunity or frappe.db.exists("Project Budget", {"project": project, "docstatus": ("<", 2)}):
		return None
	rows, goods = bid_rows(handover.opportunity)
	if not rows and not goods:
		return None
	budget = frappe.new_doc("Project Budget")
	budget.update(
		{
			"project": project,
			"company": handover.company,
			"prepared_by": handover.project_manager,
			"boq": frappe.db.get_value("Project", project, "muhick_boq"),
			"remarks": _("From the cost estimate of bid {0}.").format(handover.opportunity),
		}
	)
	tables = {section: field for field, section in ESTIMATE_TABLES.items()}
	for row in rows:
		budget.append(tables[row["section"]], row)
	for good in goods:
		budget.append(TAX_TABLE, good)
	budget.flags.ignore_permissions = True
	budget.flags.from_estimate = True
	budget.insert()
	try:
		from frappe.desk.form.assign_to import add as assign

		assign(
			{
				"assign_to": [handover.project_manager],
				"doctype": "Project Budget",
				"name": budget.name,
				"description": _("Adjust the budget made from the bid's cost estimate, then send it for approval."),
			}
		)
	except Exception:
		frappe.log_error(title=f"Muhick: could not assign budget {budget.name}")
	frappe.msgprint(
		_("Draft budget {0} was made from the bid's cost estimate. Adjust it, then send it for approval.").format(
			frappe.utils.get_link_to_form("Project Budget", budget.name)
		),
		alert=True,
	)
	return budget.name


# ------------------------------------------------------------------ the Budget Summary print
def budget_summary(doc) -> dict:
	"""For the Budget Summary print, laid out as the business's budget summary: each section (A Equipment,
	B Installation Materials...) against the stages, in the order of the project's milestones and with
	their months, then the cost codes, the contract value and the margin."""
	lines = [*estimate_lines(doc), *(doc.get("tax_lines") or [])]
	milestones = {}
	for phase in get_phases(doc.project, ("name", "type", "subject", "exp_start_date", "exp_end_date")) if doc.get("project") else []:
		milestones.setdefault(phase.type or phase.subject, phase)
	stages = [s for s in milestones if any((line.stage or "") == s for line in lines)]
	stages += [s for s in dict.fromkeys(line.stage or "" for line in lines) if s not in stages and s]
	if any(not line.stage for line in lines):
		stages.append("")
	cells, by_code = defaultdict(float), defaultdict(float)
	for line in lines:
		cells[(line.section or "", line.stage or "")] += flt(line.amount)
		by_code[line.cost_code] += flt(line.amount)
	present = [s for s in [*SECTIONS, ""] if any(section == s for section, _stage in cells)]
	sections = []
	for letter, section in zip("ABCDEFGHIJ", present):
		values = [cells[(section, stage)] for stage in stages]
		sections.append({"letter": letter, "section": _(section) if section else _("Other"), "amounts": values, "total": sum(values)})
	totals = [sum(cells[(section, stage)] for section in present) for stage in stages]
	contract = flt(doc.get("contract_value"))
	total = sum(totals)
	current = flt(doc.get("total_current_budget")) or total
	return {
		"stages": [{"name": s, "period": _period(milestones.get(s))} for s in stages],
		"sections": sections,
		"amounts": totals,
		"total": total,
		"cost_codes": [
			{"cost_code": code, "name": frappe.get_cached_value("Cost Code", code, "cost_code_name") or "", "amount": amount}
			for code, amount in sorted((c, a) for c, a in by_code.items() if c)
		],
		"variations": flt(doc.get("total_approved_variations")),
		"current": current,
		"contract_value": contract,
		"margin": contract - current if contract else 0,
		"margin_percent": calc.margin_percent(contract, current),
	}


def _period(phase) -> str:
	"""A milestone's months: Oct 2026, or Sep - Oct 2026."""
	if not phase or not phase.exp_start_date:
		return ""
	start, end = getdate(phase.exp_start_date), getdate(phase.exp_end_date or phase.exp_start_date)
	if (start.year, start.month) == (end.year, end.month):
		return formatdate(start, "MMM yyyy")
	return f"{formatdate(start, 'MMM yyyy' if start.year != end.year else 'MMM')} - {formatdate(end, 'MMM yyyy')}"


# ------------------------------------------------------------------ the Bid Budget print
def bid_budget(doc) -> dict:
	"""For the Bid Budget print of an opportunity, laid out as the business's Budget Summary and Profitability
	sheets: the equipment and materials system by system (their suppliers, the origin, shipment and taxes of the
	imported goods, the amounts as quoted in each currency and without VAT), the taxes and freight, installation
	costs and overheads; the grand total, contract value, project cost and profit; then the profitability, part by
	part without VAT."""
	company_currency = frappe.get_cached_value("Company", doc.company, "default_currency") if doc.get("company") else None
	lines, goods, freight = estimate_lines(doc), doc.get(TAX_TABLE) or [], doc.get("muhick_freight") or []

	def currency(row):
		return row.currency or company_currency

	def rate(row):
		return 1 if currency(row) == company_currency else flt(row.exchange_rate) or 1

	def part(rows, taxed=(), costed=(), **extra):
		quoted = [sum(flt(r.quoted_amount) for r in rows if currency(r) == c) for c in currencies]
		# without VAT in the company's currency, with the goods' cost besides their price: the profitability's
		amount = sum(flt(r.amount) for r in rows) + sum(flt(g.cost) for g in costed)
		# every currency together in the company's, at the lines' rates: a USD total also in UGX
		in_company = sum(flt(r.quoted_amount) * rate(r) for r in rows)
		# the taxes of the imported goods, and the lines without VAT with what the goods cost besides their price (the
		# insurance, duty and levy), each in its own currency: a USD line's in USD, a UGX line's in UGX; an amount and a
		# good's cost are kept in the company's currency, at the line's rate
		taxes = [sum(flt(g.total_tax) for g in taxed if currency(g) == c) for c in currencies]
		without_vat = [
			sum(flt(r.amount) / rate(r) for r in rows if currency(r) == c)
			+ sum(flt(g.cost) / rate(g) for g in costed if currency(g) == c)
			for c in currencies
		]
		return {
			"quoted": quoted, "in_company": in_company, "taxes": taxes, "without_vat": without_vat, "amount": amount,
			"supplier": "", "country": "", "shipment": "", **extra,
		}

	def stages(rows):
		order = list(dict.fromkeys(r.stage or "" for r in rows))
		return [s for s in order if s] + [s for s in order if not s]

	def joined(values):
		return ", ".join(dict.fromkeys(v for v in values if v))

	def amount_of(field):
		return sum(flt(r.amount) for r in doc.get(field) or [])

	# every figure in its own currency: a USD line's amount, taxes and amount without VAT in USD, a UGX line's in UGX
	currencies = sorted(
		{currency(line) for line in lines} | {currency(g) for g in goods} | {company_currency},
		key=lambda c: (c == company_currency, c or ""),
	)
	# the rate used for each other currency of the estimate, or of the bid: the first a line has, else the bid's
	rates = {}
	for row in [*lines, *goods]:
		if currency(row) != company_currency and flt(row.exchange_rate):
			rates.setdefault(currency(row), flt(row.exchange_rate))
	bid_currency = doc.get("currency")
	if bid_currency and bid_currency != company_currency:
		rates.setdefault(bid_currency, flt(doc.conversion_rate) or 1)
	import_cost = sum(flt(g.cost) for g in goods)
	blocks = []
	for letter, field in (("A", "muhick_equipment"), ("B", "muhick_materials")):
		rows = doc.get(field) or []
		if not rows:
			continue
		equipment = field == "muhick_equipment"
		items = []
		for stage in stages(rows):
			own = [r for r in rows if (r.stage or "") == stage]
			# the origin, shipment and taxes of a system's imported goods go with its equipment
			imported = [g for g in goods if (g.stage or "") == stage] if equipment else []
			items.append(
				part(
					own, taxed=imported, name=stage or _("No stage"), supplier=joined(r.supplier for r in own),
					country=joined(g.country_of_origin for g in imported), shipment=joined(g.mode_of_shipment for g in imported),
				)
			)
		title = _(ESTIMATE_TABLES[field])
		total = part(rows, taxed=goods if equipment else (), name=_("Total Cost of {0}").format(title))
		blocks.append({"letter": letter, "title": title, "items": items, "total": total})
	if goods or freight:
		items = [
			part([], costed=goods, name=_("Insurance, Import Duty and Levy")),
			part(freight, name=_("Freight and Clearing"), supplier=joined(r.supplier for r in freight)),
		]
		total = part(freight, costed=goods, name=_("Total Cost of {0}").format(_("Taxes and Freight")))
		blocks.append({"letter": "C", "title": _("Taxes and Freight"), "items": items, "total": total})
	for letter, title, parts in (
		("D", _("Installation Costs"), (("muhick_labour", _("Labour")),)),
		("E", _("Preliminaries and Administrative Costs"), (("muhick_preliminaries", _("Preliminaries")), ("muhick_administrative", _("Administrative Costs")))),
	):
		if any(doc.get(field) for field, _name in parts):
			items = [part(doc.get(field) or [], name=name) for field, name in parts]
			rows = [row for field, _name in parts for row in doc.get(field) or []]
			blocks.append({"letter": letter, "title": title, "items": items, "total": part(rows, name=_("Total Cost of {0}").format(title))})

	profitability = []
	for title, items in (
		(_("Installation Equipment, without VAT"), [(i["name"], i["amount"]) for b in blocks if b["letter"] == "A" for i in b["items"]]),
		(_("Installation Materials, without VAT"), [(i["name"], i["amount"]) for b in blocks if b["letter"] == "B" for i in b["items"]]),
		(_("Taxes and Freight"), [(_("Insurance, Import Duty and Levy"), import_cost), (_("Freight and Clearing"), amount_of("muhick_freight"))]),
		(_("Installation Costs, without VAT"), [(_("Labour"), amount_of("muhick_labour"))]),
		(
			_("Preliminaries and Administrative Costs"),
			[(_("Preliminaries"), amount_of("muhick_preliminaries")), (_("Administrative Costs"), amount_of("muhick_administrative"))],
		),
	):
		shown = [(name, amount) for name, amount in items if flt(amount)]
		if shown:
			profitability.append({"title": title, "items": shown, "total": sum(amount for _name, amount in shown)})
	cost = sum(flt(line.amount) for line in lines) + import_cost
	contract = flt(doc.opportunity_amount) * (flt(doc.conversion_rate) or 1)
	vat_rate = flt(setting("vat_percent", DEFAULTS["vat_percent"]))
	grand_total = sum(flt(line.quoted_amount) * rate(line) for line in lines) + sum((flt(g.insurance) + flt(g.total_tax)) * rate(g) for g in goods)

	# the figures under it, each in its own currency (a USD part in USD, a UGX part in UGX), then all of it together in
	# the company's; the bid's price in the currency it is bid in, and the margin only together, as the price and the
	# costs are not in the same currencies
	priced_in = bid_currency or company_currency
	shown = currencies if priced_in in currencies else [priced_in, *currencies]
	together = len(shown) > 1
	with_vat = 1 + vat_rate / 100

	def in_own(rows, c, value):
		return sum(value(r) for r in rows if currency(r) == c)

	def priced(c, factor=1):
		return flt(doc.opportunity_amount) * factor if c == priced_in else 0.0

	def figure(label, total, of=None, bold=False):
		values = ([of(c) if of else None for c in shown] + [total]) if together else [total]
		return {"label": label, "values": values, "bold": bold}

	position = [
		figure(
			_("Grand Total, VAT and import taxes included"), grand_total,
			lambda c: in_own(lines, c, lambda r: flt(r.quoted_amount)) + in_own(goods, c, lambda g: flt(g.insurance) + flt(g.total_tax)),
		),
		figure(_("Contract Value, VAT included"), contract * with_vat, lambda c: priced(c, with_vat)),
		figure(_("Contract Value, without VAT"), contract, priced),
		figure(
			_("Total Project Cost, without VAT"), cost,
			lambda c: in_own(lines, c, lambda r: flt(r.amount) / rate(r)) + in_own(goods, c, lambda g: flt(g.cost) / rate(g)), bold=True,
		),
	] + ([figure(_("Profit Margin"), contract - cost, bold=True)] if contract else [])
	return {
		"currency": company_currency,
		"currencies": currencies,
		"foreign": len(currencies) > 1,
		"blocks": blocks,
		# every section together, each currency as quoted (the lines in USD added up in USD), the taxes and without VAT
		"grand": part(lines, taxed=goods, costed=goods, name=_("Grand Total")),
		"grand_total": grand_total,
		"rates": rates,
		# a bid priced at another rate than the estimate's says so
		"bid_rate": flt(doc.conversion_rate) if bid_currency in rates and flt(doc.conversion_rate) != rates[bid_currency] else None,
		"bid_currency": bid_currency,
		"position": position,
		# the figures' columns: a currency each, then all of them together in the company's
		"position_currencies": shown,
		"position_together": together,
		"position_columns": [*shown, company_currency] if together else shown,
		"contract": contract,
		"contract_with_vat": contract * (1 + vat_rate / 100),
		"cost": cost,
		"margin": contract - cost,
		"margin_percent": calc.margin_percent(contract, cost),
		"profitability": profitability,
	}


# ------------------------------------------------------------------ to and from Excel
# an estimate or budget prepared in Excel comes in through the workbook the system gives out, laid out as the
# business's budget sheets (a sheet per section, one row per line, and the tax computation), or through the
# business's own workbook
COST_DOCTYPES = ("Opportunity", "Project Budget")
EXCEL_COLUMNS = (
	# "Item Code", not "Item": budget sheets often number their rows in an Item column
	("stage", "Stage"), ("item_code", "Item Code"), ("description", "Description"), ("uom", "UOM"), ("brand", "Brand"),
	("supplier", "Supplier"), ("people", "People"), ("qty", "Qty"), ("rate", "Rate"), ("currency", "Currency"),
	("exchange_rate", "Exchange Rate"), ("rate_includes_vat", "Rate Includes VAT"), ("contract_percent", "% of Contract Value"),
	("cost_code", "Cost Code"), ("procurement_type", "Procurement Type"), ("remarks", "Remarks"), ("vat_percent", "VAT Rate %"),
)
# other headings budget sheets use for the same columns
HEADING_ALIASES = {
	"section": "section", "milestone": "stage", "phase": "stage", "system": "stage", "details": "description",
	"itemdescription": "description", "unit": "uom", "quantity": "qty", "vatinclusive": "rate_includes_vat",
	"includesvat": "rate_includes_vat", "comments": "remarks", "contractvalue": "contract_percent",
}
# sheet names and heading rows that name a section, as the business's budget sheets write them
SECTION_NAMES = {
	"equipment": "Equipment", "installationequipment": "Equipment",
	"installationmaterials": "Installation Materials", "materials": "Installation Materials",
	"taxesandfreight": "Taxes and Freight", "taxes": "Taxes and Freight", "taxcomputation": "Taxes and Freight",
	"taxcomputations": "Taxes and Freight", "importcosts": "Taxes and Freight", "freightandclearing": "Taxes and Freight",
	"labour": "Labour", "labor": "Labour", "labourrequirement": "Labour", "labourrequirements": "Labour",
	# tools and equipment are kept with the equipment
	"toolsandequipment": "Equipment", "toolsequipment": "Equipment", "tools": "Equipment",
	"preliminaries": "Preliminaries",
	"administrative": "Administrative", "administrativecosts": "Administrative", "admin": "Administrative",
}
# units as budget sheets write them, for the units of the unit list
UNIT_ALIASES = {
	"pcs": "Nos", "pce": "Nos", "no": "Nos", "number": "Nos", "piece": "Nos", "pieces": "Nos",
	"m": "Meter", "meters": "Meter", "metres": "Meter", "ltrs": "Litre", "litres": "Litre", "liters": "Litre",
	"days": "Day", "weeks": "Week", "hours": "Hour", "hrs": "Hour", "pairs": "Pair", "sets": "Set", "boxes": "Box",
}
# other units budget sheets write, telling a unit from a brand in a row laid out unlike its heading row
UNIT_WORDS = ("month", "months", "lump", "lumpsum", "ls", "item", "items", "trip", "trips", "bag", "bags", "packet", "packets", "roll", "lot")
# the columns of a tax computation, as the business's Taxes sheet and the Tax Computation sheet given out here
# head them
TAX_HEADINGS = {
	"total": "value", "insurance": "insurance", "ci": "customs_value", "customsvalue": "customs_value", "id": "duty",
	"importduty": "duty", "vat": "vat", "il": "levy", "infrastructurelevy": "levy", "totaltax": "total_tax",
	"insurancerate": "insurance_percent", "dutyrate": "duty_percent", "vatrate": "vat_percent", "levyrate": "levy_percent",
	"countryoforigin": "country_of_origin", "modeofshipment": "mode_of_shipment",
}
TAX_EXCEL_COLUMNS = (
	("stage", "Stage"), ("item_code", "Item Code"), ("description", "Description"), ("supplier", "Supplier"), ("country_of_origin", "Country of Origin"),
	("mode_of_shipment", "Mode of Shipment"), ("qty", "Qty"), ("uom", "UOM"), ("rate", "Rate"), ("currency", "Currency"),
	("exchange_rate", "Exchange Rate"), ("insurance_percent", "Insurance Rate %"), ("duty_percent", "Duty Rate %"),
	("vat_percent", "VAT Rate %"), ("levy_percent", "Levy Rate %"),
)
SHIPMENT_MODES = ("Sea Freight", "Air Freight", "Road Freight", "Sea and Air Freight")
PROCUREMENT_TYPES = ("Local", "International", "From Stock", "Not Applicable")
YES = ("yes", "y", "true", "1", "x")
# a heading's numbering (A., 1., 1.2), a sheet or heading naming a phase (Phase 1), and a share of the contract
# value written in a description (Miscellaneous, 1% of contract amount)
NUMBERING = re.compile(r"^\s*(?:\d+(?:\.\d+)+\.?|\d+[.)]|[A-Za-z][.)])\s+")
PHASE_WORDS = ("phase", "stage", "milestone", "lot")
CONTRACT_SHARE = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*of\s+(?:the\s+)?contract", re.IGNORECASE)
# costs a budget sheet may give as an amount alone, without a qty or rate (TAXES, FREIGHT CHARGES)
LUMP_SUMS = re.compile(r"\b(?:tax|taxes|duty|duties|levy|freight|insurance|clearing)\b", re.IGNORECASE)


def _cost_doc(doctype, name, ptype):
	"""The estimate or budget the lines belong to, once the user may read or change it; None while unsaved."""
	if doctype not in COST_DOCTYPES:
		frappe.throw(_("Cost lines belong to an opportunity or a project budget."))
	if not name:
		frappe.has_permission(doctype, "create" if ptype == "write" else "read", throw=True)
		return None
	doc = frappe.get_doc(doctype, name)
	doc.check_permission(ptype)
	return doc


@frappe.whitelist()
def download_cost_lines(doctype: str, name: str | None = None):
	"""A workbook of an estimate's or a budget's lines to prepare or change in Excel and upload again: a sheet
	per section, as in the business's budget sheets, each line's amount worked out as on screen, an
	the tax computation with its formulas, and lists to pick the stage, cost code, currency,
	procurement type, VAT, country and shipment from, on a sheet of their own."""
	from openpyxl import Workbook

	doc = _cost_doc(doctype, name, "read")
	lines = estimate_lines(doc) if doc else []
	book = Workbook()
	book.remove(book.active)
	lists = _lists(book)
	vat = flt(setting("vat_percent", DEFAULTS["vat_percent"]))
	for section in SECTIONS:
		if section == "Taxes and Freight":
			_tax_sheet(book, doc.get(TAX_TABLE) if doc else [], lists)
		_lines_sheet(book, section, [line for line in lines if line.section == section], vat, lists)
	book.move_sheet("Lists", offset=len(book.sheetnames))
	out = io.BytesIO()
	book.save(out)
	frappe.response["filename"] = f"{name or _(doctype)} - Cost Lines.xlsx"
	frappe.response["filecontent"] = out.getvalue()
	frappe.response["type"] = "binary"


def _lists(book) -> dict:
	"""The Lists sheet; {field: its range on the sheet} for the columns that pick from a list."""
	from openpyxl.styles import Font

	sheet = book.create_sheet("Lists")
	codes = frappe.get_all("Cost Code", filters={"disabled": 0}, fields=["name", "cost_code_name"], order_by="name asc")
	columns = {
		"stage": ("A", ["Stage", *frappe.get_all("Task Type", pluck="name", order_by="name asc")]),
		"cost_code": ("B", ["Cost Code", *[c.name for c in codes]]),
		"cost_code_name": ("C", ["Description", *[c.cost_code_name for c in codes]]),
		"section": ("D", ["Section", *[calc.section_of_cost_code(c.name) or "" for c in codes]]),
		"currency": ("E", ["Currency", *frappe.get_all("Currency", filters={"enabled": 1}, pluck="name", order_by="name asc")]),
		"procurement_type": ("F", ["Procurement Type", *PROCUREMENT_TYPES]),
		"rate_includes_vat": ("G", ["Rate Includes VAT", "Yes", "No"]),
		"country_of_origin": ("H", ["Country of Origin", *frappe.get_all("Country", pluck="name", order_by="name asc")]),
		"mode_of_shipment": ("I", ["Mode of Shipment", *SHIPMENT_MODES]),
	}
	for column, values in columns.values():
		for r, value in enumerate(values, 1):
			sheet[f"{column}{r}"] = value
		sheet[f"{column}1"].font = Font(bold=True)
		sheet.column_dimensions[column].width = 40 if column == "C" else 22
	return {field: f"Lists!${column}$2:${column}${max(len(values), 2)}" for field, (column, values) in columns.items()}


def _lines_sheet(book, title, lines, vat, lists):
	from openpyxl.styles import Font
	from openpyxl.worksheet.datavalidation import DataValidation

	sheet = book.create_sheet(title)
	sheet.append([heading for _field, heading in EXCEL_COLUMNS] + ["Amount"])
	for line in lines:
		sheet.append([(_yes(line.get(f)) if f == "rate_includes_vat" else line.get(f)) for f, _heading in EXCEL_COLUMNS])
	last = len(lines) + 200
	for r in range(2, last + 1):
		# G people, H qty, I rate, K exchange rate, L rate includes VAT, M % of contract value, Q VAT rate
		sheet[f"R{r}"] = (
			f'=IF(N(M{r})>0,"",IF(N(G{r})>0,G{r},1)*N(H{r})*N(I{r})*IF(N(K{r})>0,K{r},1)'
			f'/IF(UPPER(L{r})="YES",1+IF(N(Q{r})>0,Q{r},{vat})/100,1))'
		)
		for column in "HIKR":
			sheet[f"{column}{r}"].number_format = "#,##0.00"
	for cell in sheet[1]:
		cell.font = Font(bold=True)
	sheet.freeze_panes = "A2"
	for column, width in zip("ABCDEFGHIJKLMNOPQR", (22, 18, 40, 8, 14, 22, 8, 10, 14, 9, 12, 10, 12, 12, 16, 24, 10, 16)):
		sheet.column_dimensions[column].width = width
	for column, field in (("A", "stage"), ("N", "cost_code"), ("J", "currency"), ("O", "procurement_type"), ("L", "rate_includes_vat")):
		rule = DataValidation(type="list", formula1=lists[field], allow_blank=True)
		rule.add(f"{column}2:{column}{last}")
		sheet.add_data_validation(rule)


def _tax_sheet(book, rows, lists):
	"""The Tax Computation sheet, as the business's Taxes sheet: each imported good with its rates, and its
	total, insurance, customs value (C.I), import duty (ID), VAT, levy (IL) and total tax as formulas."""
	from openpyxl.styles import Font
	from openpyxl.utils import get_column_letter
	from openpyxl.worksheet.datavalidation import DataValidation

	sheet = book.create_sheet("Tax Computation")
	sheet.append([heading for _field, heading in TAX_EXCEL_COLUMNS] + ["Total", "Insurance", "C.I", "ID", "VAT", "IL", "Total Tax"])
	for row in rows:
		sheet.append([row.get(f) for f, _heading in TAX_EXCEL_COLUMNS])
	at = {field: get_column_letter(i) for i, (field, _heading) in enumerate(TAX_EXCEL_COLUMNS, 1)}
	total, insurance, customs, duty, vat, levy, tax = (get_column_letter(len(TAX_EXCEL_COLUMNS) + i) for i in range(1, 8))
	last = len(rows) + 100
	for r in range(2, last + 1):
		formulas = {
			total: f"N({at['qty']}{r})*N({at['rate']}{r})",
			insurance: f"{total}{r}*N({at['insurance_percent']}{r})/100",
			customs: f"{total}{r}+{insurance}{r}",
			duty: f"{customs}{r}*N({at['duty_percent']}{r})/100",
			vat: f"({customs}{r}+{duty}{r})*N({at['vat_percent']}{r})/100",
			levy: f"{customs}{r}*N({at['levy_percent']}{r})/100",
			tax: f"{duty}{r}+{vat}{r}+{levy}{r}",
		}
		for column, formula in formulas.items():
			sheet[f"{column}{r}"] = f"={formula}"
		for column in (at["rate"], at["exchange_rate"], *formulas):
			sheet[f"{column}{r}"].number_format = "#,##0.00"
	for cell in sheet[1]:
		cell.font = Font(bold=True)
	sheet.freeze_panes = f"{at['supplier']}2"
	widths = {"stage": 22, "item_code": 18, "description": 40, "supplier": 22, "country_of_origin": 16, "mode_of_shipment": 16}
	for field, column in at.items():
		sheet.column_dimensions[column].width = widths.get(field, 10)
	for column in (total, insurance, customs, duty, vat, levy, tax):
		sheet.column_dimensions[column].width = 14
	for field in ("stage", "country_of_origin", "mode_of_shipment", "currency"):
		rule = DataValidation(type="list", formula1=lists[field], allow_blank=True)
		rule.add(f"{at[field]}2:{at[field]}{last}")
		sheet.add_data_validation(rule)


@frappe.whitelist()
def read_cost_lines(doctype: str, filename: str, content: str, name: str | None = None, company: str | None = None) -> dict:
	"""The cost lines of an uploaded Excel (.xlsx or .xls) or CSV file, checked row by row: {rows, tax_rows,
	errors, notes}. Every sheet with a heading row (Description or Item Code, and Qty, Rate or % of Contract
	Value) is read: the workbook downloaded from here, and the business's own budget sheets.

	A line's section is its Section column, else the heading row above it naming one (PRELIMINARIES,
	LABOUR REQUIREMENT...), else its sheet's name (Equipment, Labour...). Its stage is its Stage column,
	else its sheet's when the sheet is a phase (Phase 1) or named after a milestone, else the heading above
	it naming a system (SOLAR WATER HEATING): the milestone of that name or nearly, else a new one for the
	milestone list. In Labour, a No column is the number of people. A row laid out unlike its heading row,
	as a labour block copied under the materials headings, is read from what its cells hold, as its own
	amount bears out. A tax computation (the Taxes sheet, or the Tax Computation sheet given out here)
	comes in good by good with its rates, each in the stage of the line of its description, and its
	freight as lines. Other rows without a qty, rate or percentage are headings or totals. A line given no cost code is
	proposed one; a sheet without a Rate Includes VAT column has local equipment, materials and tools
	quoted with VAT. With any error nothing is taken, so the file can be corrected and uploaded again."""
	doc = _cost_doc(doctype, name, "write")
	lists = {
		doctype_: {n.lower(): n for n in frappe.get_all(doctype_, pluck="name")}
		for doctype_ in ("Task Type", "Currency", "UOM", "Brand", "Country")
	}
	milestones = _stage_index(lists["Task Type"].values())
	settings = get_estimate_settings()
	tax_defaults = {
		"insurance_percent": settings["import_insurance_percent"], "duty_percent": settings["import_duty_percent"],
		"vat_percent": settings["vat_percent"], "levy_percent": settings["import_levy_percent"],
	}
	raw, goods, skipped = [], [], 0
	for sheet, rows in _read_sheets(filename, base64.b64decode(content.split(",", 1)[-1])):
		found = _sheet_lines(sheet, rows, milestones, set(lists["UOM"]), tax_defaults)
		raw += found["lines"]
		goods += found["goods"]
		skipped += found["skipped"]
	if not raw and not goods:
		return {
			"rows": [], "tax_rows": [], "notes": [],
			"errors": [_("No cost lines found. A sheet needs a heading row naming Description, Qty and Rate, as in the Excel file downloaded from here.")],
		}

	# the stages named in the file, as milestones of the list; those not in it are added when the user may
	everything = [values for _where, values, _given in raw + goods]
	stage_texts = Counter(_text(v.get("stage")) for v in everything if _text(v.get("stage")))
	stages = {text: _match_stage(text, milestones) for text in stage_texts}
	new_stages = _new_stages({text: count for text, count in stage_texts.items() if not stages[text]})
	may_add_stages = frappe.has_permission("Task Type", "create")
	if may_add_stages:
		stages.update(new_stages)

	wanted = lambda field: {_text(v.get(field)) for v in everything if _text(v.get(field))}  # noqa: E731
	# a line names its item by its code or name, or else is linked to the item its description names
	items = _named("Item", wanted("item_code") | wanted("description"), "item_name")
	suppliers = _named("Supplier", wanted("supplier"), "supplier_name")
	codes, budget_sections = {}, {}
	for code in frappe.get_all("Cost Code", filters={"disabled": 0}, fields=["name", "cost_code_name", "budget_section"]):
		codes[code.name.lower()] = code.name
		codes.setdefault((code.cost_code_name or "").lower(), code.name)
		budget_sections[code.name] = code.budget_section
	enabled = set(budget_sections)
	company = doc.company if doc else company
	company_currency = frappe.get_cached_value("Company", company, "default_currency") if company else None
	errors, rows, unknown = [], [], defaultdict(set)
	proposed = vat_assumed = unplaced = shares = linked = 0
	for where, values, vat_given in raw:
		row, problems, extra = {"people": 1}, [], []
		section_text = _text(values.get("section"))
		row["section"] = SECTION_NAMES.get(_key(section_text)) if section_text else None
		if section_text and not row["section"]:
			problems.append(_("section {0} is not one of {1}").format(section_text, ", ".join(SECTIONS)))
		item = _text(values.get("item_code"))
		if item and not items.get(item.lower()):
			problems.append(_("item {0} is not in the item list").format(item))
		row["item_code"] = items.get(item.lower()) if item else items.get(_text(values.get("description")).lower())
		linked += bool(row["item_code"] and not item)
		row["stage"] = stages.get(_text(values.get("stage")))
		row["description"] = _text(values.get("description")) or (
			frappe.get_cached_value("Item", row["item_code"], "item_name") if row["item_code"] else ""
		)
		if not row["description"]:
			problems.append(_("give an item or a description"))
		row["uom"] = _unit(values, lists, unknown)
		for field, records, label in (("brand", lists["Brand"], _("Brand")), ("supplier", suppliers, _("Supplier"))):
			value = _text(values.get(field))
			row[field] = records.get(value.lower()) if value else None
			if value and not row[field]:
				unknown[_("Not in the {0} list, kept in the remarks").format(label.lower())].add(value)
				extra.append(f"{label}: {value}")
		problems += _numbers(values, row, ("people", "qty", "rate", "exchange_rate", "vat_percent", "contract_percent"))
		share = CONTRACT_SHARE.search(row["description"]) if not row.get("rate") and not row.get("contract_percent") else None
		if share:
			row["contract_percent"] = flt(share.group(1))
			shares += 1
		row["people"] = int(row["people"]) or 1
		row["qty"] = row.get("qty", 1) if not row.get("contract_percent") else 1
		problems += _currency(values, row, lists, company_currency)
		code = _text(values.get("cost_code"))
		if code:
			row["cost_code"] = codes.get(code.lower())
			if not row["cost_code"]:
				problems.append(_("cost code {0} is not in the cost code list").format(code))
		if not row["section"] and row.get("cost_code"):
			row["section"] = calc.section_of_cost_code(row["cost_code"], budget_sections.get(row["cost_code"]))
		if not row["section"]:
			# a block of lines under no section heading, on a sheet not named after one; imported goods are equipment
			row["section"] = "Equipment" if row.get("currency") else "Installation Materials"
			unplaced += 1
		if not code:
			row["cost_code"] = propose_cost_code(row["section"], row["description"], row["item_code"], enabled)
			if row["cost_code"]:
				proposed += 1
			elif doctype != "Opportunity":
				problems.append(_("give a cost code"))
		if vat_given:
			row["rate_includes_vat"] = 1 if _text(values.get("rate_includes_vat")).lower() in YES else 0
		else:
			row["rate_includes_vat"] = calc.rate_includes_vat_by_default(row["section"], bool(row.get("currency")))
			# an item that pays no VAT is not quoted with it
			if row["rate_includes_vat"] and row["item_code"] and not item_tax_rates(row["item_code"], company)["vat_percent"]:
				row["rate_includes_vat"] = 0
			vat_assumed += row["rate_includes_vat"]
		kind = _text(values.get("procurement_type"))
		row["procurement_type"] = next((k for k in PROCUREMENT_TYPES if k.lower() == kind.lower()), None) if kind else None
		if kind and not row["procurement_type"]:
			problems.append(_("procurement type {0} is not one of {1}").format(kind, ", ".join(PROCUREMENT_TYPES)))
		row["remarks"] = "; ".join(filter(None, [_text(values.get("remarks")), *extra])) or None
		if problems:
			errors.append(f"{where}: {'; '.join(problems)}")
		rows.append(row)

	# the tax computation's goods, each in the stage of the line of its description when it names none
	staged = {_key(r["description"]): r["stage"] for r in rows if r.get("stage")}
	tax_rows = []
	for where, values, _given in goods:
		row = {"description": _text(values.get("description"))}
		item = _text(values.get("item_code"))
		row["item_code"] = items.get((item or row["description"]).lower())
		if item and not row["item_code"]:
			unknown[_("Imported goods: not in the item list, left without an item")].add(item)
		row["stage"] = stages.get(_text(values.get("stage"))) or _staged(row["description"], staged)
		row["uom"] = _unit(values, lists, unknown)
		supplier, country, mode = (_text(values.get(f)) for f in ("supplier", "country_of_origin", "mode_of_shipment"))
		row["supplier"] = suppliers.get(supplier.lower()) if supplier else None
		row["country_of_origin"] = lists["Country"].get(country.lower()) if country else None
		row["mode_of_shipment"] = next((m for m in SHIPMENT_MODES if m.lower() == mode.lower()), None) if mode else None
		for value, found, label in ((supplier, row["supplier"], _("supplier")), (country, row["country_of_origin"], _("country"))):
			if value and not found:
				unknown[_("Imported goods: not in the {0} list, left blank").format(label)].add(value)
		problems = _numbers(values, row, ("qty", "rate", "exchange_rate", *tax_defaults))
		row["qty"] = row.get("qty", 1)
		problems += _currency(values, row, lists, company_currency)
		if problems:
			errors.append(f"{where}: {'; '.join(problems)}")
		tax_rows.append(row)

	# a row in a currency without a rate takes the rate its currency has elsewhere in the file, else on the
	# lines already here, else today's rate
	given, used, today_rates = {}, {}, {}
	for row in rows + tax_rows:
		if row.get("currency") and flt(row.get("exchange_rate")):
			given.setdefault(row["currency"], row["exchange_rate"])
	for line in [*estimate_lines(doc), *(doc.get(TAX_TABLE) or [])] if doc else []:
		if line.currency and flt(line.exchange_rate):
			used.setdefault(line.currency, line.exchange_rate)
	for row in rows + tax_rows:
		if not row.get("currency"):
			row["exchange_rate"] = 1
		elif not flt(row.get("exchange_rate")):
			currency = row["currency"]
			if currency not in given and currency not in used and currency not in today_rates:
				from erpnext.setup.utils import get_exchange_rate

				today_rates[currency] = flt(get_exchange_rate(currency, company_currency)) if company_currency else 0
			row["exchange_rate"] = given.get(currency) or used.get(currency) or today_rates.get(currency)
	missing = sorted({r["currency"] for r in rows + tax_rows if r.get("currency") and not flt(r.get("exchange_rate"))})
	errors += [_("Give the exchange rate of {0} on at least one of its rows.").format(c) for c in missing]
	if errors:
		more = [_("... and {0} more.").format(len(errors) - 40)] if len(errors) > 40 else []
		return {"rows": [], "tax_rows": [], "errors": errors[:40] + more, "notes": []}

	notes = [f"{label}: {', '.join(sorted(values))}" for label, values in unknown.items()]
	for row in tax_rows:
		row["value"] = flt(row["qty"]) * flt(row.get("rate"))
		taxes = calc.import_taxes(row["value"], *(row.get(f) for f in tax_defaults))
		row.update({field: flt(taxes[field], 2) for field in ("insurance", "customs_value", "duty", "vat", "levy", "total_tax")})
		row["cost"] = flt(taxes["cost"] * flt(row["exchange_rate"]), 2)
	added = sorted({ensure_milestone(n) for n in new_stages.values()}) if may_add_stages else []
	if added:
		notes.append(_("Stages added to the milestone list: {0}").format(", ".join(added)))
	elif new_stages:
		notes.append(_("Not in the milestone list, so their lines have no stage: {0}").format(", ".join(sorted(set(new_stages.values())))))
	if unplaced:
		notes.append(_("{0} line(s) under no section heading were put in Installation Materials, or Equipment when priced in another currency; check them.").format(unplaced))
	if proposed and doctype != "Opportunity":
		notes.append(_("{0} line(s) had no cost code and were given one from their item, description or section; check them.").format(proposed))
	if vat_assumed:
		notes.append(_("{0} local equipment, materials and tools line(s) were taken as quoted with VAT, as the budget sheets have them.").format(vat_assumed))
	if shares:
		notes.append(_("{0} line(s) were priced as the share of the contract value their description gives.").format(shares))
	if linked:
		notes.append(_("{0} line(s) were linked to the item of the item master their description names.").format(linked))
	unlinked = sum(1 for row in rows if not row.get("item_code"))
	if unlinked:
		notes.append(
			_("{0} line(s) have no item yet: pick each one's item or service from the item master in its Item / Service column, adding it to the item master first where it is missing.").format(unlinked)
		)
	if tax_rows:
		notes.append(_("{0} imported good(s) came into the tax computation with their rates.").format(len(tax_rows)))
	notes += [
		_("{0} lines are at today's rate of {1}; change it on one line and the others follow.").format(c, flt(r, 2))
		for c, r in today_rates.items() if r
	]
	if skipped:
		notes.append(_("{0} row(s) without a qty, rate or percentage were skipped as headings or totals.").format(skipped))
	return {
		"rows": [{f: row.get(f) for f in LINE_FIELDS} for row in rows],
		"tax_rows": [{f: row.get(f) for f in (*TAX_FIELDS, *TAX_AMOUNTS)} for row in tax_rows],
		"errors": [],
		"notes": notes,
	}


def _unit(values, lists, unknown):
	"""The unit list's unit an uploaded row names, as such or as budget sheets write it; None for none."""
	unit = _text(values.get("uom"))
	if not unit:
		return None
	found = lists["UOM"].get(unit.lower()) or lists["UOM"].get(UNIT_ALIASES.get(unit.lower().rstrip("."), "").lower())
	if not found:
		unknown[_("Units not in the unit list, left blank")].add(unit)
	return found


def _numbers(values, row, fields) -> list:
	"""The numbers of an uploaded row put on the line; the problems of those that are not."""
	problems = []
	for field in fields:
		value = values.get(field)
		if _text(value):
			number = _number(value)
			if number is None:
				problems.append(_("{0} is not a number").format(value))
			else:
				row[field] = number
	return problems


def _currency(values, row, lists, company_currency) -> list:
	"""An uploaded row's currency on the line, none for the company's; the problem of one not in the list."""
	currency = _text(values.get("currency"))
	if currency and currency.lower() != (company_currency or "").lower():
		row["currency"] = lists["Currency"].get(currency.lower())
		if not row["currency"]:
			return [_("currency {0} is not in the currency list").format(currency)]
	else:
		row["currency"], row["exchange_rate"] = None, 1
	return []


def _staged(description, staged):
	"""The stage of the line of an imported good's description ({description key: stage}): the same
	description, or one starting the other."""
	key = _key(description)
	if key in staged:
		return staged[key]
	return next((stage for other, stage in staged.items() if len(key) >= 12 and (other.startswith(key) or key.startswith(other))), None)


def _sheet_lines(sheet, rows, milestones, units, tax_defaults):
	"""{lines: [(where, values, whether the sheet gives the VAT)], goods: the imported goods of a tax
	computation, skipped: rows skipped} of one sheet: its lines with the section and stage the sheet gives
	each (see read_cost_lines)."""
	header, columns, money, number_column = _heading_row(rows)
	if header is None:
		return {"lines": [], "goods": [], "skipped": 0}
	titles = [t for t in (_heading_text(_row_text(r)) for r in rows[:header]) if t]
	section = SECTION_NAMES.get(_key(_heading_text(sheet)))
	above = next((SECTION_NAMES[_key(t)] for t in reversed(titles) if _key(t) in SECTION_NAMES), None)
	if above and (not section or {section, above} <= {"Preliminaries", "Administrative"}):
		section = above
	taxes = _tax_lines(sheet, rows, header, columns, money, tax_defaults) if section == "Taxes and Freight" else None
	if taxes:
		return {"lines": taxes[1], "goods": taxes[0], "skipped": 0}
	# a phase's sheet (Phase 1), or one named after a milestone, gives all its lines that stage; on other sheets
	# the headings of the systems do, the first possibly just above the heading row
	fixed = sheet if not section and (_phase(_stage_words(sheet)) or _match_stage(sheet, milestones)) else None
	stage = fixed or next((t for t in titles[-1:] if _key(t) not in SECTION_NAMES and _match_stage(t, milestones)), None)
	# on a sheet of no one section, as a phase's, each system's block finds its own: its equipment comes first,
	# then an INSTALLATION MATERIALS heading over its materials
	mixed, block = section is None, 0
	vat_given = "rate_includes_vat" in columns.values()
	lines, skipped = [], 0
	for number, row in enumerate(rows[header + 1 :], header + 2):
		values = {field: row[c] if c < len(row) else None for c, field in columns.items()}
		# a sheet without a Currency column may keep each line's amount under "Amount (USD)" or "Amount (UGX)"
		priced = {c: code for c, code in money.items() if c < len(row) and _number(row[c])}
		amount = next((_number(row[c]) for c in priced), None)
		if not any(_text(values.get(f)) for f in ("qty", "rate", "contract_percent")):
			text = _heading_text(_row_text(row))
			named = SECTION_NAMES.get(_key(text))
			if amount and LUMP_SUMS.search(text) and "total" not in text.lower():
				# taxes or freight given as an amount alone
				lump = {"section": "Taxes and Freight", "stage": stage or "", "description": _title(text), "qty": 1, "rate": amount}
				lump["currency"] = next(iter(priced.values()))
				lines.append((_("{0} row {1}").format(sheet, number), lump, False))
			elif named:
				if mixed and named == "Installation Materials":
					for _where, earlier, _given in lines[block:]:
						earlier["section"] = earlier["section"] or "Equipment"
				section, stage = named, fixed
			elif text and "total" not in text.lower() and (_match_stage(text, milestones) or _looks_like_heading(text)):
				stage = fixed or text
				if mixed and section in (None, "Equipment", "Installation Materials"):
					section, block = None, len(lines)
			elif text:
				skipped += 1
			continue
		values["section"] = _text(values.get("section")) or section or ""
		values["stage"] = _text(values.get("stage")) or stage or ""
		labour = SECTION_NAMES.get(_key(values["section"])) == "Labour"
		if labour and number_column is not None and number_column < len(row) and not _text(values.get("people")):
			values["people"] = row[number_column]
		if not _fits(values, amount):
			values = _realign(values, row, columns, amount, units)
		if not _text(values.get("currency")) and len(set(priced.values())) == 1:
			values["currency"] = next(iter(priced.values()))
		lines.append((_("{0} row {1}").format(sheet, number), values, vat_given))
	return {"lines": lines, "goods": [], "skipped": skipped}


def _fits(values, amount) -> bool:
	"""Whether a row reads right under its heading row: numbers where the people and qty go, no number where
	the unit goes, and people x qty x rate making the row's own amount where it has one."""
	people, qty, rate, unit = (values.get(f) for f in ("people", "qty", "rate", "uom"))
	if any(_text(v) and _number(v) is None for v in (people, qty)) or (_text(unit) and _number(unit) is not None):
		return False
	if not amount or not _number(rate):
		return True
	made = (_number(people) or 1) * (_number(qty) if _text(qty) else 1) * _number(rate)
	return abs(made - amount) <= max(1.0, abs(amount) / 200)


def _realign(values, row, columns, amount, units):
	"""A row laid out unlike its heading row, as when a phase sheet copies the labour or overhead block of the
	main budget under the materials headings (Details | No | Qty | Unit | Rate under Description | Brand |
	Unit | Qty | Rate), read from what the cells between its description and rate hold: two numbers are the
	people and the qty, one the qty, a unit word the unit and other text the brand. Kept as it was when that
	does not make the row's own amount either."""
	at = {field: c for c, field in columns.items()}
	start, end = at.get("description", at.get("item_code")), at.get("rate")
	if start is None or end is None or end <= start + 1:
		return values
	cells = [row[c] for c in range(start + 1, min(end, len(row))) if _text(row[c])]
	numbers = [_number(v) for v in cells if _number(v) is not None]
	texts = [_text(v) for v in cells if _number(v) is None]
	if len(numbers) > 2:
		return values
	people, qty = ([1.0, 1.0] + numbers)[-2:]
	rate = _number(values.get("rate"))
	if amount and rate and abs(people * qty * rate - amount) > max(1.0, abs(amount) / 200):
		return values
	unit = next((t for t in texts if t.lower().rstrip(".") in units or t.lower().rstrip(".") in UNIT_ALIASES or t.lower().rstrip(".") in UNIT_WORDS), None)
	return {**values, "people": people, "qty": qty, "uom": unit, "brand": next((t for t in texts if t != unit), None)}


def _tax_lines(sheet, rows, header, columns, money, defaults):
	"""A tax computation, as the business's Taxes sheet or the Tax Computation sheet given out here: (its
	imported goods, each the values of a tax computation line, [(where, values, False)]; the freight below
	them as lines of Taxes and Freight). None for a sheet that is not one. A sheet giving the taxes but not
	their rates, as the Taxes sheet, has each good's rates worked out from its own figures, so they stand;
	a good without figures takes the usual rates."""
	heads = {}
	for c, value in enumerate(rows[header]):
		key = _key(_heading_text(value))
		if c not in columns and key in TAX_HEADINGS:
			heads[c] = TAX_HEADINGS[key]
	if len({"insurance", "duty", "levy"} & set(heads.values())) < 2:
		return None
	currency = next(iter(money.values()), "")
	goods, freight = [], []
	for number, row in enumerate(rows[header + 1 :], header + 2):
		values = {field: row[c] if c < len(row) else None for c, field in {**columns, **heads}.items()}
		text = _row_text(row)
		where = _("{0} row {1}").format(sheet, number)
		if "total" in text.lower():
			continue
		if "freight" in text.lower() and not _number(values.get("qty")):
			amount = next((float(v) for v in reversed(row) if isinstance(v, (int, float)) and v), None)
			if amount:
				line = {"section": "Taxes and Freight", "description": re.split(r"[/(]", text)[0].strip() or _("Freight"), "qty": 1, "rate": amount}
				freight.append((where, {**line, "currency": _text(values.get("currency")) or currency}, False))
			continue
		if not _text(values.get("description")):
			continue
		value = _number(values.get("value"))
		if value is None:
			value = (_number(values.get("qty")) or 1) * (_number(values.get("rate")) or 0)
		insurance, duty = _number(values.get("insurance")), _number(values.get("duty"))
		customs = _number(values.get("customs_value"))
		if customs is None:
			customs = value + (insurance or 0)
		bases = {
			"insurance_percent": (insurance, value), "duty_percent": (duty, customs),
			"vat_percent": (_number(values.get("vat")), customs + (duty or 0)), "levy_percent": (_number(values.get("levy")), customs),
		}
		for field, (amount, base) in bases.items():
			if _number(values.get(field)) is None:
				values[field] = flt(amount / base * 100, 2) if amount is not None and base else defaults[field]
		values["currency"] = _text(values.get("currency")) or currency
		goods.append((where, values, False))
	return goods, freight


def _heading_row(rows):
	"""(index, {column: field}, {column: currency}, the column of No or None) of the heading row among a
	sheet's first rows: one naming Description or Item Code, and Qty, Rate or % of Contract Value. The
	currencies are those of amount columns such as "Amount (USD)". (None, None, None, None) for a sheet
	without lines."""
	headings = {_key(f): f for f, _heading in EXCEL_COLUMNS} | {_key(h): f for f, h in EXCEL_COLUMNS} | HEADING_ALIASES
	for index, row in enumerate(rows[:15]):
		columns = {c: headings[_key(v)] for c, v in enumerate(row) if _key(v) in headings}
		found = set(columns.values())
		if found & {"description", "item_code"} and found & {"qty", "rate", "contract_percent"}:
			money, number_column = {}, None
			first = min(c for c, f in columns.items() if f in ("description", "item_code"))
			for c, v in enumerate(row):
				if c in columns:
					continue
				code = re.search(r"\(\s*([A-Za-z]{3}|\$)\s*\)", _text(v))
				if code:
					money[c] = "USD" if code.group(1) == "$" else code.group(1).upper()
				elif _key(v) == "no" and number_column is None and c > first:
					# after the description a No column counts people (Details | No | Qty); before it, it numbers the rows
					number_column = c
			return index, columns, money, number_column
	return None, None, None, None


def _row_text(row) -> str:
	"""The first piece of text on a row: a heading row's heading."""
	return next((_text(v) for v in row if isinstance(v, str) and v.strip()), "")


def _heading_text(value) -> str:
	"""A heading without its numbering and bracketed notes: "A. EQUIPMENT (VAT Exc.)" -> "EQUIPMENT"."""
	text = re.sub(r"\([^)]*\)", " ", NUMBERING.sub("", _text(value)))
	return re.sub(r"\s+", " ", text).strip(" :-/")


def _looks_like_heading(text) -> bool:
	"""Whether a row's only text reads as a heading: a few words in capitals, as budget sheets head a system."""
	return sum(c.isalpha() for c in text) >= 3 and len(text.split()) <= 8 and _capitals(text)


def _capitals(text) -> bool:
	letters = [c for c in text if c.isalpha()]
	return bool(letters) and sum(c.isupper() for c in letters) >= 0.7 * len(letters)


def _stage_words(text) -> tuple:
	"""A stage's name as words, without numbering, bracketed notes and signs: "Water Supply (Tank & Pump)"
	-> ("water", "supply")."""
	return tuple(re.findall(r"[a-z0-9]+", _heading_text(text).lower()))


def _phase(words) -> bool:
	"""Whether a name's words name a phase: Phase 1, Stage 2."""
	return len(words) >= 2 and words[0] in PHASE_WORDS and words[1].isdigit()


def _stage_index(names) -> dict:
	return {"names": {n.lower(): n for n in names}, "words": {_stage_words(n): n for n in names if _stage_words(n)}}


def _match_stage(text, index):
	"""The milestone of an index (_stage_index) that a Stage cell, sheet or heading names: by name; else by its
	words without numbering and brackets; else, for a phase, the one milestone of that phase (Phase 1 -
	Pipe Work for Phase 1); else nearly the same words with the same numbers, as with a slip (FIGHTNG for
	FIGHTING). None for none."""
	text = _text(text)
	if text.lower() in index["names"]:
		return index["names"][text.lower()]
	words = _stage_words(text)
	if not words:
		return None
	if words in index["words"]:
		return index["words"][words]
	if _phase(words):
		same = [n for w, n in index["words"].items() if w[:2] == words[:2]]
		return same[0] if len(same) == 1 else None
	joined = "".join(words)
	digits = re.sub(r"\D", "", joined)
	candidates = {"".join(w): n for w, n in index["words"].items() if re.sub(r"\D", "", "".join(w)) == digits}
	close = difflib.get_close_matches(joined, list(candidates), n=1, cutoff=0.9) if len(joined) >= 6 else []
	return candidates[close[0]] if close else None


def _new_stages(texts) -> dict:
	"""{stage text: name} for the stages of a file ({text: lines}) not in the milestone list: texts nearly the
	same are one stage, under the spelling most lines have."""
	names = {}
	for text in sorted(texts, key=lambda t: -texts[t]):
		names[text] = _match_stage(text, _stage_index(names.values())) or _title(text)
	return names


def _title(text) -> str:
	"""A heading in capitals as a name: WATER SUPPLY & DRAINAGE WORKS -> Water Supply & Drainage Works (kVA kept)."""
	if not _capitals(text):
		return text
	return re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize() if m.group(0).isupper() else m.group(0), text)


def _read_sheets(filename, data, states=False) -> list:
	"""[(sheet name, rows)] of an .xlsx, .xls or .csv file; with states, [(sheet name, rows, whether it is shown)]."""
	extension = (filename or "").rsplit(".", 1)[-1].lower()
	if extension == "csv":
		from frappe.utils.csvutils import read_csv_content

		sheets = [("CSV", read_csv_content(data), True)]
	elif extension == "xls":
		import xlrd

		book = xlrd.open_workbook(file_contents=data)
		sheets = [(s.name, [s.row_values(i) for i in range(s.nrows)], not s.visibility) for s in book.sheets()]
	else:
		from openpyxl import load_workbook

		book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
		sheets = [(ws.title, [list(row) for row in ws.iter_rows(values_only=True)], ws.sheet_state == "visible") for ws in book.worksheets]
	return sheets if states else [(name, rows) for name, rows, _shown in sheets]


def _named(doctype, values, title_field) -> dict:
	"""{lowercased name or title: name} of the records of doctype named or titled as in values."""
	found = {}
	if not values:
		return found
	for field in ("name", title_field):
		for record in frappe.get_all(doctype, filters={field: ("in", list(values))}, fields=["name", title_field]):
			found.setdefault((record.get(field) or "").lower(), record.name)
	return found


def _key(value) -> str:
	return re.sub(r"[^a-z]", "", str(value or "").lower())


def _text(value) -> str:
	if isinstance(value, float) and value.is_integer():
		value = int(value)
	return str(value).strip() if value is not None else ""


def _number(value):
	if isinstance(value, (int, float)):
		return float(value)
	try:
		return float(_text(value).replace(",", "").replace("%", ""))
	except ValueError:
		return None


def _yes(value) -> str:
	return "Yes" if value else "No"


def _plain(text) -> str:
	"""A description as plain text on one line: no tags, entities or runs of spaces."""
	return re.sub(r"\s+", " ", html.unescape(strip_html(text or ""))).strip()


# ------------------------------------------------------------------ the BOQ to and from Excel
# the bid's BOQ goes out with each line's cost price, bid price and gross profit, to be worked on in Excel, and comes back
# from that workbook or from the client's own bill of quantities, whose lines need not be items of the item list
BOQ_EXCEL_COLUMNS = (
	("no", "No."), ("item_code", "Item Code"), ("description", "Description"), ("stage", "Stage"), ("uom", "UOM"),
	("qty", "Qty"), ("cost_rate", "Cost Price"), ("rate", "Bid Price"), ("amount", "Bid Amount"),
	("gross_profit", "Gross Profit"), ("margin", "Gross Margin %"),
)
# the columns in money, headed with the bid's currency
BOQ_MONEY = ("cost_rate", "rate", "amount", "gross_profit")
# the headings bills of quantities give the same columns; their Item column numbers the rows, so it is not the item code
BOQ_HEADINGS = {
	"no": "no", "itemcode": "item_code", "description": "description", "itemdescription": "description",
	"descriptionofworks": "description", "particulars": "description", "details": "description", "itemname": "item_name",
	"stage": "stage", "milestone": "stage", "system": "stage", "phase": "stage", "uom": "uom", "unit": "uom", "units": "uom",
	"qty": "qty", "quantity": "qty", "quantities": "qty", "costprice": "cost_rate", "unitcost": "cost_rate",
	"costrate": "cost_rate", "bidprice": "rate", "rate": "rate", "unitrate": "rate", "unitprice": "rate", "price": "rate",
	"bidamount": "amount", "amount": "amount", "totalamount": "amount", "total": "amount",
}
# the currency bills of quantities write after a heading: Rate (Ushs.), Rate Ugshs
BOQ_HEADING_CURRENCY = re.compile(r"(?:ugshs|ugsh|ushs|ugx|shs|usd)$")
# units as bills of quantities write them, for the units of the unit list; a lump sum is one unit
BOQ_UNITS = {
	**UNIT_ALIASES, "lm": "Meter", "rm": "Meter", "lin m": "Meter", "m2": "Square Meter", "sqm": "Square Meter",
	"sq m": "Square Meter", "m3": "Cubic Meter", "cum": "Cubic Meter", "cu m": "Cubic Meter", "nr": "Nos", "ea": "Nos",
	"each": "Nos", "kgs": "Kg", "item": "Unit", "items": "Unit", "ls": "Unit", "l.s": "Unit", "lump sum": "Unit",
	"lumpsum": "Unit", "sum": "Unit", "lot": "Unit", "ps": "Unit", "p.s": "Unit", "provisional sum": "Unit",
}


@frappe.whitelist()
def download_boq(opportunity: str | None = None):
	"""A workbook of the bid's BOQ to work on in Excel and upload again: a row per line with its number, item,
	description, stage, unit and quantity, its cost price and bid price in the bid's currency, and its bid amount, gross
	profit and margin as formulas, totalled under the lines; lists of the stages and units to pick from, on a sheet of
	their own. Without a bid, the headings alone."""
	from openpyxl import Workbook
	from openpyxl.styles import Font
	from openpyxl.worksheet.datavalidation import DataValidation

	doc = _cost_doc("Opportunity", opportunity, "read")
	rows = (doc.get("items") or []) if doc else []
	currency = doc.get("currency") if doc else None
	book = Workbook()
	sheet = book.active
	sheet.title = "BOQ"
	sheet.append([f"{heading} ({currency})" if currency and field in BOQ_MONEY else heading for field, heading in BOQ_EXCEL_COLUMNS])
	for r, row in enumerate(rows, 2):
		sheet.append(
			[
				row.idx, row.item_code, _plain(row.get("description")) or row.item_name, row.get("muhick_stage"), row.uom,
				flt(row.qty), flt(row.get("muhick_cost_rate")), flt(row.rate),
				f"=F{r}*H{r}", f"=I{r}-F{r}*G{r}", f'=IF(I{r}=0,"",J{r}/I{r})',
			]
		)
		# wording that starts with = stays wording, not a formula
		for cell in sheet[r][1:5]:
			if isinstance(cell.value, str) and cell.value.startswith("="):
				cell.data_type = "s"
	end = len(rows) + 1
	if rows:
		total = end + 1
		sheet.append([None, None, "Total", None, None, None, None, None, f"=SUM(I2:I{end})", f"=SUM(J2:J{end})", f'=IF(I{total}=0,"",J{total}/I{total})'])
		for cell in sheet[total]:
			cell.font = Font(bold=True)
	for r in range(2, end + 2 if rows else 2):
		for column in "GHIJ":
			sheet[f"{column}{r}"].number_format = "#,##0.00"
		sheet[f"K{r}"].number_format = "0.0%"
	for cell in sheet[1]:
		cell.font = Font(bold=True)
	sheet.freeze_panes = "A2"
	for column, width in zip("ABCDEFGHIJK", (6, 22, 60, 22, 10, 10, 16, 16, 18, 18, 14)):
		sheet.column_dimensions[column].width = width
	lists = book.create_sheet("Lists")
	for column, picked, values in (
		("A", "D", ["Stage", *frappe.get_all("Task Type", pluck="name", order_by="name asc")]),
		("B", "E", ["UOM", *frappe.get_all("UOM", pluck="name", order_by="name asc")]),
	):
		for r, value in enumerate(values, 1):
			lists[f"{column}{r}"] = value
		lists[f"{column}1"].font = Font(bold=True)
		lists.column_dimensions[column].width = 30
		# offered, not forced: a client's own units and stages are read as well
		rule = DataValidation(type="list", formula1=f"Lists!${column}$2:${column}${max(len(values), 2)}", allow_blank=True, showErrorMessage=False)
		rule.add(f"{picked}2:{picked}{end + 200}")
		sheet.add_data_validation(rule)
	out = io.BytesIO()
	book.save(out)
	frappe.response["filename"] = f"{opportunity or _('Opportunity')} - BOQ.xlsx"
	frappe.response["filecontent"] = out.getvalue()
	frappe.response["type"] = "binary"


@frappe.whitelist()
def read_boq(filename: str, content: str, opportunity: str | None = None) -> dict:
	"""The BOQ lines of an uploaded Excel (.xlsx or .xls) or CSV file, checked row by row: {lines, errors, notes}.

	Each shown sheet with a heading row naming Description or Item Code, and Qty, is read: the workbook downloaded from
	here, or the client's own bill of quantities (Item, Description, Unit, Qty, Rate, Amount). A row with a quantity, or
	with a unit and a rate or amount (a lump sum, one of its unit), is a line; other rows are headings, notes and totals.
	A heading naming a milestone gives the lines under it that stage, until the next heading in capitals. A line need
	not be an item of the item list: one that names none keeps its description. A price that is not a number is left
	out; with any other error nothing is taken, so the file can be corrected and uploaded again."""
	_cost_doc("Opportunity", opportunity, "write")
	units = {name.lower(): name for name in frappe.get_all("UOM", pluck="name")}
	milestones = _stage_index(frappe.get_all("Task Type", pluck="name"))
	raw, hidden = [], []
	for sheet, rows, shown in _read_sheets(filename, base64.b64decode(content.split(",", 1)[-1]), states=True):
		if shown:
			raw += _boq_sheet_lines(sheet, rows, milestones)
		elif _boq_heading_row(rows)[0] is not None:
			hidden.append(sheet)
	if not raw:
		return {
			"lines": [], "notes": [],
			"errors": [_("No BOQ lines found. A sheet needs a heading row naming Description and Qty, as in the Excel file downloaded from here.")],
		}
	if len(raw) > 5000:
		return {"lines": [], "notes": [], "errors": [_("The file has {0} lines; a BOQ takes up to 5,000.").format(len(raw))]}
	items = _named("Item", {_text(values.get("item_code")) for _where, values in raw} - {""}, "item_name")
	lines, errors, unknown = [], [], defaultdict(set)
	for where, values in raw:
		line, problems = {"rate": None, "cost_rate": None}, []
		code = _text(values.get("item_code"))
		line["item_code"] = items.get(code.lower()) if code else None
		if code and not line["item_code"]:
			unknown[_("Not in the item list, kept as the line's description")].add(code)
		item_name = frappe.get_cached_value("Item", line["item_code"], "item_name") if line["item_code"] else None
		line["description"] = _text(values.get("description")) or _text(values.get("item_name")) or item_name or code
		line["item_name"] = item_name or line["description"][:140]
		for field in ("qty", "rate", "cost_rate", "amount"):
			if not _given(values.get(field)):
				continue
			number = _number(values.get(field))
			if number is not None:
				line[field] = number
			elif field == "qty":
				problems.append(_("{0} is not a number").format(_text(values.get(field))))
			else:
				unknown[_("Not a price, left out")].add(_text(values.get(field)))
		amount = line.pop("amount", None)
		line["qty"] = line.get("qty", 1.0)
		if line["rate"] is None and amount and line["qty"]:
			line["rate"] = amount / line["qty"]
		number = _number(values.get("no")) if _given(values.get("no")) else None
		line["no"] = int(number) if number is not None and float(number).is_integer() else None
		stage = _text(values.get("stage"))
		line["stage"] = _match_stage(stage, milestones) if stage else None
		if stage and not line["stage"]:
			unknown[_("Stages not in the milestone list, left blank")].add(stage)
		line["uom"] = _boq_unit(_text(values.get("uom")), units, unknown)
		if problems:
			errors.append(f"{where}: {'; '.join(problems)}")
		lines.append(line)
	notes = [f"{title}: {', '.join(sorted(texts))}" for title, texts in unknown.items()]
	if hidden:
		notes.append(_("Hidden sheets not read: {0}").format(", ".join(hidden)))
	return {"lines": [] if errors else lines, "errors": errors, "notes": notes}


def _boq_sheet_lines(sheet, rows, milestones) -> list:
	"""[(where, values)] of the lines of one sheet, each with the stage it is under (see read_boq)."""
	header, columns = _boq_heading_row(rows)
	if header is None:
		return []
	lines, stage = [], None
	for number, row in enumerate(rows[header + 1 :], header + 2):
		values = {field: row[c] if c < len(row) else None for c, field in columns.items()}
		text = _text(values.get("description")) or _text(values.get("item_name")) or _text(values.get("item_code"))
		priced = _given(values.get("rate")) or _given(values.get("amount"))
		if not text or not (_given(values.get("qty")) or (_given(values.get("uom")) and priced)):
			heading = _heading_text(text or _row_text(row))
			if heading and "total" not in heading.lower():
				named = _match_stage(heading, milestones)
				if named or _looks_like_heading(heading):
					stage = named
			continue
		values["stage"] = _text(values.get("stage")) or stage or ""
		lines.append((_("{0} row {1}").format(sheet, number), values))
	return lines


def _boq_heading_row(rows):
	"""(index, {column: field}) of a sheet's heading row among its first rows: one naming Description or Item Code, and
	Qty. (None, None) for a sheet without lines."""
	for index, row in enumerate(rows[:15]):
		columns = {}
		for c, value in enumerate(row):
			field = BOQ_HEADINGS.get(_boq_heading(value))
			if field and field not in columns.values():
				columns[c] = field
		found = set(columns.values())
		if found & {"description", "item_name", "item_code"} and "qty" in found:
			return index, columns
	return None, None


def _boq_heading(value) -> str:
	"""A heading as a key, without its bracketed notes and currency: "Bid Price (UGX)" -> bidprice, " Rate Ugshs" -> rate."""
	key = _key(re.sub(r"\([^)]*\)", " ", _text(value)))
	return BOQ_HEADING_CURRENCY.sub("", key) or key


def _boq_unit(text, units, unknown):
	"""The unit list's unit a BOQ line names, as such or as bills of quantities write it; None for none."""
	if not text:
		return None
	key = text.lower().rstrip(".").strip()
	found = units.get(text.lower()) or units.get(key) or units.get(BOQ_UNITS.get(key, "").lower())
	if not found:
		unknown[_("Units not in the unit list, left blank")].add(text)
	return found


def _given(value) -> bool:
	"""Whether a cell holds anything but a dash, which bills of quantities write for nothing."""
	return bool(_text(value).strip("-\u2013\u2014 "))
