# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

ITEM_FIELDS = ("category", "item_code", "description", "location", "qty", "uom", "specification", "notes")


class SurveyTemplate(Document):
	pass


@frappe.whitelist()
def get_template_rows(template):
	"""Checklist questions and typical items of a template, for filling a Site Survey."""
	doc = frappe.get_doc("Survey Template", template)
	doc.check_permission("read")
	return {
		"questions": [{"question": q.question, "is_mandatory": q.is_mandatory} for q in doc.questions],
		"items": [{f: row.get(f) for f in ITEM_FIELDS} for row in doc.items],
	}
