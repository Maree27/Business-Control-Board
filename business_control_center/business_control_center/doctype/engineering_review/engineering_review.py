# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import add_days, nowdate, now_datetime


class EngineeringReview(Document):
	def validate(self):
		self.requires_supplier_quotation = 1 if any(i.requires_supplier_quote for i in self.items) else 0
		if self.status == "Completed" and not self.completed_on:
			self.completed_on = now_datetime()
		self.title = self.party_name or self.opportunity or self.name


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
				"condition": lambda row: row.requires_supplier_quote,
			},
		},
		target_doc,
		postprocess,
	)
