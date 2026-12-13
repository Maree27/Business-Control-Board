# Copyright (c) 2026, Business Control Center Contributors
# For license information, please see license.txt

"""Who is following up and keeping commitments? One row per salesperson."""

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, flt, getdate, nowdate

TRACKED_REFERENCES = ("Lead", "Opportunity", "Quotation", "Process Tracker")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.from_date or add_days(nowdate(), -30))
	filters.to_date = getdate(filters.to_date or nowdate())
	data = get_data(filters)
	return get_columns(), data, None, get_chart(data), get_summary(data)


def get_columns():
	return [
		{"fieldname": "user", "label": _("Salesperson"), "fieldtype": "Link", "options": "User", "width": 180},
		{"fieldname": "score", "label": _("Discipline Score"), "fieldtype": "Percent", "width": 120},
		{"fieldname": "open_items", "label": _("Open Items"), "fieldtype": "Int", "width": 90},
		{"fieldname": "overdue", "label": _("Overdue Now"), "fieldtype": "Int", "width": 100},
		{"fieldname": "missed_follow_ups", "label": _("Missed Follow Ups"), "fieldtype": "Int", "width": 120},
		{"fieldname": "no_next_step", "label": _("No Next Follow Up"), "fieldtype": "Int", "width": 120},
		{"fieldname": "stalled", "label": _("No Activity"), "fieldtype": "Int", "width": 90},
		{"fieldname": "follow_ups", "label": _("Follow Ups Logged"), "fieldtype": "Int", "width": 120},
		{"fieldname": "emails", "label": _("Emails & Calls"), "fieldtype": "Int", "width": 110},
		{"fieldname": "notes", "label": _("Notes On Deals"), "fieldtype": "Int", "width": 110},
		{"fieldname": "quotations", "label": _("Quotations Made"), "fieldtype": "Int", "width": 110},
		{"fieldname": "on_time_percent", "label": _("Stages On Time"), "fieldtype": "Percent", "width": 110},
		{"fieldname": "avg_days_idle", "label": _("Avg Days Since Activity"), "fieldtype": "Float", "precision": 1, "width": 150},
		{"fieldname": "won", "label": _("Won"), "fieldtype": "Int", "width": 70},
		{"fieldname": "lost", "label": _("Lost"), "fieldtype": "Int", "width": 70},
		{"fieldname": "won_value", "label": _("Won Value"), "fieldtype": "Currency", "width": 120},
	]


def get_data(filters):
	board_filter = {"board": filters.board} if filters.board else {}
	period = (filters.from_date, filters.to_date)
	open_items = frappe.get_all(
		"Process Tracker",
		filters={**board_filter, "status": "Open"},
		fields=["responsible", "sla_status", "follow_up_missed", "is_stalled", "next_follow_up_on",
				"current_stage", "last_activity_on"],
	)
	closed = frappe.get_all(
		"Process Tracker",
		filters={**board_filter, "status": ("in", ("Won", "Lost")), "modified": ("between", period)},
		fields=["responsible", "status", "expected_value"],
	)
	follow_ups = frappe.get_all(
		"Sales Follow Up", filters={"follow_up_date": ("between", period)}, fields=["done_by", "owner"]
	)
	emails = frappe.get_all(
		"Communication",
		filters={
			"communication_type": "Communication",
			"reference_doctype": ("in", TRACKED_REFERENCES),
			"creation": ("between", period),
		},
		or_filters={"sent_or_received": "Sent", "communication_medium": ("in", ("Phone", "Meeting", "Chat"))},
		fields=["owner"],
	)
	notes = frappe.get_all(
		"Comment",
		filters={
			"comment_type": "Comment",
			"reference_doctype": ("in", TRACKED_REFERENCES),
			"creation": ("between", period),
		},
		fields=["owner"],
	)
	quotations = frappe.get_all(
		"Quotation", filters={"docstatus": ("<", 2), "creation": ("between", period)}, fields=["owner"]
	)
	logs = frappe.db.sql(
		"""
		select log.responsible, log.result
		from `tabProcess Stage Log` log
		inner join `tabProcess Tracker` pt on pt.name = log.parent and log.parenttype = 'Process Tracker'
		where log.result in ('On Time', 'Late') and date(log.exited_on) between %(from_date)s and %(to_date)s
		{board}
		""".format(board="and pt.board = %(board)s" if filters.board else ""),
		filters,
		as_dict=True,
	)

	users = {r.responsible for r in open_items + closed if r.responsible}
	users |= {f.done_by or f.owner for f in follow_ups}
	users |= {e.owner for e in emails} | {n.owner for n in notes}
	users |= {l.responsible for l in logs if l.responsible}
	users -= {None, "", "Administrator", "Guest"}

	today = getdate()
	rows = []
	for user in sorted(users):
		mine = [r for r in open_items if r.responsible == user]
		follow_up_stages = ("Follow Up", "Negotiation")
		row = frappe._dict(
			user=user,
			open_items=len(mine),
			overdue=len([r for r in mine if r.sla_status == "Overdue"]),
			missed_follow_ups=len([r for r in mine if r.follow_up_missed]),
			no_next_step=len([r for r in mine if r.current_stage in follow_up_stages and not r.next_follow_up_on]),
			stalled=len([r for r in mine if r.is_stalled]),
			follow_ups=len([f for f in follow_ups if (f.done_by or f.owner) == user]),
			emails=len([e for e in emails if e.owner == user]),
			notes=len([n for n in notes if n.owner == user]),
			quotations=len([q for q in quotations if q.owner == user]),
			won=len([c for c in closed if c.responsible == user and c.status == "Won"]),
			lost=len([c for c in closed if c.responsible == user and c.status == "Lost"]),
			won_value=sum(flt(c.expected_value) for c in closed if c.responsible == user and c.status == "Won"),
		)
		my_logs = [l for l in logs if l.responsible == user]
		on_time = len([l for l in my_logs if l.result == "On Time"])
		row.on_time_percent = round(on_time / len(my_logs) * 100, 1) if my_logs else None
		idle = [date_diff(today, getdate(r.last_activity_on)) for r in mine if r.last_activity_on]
		row.avg_days_idle = round(sum(idle) / len(idle), 1) if idle else 0
		row.score = discipline_score(row)
		rows.append(row)
	return sorted(rows, key=lambda r: r.score)


def discipline_score(row) -> float:
	"""0-100. 40% stages on time, 35% follow ups kept, 25% activity per open item."""
	on_time = (row.on_time_percent if row.on_time_percent is not None else 100) / 100
	problems = row.missed_follow_ups + row.no_next_step
	kept = 1 - min(1, problems / row.open_items) if row.open_items else 1
	touches = row.follow_ups + row.emails + row.notes
	activity = min(1, touches / row.open_items) if row.open_items else 1
	return round((0.40 * on_time + 0.35 * kept + 0.25 * activity) * 100, 1)


def get_chart(data):
	return {
		"data": {
			"labels": [frappe.utils.get_fullname(d.user) for d in data],
			"datasets": [{"name": _("Discipline Score"), "values": [d.score for d in data]}],
		},
		"type": "bar",
		"colors": ["#5e9ed6"],
		"height": 240,
	}


def get_summary(data):
	return [
		{"label": _("Missed Follow Ups"), "value": sum(d.missed_follow_ups for d in data), "indicator": "Red"},
		{"label": _("Follow Ups Logged"), "value": sum(d.follow_ups for d in data), "indicator": "Blue"},
		{"label": _("Emails & Calls"), "value": sum(d.emails for d in data), "indicator": "Blue"},
		{"label": _("Notes On Deals"), "value": sum(d.notes for d in data), "indicator": "Blue"},
		{"label": _("Won"), "value": sum(d.won for d in data), "indicator": "Green"},
	]
