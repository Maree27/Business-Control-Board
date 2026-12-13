"""Scheduled jobs: SLA refresh, deadline alerts, stalled detection and manager escalation."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, flt, format_date, format_datetime, getdate, now_datetime

from business_control_center.engine import activity, notifications, sla

SLA_FIELDS = (
	"stage_due_on",
	"sla_status",
	"sla_elapsed_percent",
	"business_days_in_stage",
	"days_overdue",
	"is_stalled",
)


def update_sla_and_alerts():
	"""Every 15 minutes: recalculate indicators and raise alerts/escalations once per stage."""
	settings = frappe.get_cached_doc("Business Control Settings")
	names = frappe.get_all("Process Tracker", filters={"status": ("in", ("Open", "On Hold"))}, pluck="name")
	for name in names:
		try:
			process_tracker(name, settings)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=_("Business Control Center SLA job failed for {0}").format(name))


def process_tracker(name, settings=None, now=None):
	settings = settings or frappe.get_cached_doc("Business Control Settings")
	now = now or now_datetime()
	tracker = frappe.get_doc("Process Tracker", name)
	board = frappe.get_cached_doc("Control Board", tracker.board)
	if not cint(board.enabled):
		return
	was_stalled = cint(tracker.is_stalled)
	values = sla.evaluate(tracker, board, now)
	updates = {k: values[k] for k in SLA_FIELDS if k in values}

	planned_before = tracker.next_follow_up_on
	activity.ensure_follow_up_planned(tracker, board)
	if tracker.next_follow_up_on != planned_before:
		updates["next_follow_up_on"] = tracker.next_follow_up_on
	updates.update(_check_follow_up(tracker))
	if tracker.status == "Open" and cint(settings.enable_alerts):
		updates.update(_alerts(tracker, board, settings, now, was_stalled))

	frappe.db.set_value("Process Tracker", name, updates, update_modified=False)
	return updates


def _check_follow_up(tracker) -> dict:
	"""A follow up is missed when its planned date passed and nothing was logged since."""
	planned = getdate(tracker.next_follow_up_on) if tracker.next_follow_up_on else None
	last = getdate(tracker.last_follow_up_on) if tracker.last_follow_up_on else None
	missed = 1 if (tracker.status == "Open" and planned and planned < getdate() and (not last or last < planned)) else 0
	tracker.follow_up_missed = missed
	return {"follow_up_missed": missed}


def _alerts(tracker, board, settings, now, was_stalled) -> dict:
	updates = {}
	if cint(tracker.follow_up_missed) and not cint(tracker.missed_follow_up_alert_sent):
		notifications.notify(
			board,
			[tracker.responsible, tracker.manager],
			_("Missed follow up: {0}").format(tracker.title),
			_("The follow up planned for {0} on {1} was not logged. Contact the customer and log a Sales Follow Up.").format(
				format_date(tracker.next_follow_up_on), tracker.title
			),
			tracker,
		)
		updates["missed_follow_up_alert_sent"] = 1

	stage = board.get_stage(tracker.current_stage)
	due = format_datetime(tracker.stage_due_on) if tracker.stage_due_on else ""
	responsible = tracker.responsible

	if tracker.sla_status == "Due Soon" and not cint(tracker.warning_sent):
		notifications.notify(
			board,
			[responsible],
			_("Due soon: {0} ({1})").format(tracker.title, tracker.current_stage),
			_("Stage <b>{0}</b> for {1} is due on {2}.").format(tracker.current_stage, tracker.title, due),
			tracker,
		)
		updates["warning_sent"] = 1

	if tracker.sla_status == "Overdue":
		if not cint(tracker.overdue_alert_sent):
			notifications.notify(
				board,
				[responsible, tracker.manager],
				_("Overdue: {0} ({1})").format(tracker.title, tracker.current_stage),
				_("Stage <b>{0}</b> for {1} was due on {2} and is overdue.").format(
					tracker.current_stage, tracker.title, due
				),
				tracker,
			)
			updates.update(warning_sent=1, overdue_alert_sent=1, escalation_level=max(1, cint(tracker.escalation_level)),
						   last_escalated_on=now)
		elif cint(settings.enable_escalation) and cint(tracker.escalation_level) < 2:
			escalate_after = flt(stage.escalate_after_days) if stage else 1
			if flt(tracker.days_overdue) >= (escalate_after or 1):
				top = (stage.escalation_user if stage else None) or board.escalation_user or tracker.manager
				notifications.notify(
					board,
					[top, tracker.manager],
					_("Escalation: {0} is {1} business days overdue").format(
						tracker.title, round(flt(tracker.days_overdue), 1)
					),
					_("Stage <b>{0}</b> for {1} (responsible: {2}) is still open, {3} business days after its deadline.").format(
						tracker.current_stage, tracker.title, responsible, round(flt(tracker.days_overdue), 1)
					),
					tracker,
				)
				updates.update(escalation_level=2, last_escalated_on=now)

	if cint(tracker.is_stalled) and not was_stalled:
		notifications.notify(
			board,
			[responsible, tracker.manager],
			_("No activity: {0}").format(tracker.title),
			_("Nothing has happened on {0} for {1} business days (stage <b>{2}</b>).").format(
				tracker.title, board.stalled_after_days, tracker.current_stage
			),
			tracker,
			email=False,
		)
	return updates


def send_daily_digest():
	"""Daily: one summary email per manager with overdue, due soon, blocked and stalled items."""
	if not cint(frappe.db.get_single_value("Business Control Settings", "daily_digest")):
		return
	rows = frappe.get_all(
		"Process Tracker",
		filters={"status": "Open"},
		or_filters={
			"sla_status": ("in", ("Overdue", "Due Soon")),
			"is_blocked": 1,
			"is_stalled": 1,
			"follow_up_missed": 1,
		},
		fields=["name", "title", "board", "current_stage", "responsible", "manager", "sla_status", "stage_due_on",
				"days_overdue", "is_blocked", "is_stalled", "follow_up_missed"],
		order_by="days_overdue desc",
	)
	by_manager = {}
	for row in rows:
		if row.manager:
			by_manager.setdefault(row.manager, []).append(row)
	for manager, items in by_manager.items():
		email = frappe.db.get_value("User", manager, "email")
		if not email:
			continue
		frappe.sendmail(
			recipients=[email],
			subject=_("Business Control Center: {0} items need attention").format(len(items)),
			template="bcc_daily_digest",
			args={"items": items, "url": frappe.utils.get_url("/app/process-board")},
		)
