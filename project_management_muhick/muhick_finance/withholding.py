# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""Withholding tax: what is set up and what is missing, the set-up of what is missing, exemption certificates, and the
tax clients withhold from what they pay.

Tax withheld from suppliers follows the standard: a Tax Withholding Category on the supplier, with its rate, threshold
and account for the company, is applied on its invoices; a supplier URA exempts has a certificate (the standard Lower
Deduction Certificate) at rate 0 for its period. Tax a client withholds is a deduction on the receipt, to the account
Muhick Settings names, claimed back from URA. (The standard's own customer-side withholding adds tax to the client's
invoice, which is not how it works here.)"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, cint, cstr, date_diff, flt, formatdate, getdate, nowdate

from project_management_muhick.muhick_finance import finance_summary as figures
from project_management_muhick.utils.common import FM, money, require_roles, setting

LOCAL = "Withholding Tax - Local Suppliers"
NON_RESIDENT = "Withholding Tax - Non-Resident Suppliers"
# the starting rates and threshold, until Muhick confirms its own
LOCAL_RATE, LOCAL_THRESHOLD, NON_RESIDENT_RATE, CLIENT_RATE = 6, 1_000_000, 15, 6
# a rate set up here runs until a new rate row ends it
RATES_UNTIL = "2099-12-31"
# a certificate covers whatever the supplier is paid in its period; the standard skips one without a limit
NO_LIMIT = 999_999_999_999

FIX, CHECK, OK = "Fix", "Check", "OK"
RANK = {FIX: 0, CHECK: 1, OK: 2}
# a supplier bought from in this many days is in use; a certificate or rate ending within these days is flagged
ACTIVE_DAYS = 365
ENDING_DAYS = 30
RATE_ENDING_DAYS = 60
LAPSED_DAYS = 60


def account_for_clients():
	return setting("client_withholding_account")


# ------------------------------------------------------------------ the check
def check(company) -> list:
	"""What is set up for withholding tax and what is missing or wrong, area by area. Each row says what it found
	(OK), what will go wrong (Fix) or what to look at (Check), and what to do."""
	today = getdate(nowdate())
	out = []
	for source in (_categories, _suppliers, _invoices, _certificates, _agreements, _clients, _ura):
		out.extend(source(company, today))
	return out


def _row(area, item, status, detail, action="", doctype="", name=""):
	return {
		"area": area, "item": item, "status": status, "detail": detail, "action": action, "document_type": doctype,
		"document": name,
	}


def _pct(value) -> str:
	"""A rate as it is said: 6, not 6.0."""
	return f"{flt(value):g}"


def _worst(problems) -> str:
	return min((status for status, _detail, _action in problems), key=RANK.get, default=OK)


def _rate_on(category, day, group="") -> frappe._dict | None:
	"""The category's rate in force on a day for a withholding group (none for most suppliers)."""
	return next(
		(
			row for row in category.rates
			if getdate(row.from_date) <= day <= getdate(row.to_date) and cstr(row.tax_withholding_group) == cstr(group)
		),
		None,
	)


def _describe_rate(category, rate, company) -> str:
	"""The rate and when it applies, as the standard works it out."""
	if category.disable_cumulative_threshold:
		if flt(rate.single_threshold):
			return _("{0}% on an invoice of {1} or more").format(_pct(rate.tax_withholding_rate), money(rate.single_threshold, company))
		return _("{0}% on every invoice").format(_pct(rate.tax_withholding_rate))
	if not flt(rate.cumulative_threshold):
		return _("{0}% on every invoice").format(_pct(rate.tax_withholding_rate))
	if category.tax_on_excess_amount:
		return _("{0}% on what a supplier is invoiced above {1} in the rate's period").format(
			_pct(rate.tax_withholding_rate), money(rate.cumulative_threshold, company)
		)
	if category.disable_transaction_threshold or not flt(rate.single_threshold):
		return _("{0}% once a supplier is invoiced {1} in the rate's period").format(
			_pct(rate.tax_withholding_rate), money(rate.cumulative_threshold, company)
		)
	return _("{0}% once a supplier is invoiced {1} in the rate's period, or on an invoice of {2} or more").format(
		_pct(rate.tax_withholding_rate), money(rate.cumulative_threshold, company), money(rate.single_threshold, company)
	)


def _suppliers_by_category() -> dict:
	out = defaultdict(list)
	for row in frappe.get_all(
		"Supplier", filters={"disabled": 0, "tax_withholding_category": ("is", "set")}, fields=["name", "tax_withholding_category", "tax_withholding_group"]
	):
		out[row.tax_withholding_category].append(row)
	return out


def _items_by_category() -> dict:
	return dict(
		frappe.db.sql(
			"""
			select purchase_tax_withholding_category, count(*) from `tabItem`
			where disabled = 0 and ifnull(purchase_tax_withholding_category, '') != '' group by purchase_tax_withholding_category
			"""
		)
	)


def _categories(company, today) -> list:
	area = _("Categories")
	names = frappe.get_all("Tax Withholding Category", pluck="name", order_by="name")
	suppliers, items = _suppliers_by_category(), _items_by_category()
	out, accounted = [], False
	for name in names:
		category = frappe.get_doc("Tax Withholding Category", name)
		account = next((row.account for row in category.accounts if row.company == company), None)
		users = suppliers.get(name, [])
		if not account and not users and not items.get(name):
			continue  # another company's category
		problems = []
		if account:
			accounted = True
			if frappe.get_cached_value("Account", account, "root_type") != "Liability":
				problems.append(
					(CHECK, _("Its account {0} is not a liability, and the tax withheld is owed to URA").format(account),
						_("Use a liability account, such as Withholding Tax Payable"))
				)
		else:
			problems.append(
				(FIX, _("No account for {0}: invoices of its suppliers cannot be saved").format(company),
					_("Add the company's account (Set Up), or on the category under Accounts"))
			)
		current = None
		# the rows the suppliers use: their withholding group's, else the row without a group (items of the
		# category bought from a supplier without a group, too)
		groups = {cstr(row.tax_withholding_group) for row in users}
		if not users or items.get(name):
			groups.add("")
		for group in sorted(groups):
			rate = _rate_on(category, today, group)
			where = _(" for group {0}").format(group) if group else ""
			if not rate:
				problems.append(
					(FIX if users or items.get(name) else CHECK,
						_("No rate covers today{0}: invoices of its suppliers cannot be saved").format(where),
						_("Add a rate row from today on the category"))
				)
				continue
			current = current or rate
			if date_diff(rate.to_date, today) <= RATE_ENDING_DAYS:
				problems.append(
					(CHECK, _("Its rate{0} ends on {1}").format(where, formatdate(rate.to_date)), _("Add the rate that follows on the category"))
				)
		if category.tax_deduction_basis == "Gross Total":
			problems.append(
				(CHECK, _("The tax is worked out on the total with VAT"), _("Set Tax Deduction Basis to Net Total, unless the tax is due on VAT too"))
			)
		if category.tax_on_excess_amount:
			problems.append(
				(CHECK, _("Only the amount above the threshold is taxed"), _("Untick Tax on Excess Amount, unless that is the rule"))
			)
		parts = [_describe_rate(category, current, company)] if current else []
		parts.append(_("before VAT") if category.tax_deduction_basis != "Gross Total" else _("on the total with VAT"))
		if account:
			parts.append(_("to {0}").format(account))
		parts.append(_("1 supplier") if len(users) == 1 else _("{0} suppliers").format(len(users)))
		if items.get(name):
			parts.append(_("1 item of its own") if items[name] == 1 else _("{0} items of their own").format(items[name]))
		out.append(_row(area, name, _worst(problems), "; ".join(parts), "", "Tax Withholding Category", name))
		out.extend(_row(area, name, status, detail, action, "Tax Withholding Category", name) for status, detail, action in problems)
	if not accounted:
		out.insert(
			0,
			_row(area, _("Withholding tax categories"), FIX,
				_("No category has an account for {0}: no tax is withheld from its suppliers").format(company), _("Set up the categories (Set Up)")),
		)
	return out


def _is_local(supplier, country, currency) -> bool:
	"""A supplier in the company's country; one whose country is not set counts as local when it bills in the company's
	currency."""
	if supplier.country:
		return supplier.country == country
	return (supplier.default_currency or currency) == currency


def _bought(company, today) -> dict:
	"""{supplier: invoiced before VAT} over the last year."""
	return {
		supplier: flt(amount)
		for supplier, amount in frappe.db.sql(
			"""
			select supplier, sum(base_net_total) from `tabPurchase Invoice`
			where company = %s and docstatus = 1 and posting_date >= %s group by supplier
			""",
			(company, add_days(today, -ACTIVE_DAYS)),
		)
	}


def _suppliers(company, today) -> list:
	area = _("Suppliers")
	country = frappe.get_cached_value("Company", company, "country")
	currency = figures.currency_of(company)
	bought = _bought(company, today)
	ordered = set(
		frappe.get_all(
			"Purchase Order", filters={"company": company, "docstatus": 1, "transaction_date": (">=", add_days(today, -ACTIVE_DAYS))},
			pluck="supplier", distinct=True,
		)
	)
	out, idle = [], 0
	for supplier in frappe.get_all(
		"Supplier",
		filters={"disabled": 0, "is_internal_supplier": 0},
		fields=["name", "supplier_name", "country", "default_currency", "tax_id", "tax_withholding_category"],
		order_by="supplier_name",
	):
		if not _is_local(supplier, country, currency):
			continue
		active = supplier.name in bought or supplier.name in ordered
		who = supplier.supplier_name or supplier.name
		if not supplier.tax_withholding_category:
			if not active:
				idle += 1
				continue
			out.append(
				_row(area, who, CHECK, _("No withholding category; invoiced {0} before VAT in the last 12 months").format(money(bought.get(supplier.name, 0), company)),
					_("Give it the category, or, if URA exempts it, the category and its exemption certificate"), "Supplier", supplier.name)
			)
		elif active and not cstr(supplier.tax_id).strip():
			out.append(
				_row(area, who, CHECK, _("No TIN"), _("Enter its TIN in Tax ID: URA's return names each supplier by TIN, and certificates are matched by it"),
					"Supplier", supplier.name)
			)
	if idle:
		out.append(
			_row(area, _("Other local suppliers"), CHECK, _("{0} with no withholding category, not bought from in the last 12 months").format(idle),
				_("Give them the category before buying from them"))
		)
	return out


def _invoices(company, today) -> list:
	"""Unpaid invoices of suppliers in a category on which no withholding tax was worked out at all: the tax was not
	considered (the tick was off, or the lines had no category)."""
	area = _("Invoices")
	out = []
	categories = {}
	for row in frappe.db.sql(
		"""
		select pi.name, pi.supplier_name, pi.base_net_total, pi.posting_date, s.tax_withholding_category
		from `tabPurchase Invoice` pi inner join `tabSupplier` s on s.name = pi.supplier
		where pi.company = %(company)s and pi.docstatus = 1 and pi.is_return = 0 and ifnull(pi.is_opening, 'No') != 'Yes'
			and pi.outstanding_amount > 0 and pi.posting_date >= %(since)s and ifnull(s.tax_withholding_category, '') != ''
			and not exists (
				select 1 from `tabTax Withholding Entry` entry where entry.parenttype = 'Purchase Invoice' and entry.parent = pi.name
			)
		order by pi.posting_date
		""",
		{"company": company, "since": add_days(today, -ACTIVE_DAYS)},
		as_dict=True,
	):
		if row.tax_withholding_category not in categories:
			category = frappe.get_doc("Tax Withholding Category", row.tax_withholding_category)
			categories[row.tax_withholding_category] = (category, _rate_on(category, getdate(row.posting_date)))
		category, rate = categories[row.tax_withholding_category]
		if rate and category.disable_cumulative_threshold and flt(row.base_net_total) < flt(rate.single_threshold):
			continue  # under the threshold: no tax was due
		out.append(
			_row(area, row.name, CHECK,
				_("{0}: no withholding tax worked out on {1}, though the supplier is in {2}").format(
					row.supplier_name, money(row.base_net_total, company), row.tax_withholding_category),
				_("If tax was due, amend the invoice before it is paid, so the tax is withheld"), "Purchase Invoice", row.name)
		)
	return out


def _certificates(company, today) -> list:
	area = _("Exemptions")
	certificates = frappe.get_all(
		"Lower Deduction Certificate",
		filters={"company": company, "valid_upto": (">=", add_days(today, -LAPSED_DAYS))},
		fields=["name", "supplier", "pan_no", "rate", "valid_from", "valid_upto", "tax_withholding_category"],
		order_by="valid_upto desc",
	)
	if not certificates:
		return []
	suppliers = {
		row.name: row
		for row in frappe.get_all(
			"Supplier", filters={"name": ("in", list({row.supplier for row in certificates}))}, fields=["name", "supplier_name", "tax_id", "tax_withholding_category"]
		)
	}
	out = []
	for certificate in certificates:
		supplier = suppliers.get(certificate.supplier) or frappe._dict(name=certificate.supplier)
		who = supplier.supplier_name or certificate.supplier
		start, end = getdate(certificate.valid_from), getdate(certificate.valid_upto)
		if end < today:
			renewed = any(
				other.supplier == certificate.supplier and other.tax_withholding_category == certificate.tax_withholding_category
				and getdate(other.valid_upto) >= today
				for other in certificates
			)
			if not renewed:
				out.append(
					_row(area, who, CHECK, _("Certificate {0} ended on {1}: tax is withheld again").format(certificate.name, formatdate(end)),
						_("Ask the supplier for its renewed certificate"), "Lower Deduction Certificate", certificate.name)
				)
			continue
		problems = []
		if cstr(supplier.tax_id).strip() and cstr(certificate.pan_no).strip() != cstr(supplier.tax_id).strip():
			problems.append(
				(FIX, _("Its TIN {0} is not the supplier's Tax ID {1}, so it is ignored").format(certificate.pan_no or "-", supplier.tax_id),
					_("Correct the supplier's Tax ID, or open the certificate and save it"))
			)
		if supplier.tax_withholding_category and supplier.tax_withholding_category != certificate.tax_withholding_category:
			problems.append(
				(FIX, _("It is for {0} and the supplier is in {1}, so it is ignored").format(certificate.tax_withholding_category, supplier.tax_withholding_category),
					_("Make the certificate for the supplier's category"))
			)
		if start <= today and date_diff(end, today) <= ENDING_DAYS:
			problems.append((CHECK, _("Ends on {0}").format(formatdate(end)), _("Ask the supplier for its renewed certificate")))
		detail = _("{0}% from {1} to {2}").format(_pct(certificate.rate), formatdate(start), formatdate(end))
		if start > today:
			detail = _("{0}; not started yet").format(detail)
		out.append(_row(area, who, _worst(problems), detail, "", "Lower Deduction Certificate", certificate.name))
		out.extend(_row(area, who, status, text, action, "Lower Deduction Certificate", certificate.name) for status, text, action in problems)
	return out


def exempt_today(company, day=None) -> set:
	"""Suppliers with an exemption or lower-rate certificate valid on a day."""
	day = str(getdate(day or nowdate()))
	return set(
		frappe.get_all(
			"Lower Deduction Certificate",
			filters={"company": company, "valid_from": ("<=", day), "valid_upto": (">=", day)},
			pluck="supplier",
		)
	)


def _agreements(company, today) -> list:
	area = _("Subcontracts")
	agreements = frappe.get_all(
		"Subcontract Agreement",
		filters={"company": company, "docstatus": ("<", 2), "status": ("in", ("Draft", "Pending Approval", "Active"))},
		fields=["name", "supplier", "supplier_name", "withholding_tax_applicable"],
	)
	if not agreements:
		return []
	categories = dict(
		frappe.get_all(
			"Supplier", filters={"name": ("in", list({row.supplier for row in agreements}))}, fields=["name", "tax_withholding_category"], as_list=True
		)
	)
	exempt = exempt_today(company, today)
	out = []
	for agreement in agreements:
		category, who = categories.get(agreement.supplier), agreement.supplier_name or agreement.supplier
		if cint(agreement.withholding_tax_applicable) and not category:
			out.append(
				_row(area, who, FIX, _("Agreement {0} withholds tax, but the subcontractor has no withholding category: its invoices are refused").format(agreement.name),
					_("Give the subcontractor the category, or untick Withholding Tax Applies if URA exempts it"), "Subcontract Agreement", agreement.name)
			)
		elif not cint(agreement.withholding_tax_applicable) and category and agreement.supplier not in exempt:
			out.append(
				_row(area, who, CHECK, _("Agreement {0} withholds no tax, and the subcontractor has no exemption certificate").format(agreement.name),
					_("Record the subcontractor's exemption certificate, or tick Withholding Tax Applies"), "Subcontract Agreement", agreement.name)
			)
	return out


def _clients(company, today) -> list:
	area = _("Clients")
	out = []
	account, rate = account_for_clients(), flt(setting("client_withholding_percent", CLIENT_RATE))
	if not account:
		out.append(
			_row(area, _("Tax withheld by clients"), CHECK, _("No account set, so a receipt cannot take the tax a client withheld in one step"),
				_("Set the account (Set Up), or in Muhick Settings under Billing"))
		)
	else:
		details = frappe.db.get_value("Account", account, ["company", "root_type", "is_group", "disabled"], as_dict=True) or frappe._dict()
		if details.company != company or details.is_group or details.disabled:
			out.append(
				_row(area, _("Tax withheld by clients"), FIX, _("Its account {0} is not an open ledger account of {1}").format(account, company),
					_("Set the account (Set Up), or in Muhick Settings under Billing"))
			)
		elif details.root_type != "Asset":
			out.append(
				_row(area, _("Tax withheld by clients"), CHECK, _("Its account {0} is not an asset, and the tax is claimed back from URA").format(account),
					_("Use an asset account, such as Withholding Tax Receivable"))
			)
		elif not rate:
			out.append(
				_row(area, _("Tax withheld by clients"), CHECK, _("No rate set"), _("Set the rate (Set Up), or in Muhick Settings under Billing"))
			)
		else:
			out.append(_row(area, _("Tax withheld by clients"), OK, _("{0}% to {1}").format(_pct(rate), account), "", "Account", account))
	# the standard's customer-side withholding adds the tax to the client's invoice
	for customer in frappe.get_all(
		"Customer", filters={"disabled": 0, "tax_withholding_category": ("is", "set")}, fields=["name", "customer_name", "tax_withholding_category"]
	):
		out.append(
			_row(area, customer.customer_name or customer.name, FIX,
				_("It has withholding category {0}, which adds the tax to its invoices").format(customer.tax_withholding_category),
				_("Clear Tax Withholding Category on the customer: a client's withholding is entered on the receipt"), "Customer", customer.name)
		)
	for item in frappe.get_all(
		"Item", filters={"disabled": 0, "sales_tax_withholding_category": ("is", "set")}, fields=["name", "item_name", "sales_tax_withholding_category"]
	):
		out.append(
			_row(area, item.item_name or item.name, FIX,
				_("Its sales withholding category {0} adds the tax to client invoices").format(item.sales_tax_withholding_category),
				_("Clear it on the item: a client's withholding is entered on the receipt"), "Item", item.name)
		)
	return out


def _ura(company, today) -> list:
	if not figures.withholding_accounts(company):
		return []
	area, item = _("URA"), _("Withholding tax")
	position = not_paid_to_ura(company, today)
	if position.amount:
		return [
			_row(area, item, FIX,
				_("{0} withheld up to {1} is still owed, and was due by {2}").format(money(position.amount, company), formatdate(position.upto), formatdate(position.due)),
				_("Pay it to URA and post the payment to the withholding tax account"))
		]
	return [
		_row(area, item, OK,
			_("Nothing overdue; {0} withheld in {1} is due by {2}").format(
				money(position.next_amount, company), getdate(position.period).strftime("%B %Y"), formatdate(position.next_due)))
	]


def not_paid_to_ura(company, day=None) -> frappe._dict:
	"""Withholding tax withheld in months already due to URA and still on the withholding tax accounts: the accounts'
	balance less what was withheld since the month falling due next began (payments settle the oldest first)."""
	day = getdate(day or nowdate())
	accounts = figures.withholding_accounts(company)
	start, end, next_due = figures.tax_period(day)
	if not accounts:
		return frappe._dict(amount=0, next_amount=0, period=start, next_due=next_due)
	values = {"company": company, "accounts": tuple(accounts), "start": start, "end": min(getdate(end), day), "day": day}
	balance = flt(
		frappe.db.sql(
			"""
			select sum(credit - debit) from `tabGL Entry`
			where is_cancelled = 0 and company = %(company)s and account in %(accounts)s and posting_date <= %(day)s
			""",
			values,
		)[0][0]
	)
	withheld_since = flt(
		frappe.db.sql(
			"""
			select sum(credit) from `tabGL Entry`
			where is_cancelled = 0 and company = %(company)s and account in %(accounts)s and posting_date between %(start)s and %(day)s
			""",
			values,
		)[0][0]
	)
	in_period = flt(
		frappe.db.sql(
			"""
			select sum(credit) from `tabGL Entry`
			where is_cancelled = 0 and company = %(company)s and account in %(accounts)s and posting_date between %(start)s and %(end)s
			""",
			values,
		)[0][0]
	)
	owed = balance - withheld_since
	return frappe._dict(
		amount=owed if owed > 0.5 else 0,
		upto=str(add_days(start, -1)),
		due=str(add_days(start, 14)),
		# what falls due next, less what of it is already paid (after anything older)
		next_amount=max(min(in_period, balance - (withheld_since - in_period)), 0),
		period=start,
		next_due=next_due,
	)


def withheld_by_clients(company, start, end) -> float:
	"""Tax clients withheld from what they paid in a period, as entered on the receipts."""
	account = account_for_clients()
	if not account:
		return 0.0
	return flt(
		frappe.db.sql(
			"""
			select sum(debit - credit) from `tabGL Entry`
			where is_cancelled = 0 and company = %s and account = %s and voucher_type = 'Payment Entry' and posting_date between %s and %s
			""",
			(company, account, start, end),
		)[0][0]
	)


# ------------------------------------------------------------------ setting up what is missing
def _guess_account(company, root_type):
	for pattern in ("%withholding%", "%WHT%"):
		name = frappe.db.get_value(
			"Account", {"company": company, "is_group": 0, "disabled": 0, "root_type": root_type, "account_name": ("like", pattern)}, "name"
		)
		if name:
			return name


def _category_values(name, company, today) -> frappe._dict:
	if not frappe.db.exists("Tax Withholding Category", name):
		return frappe._dict(exists=False)
	category = frappe.get_doc("Tax Withholding Category", name)
	rate = _rate_on(category, today)
	return frappe._dict(
		exists=True,
		account=next((row.account for row in category.accounts if row.company == company), None),
		rate=flt(rate.tax_withholding_rate) if rate else None,
		threshold=flt(rate.single_threshold) if rate else None,
	)


@frappe.whitelist()
def set_up_defaults(company):
	require_roles(FM, "Accounts Manager")
	today = getdate(nowdate())
	local, foreign = _category_values(LOCAL, company, today), _category_values(NON_RESIDENT, company, today)
	return {
		"account": local.get("account") or foreign.get("account") or _guess_account(company, "Liability"),
		"local_exists": local.exists,
		"local_rate": local.rate if local.exists else LOCAL_RATE,
		"threshold": local.threshold if local.exists else LOCAL_THRESHOLD,
		"non_resident_exists": foreign.exists,
		"non_resident_rate": foreign.rate if foreign.exists else NON_RESIDENT_RATE,
		"client_account": account_for_clients() or _guess_account(company, "Asset"),
		"client_rate": flt(setting("client_withholding_percent", CLIENT_RATE)),
	}


def _ledger_account(account, company, root_type, label):
	details = frappe.db.get_value("Account", account, ["company", "root_type", "is_group", "disabled"], as_dict=True)
	if not details or details.company != company or details.is_group or details.disabled:
		frappe.throw(_("{0}: {1} is not an open ledger account of {2}.").format(label, account, company))
	if details.root_type != root_type:
		message = _("{0}: {1} is not a liability account.") if root_type == "Liability" else _("{0}: {1} is not an asset account.")
		frappe.throw(message.format(label, account))


@frappe.whitelist()
def set_up(company, account, local_rate=LOCAL_RATE, threshold=LOCAL_THRESHOLD, non_resident_rate=NON_RESIDENT_RATE, client_account=None, client_rate=CLIENT_RATE):
	"""Create the categories that are missing, add the company's account to those without one, and name the account
	for tax clients withhold. A category's existing rates are never changed: a rate is changed by adding a row."""
	require_roles(FM, "Accounts Manager")
	_ledger_account(account, company, "Liability", _("Withholding Tax Payable Account"))
	if client_account:
		_ledger_account(client_account, company, "Asset", _("Account for Tax Withheld by Clients"))
	first = frappe.db.sql("select min(year_start_date) from `tabFiscal Year`")[0][0] or figures.year_start(company)
	done = []
	for name, rate, single in ((LOCAL, local_rate, threshold), (NON_RESIDENT, non_resident_rate, 0)):
		if frappe.db.exists("Tax Withholding Category", name):
			category = frappe.get_doc("Tax Withholding Category", name)
			if not any(row.company == company for row in category.accounts):
				category.append("accounts", {"company": company, "account": account})
				category.save()
				done.append(_("{0}: account {1} added").format(name, account))
			continue
		if not flt(rate):
			continue
		frappe.get_doc(
			{
				"doctype": "Tax Withholding Category",
				"category_name": name,
				# the tax is on the amount before VAT, and each invoice is taken on its own against the threshold
				"tax_deduction_basis": "Net Total",
				"disable_cumulative_threshold": 1,
				"rates": [
					{"tax_withholding_rate": flt(rate), "single_threshold": flt(single), "cumulative_threshold": 0, "from_date": first, "to_date": RATES_UNTIL}
				],
				"accounts": [{"company": company, "account": account}],
			}
		).insert(set_name=name)
		done.append(_("{0} created: {1}% from {2}").format(name, _pct(rate), money(single, company)) if flt(single) else _("{0} created: {1}%").format(name, _pct(rate)))
	if client_account:
		values = {"client_withholding_account": client_account, "client_withholding_percent": flt(client_rate)}
		if any(cstr(setting(field)) != cstr(value) for field, value in values.items()):
			frappe.db.set_single_value("Muhick Settings", values)
			done.append(_("Tax withheld by clients: {0}% to {1}").format(_pct(client_rate), client_account))
	return done


# ------------------------------------------------------------------ exemption certificates
def validate_certificate(doc, method=None):
	"""A certificate URA gives a supplier (rate 0 when exempt) for a period. It is matched to the supplier by its TIN
	and covers whatever the supplier is paid in the period."""
	tax_id = frappe.db.get_value("Supplier", doc.supplier, "tax_id") if doc.supplier else None
	if not cstr(tax_id).strip():
		frappe.throw(_("Enter the TIN of {0} in its Tax ID first: the certificate is matched to the supplier by its TIN.").format(doc.supplier))
	doc.pan_no = tax_id
	if not flt(doc.certificate_limit):
		doc.certificate_limit = NO_LIMIT
	category = frappe.db.get_value("Supplier", doc.supplier, "tax_withholding_category")
	if category and doc.tax_withholding_category and category != doc.tax_withholding_category:
		frappe.msgprint(
			_("{0} is in {1}: a certificate for {2} is not used on its invoices.").format(doc.supplier, category, doc.tax_withholding_category),
			indicator="orange",
			alert=True,
		)


# ------------------------------------------------------------------ tax withheld by a client, on the receipt
@frappe.whitelist()
def withheld_by_client(doc) -> dict:
	"""The deduction for the tax a client withheld from a receipt: the rate on the part before VAT of the invoices
	(and orders) the receipt is allocated to."""
	doc = frappe._dict(frappe.parse_json(doc))
	if not frappe.has_permission("Payment Entry", "write"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	if doc.payment_type != "Receive" or doc.party_type != "Customer":
		frappe.throw(_("Only a receipt from a client has tax withheld by the client."))
	account, rate = account_for_clients(), flt(setting("client_withholding_percent", CLIENT_RATE))
	if not account or not rate:
		frappe.throw(_("Set the account and rate for tax withheld by clients in Muhick Settings, under Billing."))
	if frappe.db.get_value("Account", account, "company") != doc.company:
		frappe.throw(_("The account for tax withheld by clients, {0}, is not {1}'s.").format(account, doc.company))
	exchange_rate = flt(doc.source_exchange_rate) or 1
	taxable = 0.0
	for ref in doc.get("references") or []:
		ref = frappe._dict(ref)
		if ref.reference_doctype not in ("Sales Invoice", "Sales Order") or not flt(ref.allocated_amount):
			continue
		totals = frappe.db.get_value(ref.reference_doctype, ref.reference_name, ["base_net_total", "base_grand_total"], as_dict=True)
		if totals and flt(totals.base_grand_total):
			taxable += flt(ref.allocated_amount) * exchange_rate * flt(totals.base_net_total) / flt(totals.base_grand_total)
	if not taxable:
		frappe.throw(_("Allocate the receipt to the client's invoices first."))
	return {
		"account": account,
		"cost_center": doc.cost_center or frappe.get_cached_value("Company", doc.company, "cost_center"),
		"amount": flt(taxable * rate / 100, frappe.get_precision("Payment Entry Deduction", "amount")),
		"description": _("Withholding tax {0}% on {1}").format(_pct(rate), money(taxable, doc.company)),
	}
