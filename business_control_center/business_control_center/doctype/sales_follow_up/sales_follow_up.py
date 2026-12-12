# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

CLOSING_OUTCOMES = ("Lost", "Verbal Approval")


class SalesFollowUp(Document):
	def validate(self):
		if self.next_follow_up_on and getdate(self.next_follow_up_on) < getdate(self.follow_up_date):
			frappe.throw(_("Next follow up cannot be before this follow up."))
		if not self.next_follow_up_on and self.outcome not in CLOSING_OUTCOMES:
			frappe.throw(_("Set the next follow up date, so this opportunity always has a next step."))
		if self.process_tracker and not (self.quotation or self.opportunity):
			quotation, opportunity, party = frappe.db.get_value(
				"Process Tracker", self.process_tracker, ["quotation", "opportunity", "party_name"]
			)
			self.quotation = self.quotation or quotation
			self.opportunity = self.opportunity or opportunity
			self.party_name = self.party_name or party
		if self.quotation and not self.party_name:
			self.party_name = frappe.db.get_value("Quotation", self.quotation, "customer_name")

	def on_update(self):
		"""Carry the next follow up date onto the tracked item so its deadline follows it."""
		from business_control_center.engine import resolver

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
		tracker.next_follow_up_on = self.next_follow_up_on
		tracker.last_follow_up_on = max(
			getdate(self.follow_up_date), getdate(tracker.last_follow_up_on or self.follow_up_date)
		)
		tracker.follow_up_count = frappe.db.count("Sales Follow Up", {"process_tracker": name})
		tracker.follow_up_missed = 0
		tracker.missed_follow_up_alert_sent = 0
		tracker.last_activity_on = frappe.utils.now_datetime()
		tracker.is_stalled = 0
		tracker.save(ignore_permissions=True)
