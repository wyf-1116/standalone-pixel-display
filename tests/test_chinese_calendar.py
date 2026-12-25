import unittest
from types import SimpleNamespace
from unittest.mock import patch

from apps import chinese_calendar


class ChineseCalendarTests(unittest.TestCase):
    def test_lunar_date_format_and_icon(self):
        for month, day, text in (
            (8, 25, "08-25"),
            (1, 1, "01-01"),
            (8, 9, "08-09"),
            (12, 30, "12-30"),
        ):
            with self.subTest(month=month, day=day), patch.object(
                chinese_calendar,
                "get_lunar_data",
                return_value=SimpleNamespace(month=month, day=day),
            ):
                self.assertEqual(
                    chinese_calendar.run(),
                    {"name": "chinese_calendar", "text": text, "icon": 74462},
                )

    def test_conversion_failure_does_not_stop_dispatcher(self):
        with patch.object(
            chinese_calendar, "get_lunar_data", side_effect=ValueError("invalid date")
        ), patch("builtins.print"):
            self.assertIsNone(chinese_calendar.run())


if __name__ == "__main__":
    unittest.main()
