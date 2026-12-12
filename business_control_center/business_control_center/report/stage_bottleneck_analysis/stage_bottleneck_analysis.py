# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

"""Where do items wait? Per stage: throughput, average time, late share and current load."""

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, getdate, nowdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.board:
		filters.board = frappe.db.get_value("Control Board", {"enabled": 1}, "name", order_by="creation asc")
	if not filters.board:
		return get_columns(), []
	filters.from_date = getdate(filters.from_date or add_months(nowdate(), -3))
	filters.to_date = getdate(filters.to_date or nowdate())
	data = get_data(filters)
	return get_columns(), data, None, get_chart(data)


def get_columns():
	return [
		{"fieldname": "stage", "label": _("Stage"), "fieldtype": "Data", "width": 170},
		{"fieldname": "sla_days", "label": _("SLA (Days)"), "fieldtype": "Float", "precision": 1, "width": 90},
		{"fieldname": "completed", "label": _("Passed Through"), "fieldtype": "Int", "width": 110},
		{"fieldname": "avg_days", "label": _("Avg Days"), "fieldtype": "Float", "precision": 2, "width": 90},
		{"fieldname": "max_days", "label": _("Max Days"), "fieldtype": "Float", "precision": 2, "width": 90},
		{"fieldname": "late", "label": _("Late"), "fieldtype": "Int", "width": 70},
		{"fieldname": "late_percent", "label": _("Late %"), "fieldtype": "Percent", "width": 80},
		{"fieldname": "skipped", "label": _("Skipped"), "fieldtype": "Int", "width": 80},
		{"fieldname": "current_wip", "label": _("Open Now"), "fieldtype": "Int", "width": 90},
		{"fieldname": "current_overdue", "label": _("Overdue Now"), "fieldtype": "Int", "width": 100},
		{"fieldname": "current_blocked", "label": _("Blocked Now"), "fieldtype": "Int", "width": 100},
		{"fieldname": "bottleneck", "label": _("Bottleneck"), "fieldtype": "Data", "width": 260},
	]


def get_data(filters):
	board = frappe.get_doc("Control Board", filters.board)
	logs = frappe.db.sql(
		"""
		select log.stage, log.result, log.business_days_taken
		from `tabProcess Stage Log` log
		inner join `tabProcess Tracker` pt on pt.name = log.parent and log.parenttype = 'Process Tracker'
		where pt.board = %(board)s and date(log.entered_on) between %(from_date)s and %(to_date)s
		""",
		filters,
		as_dict=True,
	)
	current = frappe.get_all(
		"Process Tracker",
		filters={"board": board.name, "status": ("in", ("Open", "On Hold"))},
		fields=["current_stage", "sla_status", "is_blocked"],
	)

	rows = []
	for stage in board.stages:
		stage_logs = [l for l in logs if l.stage == stage.stage_name]
		done = [l for l in stage_logs if l.result in ("On Time", "Late")]
		late = [l for l in done if l.result == "Late"]
		days = [flt(l.business_days_taken) for l in done]
		wip = [c for c in current if c.current_stage == stage.stage_name]
		overdue = [c for c in wip if c.sla_status == "Overdue"]
		avg = sum(days) / len(days) if days else 0
		reasons = []
		if stage.sla_days and avg > flt(stage.sla_days):
			reasons.append(_("avg time above SLA"))
		if done and len(late) / len(done) >= 0.3:
			reasons.append(_("{0}% late").format(round(len(late) / len(done) * 100)))
		if cint(stage.wip_limit) and len(wip) > cint(stage.wip_limit):
			reasons.append(_("over WIP limit"))
		if len(wip) >= 3 and len(overdue) / len(wip) >= 0.5:
			reasons.append(_("most open items overdue"))
		rows.append(
			{
				"stage": stage.stage_name,
				"sla_days": flt(stage.sla_days),
				"completed": len(done),
				"avg_days": round(avg, 2),
				"max_days": max(days) if days else 0,
				"late": len(late),
				"late_percent": round(len(late) / len(done) * 100, 1) if done else 0,
				"skipped": len([l for l in stage_logs if l.result == "Skipped"]),
				"current_wip": len(wip),
				"current_overdue": len(overdue),
				"current_blocked": len([c for c in wip if c.is_blocked]),
				"bottleneck": ", ".join(reasons),
			}
		)
	return rows


def get_chart(data):
	return {
		"data": {
			"labels": [d["stage"] for d in data],
			"datasets": [
				{"name": _("Avg Days"), "values": [d["avg_days"] for d in data]},
				{"name": _("SLA (Days)"), "values": [d["sla_days"] for d in data]},
			],
		},
		"type": "bar",
		"colors": ["#5e9ed6", "#d1d8dd"],
		"height": 260,
	}
