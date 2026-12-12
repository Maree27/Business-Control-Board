# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import add_days, flt, now_datetime, nowdate


class EngineeringReview(Document):
	def validate(self):
		self.set_rates()
		self.requires_supplier_quotation = 1 if any(i.requires_supplier_quote for i in self.items) else 0
		if self.status == "Completed" and not self.completed_on:
			self.completed_on = now_datetime()
		self.title = self.party_name or self.opportunity or self.name

	def set_rates(self):
		"""Fill empty rates from the price list and total the bill of materials."""
		if self.price_list and not self.currency:
			self.currency = frappe.db.get_value("Price List", self.price_list, "currency")
		total = 0
		for row in self.items:
			if row.item_code and not row.uom:
				row.uom = frappe.db.get_value("Item", row.item_code, "stock_uom")
			if row.item_code and not flt(row.rate) and self.price_list:
				filters = {"item_code": row.item_code, "price_list": self.price_list}
				rate = frappe.db.get_value("Item Price", {**filters, "uom": row.uom}, "price_list_rate")
				if rate is None:
					rate = frappe.db.get_value("Item Price", filters, "price_list_rate")
				row.rate = flt(rate)
			row.currency = self.currency
			row.amount = flt(row.qty) * flt(row.rate)
			total += row.amount
		self.total_amount = total


@frappe.whitelist()
def make_quotation(source_name, target_doc=None):
	"""Customer Quotation built from the engineering bill of materials."""
	review = frappe.get_doc("Engineering Review", source_name)
	review.check_permission("read")
	lines = [row for row in review.items if row.item_code]
	if not lines:
		frappe.throw(_("Link the lines to Items before creating a Quotation."))

	if review.opportunity:
		from erpnext.crm.doctype.opportunity.opportunity import make_quotation as from_opportunity

		quotation = from_opportunity(review.opportunity)
		quotation.items = []
	else:
		quotation = frappe.new_doc("Quotation")
		tracker = frappe.get_doc("Process Tracker", review.process_tracker) if review.process_tracker else None
		if tracker and tracker.customer:
			quotation.quotation_to, quotation.party_name = "Customer", tracker.customer
		elif tracker and tracker.lead:
			quotation.quotation_to, quotation.party_name = "Lead", tracker.lead
	if review.price_list:
		quotation.selling_price_list = review.price_list
	if review.process_tracker:
		quotation.process_tracker = review.process_tracker
	quotation.transaction_date = nowdate()
	quotation.valid_till = add_days(nowdate(), 30)
	for row in lines:
		quotation.append(
			"items",
			{
				"item_code": row.item_code,
				"qty": row.qty,
				"uom": row.uom,
				"description": row.description,
				"rate": row.rate,
				"price_list_rate": row.rate,
			},
		)
	quotation.run_method("set_missing_values")
	for item, row in zip(quotation.items, lines):
		if flt(row.rate):
			item.rate = row.rate
	quotation.run_method("calculate_taxes_and_totals")
	return quotation


@frappe.whitelist()
def make_request_for_quotation(source_name, target_doc=None):
	def postprocess(source, target):
		target.opportunity = source.opportunity
		if hasattr(target, "process_tracker"):
			target.process_tracker = source.process_tracker
		target.transaction_date = nowdate()
		target.schedule_date = add_days(nowdate(), 7)
		for item in target.items:
			item.schedule_date = target.schedule_date
			item.conversion_factor = item.conversion_factor or 1
			item.stock_uom = item.stock_uom or item.uom

	return get_mapped_doc(
		"Engineering Review",
		source_name,
		{
			"Engineering Review": {"doctype": "Request for Quotation", "field_no_map": ["status", "title"]},
			"Engineering Review Item": {
				"doctype": "Request for Quotation Item",
				"field_map": {"uom": "uom"},
				"field_no_map": ["rate", "amount"],
				"condition": lambda row: row.requires_supplier_quote,
			},
		},
		target_doc,
		postprocess,
	)
