# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import add_days, flt, now_datetime, nowdate


def settings():
	return frappe.get_cached_doc("Business Control Settings")


class EngineeringReview(Document):
	def before_insert(self):
		self.price_list = self.price_list or frappe.db.get_single_value("Selling Settings", "selling_price_list")
		if self.markup_percent is None or self.markup_percent == "":
			self.markup_percent = settings().default_markup_percent
		if not self.engineer:
			self.engineer = default_engineer(self.process_tracker)

	def validate(self):
		self.set_rates()
		self.requires_supplier_quotation = 1 if any(i.requires_supplier_quote for i in self.items) else 0
		if self.status == "Completed" and not self.completed_on:
			self.completed_on = now_datetime()
		self.title = self.party_name or self.opportunity or self.name

	def on_update(self):
		previous = self.get_doc_before_save()
		just_completed = self.status == "Completed" and (previous is None or previous.status != "Completed")
		if just_completed and self.is_ready_for_quotation():
			draft_quotation(self)

	def set_rates(self):
		"""Fill empty rates from the price list, flag unpriced materials for supplier quotes, total it."""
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
				if flt(rate):
					row.rate = flt(rate)
					row.rate_source = "Price List"
			if flt(row.rate) and not row.rate_source:
				row.rate_source = "Manual"
			if row.item_code and not flt(row.rate) and row.category != "Labour" and row.is_new():
				# No price on file: this line needs a supplier quote. Ticked for the engineer.
				row.requires_supplier_quote = 1
			row.currency = self.currency
			row.amount = flt(row.qty) * flt(row.rate)
			total += row.amount
		self.total_amount = total

	def is_ready_for_quotation(self):
		"""Every line priced, and lines waiting for a supplier quote have received one."""
		lines = [row for row in self.items if row.item_code]
		return bool(lines) and all(
			flt(row.rate) and (not row.requires_supplier_quote or row.rate_source == "Supplier Quotation")
			for row in lines
		)


def default_engineer(tracker_name):
	if not tracker_name:
		return None
	board = frappe.db.get_value("Process Tracker", tracker_name, "board")
	if not board:
		return None
	stage = frappe.get_cached_doc("Control Board", board).get_stage("Engineering")
	return stage.default_responsible if stage else None


def draft_quotation(review):
	"""Create the customer Quotation as a draft once every line has a price."""
	if review.quotation or not frappe.db.get_single_value("Business Control Settings", "auto_create_quotation"):
		return None
	quotation = make_quotation(review.name, ignore_permissions=True)
	quotation.insert(ignore_permissions=True)
	review.db_set("quotation", quotation.name, update_modified=False)
	frappe.msgprint(
		_("Draft Quotation {0} was created from this bill of materials.").format(
			frappe.utils.get_link_to_form("Quotation", quotation.name)
		),
		alert=True,
	)
	return quotation


def apply_supplier_prices(doc, method=None):
	"""Supplier Quotation submitted: copy its prices (plus markup) into the bill of materials."""
	from business_control_center.engine import resolver

	reviews = set()
	for board in frappe.get_all("Control Board", filters={"enabled": 1}, pluck="name"):
		tracker = resolver.resolve(doc, board)
		if tracker:
			reviews.update(
				frappe.get_all(
					"Engineering Review",
					filters={"process_tracker": tracker, "status": ("!=", "Cancelled")},
					pluck="name",
				)
			)
	if doc.get("opportunity"):
		reviews.update(
			frappe.get_all(
				"Engineering Review",
				filters={"opportunity": doc.opportunity, "status": ("!=", "Cancelled")},
				pluck="name",
			)
		)
	prices = {}
	for item in doc.items:
		prices.setdefault(item.item_code, flt(item.rate) / (flt(item.conversion_factor) or 1))
	for name in reviews:
		review = frappe.get_doc("Engineering Review", name)
		markup = flt(review.markup_percent)
		changed = False
		for row in review.items:
			if row.item_code in prices and row.requires_supplier_quote and row.rate_source != "Manual":
				row.rate = prices[row.item_code] * (1 + markup / 100)
				row.rate_source = "Supplier Quotation"
				changed = True
		if changed:
			review.add_comment(
				"Info", _("Prices updated from Supplier Quotation {0} with {1}% markup").format(doc.name, markup)
			)
			review.save(ignore_permissions=True)
			if review.status == "Completed" and review.is_ready_for_quotation():
				draft_quotation(review)


@frappe.whitelist()
def make_quotation(source_name, target_doc=None, ignore_permissions=False):
	"""Customer Quotation built from the engineering bill of materials."""
	review = frappe.get_doc("Engineering Review", source_name)
	if not ignore_permissions:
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
