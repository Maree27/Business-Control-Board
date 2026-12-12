"""Pure unit tests for business-day arithmetic (no Frappe site needed)."""

import unittest
from datetime import date, datetime

from business_control_center.engine import business_days as bd

# Mon 2026-12-07 ... Sun 2026-12-13, weekend Sat/Sun.
WEEKENDS = bd.weekend_dates(date(2026, 11, 1), date(2027, 2, 28), {5, 6})


class TestBusinessDays(unittest.TestCase):
	def test_add_whole_days_within_week(self):
		start = datetime(2026, 12, 7, 10, 0)  # Monday
		self.assertEqual(bd.add_business_days(start, 3, WEEKENDS), datetime(2026, 12, 10, 10, 0))

	def test_add_days_skips_weekend(self):
		start = datetime(2026, 12, 10, 15, 0)  # Thursday
		self.assertEqual(bd.add_business_days(start, 3, WEEKENDS), datetime(2026, 12, 15, 15, 0))

	def test_start_on_weekend_counts_from_monday(self):
		start = datetime(2026, 12, 12, 9, 0)  # Saturday
		self.assertEqual(bd.add_business_days(start, 1, WEEKENDS), datetime(2026, 12, 15, 0, 0))

	def test_holiday_is_skipped(self):
		holidays = set(WEEKENDS) | {date(2026, 12, 25)}  # Friday
		start = datetime(2026, 12, 24, 12, 0)
		self.assertEqual(bd.add_business_days(start, 1, holidays), datetime(2026, 12, 28, 12, 0))

	def test_fraction_crossing_weekend(self):
		start = datetime(2026, 12, 11, 18, 0)  # Friday 18:00, 6h left in the day
		self.assertEqual(bd.add_business_days(start, 0.5, WEEKENDS), datetime(2026, 12, 14, 6, 0))

	def test_elapsed_ignores_weekend(self):
		start = datetime(2026, 12, 11, 12, 0)  # Friday noon
		end = datetime(2026, 12, 14, 12, 0)  # Monday noon
		self.assertAlmostEqual(bd.business_days_between(start, end, WEEKENDS), 1.0)

	def test_elapsed_is_inverse_of_add(self):
		start = datetime(2026, 12, 9, 8, 30)
		for days in (0.25, 1, 2.5, 7, 13):
			end = bd.add_business_days(start, days, WEEKENDS)
			self.assertAlmostEqual(bd.business_days_between(start, end, WEEKENDS), days, places=3)

	def test_classify(self):
		now = datetime(2026, 12, 9, 12, 0)
		due = datetime(2026, 12, 10, 12, 0)
		self.assertEqual(bd.classify(1, 3, 70, now, due)[0], "On Track")
		self.assertEqual(bd.classify(2.2, 3, 70, now, due)[0], "Due Soon")
		self.assertEqual(bd.classify(3.5, 3, 70, datetime(2026, 12, 11), due)[0], "Overdue")
		self.assertEqual(bd.classify(3, 0, 70, now, None)[0], "No SLA")


if __name__ == "__main__":
	unittest.main()
