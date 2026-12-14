"""Unit test untuk schedule_guard.py (tanpa jaringan / Playwright)."""

import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import schedule_guard as sg  # noqa: E402


def item(item_id, status="pending", scheduled_at=None, posted_at=None):
    data = {"id": item_id, "status": status, "posts": [{"text": "x"}]}
    if scheduled_at:
        data["scheduled_at"] = scheduled_at
    if posted_at:
        data["posted_at"] = posted_at
    return data


class CooldownTests(unittest.TestCase):
    def test_no_posted_items(self):
        blocked, reason = sg.is_cooldown_active([item("a")])
        self.assertFalse(blocked)
        self.assertEqual(reason, "")

    def test_recent_post_blocks(self):
        now = datetime(2026, 12, 10, 12, 0, tzinfo=sg.WIB)
        posted = (now - timedelta(minutes=10)).isoformat()
        blocked, reason = sg.is_cooldown_active(
            [item("a", status="posted", posted_at=posted)], now=now
        )
        self.assertTrue(blocked)
        self.assertIn("Cooldown aktif", reason)

    def test_old_post_does_not_block(self):
        now = datetime(2026, 12, 10, 12, 0, tzinfo=sg.WIB)
        posted = (now - timedelta(minutes=90)).isoformat()
        blocked, _ = sg.is_cooldown_active(
            [item("a", status="posted", posted_at=posted)], now=now
        )
        self.assertFalse(blocked)

    def test_naive_posted_at_is_wib(self):
        now = datetime(2026, 12, 10, 12, 0, tzinfo=sg.WIB)
        blocked, _ = sg.is_cooldown_active(
            [item("a", status="posted", posted_at="2026-12-10T11:45:00")], now=now
        )
        self.assertTrue(blocked)


class ManualGuardTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 14, 22, 40, tzinfo=sg.WIB)

    def test_future_schedule_is_rejected(self):
        target = item("besok", scheduled_at="2026-12-15T08:00:00+07:00")
        reason = sg.manual_post_block_reason([target], target, now=self.now)
        self.assertIsNotNone(reason)
        self.assertIn("Belum waktunya", reason)

    def test_due_schedule_is_allowed(self):
        target = item("sekarang", scheduled_at="2026-12-14T22:00:00+07:00")
        self.assertIsNone(sg.manual_post_block_reason([target], target, now=self.now))

    def test_item_without_schedule_is_allowed(self):
        target = item("bebas")
        self.assertIsNone(sg.manual_post_block_reason([target], target, now=self.now))

    def test_gap_after_recent_post_is_rejected(self):
        target = item("baru", scheduled_at="2026-12-14T22:00:00+07:00")
        posted = item("lama", status="posted", posted_at="2026-12-14T22:30:00+07:00")
        reason = sg.manual_post_block_reason([posted, target], target, now=self.now)
        self.assertIsNotNone(reason)
        self.assertIn("Cooldown aktif", reason)


class PickDueTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 10, 12, 0, tzinfo=sg.WIB)

    def test_picks_earliest_due(self):
        queue = [
            item("nanti", scheduled_at="2026-12-10T18:00:00+07:00"),
            item("kedua", scheduled_at="2026-12-10T11:00:00+07:00"),
            item("pertama", scheduled_at="2026-12-10T09:00:00+07:00"),
        ]
        self.assertEqual(sg.pick_next_due_thread(queue, now=self.now)["id"], "pertama")

    def test_skips_future(self):
        queue = [item("nanti", scheduled_at="2026-12-11T09:00:00+07:00")]
        self.assertIsNone(sg.pick_next_due_thread(queue, now=self.now))

    def test_item_without_schedule_is_due(self):
        queue = [item("bebas")]
        self.assertEqual(sg.pick_next_due_thread(queue, now=self.now)["id"], "bebas")

    def test_skips_posted_item(self):
        queue = [item("sudah", status="posted", scheduled_at="2026-12-10T09:00:00+07:00")]
        self.assertIsNone(sg.pick_next_due_thread(queue, now=self.now))

    def test_future_item_does_not_block_free_item(self):
        queue = [item("nanti", scheduled_at="2026-12-11T09:00:00+07:00"), item("bebas")]
        self.assertEqual(sg.pick_next_due_thread(queue, now=self.now)["id"], "bebas")


class TargetScheduleTests(unittest.TestCase):
    def test_day_two(self):
        result = sg.parse_target_schedule("Hari 2 - 11:30", date(2026, 12, 10))
        self.assertEqual(result, "2026-12-11T11:30:00+07:00")

    def test_day_one(self):
        result = sg.parse_target_schedule("Hari 1 - 09:05", date(2026, 12, 10))
        self.assertEqual(result, "2026-12-10T09:05:00+07:00")

    def test_invalid_text(self):
        self.assertIsNone(sg.parse_target_schedule("besok pagi", date(2026, 12, 10)))

    def test_invalid_hour(self):
        self.assertIsNone(sg.parse_target_schedule("Hari 1 - 25:00", date(2026, 12, 10)))


class ParseIsoTests(unittest.TestCase):
    def test_naive_becomes_wib(self):
        dt = sg.parse_iso_wib("2026-12-10T11:30:00")
        self.assertEqual(dt.utcoffset(), timedelta(hours=7))

    def test_z_suffix(self):
        dt = sg.parse_iso_wib("2026-12-10T04:30:00Z")
        self.assertEqual(dt.hour, 4)
        self.assertEqual(dt.utcoffset(), timedelta(0))


if __name__ == "__main__":
    unittest.main()
