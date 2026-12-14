"""Unit test untuk queue_validation.py (tanpa Playwright / tanpa jaringan)."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import queue_validation as qv  # noqa: E402


def make_post(text="Halo dunia", **extra):
    post = {"text": text}
    post.update(extra)
    return post


def make_item(item_id="utas-1", status="pending", posts=None):
    return {
        "id": item_id,
        "status": status,
        "posts": posts if posts is not None else [make_post()],
    }


class TempDirTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write(self, relpath: str, content: bytes = b"x") -> Path:
        path = self.tmp / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path


class ValidatePostTests(unittest.TestCase):
    def test_valid_post(self):
        self.assertEqual(qv.validate_post(make_post(), "utas-1", 1), [])

    def test_text_must_be_string(self):
        errors = qv.validate_post({"text": 123}, "utas-1", 1)
        self.assertEqual(len(errors), 1)
        self.assertIn("text", errors[0])

    def test_text_empty(self):
        errors = qv.validate_post(make_post("   "), "utas-1", 1)
        self.assertTrue(any("kosong" in e for e in errors))

    def test_text_too_long(self):
        errors = qv.validate_post(make_post("a" * (qv.MAX_TEXT_LENGTH + 1)), "utas-1", 1)
        self.assertTrue(any("melebihi batas" in e for e in errors))

    def test_text_at_limit_is_valid(self):
        self.assertEqual(qv.validate_post(make_post("a" * qv.MAX_TEXT_LENGTH), "utas-1", 1), [])

    def test_image_url_invalid(self):
        errors = qv.validate_post(make_post(image_url="bukan-url"), "utas-1", 1)
        self.assertTrue(any("image_url" in e for e in errors))

    def test_image_url_valid(self):
        post = make_post(image_url="https://example.com/a.jpg")
        self.assertEqual(qv.validate_post(post, "utas-1", 1), [])

    def test_image_paths_must_be_list(self):
        errors = qv.validate_post(make_post(image_paths="images/a.jpg"), "utas-1", 1)
        self.assertTrue(any("image_paths" in e for e in errors))

    def test_image_paths_must_contain_strings(self):
        errors = qv.validate_post(make_post(image_paths=["ok.jpg", 3]), "utas-1", 1)
        self.assertTrue(any("image_paths" in e for e in errors))

    def test_image_paths_empty_list_is_error(self):
        errors = qv.validate_post(make_post(image_paths=[]), "utas-1", 1)
        self.assertTrue(any("image_paths" in e for e in errors))

    def test_post_must_be_dict(self):
        errors = qv.validate_post("bukan objek", "utas-1", 1)
        self.assertTrue(errors)


class ValidateQueueTests(unittest.TestCase):
    def test_valid_queue(self):
        self.assertEqual(qv.validate_queue([make_item()]), [])

    def test_not_a_list(self):
        self.assertTrue(qv.validate_queue({"id": "x"}))

    def test_empty_queue(self):
        self.assertTrue(qv.validate_queue([]))

    def test_duplicate_id(self):
        errors = qv.validate_queue([make_item("sama"), make_item("sama")])
        self.assertTrue(any("duplikat" in e for e in errors))

    def test_missing_id(self):
        item = make_item()
        del item["id"]
        self.assertTrue(any("'id'" in e for e in qv.validate_queue([item])))

    def test_missing_status(self):
        item = make_item()
        del item["status"]
        self.assertTrue(any("'status'" in e for e in qv.validate_queue([item])))

    def test_posts_must_be_non_empty_list(self):
        self.assertTrue(qv.validate_queue([make_item(posts=[])]))

    def test_item_must_be_dict(self):
        self.assertTrue(qv.validate_queue(["bukan objek"]))


class CollectImageFilesTests(TempDirTestCase):
    def test_direct_image_file(self):
        img = self.write("a.jpg")
        files, problems = qv.collect_image_files([str(img)])
        self.assertEqual(files, [str(img)])
        self.assertEqual(problems, [])

    def test_folder_is_recursive_and_ignores_non_images(self):
        post1 = self.write("batch/post1/1.png")
        reply2 = self.write("batch/reply2/2.webp")
        self.write("batch/catatan.txt")
        files, problems = qv.collect_image_files([str(self.tmp / "batch")])
        self.assertEqual(set(files), {str(post1), str(reply2)})
        self.assertEqual(problems, [])

    def test_folder_without_images_is_a_problem(self):
        (self.tmp / "kosong").mkdir()
        files, problems = qv.collect_image_files([str(self.tmp / "kosong")])
        self.assertEqual(files, [])
        self.assertEqual(len(problems), 1)
        self.assertIn("folder tanpa gambar", problems[0])

    def test_missing_path_is_a_problem(self):
        files, problems = qv.collect_image_files([str(self.tmp / "hilang.jpg")])
        self.assertEqual(files, [])
        self.assertEqual(len(problems), 1)
        self.assertIn("tidak ditemukan", problems[0])

    def test_unsupported_extension_is_a_problem(self):
        doc = self.write("a.gif")
        files, problems = qv.collect_image_files([str(doc)])
        self.assertEqual(files, [])
        self.assertEqual(len(problems), 1)
        self.assertIn("ekstensi", problems[0])

    def test_empty_or_non_string_entries_are_problems(self):
        files, problems = qv.collect_image_files(["", None])
        self.assertEqual(files, [])
        self.assertEqual(len(problems), 2)

    def test_duplicates_are_removed(self):
        img = self.write("a.jpg")
        duplicate = str(self.tmp / "." / "a.jpg")
        files, problems = qv.collect_image_files([str(img), duplicate])
        self.assertEqual(len(files), 1)
        self.assertEqual(problems, [])

    def test_order_is_preserved(self):
        first = self.write("1.jpg")
        second = self.write("2.jpg")
        files, _ = qv.collect_image_files([str(second), str(first)])
        self.assertEqual(files, [str(second), str(first)])

    def test_none_input(self):
        self.assertEqual(qv.collect_image_files(None), ([], []))


class ImageWarningsTests(TempDirTestCase):
    def test_missing_path_warns(self):
        post = make_post(image_paths=[str(self.tmp / "hilang.jpg")])
        warnings = qv.image_warnings(post, "utas-1", 1)
        self.assertEqual(len(warnings), 1)
        self.assertIn("tidak dipakai", warnings[0])

    def test_existing_image_has_no_warning(self):
        img = self.write("a.jpg")
        post = make_post(image_paths=[str(img)])
        self.assertEqual(qv.image_warnings(post, "utas-1", 1), [])

    def test_too_many_images_warns(self):
        paths = [str(self.write(f"img-{i}.jpg")) for i in range(qv.MAX_IMAGES_PER_POST + 1)]
        warnings = qv.image_warnings(make_post(image_paths=paths), "utas-1", 1)
        self.assertTrue(any("maksimal" in w for w in warnings))

    def test_oversize_image_warns(self):
        img = self.write("besar.jpg", b"0" * (qv.MAX_IMAGE_BYTES + 1))
        warnings = qv.image_warnings(make_post(image_paths=[str(img)]), "utas-1", 1)
        self.assertTrue(any("melebihi batas" in w for w in warnings))

    def test_collect_warnings_skips_invalid_items(self):
        post_ok = make_post(image_paths=[str(self.tmp / "hilang.jpg")])
        queue = [make_item("a", posts=[post_ok]), "bukan objek"]
        self.assertEqual(len(qv.collect_warnings(queue)), 1)


class ScheduleWarningTests(unittest.TestCase):
    def test_close_schedule_warns(self):
        queue = [
            make_item("a"),
            make_item("b"),
        ]
        queue[0]["scheduled_at"] = "2026-12-15T14:00:00+07:00"
        queue[1]["scheduled_at"] = "2026-12-15T14:20:00+07:00"
        warnings = qv.schedule_warnings(queue)
        self.assertEqual(len(warnings), 1)
        self.assertIn("a -> b", warnings[0])

    def test_wide_schedule_is_clean(self):
        queue = [make_item("a"), make_item("b")]
        queue[0]["scheduled_at"] = "2026-12-15T14:00:00+07:00"
        queue[1]["scheduled_at"] = "2026-12-15T15:30:00+07:00"
        self.assertEqual(qv.schedule_warnings(queue), [])

    def test_gap_from_last_post_is_checked(self):
        queue = [make_item("lama", status="posted"), make_item("baru")]
        queue[0]["posted_at"] = "2026-12-14T20:00:00+07:00"
        queue[1]["scheduled_at"] = "2026-12-14T20:10:00+07:00"
        warnings = qv.schedule_warnings(queue)
        self.assertEqual(len(warnings), 1)
        self.assertIn("lama -> baru", warnings[0])


class DescribeQueueTests(unittest.TestCase):
    def test_pending_item_is_described(self):
        queue = [make_item("a", status="posted"), make_item("b", status="pending")]
        text = qv.describe_queue(queue)
        self.assertIn("Total utas: 2", text)
        self.assertIn("Utas berikutnya yang akan diposting: b", text)

    def test_no_pending_item(self):
        text = qv.describe_queue([make_item("a", status="posted")])
        self.assertIn("Tidak ada utas berstatus 'pending'", text)


class DryRunTests(TempDirTestCase):
    def run_dry_run(self, path, **kwargs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = qv.dry_run(str(path), **kwargs)
        return code, out.getvalue()

    def write_queue(self, data) -> Path:
        path = self.tmp / "queue.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_missing_file(self):
        code, out = self.run_dry_run(self.tmp / "tidak-ada.json")
        self.assertEqual(code, 1)
        self.assertIn("tidak ditemukan", out)

    def test_invalid_json(self):
        path = self.tmp / "rusak.json"
        path.write_text("{bukan json", encoding="utf-8")
        code, out = self.run_dry_run(path)
        self.assertEqual(code, 1)
        self.assertIn("JSON tidak valid", out)

    def test_valid_queue_returns_zero(self):
        code, out = self.run_dry_run(self.write_queue([make_item()]))
        self.assertEqual(code, 0)
        self.assertIn("Valid: struktur antrean OK", out)

    def test_invalid_queue_returns_one(self):
        code, out = self.run_dry_run(self.write_queue([make_item(posts=[])]))
        self.assertEqual(code, 1)
        self.assertIn("GAGAL", out)

    def test_image_warnings_reported(self):
        post = make_post(image_paths=[str(self.tmp / "hilang.jpg")])
        code, out = self.run_dry_run(self.write_queue([make_item(posts=[post])]))
        self.assertEqual(code, 0)
        self.assertIn("Peringatan gambar: 1", out)

    def test_check_images_false_skips_warnings(self):
        post = make_post(image_paths=[str(self.tmp / "hilang.jpg")])
        path = self.write_queue([make_item(posts=[post])])
        code, out = self.run_dry_run(path, check_images=False)
        self.assertEqual(code, 0)
        self.assertNotIn("Peringatan gambar", out)


class LoadQueueTests(unittest.TestCase):
    def test_load_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.json"
            path.write_text(json.dumps([make_item()]), encoding="utf-8")
            self.assertEqual(len(qv.load_queue(str(path))), 1)

    def test_invalid_json_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.json"
            path.write_text("nope", encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                qv.load_queue(str(path))


class AddDryRunArgTests(unittest.TestCase):
    def test_defaults(self):
        import argparse

        parser = argparse.ArgumentParser()
        qv.add_dry_run_arg(parser, "threads_queue.json")
        args = parser.parse_args([])
        self.assertFalse(args.dry_run)
        self.assertTrue(args.check_images)
        self.assertEqual(args.queue, "threads_queue.json")

    def test_no_check_images_flag(self):
        import argparse

        parser = argparse.ArgumentParser()
        qv.add_dry_run_arg(parser, "threads_queue.json")
        args = parser.parse_args(["--dry-run", "--no-check-images"])
        self.assertTrue(args.dry_run)
        self.assertFalse(args.check_images)


if __name__ == "__main__":
    unittest.main()
