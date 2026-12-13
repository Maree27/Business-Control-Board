"""Install / migrate hooks: custom fields and the default Sales Process board.

Nothing in ERPNext core is modified. Custom fields are regular Custom Field
records, the same as adding a field through Customize Form.
"""

from __future__ import annotations

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

TRACKED_DOCTYPES = (
	"Lead",
	"Opportunity",
	"Quotation",
	"Supplier Quotation",
	"Request for Quotation",
	"Sales Order",
)

SALES_BOARD = "Sales Process"


def get_custom_fields():
	field = {
		"fieldname": "process_tracker",
		"label": "Process Tracker",
		"fieldtype": "Link",
		"options": "Process Tracker",
		"insert_after": "naming_series",
		"read_only": 1,
		"no_copy": 1,
		"allow_on_submit": 1,
		"ignore_user_permissions": 1,
		"print_hide": 1,
		"report_hide": 0,
		"search_index": 1,
	}
	return {dt: [dict(field)] for dt in TRACKED_DOCTYPES}


def after_install():
	create_custom_fields(get_custom_fields(), ignore_validate=True)
	setup_settings()
	create_sales_board()
	create_survey_templates()
	frappe.db.commit()


def after_migrate():
	create_custom_fields(get_custom_fields(), ignore_validate=True)
	if not frappe.db.exists("Control Board", SALES_BOARD):
		create_sales_board()
	else:
		add_missing_default_rules(SALES_BOARD)
	if not frappe.db.count("Survey Template"):
		create_survey_templates()
	ensure_settings_defaults()
	from business_control_center.engine.automation import clear_rule_cache

	clear_rule_cache()


def before_uninstall():
	for dt in TRACKED_DOCTYPES:
		name = frappe.db.get_value("Custom Field", {"dt": dt, "fieldname": "process_tracker"})
		if name:
			frappe.delete_doc("Custom Field", name, ignore_permissions=True)


SETTINGS_DEFAULTS = {
	"enable_alerts": 1,
	"enable_escalation": 1,
	"daily_digest": 1,
	"auto_create_engineering_review": 1,
	"auto_create_quotation": 1,
	"default_markup_percent": 25,
}


def ensure_settings_defaults():
	"""Give settings added in a later version their default value on existing sites."""
	for field, value in SETTINGS_DEFAULTS.items():
		stored = frappe.db.sql(
			"select value from `tabSingles` where doctype='Business Control Settings' and field=%s", field
		)
		if not stored:
			frappe.db.set_single_value("Business Control Settings", field, value)


def setup_settings():
	settings = frappe.get_single("Business Control Settings")
	settings.enable_alerts = 1
	settings.enable_escalation = 1
	settings.daily_digest = 1
	settings.weekend_days = settings.weekend_days or "Saturday\nSunday"
	settings.auto_create_engineering_review = 1
	settings.auto_create_quotation = 1
	settings.default_markup_percent = settings.default_markup_percent or 25
	settings.save(ignore_permissions=True)


SALES_STAGES = [
	{
		"stage_name": "Customer Request",
		"sla_days": 1,
		"quick_create_doctype": "Opportunity",
		"action_hint": "Qualify the request, record the customer requirements and decide if a site survey is needed.",
		"color": "#7c8ea3",
	},
	{
		"stage_name": "Site Survey",
		"sla_days": 3,
		"is_skippable": 1,
		"quick_create_doctype": "Site Survey",
		"action_hint": "Schedule and complete the site survey. Mark it Completed (or Not Required) to move on.",
		"color": "#5e9ed6",
	},
	{
		"stage_name": "Engineering",
		"sla_days": 3,
		"is_skippable": 1,
		"quick_create_doctype": "Engineering Review",
		"action_hint": "Design the solution and list the items. Tick 'Needs Supplier Quote' on items to buy.",
		"color": "#4f7fd9",
	},
	{
		"stage_name": "Supplier Quotation",
		"sla_days": 5,
		"is_skippable": 1,
		"quick_create_doctype": "Request for Quotation",
		"action_hint": "Send the Request for Quotation and record the Supplier Quotations received.",
		"color": "#8a63d2",
	},
	{
		"stage_name": "Proposal Preparation",
		"sla_days": 3,
		"quick_create_doctype": "Quotation",
		"action_hint": "Prepare the Quotation for the customer and submit it once approved.",
		"color": "#c96bb3",
	},
	{
		"stage_name": "Proposal Submission",
		"sla_days": 1,
		"action_hint": "Email the submitted Quotation to the customer (from the Quotation form) or log a Follow Up.",
		"color": "#e0884f",
	},
	{
		"stage_name": "Follow Up",
		"sla_days": 3,
		"use_next_follow_up_date": 1,
		"quick_create_doctype": "Sales Follow Up",
		"action_hint": "Contact the customer and log each Follow Up with its outcome and next date.",
		"color": "#d9a43b",
	},
	{
		"stage_name": "Negotiation",
		"sla_days": 5,
		"quick_create_doctype": "Sales Follow Up",
		"action_hint": "Agree price and terms. Amend the Quotation if needed. Create the Sales Order on PO receipt.",
		"color": "#5aa469",
	},
	{
		"stage_name": "Order Confirmation",
		"sla_days": 0,
		"is_final": 1,
		"quick_create_doctype": "Sales Order",
		"action_hint": "Purchase Order received and Sales Order submitted.",
		"color": "#2f8f4e",
	},
]

SALES_RULES = [
	# Customer Request
	{"reference_doctype": "Lead", "event": "After Insert", "action": "Create Tracker",
	 "target_stage": "Customer Request", "responsible_field": "lead_owner",
	 "description": "A new Lead starts a tracked sales request."},
	{"reference_doctype": "Opportunity", "event": "After Insert", "action": "Create Tracker",
	 "target_stage": "Customer Request", "responsible_field": "opportunity_owner",
	 "description": "A new Opportunity starts (or joins its Lead's) sales request."},
	# Site Survey
	{"reference_doctype": "Site Survey", "event": "After Insert", "action": "Move to Stage",
	 "target_stage": "Site Survey", "responsible_field": "surveyor"},
	{"reference_doctype": "Site Survey", "event": "On Change", "action": "Move to Stage",
	 "target_stage": "Engineering", "condition": 'doc.status in ("Completed", "Not Required")',
	 "description": "Completed survey hands over to engineering."},
	# Engineering
	{"reference_doctype": "Engineering Review", "event": "After Insert", "action": "Move to Stage",
	 "target_stage": "Engineering", "responsible_field": "engineer"},
	{"reference_doctype": "Engineering Review", "event": "On Change", "action": "Move to Stage",
	 "target_stage": "Supplier Quotation",
	 "condition": 'doc.status == "Completed" and doc.requires_supplier_quotation'},
	{"reference_doctype": "Engineering Review", "event": "On Change", "action": "Move to Stage",
	 "target_stage": "Proposal Preparation",
	 "condition": 'doc.status == "Completed" and not doc.requires_supplier_quotation'},
	# Supplier quotation
	{"reference_doctype": "Request for Quotation", "event": "After Insert", "action": "Move to Stage",
	 "target_stage": "Supplier Quotation"},
	{"reference_doctype": "Supplier Quotation", "event": "After Insert", "action": "Move to Stage",
	 "target_stage": "Supplier Quotation"},
	{"reference_doctype": "Supplier Quotation", "event": "On Submit", "action": "Move to Stage",
	 "target_stage": "Proposal Preparation",
	 "description": "First submitted supplier quotation releases the proposal."},
	# Proposal
	{"reference_doctype": "Quotation", "event": "After Insert", "action": "Move to Stage",
	 "target_stage": "Proposal Preparation", "responsible_field": "owner", "create_if_missing": 1,
	 "description": "Quotation drafts are proposal preparation. Quotations made without an Opportunity are tracked too."},
	{"reference_doctype": "Quotation", "event": "After Insert", "action": "Move to Stage",
	 "target_stage": "Negotiation", "condition": "doc.amended_from",
	 "description": "A revised Quotation during follow up means negotiation."},
	{"reference_doctype": "Quotation", "event": "On Submit", "action": "Move to Stage",
	 "target_stage": "Proposal Submission"},
	{"reference_doctype": "Communication", "event": "After Insert", "action": "Move to Stage",
	 "target_stage": "Follow Up",
	 "condition": 'doc.reference_doctype == "Quotation" and doc.sent_or_received == "Sent"',
	 "description": "Emailing the Quotation to the customer starts the follow up clock."},
	{"reference_doctype": "Communication", "event": "After Insert", "action": "Link Only",
	 "condition": 'doc.communication_type == "Communication"',
	 "description": "Emails and calls on a Lead, Opportunity or Quotation count as activity; outgoing ones count as a follow up."},
	{"reference_doctype": "Comment", "event": "After Insert", "action": "Link Only",
	 "condition": 'doc.comment_type == "Comment" and doc.reference_doctype in ("Lead", "Opportunity", "Quotation")',
	 "description": "A note written on the deal counts as a follow up."},
	{"reference_doctype": "Customer", "event": "After Insert", "action": "Link Only",
	 "description": "When a Lead becomes a Customer, the tracked item picks up the customer."},
	# Follow up and negotiation
	{"reference_doctype": "Sales Follow Up", "event": "After Insert", "action": "Move to Stage",
	 "target_stage": "Follow Up"},
	{"reference_doctype": "Sales Follow Up", "event": "After Insert", "action": "Move to Stage",
	 "target_stage": "Negotiation",
	 "condition": 'doc.outcome in ("Negotiation", "Needs Revision", "Verbal Approval")'},
	{"reference_doctype": "Sales Follow Up", "event": "After Insert", "action": "Mark Lost",
	 "condition": 'doc.outcome == "Lost"'},
	# Order confirmation (PO received)
	{"reference_doctype": "Sales Order", "event": "On Submit", "action": "Move to Stage",
	 "target_stage": "Order Confirmation", "allow_backward": 0,
	 "description": "Submitted Sales Order (customer PO) closes the item as Won."},
	# Lost
	{"reference_doctype": "Opportunity", "event": "On Change", "action": "Mark Lost",
	 "condition": 'doc.status == "Lost"'},
	{"reference_doctype": "Quotation", "event": "On Change", "action": "Mark Lost",
	 "condition": 'doc.status == "Lost"'},
]


def _rule_key(rule):
	return (
		rule.get("reference_doctype"),
		rule.get("event"),
		rule.get("action"),
		rule.get("target_stage") or "",
		(rule.get("condition") or "").strip(),
	)


def add_missing_default_rules(name: str = SALES_BOARD):
	"""Rules added in a later version of the app are appended to an existing board on migrate.
	Rules the user changed or disabled are left alone (only exact new ones are added)."""
	board = frappe.get_doc("Control Board", name)
	existing = {_rule_key(r.as_dict()) for r in board.rules}
	added = False
	for rule in SALES_RULES:
		if _rule_key(rule) not in existing and frappe.db.exists("DocType", rule["reference_doctype"]):
			board.append("rules", dict(enabled=1, **rule))
			added = True
	if added:
		board.save(ignore_permissions=True)


def create_sales_board(name: str = SALES_BOARD):
	if frappe.db.exists("Control Board", name):
		return frappe.get_doc("Control Board", name)
	company = frappe.defaults.get_global_default("company")
	board = frappe.get_doc(
		{
			"doctype": "Control Board",
			"board_name": name,
			"board_type": "Sales",
			"enabled": 1,
			"company": company,
			"description": "From the customer request to the purchase order.",
			"warning_threshold": 70,
			"stalled_after_days": 5,
			"use_employee_hierarchy": 1,
			"follow_up_interval_days": 3,
			"assign_todo": 1,
			"notify_on_stage_change": 1,
			"send_email_alerts": 1,
			"stages": SALES_STAGES,
			"rules": [dict(enabled=1, **rule) for rule in SALES_RULES],
		}
	)
	board.insert(ignore_permissions=True)
	return board


SURVEY_TEMPLATES = {
	"CCTV": {
		"questions": [
			("Number of areas / zones to cover", 1),
			("Indoor or outdoor cameras", 1),
			("Ceiling / mounting height (m)", 1),
			("Existing network and switch available", 0),
			("Power available near camera points", 1),
			("Recording days required", 1),
			("Cable route (tray, conduit, ceiling)", 1),
		],
		"items": [
			("Device", "IP camera (dome / bullet)", "e.g. 4MP, IR 30m, IP67"),
			("Equipment", "NVR / recorder", "channels, storage TB"),
			("Equipment", "PoE switch", "ports, PoE budget"),
			("Cable", "Network cable (m)", "Cat6 UTP / outdoor FTP"),
			("Accessory", "Junction boxes, conduit, connectors", ""),
			("Labour", "Installation and configuration", "days / technicians"),
		],
	},
	"Access Control": {
		"questions": [
			("Number of doors", 1),
			("Door type (glass, wood, metal)", 1),
			("Lock type required (magnetic, strike)", 1),
			("Credential type (card, PIN, biometric)", 1),
			("Fire alarm integration needed", 0),
			("Cable route", 1),
		],
		"items": [
			("Device", "Reader", "card / biometric"),
			("Equipment", "Door controller", "doors per controller"),
			("Device", "Electric lock", "magnetic 600lb / strike"),
			("Accessory", "Exit button, door contact, power supply", ""),
			("Cable", "Control cable (m)", "e.g. 8 core shielded"),
			("Labour", "Installation and configuration", ""),
		],
	},
	"Structured Cabling": {
		"questions": [
			("Number of data points", 1),
			("Rack location and space", 1),
			("Cable category required", 1),
			("Ceiling / floor access", 1),
			("Distance from rack to farthest point (m)", 1),
		],
		"items": [
			("Cable", "Network cable (m)", "Cat6 / Cat6A"),
			("Accessory", "Faceplates and keystone jacks", ""),
			("Equipment", "Patch panel and rack", "U size"),
			("Accessory", "Cable tray / conduit (m)", ""),
			("Labour", "Installation, termination and testing", ""),
		],
	},
}


def create_survey_templates():
	for name, data in SURVEY_TEMPLATES.items():
		if frappe.db.exists("Survey Template", name):
			continue
		frappe.get_doc(
			{
				"doctype": "Survey Template",
				"template_name": name,
				"solution_type": name,
				"enabled": 1,
				"questions": [{"question": q, "is_mandatory": m} for q, m in data["questions"]],
				"items": [
					{"category": c, "description": d, "specification": spec, "qty": 1} for c, d, spec in data["items"]
				],
			}
		).insert(ignore_permissions=True)
