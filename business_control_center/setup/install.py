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
	frappe.db.commit()


def after_migrate():
	create_custom_fields(get_custom_fields(), ignore_validate=True)
	if not frappe.db.exists("Control Board", SALES_BOARD):
		create_sales_board()
	from business_control_center.engine.automation import clear_rule_cache

	clear_rule_cache()


def before_uninstall():
	for dt in TRACKED_DOCTYPES:
		name = frappe.db.get_value("Custom Field", {"dt": dt, "fieldname": "process_tracker"})
		if name:
			frappe.delete_doc("Custom Field", name, ignore_permissions=True)


def setup_settings():
	settings = frappe.get_single("Business Control Settings")
	settings.enable_alerts = 1
	settings.enable_escalation = 1
	settings.daily_digest = 1
	settings.weekend_days = settings.weekend_days or "Saturday\nSunday"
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
			"assign_todo": 1,
			"notify_on_stage_change": 1,
			"send_email_alerts": 1,
			"stages": SALES_STAGES,
			"rules": [dict(enabled=1, **rule) for rule in SALES_RULES],
		}
	)
	board.insert(ignore_permissions=True)
	return board
