# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import flt

from business_control_center.engine import notifications, sla
from business_control_center.engine import tracker as engine


class ProcessTracker(Document):
	def validate(self):
		board = frappe.get_cached_doc("Control Board", self.board)
		if not self.current_stage:
			# Created by hand from the form or by data import: start at the first stage.
			engine._enter_stage(self, board, board.stages[0], triggered_by="Created manually")
		if not self.title:
			self.title = engine.build_title(self)
		if not self.manager:
			self.manager = notifications.get_manager(board, self.responsible)
		if board.high_value_amount and flt(self.expected_value) >= flt(board.high_value_amount):
			if self.priority in (None, "", "Low", "Medium"):
				self.priority = "High"
		sla.evaluate(self, board)

	def on_update(self):
		board = frappe.get_cached_doc("Control Board", self.board)
		notifications.sync_assignment(self, board)
		if self.flags.stage_changed and board.notify_on_stage_change and self.responsible:
			if self.responsible != frappe.session.user and self.status == "Open":
				notifications.notify(
					board,
					[self.responsible],
					frappe._("{0} moved to {1}").format(self.title, self.current_stage),
					frappe._("{0} is now in stage <b>{1}</b> and assigned to you.").format(
						self.title, self.current_stage
					),
					self,
					email=False,
				)
		self.flags.stage_changed = False
		frappe.publish_realtime(
			"bcc_board_update", {"board": self.board, "name": self.name}, after_commit=True
		)
