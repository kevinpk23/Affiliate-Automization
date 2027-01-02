import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from queue_health_check import WIB, already_sent_today, mark_sent_today, should_send_daily_report


class DailyReportGateTests(unittest.TestCase):
    def test_sends_at_or_after_report_hour_only_once_per_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "daily.txt"
            morning = datetime(2027, 1, 2, 11, 0, tzinfo=WIB)
            evening = datetime(2027, 1, 2, 20, 5, tzinfo=WIB)
            next_day = datetime(2027, 1, 3, 20, 10, tzinfo=WIB)

            self.assertFalse(should_send_daily_report(pending_count=7, report_hour=20, marker_path=marker, now=morning))
            self.assertTrue(should_send_daily_report(pending_count=7, report_hour=20, marker_path=marker, now=evening))

            mark_sent_today(marker_path=marker, now=evening)
            self.assertTrue(already_sent_today(marker_path=marker, now=evening))
            self.assertFalse(should_send_daily_report(pending_count=7, report_hour=20, marker_path=marker, now=evening))
            self.assertTrue(should_send_daily_report(pending_count=7, report_hour=20, marker_path=marker, now=next_day))

    def test_zero_stock_triggers_immediately_but_still_once_per_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "daily.txt"
            noon = datetime(2027, 1, 2, 12, 30, tzinfo=WIB)
            self.assertTrue(should_send_daily_report(pending_count=0, report_hour=20, marker_path=marker, now=noon))
            mark_sent_today(marker_path=marker, now=noon)
            self.assertFalse(should_send_daily_report(pending_count=0, report_hour=20, marker_path=marker, now=noon))


if __name__ == "__main__":
    unittest.main()
