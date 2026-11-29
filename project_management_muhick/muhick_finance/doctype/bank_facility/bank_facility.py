# Copyright (c) 2026, CyveTech and contributors
# For license information, please see license.txt

"""A facility agreed with a bank and its limit. What is in use is the total of the instruments
still running against it (letters of credit, bid securities, bonds, guarantees), so the limit,
the amount running and the balance are always known."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

RUNNING = ("Requested", "Active", "Cancellation Requested")


class BankFacility(Document):
	def before_insert(self):
		"""A facility is known by its bank and its type."""
		if not self.facility_name:
			base = " - ".join(filter(None, (self.bank, self.facility_type)))
			name, count = base, 1
			while frappe.db.exists("Bank Facility", name):
				count += 1
				name = f"{base} {count}"
			self.facility_name = name

	def validate(self):
		if flt(self.limit_amount) <= 0:
			frappe.throw(_("Enter the facility limit."))
		self.utilised = get_utilised(self.name) if not self.is_new() else 0
		self.available = flt(self.limit_amount) - flt(self.utilised)
		self.set_fees()

	def set_fees(self):
		"""What the facility costs, from its limit and the bank's rates."""
		limit = flt(self.limit_amount)
		self.arrangement_fee = limit * flt(self.arrangement_fee_percent) / 100
		self.renewal_fee = limit * flt(self.renewal_fee_percent) / 100
		self.instrument_fee_on_limit = limit * flt(self.instrument_fee_percent) / 100
		self.instrument_fee_in_use = flt(self.utilised) * flt(self.instrument_fee_percent) / 100


def get_utilised(facility, exclude=None) -> float:
	amounts = frappe.get_all(
		"Bank Instrument",
		filters={"bank_facility": facility, "status": ("in", RUNNING), "name": ("!=", exclude or "")},
		pluck="amount",
	)
	return sum(flt(a) for a in amounts)


def update_utilisation(facility):
	if not facility or not frappe.db.exists("Bank Facility", facility):
		return
	utilised = get_utilised(facility)
	limit = flt(frappe.db.get_value("Bank Facility", facility, "limit_amount"))
	frappe.db.set_value("Bank Facility", facility, {"utilised": utilised, "available": limit - utilised}, update_modified=False)
