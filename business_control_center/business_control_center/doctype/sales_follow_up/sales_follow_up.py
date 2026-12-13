# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from business_control_center.engine.activity import CLOSING_OUTCOMES


class SalesFollowUp(Document):
	def validate(self):
		self.fill_from_related_records()
		if self.next_follow_up_on and getdate(self.next_follow_up_on) < getdate(self.follow_up_date):
			frappe.throw(_("Next follow up cannot be before this follow up."))
		if not self.next_follow_up_on and self.outcome not in CLOSING_OUTCOMES:
			# Planned automatically from the board's follow-up interval, nobody has to type it.
			board = self.get_board()
			if board:
				from business_control_center.engine.activity import plan_next_follow_up

				self.next_follow_up_on = plan_next_follow_up(board, self.follow_up_date)

	def fill_from_related_records(self):
		if self.process_tracker:
			quotation, opportunity, party = frappe.db.get_value(
				"Process Tracker", self.process_tracker, ["quotation", "opportunity", "party_name"]
			)
			self.quotation = self.quotation or quotation
			self.opportunity = self.opportunity or opportunity
			self.party_name = self.party_name or party
		if self.quotation:
			customer_name, contact = frappe.db.get_value("Quotation", self.quotation, ["customer_name", "contact_person"])
			self.party_name = self.party_name or customer_name
			self.contact = self.contact or contact
		if self.opportunity and not self.contact:
			self.contact = frappe.db.get_value("Opportunity", self.opportunity, "contact_person")
		self.done_by = self.done_by or frappe.session.user

	def get_board(self):
		if self.process_tracker:
			return frappe.get_cached_doc(
				"Control Board", frappe.db.get_value("Process Tracker", self.process_tracker, "board")
			)
		return None

	def on_update(self):
		"""Carry the outcome and next follow up date onto the tracked item."""
		from business_control_center.engine import activity, resolver

		name = self.process_tracker
		if not name:
			for board in frappe.get_all("Control Board", filters={"enabled": 1}, pluck="name"):
				name = resolver.resolve(self, board)
				if name:
					break
		if not name:
			return
		if self.process_tracker != name:
			self.db_set("process_tracker", name, update_modified=False)
		tracker = frappe.get_doc("Process Tracker", name)
		board = frappe.get_cached_doc("Control Board", tracker.board)
		activity.record_touch(
			tracker,
			board,
			next_date=self.next_follow_up_on,
			outcome=self.outcome,
			contact_date=self.follow_up_date,
		)
		tracker.follow_up_count = frappe.db.count("Sales Follow Up", {"process_tracker": name})
		tracker.save(ignore_permissions=True)
