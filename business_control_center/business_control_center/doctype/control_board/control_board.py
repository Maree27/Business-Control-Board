# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class ControlBoard(Document):
	def validate(self):
		self.validate_stages()
		self.validate_rules()

	def validate_stages(self):
		if not self.stages:
			frappe.throw(_("Add at least one stage."))
		seen = set()
		for stage in self.stages:
			stage.stage_name = (stage.stage_name or "").strip()
			key = stage.stage_name.lower()
			if key in seen:
				frappe.throw(_("Stage {0} is listed twice.").format(frappe.bold(stage.stage_name)))
			seen.add(key)
			if stage.sla_days and stage.sla_days < 0:
				frappe.throw(_("SLA days cannot be negative for stage {0}.").format(stage.stage_name))
		if len([s for s in self.stages if cint(s.is_final)]) > 1:
			frappe.throw(_("Only one stage can be the final (Won) stage."))

	def validate_rules(self):
		names = {s.stage_name for s in self.stages}
		for rule in self.rules:
			if rule.action in ("Move to Stage", "Create Tracker") and rule.target_stage not in names and not (
				rule.action == "Create Tracker" and not rule.target_stage
			):
				frappe.throw(
					_("Row {0}: target stage {1} is not a stage of this board.").format(
						rule.idx, frappe.bold(rule.target_stage or "")
					)
				)
			if rule.condition:
				try:
					compile(rule.condition, "<condition>", "eval")
				except SyntaxError as e:
					frappe.throw(_("Row {0}: the condition is not valid Python: {1}").format(rule.idx, e))
			if rule.responsible_field and not frappe.get_meta(rule.reference_doctype).has_field(
				rule.responsible_field
			) and rule.responsible_field not in ("owner", "modified_by"):
				frappe.throw(
					_("Row {0}: {1} has no field {2}.").format(
						rule.idx, rule.reference_doctype, frappe.bold(rule.responsible_field)
					)
				)

	def on_update(self):
		from business_control_center.engine.automation import clear_rule_cache
		from business_control_center.engine.sla import clear_holiday_cache

		clear_rule_cache()
		clear_holiday_cache()

	def on_trash(self):
		from business_control_center.engine.automation import clear_rule_cache

		if frappe.db.exists("Process Tracker", {"board": self.name}):
			frappe.throw(_("This board still has tracked items. Disable it instead of deleting it."))
		clear_rule_cache()

	def get_stage(self, stage_name):
		if not stage_name:
			return None
		for stage in self.stages:
			if stage.stage_name == stage_name:
				return stage
		return None
