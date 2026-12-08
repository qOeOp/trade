from datetime import date
import unittest

from shared import clock


class MonthNamesTests(unittest.TestCase):
    def test_an_empty_interval_touches_no_month(self):
        middle, start = clock.day_ms(date(2025, 5, 15)), clock.day_ms(date(2025, 5, 1))
        self.assertEqual([clock.month_names(t, t) for t in (middle, start)], [[], []])
        self.assertEqual(clock.month_names(start, middle + 1), ["2025-05"])


if __name__ == "__main__":
    unittest.main()
