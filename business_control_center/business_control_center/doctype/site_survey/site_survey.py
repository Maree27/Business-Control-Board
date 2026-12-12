# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime


class SiteSurvey(Document):
	def validate(self):
		if self.site_address and not self.address_display:
			from frappe.contacts.doctype.address.address import get_address_display

			self.address_display = get_address_display(self.site_address)
		if self.status == "Completed" and not self.completed_on:
			self.completed_on = now_datetime()
		self.title = self.party_name or self.opportunity or self.name


@frappe.whitelist()
def make_engineering_review(source_name):
	survey = frappe.get_doc("Site Survey", source_name)
	survey.check_permission("read")
	review = frappe.new_doc("Engineering Review")
	review.opportunity = survey.opportunity
	review.party_name = survey.party_name
	review.site_survey = survey.name
	review.process_tracker = survey.process_tracker
	return review
