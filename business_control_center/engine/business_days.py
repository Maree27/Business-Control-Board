"""Business-day arithmetic.

Pure functions with no Frappe dependency so they are easy to unit test.

A business day is a calendar day that is not in ``holidays`` (the holiday set
already contains weekly offs when it comes from an ERPNext Holiday List).
Time inside a business day counts fully (24h), so "3 business days" from
Monday 10:00 is Thursday 10:00 when there are no holidays in between.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from math import floor

DAY = timedelta(days=1)


def _start_of(d: date) -> datetime:
	return datetime.combine(d, time.min)


def next_business_start(moment: datetime, holidays: set[date]) -> datetime:
	"""Return ``moment`` if it falls on a business day, else the start of the next business day."""
	d = moment.date()
	if d not in holidays:
		return moment
	guard = 0
	while d in holidays:
		d += DAY
		guard += 1
		if guard > 3660:
			raise ValueError("Holiday list covers every day for ten years")
	return _start_of(d)


def add_business_days(start: datetime, days: float, holidays: set[date]) -> datetime:
	"""Add ``days`` business days (fractions allowed) to ``start``."""
	if days <= 0:
		return start
	current = next_business_start(start, holidays)
	whole = floor(days)
	fraction = days - whole

	for _ in range(whole):
		current = current + DAY
		while current.date() in holidays:
			current = current + DAY

	if fraction:
		remaining = timedelta(days=fraction)
		end_of_day = _start_of(current.date()) + DAY
		if current + remaining < end_of_day:
			current = current + remaining
		else:
			remaining -= end_of_day - current
			current = next_business_start(end_of_day, holidays) + remaining
	return current


def business_days_between(start: datetime, end: datetime, holidays: set[date]) -> float:
	"""Business days elapsed from ``start`` to ``end`` (negative when end is earlier)."""
	if end < start:
		return -business_days_between(end, start, holidays)
	total = timedelta()
	cursor = start
	guard = 0
	while cursor < end:
		day_end = _start_of(cursor.date()) + DAY
		segment_end = min(day_end, end)
		if cursor.date() not in holidays:
			total += segment_end - cursor
		cursor = segment_end
		guard += 1
		if guard > 36600:
			break
	return round(total.total_seconds() / 86400.0, 4)


def weekend_dates(start: date, end: date, weekday_numbers: set[int]) -> set[date]:
	"""All dates between start and end (inclusive) whose weekday() is in ``weekday_numbers``."""
	out = set()
	d = start
	while d <= end:
		if d.weekday() in weekday_numbers:
			out.add(d)
		d += DAY
	return out


WEEKDAY_NUMBERS = {
	"monday": 0,
	"tuesday": 1,
	"wednesday": 2,
	"thursday": 3,
	"friday": 4,
	"saturday": 5,
	"sunday": 6,
}


def classify(elapsed: float, sla_days: float, warning_percent: float, now: datetime, due: datetime | None):
	"""Return (sla_status, elapsed_percent).

	Green  = "On Track", Yellow = "Due Soon", Red = "Overdue".
	"""
	if not sla_days or not due:
		return "No SLA", 0.0
	percent = round(max(elapsed, 0) / sla_days * 100.0, 2)
	if now > due:
		return "Overdue", percent
	if percent >= (warning_percent or 70):
		return "Due Soon", percent
	return "On Track", percent
