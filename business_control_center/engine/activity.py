"""Follow-up tracking from work people already do in ERPNext.

An email sent, a call logged or a comment written on a tracked Lead,
Opportunity or Quotation counts as a follow-up touch. Nobody has to fill in
a separate form for the system to know that the customer was contacted, and
the next follow-up date is planned automatically.
"""

from __future__ import annotations

from datetime import datetime, time

from frappe.utils import cint, flt, getdate, now_datetime

from business_control_center.engine import business_days as bd
from business_control_center.engine import sla

CLOSING_OUTCOMES = ("Lost", "Verbal Approval")


def follow_up_interval(board) -> float:
	return flt(board.get("follow_up_interval_days")) or 3


def plan_next_follow_up(board, from_date=None):
	"""Date of the next follow up: N business days after ``from_date`` (default today)."""
	start = datetime.combine(getdate(from_date or getdate()), time(12, 0))
	return bd.add_business_days(start, follow_up_interval(board), sla.get_holidays(board.name)).date()


def is_follow_up_stage(board, tracker) -> bool:
	stage = board.get_stage(tracker.current_stage)
	return bool(stage and cint(stage.use_next_follow_up_date))


def record_touch(
	tracker, board, when=None, counts_as_follow_up=True, next_date=None, outcome=None, contact_date=None
):
	"""Update the tracker in memory after a customer contact. The caller saves it."""
	when = when or now_datetime()
	contact_date = getdate(contact_date or when)
	tracker.last_activity_on = when
	tracker.is_stalled = 0
	if not counts_as_follow_up:
		return
	tracker.last_follow_up_on = max(contact_date, getdate(tracker.last_follow_up_on or contact_date))
	tracker.follow_up_missed = 0
	tracker.missed_follow_up_alert_sent = 0
	if outcome in CLOSING_OUTCOMES:
		return
	if next_date:
		tracker.next_follow_up_on = next_date
	elif is_follow_up_stage(board, tracker) or tracker.next_follow_up_on:
		planned = getdate(tracker.next_follow_up_on) if tracker.next_follow_up_on else None
		if not planned or planned <= contact_date:
			tracker.next_follow_up_on = plan_next_follow_up(board, contact_date)


def ensure_follow_up_planned(tracker, board):
	"""Items that enter a follow-up stage get a follow-up date without anyone typing it."""
	if is_follow_up_stage(board, tracker) and not tracker.next_follow_up_on:
		tracker.next_follow_up_on = plan_next_follow_up(board, tracker.stage_started_on)
