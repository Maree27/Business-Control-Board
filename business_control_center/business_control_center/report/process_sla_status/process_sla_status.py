# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

import frappe
from frappe import _


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = get_columns()
	data = get_data(filters)
	chart = get_chart(data)
	summary = get_summary(data)
	return columns, data, None, chart, summary


def get_columns():
	return [
		{"fieldname": "name", "label": _("Item"), "fieldtype": "Link", "options": "Process Tracker", "width": 130},
		{"fieldname": "title", "label": _("Title"), "fieldtype": "Data", "width": 220},
		{"fieldname": "current_stage", "label": _("Stage"), "fieldtype": "Data", "width": 150},
		{"fieldname": "sla_status", "label": _("SLA"), "fieldtype": "Data", "width": 100},
		{"fieldname": "responsible", "label": _("Responsible"), "fieldtype": "Link", "options": "User", "width": 160},
		{"fieldname": "stage_started_on", "label": _("In Stage Since"), "fieldtype": "Datetime", "width": 150},
		{"fieldname": "stage_due_on", "label": _("Due"), "fieldtype": "Datetime", "width": 150},
		{"fieldname": "sla_elapsed_percent", "label": _("SLA Used %"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "days_overdue", "label": _("Days Overdue"), "fieldtype": "Float", "precision": 1, "width": 100},
		{"fieldname": "is_blocked", "label": _("Blocked"), "fieldtype": "Check", "width": 70},
		{"fieldname": "is_stalled", "label": _("No Activity"), "fieldtype": "Check", "width": 80},
		{"fieldname": "escalation_level", "label": _("Escalation"), "fieldtype": "Int", "width": 80},
		{"fieldname": "customer", "label": _("Customer"), "fieldtype": "Link", "options": "Customer", "width": 150},
		{"fieldname": "opportunity", "label": _("Opportunity"), "fieldtype": "Link", "options": "Opportunity", "width": 140},
		{"fieldname": "quotation", "label": _("Quotation"), "fieldtype": "Link", "options": "Quotation", "width": 140},
		{"fieldname": "expected_value", "label": _("Value"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 80},
	]


def get_data(filters):
	conditions = {}
	for key in ("board", "current_stage", "responsible", "sla_status", "customer"):
		if filters.get(key):
			conditions[key] = filters[key]
	conditions["status"] = filters.get("status") or ("in", ("Open", "On Hold"))
	if filters.get("blocked_only"):
		conditions["is_blocked"] = 1
	return frappe.get_list(
		"Process Tracker",
		filters=conditions,
		fields=[c["fieldname"] for c in get_columns()] + ["stage_index"],
		order_by="days_overdue desc, stage_due_on asc",
		limit_page_length=0,
	)


def get_chart(data):
	order = ["On Track", "Due Soon", "Overdue", "No SLA"]
	counts = {k: 0 for k in order}
	for row in data:
		if row.sla_status in counts:
			counts[row.sla_status] += 1
	return {
		"data": {"labels": [_(k) for k in order], "datasets": [{"name": _("Items"), "values": [counts[k] for k in order]}]},
		"type": "donut",
		"colors": ["#2f9d58", "#e5b200", "#e03636", "#a0aab4"],
		"height": 220,
	}


def get_summary(data):
	return [
		{"label": _("Open"), "value": len(data), "indicator": "Blue"},
		{"label": _("Due Soon"), "value": len([d for d in data if d.sla_status == "Due Soon"]), "indicator": "Orange"},
		{"label": _("Overdue"), "value": len([d for d in data if d.sla_status == "Overdue"]), "indicator": "Red"},
		{"label": _("Blocked"), "value": len([d for d in data if d.is_blocked]), "indicator": "Red"},
	]
