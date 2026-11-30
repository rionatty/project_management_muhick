# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Cash for the weeks ahead, week by week: what is in the bank now, what is expected in and what is to go out, and the cash
at the end of each week, with the first week it would run short."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from project_management_muhick.muhick_finance import cash_forecast
from project_management_muhick.muhick_finance import finance_summary as figures


def execute(filters=None):
	figures.check_viewer()
	filters = frappe._dict(filters or {})
	company = filters.company or frappe.defaults.get_user_default("Company")
	ahead = cash_forecast.forecast(company, cint(filters.weeks) or cash_forecast.WEEKS)
	count = len(ahead.weeks)
	keys = [f"w{index}" for index in range(count)]

	def line(label, values, total=True, **extra):
		row = {"line": label, **dict(zip(keys, values)), **extra}
		if total:
			row["total"] = sum(flt(value) for value in values)
		return row

	starting = [ahead.opening, *ahead.closing[:-1]]
	rows = [line(_("Cash at the start of the week"), starting, bold=1, total=False)]
	rows.append({"line": _("Expected in"), "bold": 1})
	rows += [line(label, values, indent=1) for label, values in ahead.lines_in.items()]
	rows.append(line(_("Total in"), ahead.money_in, bold=1))
	rows.append({"line": _("To go out"), "bold": 1})
	rows += [line(label, values, indent=1) for label, values in ahead.lines_out.items()]
	rows.append(line(_("Total out"), ahead.money_out, bold=1))
	rows.append(line(_("In less out"), [a - b for a, b in zip(ahead.money_in, ahead.money_out)], bold=1))
	rows.append(line(_("Cash at the end of the week"), ahead.closing, bold=1, total=False, is_balance=1))

	columns = [{"fieldname": "line", "label": _("Week Starting"), "fieldtype": "Data", "width": 300}]
	columns += [{"fieldname": key, "label": label, "fieldtype": "Currency", "width": 125} for key, (label, _start, _end) in zip(keys, ahead.weeks)]
	columns.append({"fieldname": "total", "label": _("Total"), "fieldtype": "Currency", "width": 140})
	chart = {
		"data": {
			"labels": [label for label, _start, _end in ahead.weeks],
			"datasets": [
				{"name": _("Cash at End of Week"), "values": ahead.closing},
				{"name": _("Expected In"), "values": ahead.money_in},
				{"name": _("To Go Out"), "values": ahead.money_out},
			],
		},
		"type": "line",
	}
	currency = figures.currency_of(company)
	summary = [
		{"value": ahead.opening, "label": _("Cash Now"), "datatype": "Currency", "currency": currency, "indicator": "Blue"},
		{"value": ahead.lowest, "label": _("Lowest, Week of {0}").format(ahead.lowest_week[0]) if ahead.lowest_week else _("Lowest"),
			"datatype": "Currency", "currency": currency, "indicator": "Red" if ahead.lowest < 0 else "Green"},
		{"value": ahead.short_week[0] if ahead.short_week else _("Not in these weeks"), "label": _("Cash Runs Short In"), "datatype": "Data",
			"indicator": "Red" if ahead.short_week else "Green"},
	]
	return columns, rows, None, chart, summary
