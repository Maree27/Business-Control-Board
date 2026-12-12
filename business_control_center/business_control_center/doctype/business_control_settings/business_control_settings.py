# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

from frappe.model.document import Document


class BusinessControlSettings(Document):
	def on_update(self):
		from business_control_center.engine.sla import clear_holiday_cache

		clear_holiday_cache()
