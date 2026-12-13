app_name = "business_control_center"
app_title = "Business Control Center"
app_publisher = "Business Control Center Contributors"
app_description = "Business Process Control Center for ERPNext: stage boards, SLA rules, alerts and escalation"
app_email = "support@example.com"
app_license = "mit"
required_apps = ["frappe/erpnext"]


# Show the item's stage, deadline and a link to the board on the ERPNext forms it follows.
doctype_js = {
	"Lead": "public/js/erpnext_forms.js",
	"Opportunity": "public/js/erpnext_forms.js",
	"Quotation": "public/js/erpnext_forms.js",
	"Supplier Quotation": "public/js/erpnext_forms.js",
	"Request for Quotation": "public/js/erpnext_forms.js",
	"Sales Order": "public/js/erpnext_forms.js",
}

# Install
after_install = "business_control_center.setup.install.after_install"
after_migrate = "business_control_center.setup.install.after_migrate"
before_uninstall = "business_control_center.setup.install.before_uninstall"

# Rule engine: one generic handler. It exits immediately for doctypes without rules.
_handler = "business_control_center.engine.automation.handle_event"
doc_events = {
	"*": {
		"after_insert": _handler,
		"on_update": _handler,
		"on_submit": _handler,
		"on_cancel": _handler,
		"on_change": _handler,
	},
	"Supplier Quotation": {
		"on_submit": "business_control_center.business_control_center.doctype.engineering_review.engineering_review.apply_supplier_prices",
	},
	"Holiday List": {
		"on_update": "business_control_center.engine.sla.clear_holiday_cache",
	},
}

scheduler_events = {
	"cron": {
		"*/15 * * * *": ["business_control_center.engine.scheduler.update_sla_and_alerts"],
		"0 7 * * *": ["business_control_center.engine.scheduler.send_daily_digest"],
	},
}

# Other apps can teach the engine how to find the tracked item for their doctypes:
# process_tracker_resolvers = {"My DocType": ["my_app.module.find_tracker"]}

# Custom fields for "process_tracker" are created on install, not exported as fixtures,
# so the app does not overwrite customisations made on site.

export_python_type_annotations = True
