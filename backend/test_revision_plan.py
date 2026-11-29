import unittest

from main import calculate_daily_minutes


class RevisionPlanDurationTests(unittest.TestCase):
    def test_one_hour_is_60_minutes(self):
        self.assertEqual(calculate_daily_minutes(1), 60)

    def test_two_half_hours_are_150_minutes(self):
        self.assertEqual(calculate_daily_minutes(2.5), 150)

    def test_fractional_hours_are_converted(self):
        self.assertEqual(calculate_daily_minutes(1.25), 75)

    def test_minimum_is_15_minutes(self):
        self.assertEqual(calculate_daily_minutes(0.25), 15)


if __name__ == "__main__":
    unittest.main()
