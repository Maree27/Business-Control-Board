"""SLA calculation for Process Trackers, using ERPNext Holiday Lists."""

from __future__ import annotations

from datetime import date, datetime, time

import frappe
from frappe.utils import add_days, cint, flt, get_datetime, getdate, now_datetime

from business_control_center.engine import business_days as bd

HORIZON_DAYS = 400


def get_holidays(board_name: str | None) -> set[date]:
	"""Holiday dates (incl. weekly offs) for a board, cached per request and in redis."""
	holiday_list = None
	if board_name:
		holiday_list, company = frappe.get_cached_value("Control Board", board_name, ["holiday_list", "company"])
		if not holiday_list and company:
			holiday_list = frappe.get_cached_value("Company", company, "default_holiday_list")
	if not holiday_list:
		company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
			"Global Defaults", "default_company"
		)
		if company:
			holiday_list = frappe.get_cached_value("Company", company, "default_holiday_list")

	key = f"bcc_holidays::{holiday_list or '__weekend__'}"
	cached = frappe.cache.get_value(key)
	if cached is not None:
		return {getdate(d) for d in cached}

	if holiday_list:
		dates = {getdate(d) for d in frappe.get_all("Holiday", filters={"parent": holiday_list}, pluck="holiday_date")}
	else:
		dates = _fallback_weekends()

	frappe.cache.set_value(key, [d.isoformat() for d in dates], expires_in_sec=6 * 3600)
	return dates


def _fallback_weekends() -> set[date]:
	raw = frappe.db.get_single_value("Business Control Settings", "weekend_days") or "Saturday\nSunday"
	numbers = {bd.WEEKDAY_NUMBERS[d.strip().lower()] for d in raw.splitlines() if d.strip().lower() in bd.WEEKDAY_NUMBERS}
	today = getdate()
	return bd.weekend_dates(add_days(today, -HORIZON_DAYS), add_days(today, HORIZON_DAYS), numbers)


def clear_holiday_cache(doc=None, method=None):
	frappe.cache.delete_keys("bcc_holidays::")


def compute_due(board_name: str, stage_row, started_on, next_follow_up_on=None) -> datetime | None:
	if not stage_row or not started_on:
		return None
	started_on = get_datetime(started_on)
	if cint(stage_row.get("use_next_follow_up_date")) and next_follow_up_on:
		follow_up_end = datetime.combine(getdate(next_follow_up_on), time(23, 59, 59))
		if follow_up_end > started_on:
			return follow_up_end
	sla = flt(stage_row.get("sla_days"))
	if sla <= 0:
		return None
	return bd.add_business_days(started_on, sla, get_holidays(board_name))


def evaluate(tracker, board=None, now: datetime | None = None) -> dict:
	"""Recalculate SLA fields on ``tracker`` in memory and return the changed values."""
	now = now or now_datetime()
	board = board or frappe.get_cached_doc("Control Board", tracker.board)
	values = {}

	if tracker.status not in ("Open", "On Hold"):
		values.update(sla_status="Completed", days_overdue=0)
		_apply(tracker, values)
		return values

	stage_row = board.get_stage(tracker.current_stage)
	holidays = get_holidays(board.name)
	started = get_datetime(tracker.stage_started_on) if tracker.stage_started_on else None
	due = compute_due(board.name, stage_row, started, tracker.next_follow_up_on) if started else None
	elapsed = bd.business_days_between(started, now, holidays) if started else 0.0
	window = bd.business_days_between(started, due, holidays) if (started and due) else 0.0
	warning = flt(stage_row.get("warning_threshold")) if stage_row else 0
	warning = warning or flt(board.warning_threshold) or 70

	status, percent = bd.classify(elapsed, window, warning, now, due)
	overdue = bd.business_days_between(due, now, holidays) if (due and now > due) else 0.0

	last_activity = get_datetime(tracker.last_activity_on or tracker.stage_started_on or tracker.creation or now)
	stalled_after = flt(board.stalled_after_days)
	stalled = 1 if stalled_after and bd.business_days_between(last_activity, now, holidays) >= stalled_after else 0

	values.update(
		stage_due_on=due,
		sla_status=status,
		sla_elapsed_percent=min(percent, 999),
		business_days_in_stage=round(elapsed, 2),
		days_overdue=round(overdue, 2),
		is_stalled=stalled,
	)
	_apply(tracker, values)
	return values


def _apply(tracker, values):
	for key, value in values.items():
		tracker.set(key, value)


INDICATOR_COLORS = {
	"On Track": "green",
	"Due Soon": "yellow",
	"Overdue": "red",
	"No SLA": "gray",
	"Completed": "blue",
}
