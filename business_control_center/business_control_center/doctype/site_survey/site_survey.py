# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from business_control_center.business_control_center.doctype.survey_template.survey_template import (
	get_template_rows,
)


class SiteSurvey(Document):
	def before_insert(self):
		if self.survey_template and not self.questions and not self.items:
			self.apply_template()

	def validate(self):
		if self.site_address and not self.address_display:
			from frappe.contacts.doctype.address.address import get_address_display

			self.address_display = get_address_display(self.site_address)
		if self.status == "Completed":
			missing = [q.question for q in self.questions if q.is_mandatory and not (q.answer or "").strip()]
			if missing:
				frappe.throw(
					_("Answer the mandatory checklist questions before completing the survey: {0}").format(
						", ".join(missing)
					)
				)
			if not self.completed_on:
				self.completed_on = now_datetime()
		self.title = self.party_name or self.opportunity or self.name

	def apply_template(self):
		rows = get_template_rows(self.survey_template)
		for q in rows["questions"]:
			self.append("questions", q)
		for item in rows["items"]:
			self.append("items", item)


@frappe.whitelist()
def make_engineering_review(source_name):
	"""Engineering Review pre-filled with everything the technician recorded on site."""
	survey = frappe.get_doc("Site Survey", source_name)
	survey.check_permission("read")
	review = frappe.new_doc("Engineering Review")
	review.opportunity = survey.opportunity
	review.party_name = survey.party_name
	review.site_survey = survey.name
	review.process_tracker = survey.process_tracker
	for row in survey.items:
		review.append(
			"items",
			{
				"category": row.category,
				"item_code": row.item_code,
				"description": row.description or row.specification,
				"specification": row.specification,
				"location": row.location,
				"qty": row.qty,
				"uom": row.uom,
			},
		)
	if survey.findings or survey.customer_requirements:
		review.solution_summary = (survey.customer_requirements or "") + (survey.findings or "")
	return review
