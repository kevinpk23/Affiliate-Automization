import unittest

from drive_images import (
    DriveRef,
    collect_item_drive_refs,
    default_slot_from_note,
    extract_drive_refs,
    is_valid_image_bytes,
    slot_from_name,
)
from sync_sheet_to_queue import parse_batch_sheet_rows


class ExtractDriveRefsTests(unittest.TestCase):
    def test_empty_and_dash_markers_return_empty(self) -> None:
        self.assertEqual(extract_drive_refs(""), [])
        self.assertEqual(extract_drive_refs("-"), [])
        self.assertEqual(extract_drive_refs(None), [])

    def test_markdown_folder_link_is_deduplicated(self) -> None:
        raw = (
            "[https://drive.google.com/drive/folders/1GpdxZuqyFyY-DJflgXbhOoG02B5iyCJX?usp=drive_link]"
            "(https://drive.google.com/drive/folders/1GpdxZuqyFyY-DJflgXbhOoG02B5iyCJX?usp=drive_link)"
        )
        refs = extract_drive_refs(raw)
        self.assertEqual(
            refs,
            [DriveRef(kind="folder", drive_id="1GpdxZuqyFyY-DJflgXbhOoG02B5iyCJX", slot=None)],
        )

    def test_slot_prefixes_in_single_cell(self) -> None:
        raw = (
            "post1: https://drive.google.com/file/d/1qJ6qx3EPoQWsn3LgDBA3D7aGbu6S6O8P/view\n"
            "reply 1: https://drive.google.com/file/d/10DoI2GK9OMwkMLnuEYnJw1hHhMZlg4xl/view | "
            "reply2: https://drive.google.com/open?id=1AUg7S9XdXfAOGQsI_fvhuA0pliCs8wE6"
        )
        refs = extract_drive_refs(raw)
        self.assertEqual(
            refs,
            [
                DriveRef(kind="file", drive_id="1qJ6qx3EPoQWsn3LgDBA3D7aGbu6S6O8P", slot=0),
                DriveRef(kind="file", drive_id="10DoI2GK9OMwkMLnuEYnJw1hHhMZlg4xl", slot=1),
                DriveRef(kind="file", drive_id="1AUg7S9XdXfAOGQsI_fvhuA0pliCs8wE6", slot=2),
            ],
        )

    def test_collect_item_combines_slot_columns_and_general_column(self) -> None:
        item = {
            "link_gambar_reply1": "https://drive.google.com/file/d/10DoI2GK9OMwkMLnuEYnJw1hHhMZlg4xl/view",
            "link_gambar": "https://drive.google.com/drive/folders/1GpdxZuqyFyY-DJflgXbhOoG02B5iyCJX",
        }
        refs = collect_item_drive_refs(item)
        self.assertEqual(
            refs,
            [
                DriveRef(kind="file", drive_id="10DoI2GK9OMwkMLnuEYnJw1hHhMZlg4xl", slot=1),
                DriveRef(kind="folder", drive_id="1GpdxZuqyFyY-DJflgXbhOoG02B5iyCJX", slot=None),
            ],
        )


class SlotDetectionTests(unittest.TestCase):
    def test_default_slot_from_note(self) -> None:
        self.assertEqual(default_slot_from_note("Produk baru PRD-029 | Gambar di Reply 1"), 1)
        self.assertEqual(default_slot_from_note("Gambar di Reply 2"), 2)
        self.assertEqual(default_slot_from_note("Produk baru PRD-026 | Gambar di Post 1"), 0)
        self.assertEqual(default_slot_from_note("Simple & to-the-point"), 0)

    def test_slot_from_filename_and_fallback(self) -> None:
        self.assertEqual(slot_from_name("1. Replay 1.jpeg", fallback_slot=0), 1)
        self.assertEqual(slot_from_name("Reply 2.webp", fallback_slot=0), 2)
        self.assertEqual(slot_from_name("Post.jpg", fallback_slot=1), 0)
        self.assertEqual(slot_from_name("id-11134207.webp", fallback_slot=1), 1)


class ImageBytesValidationTests(unittest.TestCase):
    def test_magic_bytes_detection(self) -> None:
        self.assertEqual(is_valid_image_bytes(b"\xff\xd8\xff\xe000000000"), ".jpg")
        self.assertEqual(is_valid_image_bytes(b"\x89PNG\r\n\x1a\n00000000"), ".png")
        self.assertEqual(is_valid_image_bytes(b"RIFF\x00\x00\x00\x00WEBP0000"), ".webp")
        self.assertIsNone(is_valid_image_bytes(b"<!DOCTYPE html><html>"))


class ParseBatchSheetRowsTests(unittest.TestCase):
    def test_parses_approved_rows_with_drive_links(self) -> None:
        rows = [
            ["Judul Tab"],
            [],
            [
                "Batch ID",
                "Jadwal Target (WIB)",
                "Tipe",
                "Topic Tag",
                "Post 1 (Hook)",
                "Reply 1 (Isi)",
                "Reply 2 (Link / CTA)",
                "Link Gambar",
                "Status Review",
                "Catatan / Revisi User",
            ],
            [
                "b7-h1-01",
                "Hari 1 - 08:00",
                "Affiliate",
                "Fashion Threads",
                "Hook baju kerja",
                "Isi produk + link",
                "Harga promo",
                "https://drive.google.com/drive/folders/1GpdxZuqyFyY-DJflgXbhOoG02B5iyCJX",
                "Disetujui",
                "Gambar di Reply 1",
            ],
            [
                "b7-h1-02",
                "Hari 1 - 09:30",
                "Organik",
                "Life",
                "Draf belum disetujui",
                "",
                "",
                "-",
                "Menunggu Review",
                "",
            ],
        ]
        parsed = parse_batch_sheet_rows(rows, "Batch 7")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["batch_id"], "b7-h1-01")
        self.assertEqual(
            parsed[0]["link_gambar"],
            "https://drive.google.com/drive/folders/1GpdxZuqyFyY-DJflgXbhOoG02B5iyCJX",
        )
        self.assertEqual(parsed[0]["catatan"], "Gambar di Reply 1")


if __name__ == "__main__":
    unittest.main()
