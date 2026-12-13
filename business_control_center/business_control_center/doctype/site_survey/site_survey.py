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
		self.fill_from_opportunity()
		self.survey_date = self.survey_date or frappe.utils.nowdate()
		self.surveyor = self.surveyor or frappe.session.user
		if not self.survey_template:
			self.survey_template = guess_template(self.opportunity)
		if self.survey_template and not self.questions and not self.items:
			self.apply_template()

	def fill_from_opportunity(self):
		"""Address, contact and phone come from the Opportunity, nobody retypes them."""
		if not self.opportunity:
			return
		opp = frappe.db.get_value(
			"Opportunity",
			self.opportunity,
			["customer_name", "customer_address", "contact_person", "contact_mobile", "phone"],
			as_dict=True,
		) or {}
		self.party_name = self.party_name or opp.get("customer_name")
		self.site_address = self.site_address or opp.get("customer_address")
		self.site_contact = self.site_contact or opp.get("contact_person")
		self.contact_phone = self.contact_phone or opp.get("contact_mobile") or opp.get("phone")

	def on_update(self):
		previous = self.get_doc_before_save()
		just_completed = self.status == "Completed" and (previous is None or previous.status != "Completed")
		if just_completed and frappe.db.get_single_value("Business Control Settings", "auto_create_engineering_review"):
			if not frappe.db.exists("Engineering Review", {"site_survey": self.name}):
				review = make_engineering_review(self.name)
				review.insert(ignore_permissions=True)
				frappe.msgprint(
					_("Engineering Review {0} was created with the survey items.").format(
						frappe.utils.get_link_to_form("Engineering Review", review.name)
					),
					alert=True,
				)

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
def get_survey_defaults(opportunity=None):
	"""Values shown on a new survey form straight away, before it is saved."""
	survey = frappe.new_doc("Site Survey")
	survey.opportunity = opportunity
	survey.fill_from_opportunity()
	survey.survey_template = guess_template(opportunity)
	values = {
		f: survey.get(f)
		for f in ("party_name", "site_address", "site_contact", "contact_phone", "survey_template")
		if survey.get(f)
	}
	if survey.site_address:
		from frappe.contacts.doctype.address.address import get_address_display

		values["address_display"] = get_address_display(survey.site_address)
	return values


def guess_template(opportunity):
	"""Pick the Survey Template whose solution type matches the Opportunity type or item groups."""
	templates = frappe.get_all("Survey Template", filters={"enabled": 1}, fields=["name", "solution_type"])
	if len(templates) == 1:
		return templates[0].name
	if not opportunity or not templates:
		return None
	opp = frappe.get_doc("Opportunity", opportunity)
	words = " ".join(
		filter(None, [opp.get("opportunity_type")] + [i.get("item_group") or "" for i in opp.get("items") or []])
	).lower()
	for t in templates:
		if t.solution_type and t.solution_type.lower() in words:
			return t.name
	return None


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
