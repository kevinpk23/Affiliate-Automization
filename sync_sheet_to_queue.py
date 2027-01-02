import argparse
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from drive_images import collect_item_drive_refs, sync_drive_images_for_item
from schedule_guard import WIB, parse_iso_wib, parse_target_schedule

DEFAULT_SPREADSHEET_ID = "15CJohdnQIore-YT4-OEkWLdLUSJbEFEJF7q_cQDzw7I"
DEFAULT_QUEUE_PATH = Path("threads_queue.json")
DEFAULT_IMAGES_DIR = Path("images")

MAX_TEXT_LENGTH = 500
MAX_IMAGE_BYTES = 8 * 1024 * 1024
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

# Satu subfolder per bagian utas: Post 1, Reply 1, Reply 2.
SUBFOLDER_BY_SLOT = {0: "post1", 1: "reply1", 2: "reply2"}

# Nama kolom jadwal di Sheet. Nilai boleh sudah ISO, atau 'Hari 2 - 11:30'.
SCHEDULE_KEYS = (
    "jadwal_target",
    "Jadwal Target",
    "jadwal",
    "Jadwal",
    "schedule",
    "waktu",
    "jam",
    "scheduled_at",
)
# Nama kolom tanggal untuk menetapkan Hari 1.
START_DATE_KEYS = ("tanggal", "Tanggal", "date", "tgl", "start_date")
# Nama kolom Topic Tag di Sheet (header: 'Topic Tag').
TOPIC_KEYS = ("topic_tag", "Topic Tag", "Topic tag", "topik", "Topik", "topic")
# Penanda sel kosong yang dipakai di Sheet.
EMPTY_MARKERS = {"-", "--", "n/a", "na", "none"}


def first_value(item: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    """Ambil nilai teks pertama yang terisi dari beberapa kemungkinan nama kolom."""
    for key in keys:
        value = item.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def parse_start_date(value: str | None) -> date | None:
    """Baca tanggal 'YYYY-MM-DD' (atau ISO) sebagai tanggal Hari 1."""
    if not value:
        return None
    text = str(value).strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def resolve_scheduled_at(item: dict[str, Any], default_start_date: date | None = None) -> str | None:
    """Tentukan `scheduled_at` ISO (WIB) dari baris Sheet.

    Nilai ISO dipakai apa adanya. Nilai 'Hari N - HH:MM' dihitung dari tanggal
    Hari 1: `--start-date`, lalu kolom tanggal baris, lalu hari ini (WIB).
    """
    raw = first_value(item, SCHEDULE_KEYS)
    if not raw:
        return None

    try:
        parsed = parse_iso_wib(raw)
    except ValueError:
        parsed = None
    if parsed is not None:
        return parsed.isoformat()

    start = (
        default_start_date
        or parse_start_date(first_value(item, START_DATE_KEYS))
        or datetime.now(WIB).date()
    )
    return parse_target_schedule(raw, start)


def load_schedule_overrides(path: Path) -> dict[str, str]:
    """Baca file jadwal manual: {"batch_id": "ISO waktu WIB"}.

    File boleh membungkus peta di kunci "entries". Nilai dicek dan diubah ke ISO.
    """
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and isinstance(data.get("entries"), dict):
        data = data["entries"]
    if not isinstance(data, dict):
        raise ValueError(f"{path} harus berisi objek batch_id -> waktu.")

    overrides: dict[str, str] = {}
    for batch_id, value in data.items():
        parsed = parse_iso_wib(str(value))
        if parsed is None:
            raise ValueError(f"Jadwal untuk '{batch_id}' tidak bisa dibaca: {value}")
        overrides[str(batch_id)] = parsed.isoformat()
    return overrides


def make_folder_name(batch_id: str, post_1_text: str, max_slug_len: int = 45) -> str:
    """Buat nama folder aman: '<batch_id> - <potongan awal Post 1>'."""
    clean = re.sub(r'[\\/:*?"<>|\r\n]+', " ", post_1_text).strip()
    clean = re.sub(r"\s+", " ", clean)
    if len(clean) > max_slug_len:
        clean = clean[:max_slug_len].rsplit(" ", 1)[0].rstrip(".,!?-")
    return f"{batch_id} - {clean}" if clean else batch_id


def find_batch_dir(batch_id: str, images_dir: Path) -> Path | None:
    """Cari folder images/<batch_id> atau images/<batch_id> - ..."""
    exact = images_dir / batch_id
    if exact.is_dir():
        return exact
    if images_dir.is_dir():
        for entry in sorted(images_dir.iterdir()):
            if entry.is_dir() and (
                entry.name == batch_id or entry.name.startswith(f"{batch_id} - ")
            ):
                return entry
    return None


def sort_loose_images(batch_dir: Path, dry_run: bool = False) -> int:
    """Pindahkan file gambar lepas di folder batch ke subfolder bagiannya.

    Nama file tidak diubah. Bagian ditebak dari nama file (Post/Reply 1/Reply 2).
    """
    moved = 0
    for file_path in sorted(batch_dir.iterdir()):
        if not file_path.is_file() or file_path.suffix.lower() not in ALLOWED_IMAGE_EXTENSIONS:
            continue
        sub_dir = batch_dir / SUBFOLDER_BY_SLOT[image_slot_from_filename(file_path.name)]
        target = sub_dir / file_path.name
        if target.exists():
            print(f"  Lewati {file_path.name}: sudah ada di {sub_dir.name}/.")
            continue
        if dry_run:
            print(f"  [DRY RUN] Pindah: {file_path.name} -> {sub_dir.name}/")
        else:
            sub_dir.mkdir(exist_ok=True)
            file_path.rename(target)
            print(f"  Pindah: {file_path.name} -> {sub_dir.name}/")
        moved += 1
    return moved


def prepare_image_folders(
    items: list[dict[str, Any]],
    images_dir: Path,
    only_affiliate: bool = False,
    sort_images: bool = False,
    dry_run: bool = False,
) -> None:
    """Buatkan folder batch + subfolder post1/reply1/reply2 untuk draf Disetujui."""
    images_dir.mkdir(parents=True, exist_ok=True)
    created = 0
    moved = 0
    for item in items:
        batch_id = item["batch_id"]
        if only_affiliate and item.get("tipe", "").lower() != "affiliate":
            continue

        batch_dir = find_batch_dir(batch_id, images_dir)
        if batch_dir is None:
            batch_dir = images_dir / make_folder_name(batch_id, item.get("post_1", ""))
            if not dry_run:
                batch_dir.mkdir(parents=True, exist_ok=True)
            created += 1
            print(f"Folder dibuat: {batch_dir.as_posix()}/")

        texts = {0: item.get("post_1", ""), 1: item.get("reply_1", ""), 2: item.get("reply_2", "")}
        for slot, text in texts.items():
            if not (text or "").strip():
                continue
            sub_dir = batch_dir / SUBFOLDER_BY_SLOT[slot]
            if sub_dir.is_dir():
                continue
            if not dry_run:
                sub_dir.mkdir(parents=True, exist_ok=True)
            created += 1
            print(f"  Subfolder: {sub_dir.as_posix()}/")

        if sort_images and batch_dir.is_dir():
            moved += sort_loose_images(batch_dir, dry_run=dry_run)

    prefix = "[DRY RUN] " if dry_run else ""
    print(
        f"{prefix}Selesai: {created} folder baru dan {moved} gambar dipindah "
        f"di {images_dir.as_posix()}/."
    )


# 'Reply 1' / 'Replay 1' / 'reply-2' -> indeks bagian; sisanya jatuh ke Post 1.
REPLY_SLOT_PATTERN = re.compile(r"\bre(?:p)?l(?:a)?y\s*[-_.]?\s*([12])\b", re.I)


def image_slot_from_filename(filename: str) -> int:
    """Tebak bagian tujuan dari nama file: 'Reply 1' / 'Replay 1' -> 1, 'Post' -> 0."""
    match = REPLY_SLOT_PATTERN.search(Path(filename).stem)
    if match:
        return int(match.group(1))
    return 0


def resolve_image_paths(batch_id: str, images_dir: Path) -> dict[int, list[str]]:
    """Petakan folder images/<batch_id>... ke Post 1, Reply 1, atau Reply 2.

    Subfolder `post1`/`reply1`/`reply2` didahulukan; file lepas di folder batch
    ditempatkan berdasarkan nama filenya.
    """
    mapping: dict[int, list[str]] = {}
    batch_dir = find_batch_dir(batch_id, images_dir)

    if batch_dir is not None:
        filled_slots: set[int] = set()
        for slot, folder_name in SUBFOLDER_BY_SLOT.items():
            sub_dir = batch_dir / folder_name
            if sub_dir.is_dir() and any(sub_dir.iterdir()):
                mapping[slot] = [sub_dir.as_posix()]
                filled_slots.add(slot)

        # File lepas hanya dipakai untuk bagian yang belum punya subfolder.
        for file_path in sorted(batch_dir.iterdir()):
            if not file_path.is_file():
                continue
            if file_path.suffix.lower() not in ALLOWED_IMAGE_EXTENSIONS:
                continue
            slot = image_slot_from_filename(file_path.name)
            if slot in filled_slots:
                continue
            mapping.setdefault(slot, []).append(file_path.as_posix())
        return mapping

    for ext in ALLOWED_IMAGE_EXTENSIONS:
        candidate = images_dir / f"{batch_id}{ext}"
        if candidate.is_file():
            mapping[0] = [candidate.as_posix()]
            return mapping

    return mapping


def validate_entry(entry: dict[str, Any], require_local_images: bool = True) -> list[str]:
    """Validasi struktur entri sesuai aturan queue_validation.py."""
    errors: list[str] = []
    entry_id = entry.get("id", "<tanpa-id>")
    posts = entry.get("posts", [])

    if not posts:
        errors.append(f"[{entry_id}] Daftar 'posts' kosong.")
        return errors

    for idx, post in enumerate(posts):
        text = (post.get("text") or "").strip()
        if not text:
            errors.append(f"[{entry_id}] Bagian #{idx + 1} memiliki teks kosong.")
        elif len(text) > MAX_TEXT_LENGTH:
            errors.append(
                f"[{entry_id}] Bagian #{idx + 1} melebihi {MAX_TEXT_LENGTH} karakter ({len(text)})."
            )

        for img_path_str in post.get("image_paths", []):
            img_path = Path(img_path_str)
            if not img_path.exists():
                if require_local_images:
                    errors.append(f"[{entry_id}] Path gambar tidak ditemukan: {img_path_str}")
                continue

            files = (
                [p for p in img_path.iterdir() if p.is_file()]
                if img_path.is_dir()
                else [img_path]
            )
            if not files and require_local_images:
                errors.append(f"[{entry_id}] Folder gambar kosong: {img_path_str}")
            for file_path in files:
                if file_path.suffix.lower() not in ALLOWED_IMAGE_EXTENSIONS:
                    errors.append(
                        f"[{entry_id}] Ekstensi gambar tidak didukung ({file_path.name})."
                    )
                if file_path.stat().st_size > MAX_IMAGE_BYTES:
                    errors.append(
                        f"[{entry_id}] Ukuran gambar > 8 MB ({file_path.name})."
                    )
    return errors


def load_existing_queue(queue_path: Path) -> list[dict[str, Any]]:
    if not queue_path.exists():
        return []
    with queue_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"{queue_path} harus berupa JSON array.")
    return data


def load_env_file(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = val.strip().strip('"').strip("'")


def _norm_col(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


SHEET_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "batch_id": ("batchid",),
    "status": ("statusreview",),
    "jadwal_target": ("jadwaltargetwib", "jadwaltarget", "jadwal"),
    "tipe": ("tipe", "tipekonten"),
    "topic_tag": ("topictag", "topik", "topic", "tag"),
    "post_1": ("post1hook", "post1", "hook"),
    "reply_1": ("reply1isi", "reply1"),
    "reply_2": ("reply2linkcta", "reply2", "linkcta"),
    "link_gambar": ("linkgambar", "linkgambarproduk", "gambar"),
    "link_gambar_post1": ("linkgambarpost1", "gambarpost1"),
    "link_gambar_reply1": ("linkgambarreply1", "gambarreply1"),
    "link_gambar_reply2": ("linkgambarreply2", "gambarreply2"),
    "catatan": ("catatanrevisiuser", "catatan"),
}


def parse_batch_sheet_rows(rows: list[list[Any]], tab_name: str) -> list[dict[str, Any]]:
    """Ubah matriks baris tab Batch Google Sheet menjadi daftar item 'Disetujui'."""
    header_idx = None
    col_map: dict[str, int] = {}
    for idx, row in enumerate(rows[:30]):
        normed = [_norm_col(c) for c in row]
        if "batchid" in normed and "statusreview" in normed:
            header_idx = idx
            for c_idx, name in enumerate(normed):
                if name and name not in col_map:
                    col_map[name] = c_idx
            break

    if header_idx is None:
        return []

    def _cell(row_vals: list[Any], field: str) -> str:
        for alias in SHEET_COLUMN_ALIASES[field]:
            c_idx = col_map.get(alias)
            if c_idx is not None and c_idx < len(row_vals):
                val = str(row_vals[c_idx] or "").strip()
                if val:
                    return val
        return ""

    approved: list[dict[str, Any]] = []
    for r_idx in range(header_idx + 1, len(rows)):
        row = rows[r_idx]
        if not row:
            continue
        batch_id = _cell(row, "batch_id")
        status = _norm_col(_cell(row, "status"))
        if not batch_id or status != "disetujui":
            continue
        approved.append(
            {
                "row_number": r_idx + 1,
                "tab": tab_name,
                "batch_id": batch_id,
                "jadwal_target": _cell(row, "jadwal_target"),
                "tipe": _cell(row, "tipe"),
                "topic_tag": _cell(row, "topic_tag"),
                "post_1": _cell(row, "post_1"),
                "reply_1": _cell(row, "reply_1"),
                "reply_2": _cell(row, "reply_2"),
                "link_gambar": _cell(row, "link_gambar"),
                "link_gambar_post1": _cell(row, "link_gambar_post1"),
                "link_gambar_reply1": _cell(row, "link_gambar_reply1"),
                "link_gambar_reply2": _cell(row, "link_gambar_reply2"),
                "catatan": _cell(row, "catatan"),
            }
        )
    return approved


def fetch_approved_rows_direct(spreadsheet_id: str, only_tab: str | None = None) -> list[dict[str, Any]]:
    """Baca baris 'Disetujui' langsung dari Google Sheet (via gsheets CLI atau CSV gviz)."""
    if shutil.which("gsheets"):
        proc = subprocess.run(
            ["gsheets", "readonly", "read-all", spreadsheet_id, "--markdown-links", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode == 0 and proc.stdout.strip():
            items: list[dict[str, Any]] = []
            current_tab = ""
            buf: list[str] = []

            def _flush() -> None:
                if not current_tab or not buf:
                    return
                if "batch" not in current_tab.lower():
                    return
                if only_tab and _norm_col(current_tab) != _norm_col(only_tab):
                    return
                rows = json.loads("\n".join(buf))
                items.extend(parse_batch_sheet_rows(rows, current_tab))

            for line in proc.stdout.splitlines():
                if line.startswith("--- ") and line.endswith(" ---"):
                    _flush()
                    current_tab = line[4:-4].strip()
                    buf = []
                else:
                    buf.append(line)
            _flush()
            return items

    if not only_tab:
        raise RuntimeError(
            "Membaca Google Sheet langsung tanpa CLI `gsheets` membutuhkan argumen `--tab \"Batch X\"` "
            "(atau isi APPS_SCRIPT_URL & APPS_SCRIPT_TOKEN di .env)."
        )

    csv_url = (
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}"
        f"/gviz/tq?tqx=out:csv&sheet={quote(only_tab)}"
    )
    resp = requests.get(csv_url, timeout=30)
    resp.raise_for_status()
    rows = list(csv.reader(io.StringIO(resp.text)))
    return parse_batch_sheet_rows(rows, only_tab)


def fetch_approved_rows(web_app_url: str, token: str) -> list[dict[str, Any]]:
    resp = requests.get(web_app_url, params={"token": token}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Apps Script error: {data.get('error')}")
    for warning in data.get("warnings") or []:
        print(f"Peringatan Apps Script: {warning}", file=sys.stderr)
    return data.get("items", [])


def mark_rows_queued(web_app_url: str, token: str, batch_ids: list[str]) -> int:
    resp = requests.post(
        web_app_url,
        json={"token": token, "batch_ids": batch_ids},
        timeout=30,
        allow_redirects=True,
    )
    resp.raise_for_status()
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Gagal update status di Sheet: {data.get('error')}")
    return int(data.get("updated", 0))


def sync_sheet_to_queue(
    web_app_url: str | None,
    token: str | None,
    queue_path: Path,
    images_dir: Path,
    dry_run: bool,
    mark_queued: bool,
    skip_missing_images: bool,
    start_date: date | None = None,
    schedule_overrides: dict[str, str] | None = None,
    spreadsheet_id: str = DEFAULT_SPREADSHEET_ID,
    only_tab: str | None = None,
    download_drive: bool = True,
) -> int:
    if web_app_url and token:
        items = fetch_approved_rows(web_app_url, token)
        if only_tab:
            items = [x for x in items if _norm_col(x.get("tab")) == _norm_col(only_tab)]
    else:
        items = fetch_approved_rows_direct(spreadsheet_id, only_tab=only_tab)

    if items and not any(first_value(item, TOPIC_KEYS) for item in items):
        print(
            "Peringatan: payload Sheet tidak memuat kolom 'Topic Tag', "
            "jadi topik tidak dipasang.",
            file=sys.stderr,
        )
    existing_queue = load_existing_queue(queue_path)
    existing_by_id = {item["id"]: item for item in existing_queue if "id" in item}
    existing_ids = set(existing_by_id.keys())

    new_entries: list[dict[str, Any]] = []
    added_ids: list[str] = []
    refreshed_existing = 0
    validation_errors: list[str] = []

    for item in items:
        batch_id = item["batch_id"]
        drive_refs = collect_item_drive_refs(item)
        note_text = item.get("catatan") or ""

        if batch_id in existing_ids:
            existing_entry = existing_by_id[batch_id]
            has_any_img = any(p.get("image_paths") for p in existing_entry.get("posts", []))
            if (
                download_drive
                and drive_refs
                and existing_entry.get("status") == "pending"
                and not has_any_img
            ):
                batch_dir = find_batch_dir(batch_id, images_dir) or (
                    images_dir / make_folder_name(batch_id, item.get("post_1", ""))
                )
                drive_map = sync_drive_images_for_item(
                    batch_id, batch_dir, drive_refs, note=note_text, dry_run=dry_run
                )
                if drive_map:
                    for slot_idx, paths in drive_map.items():
                        if slot_idx < len(existing_entry["posts"]):
                            existing_entry["posts"][slot_idx]["image_paths"] = paths
                    raw_link = (item.get("link_gambar") or "").strip()
                    if raw_link and raw_link not in EMPTY_MARKERS:
                        existing_entry["drive_image_link"] = raw_link
                    if note_text:
                        existing_entry["image_note"] = note_text
                    refreshed_existing += 1
                    print(f"Perbarui gambar Drive untuk entri pending '{batch_id}'.")
                    continue
            print(f"Lewati '{batch_id}': sudah ada di {queue_path}.")
            continue

        raw_parts = [item.get("post_1", ""), item.get("reply_1", ""), item.get("reply_2", "")]
        drive_map: dict[int, list[str]] = {}
        if download_drive and drive_refs:
            batch_dir = find_batch_dir(batch_id, images_dir) or (
                images_dir / make_folder_name(batch_id, item.get("post_1", ""))
            )
            drive_map = sync_drive_images_for_item(
                batch_id, batch_dir, drive_refs, note=note_text, dry_run=dry_run
            )

        image_map = drive_map or resolve_image_paths(batch_id, images_dir)

        posts: list[dict[str, Any]] = []
        for idx, text in enumerate(raw_parts):
            text = text.strip()
            if not text:
                continue
            post_obj: dict[str, Any] = {"text": text}
            if idx in image_map:
                post_obj["image_paths"] = image_map[idx]
            posts.append(post_obj)

        entry: dict[str, Any] = {
            "id": batch_id,
            "status": "pending",
            "posts": posts,
        }
        raw_link = (item.get("link_gambar") or "").strip()
        if drive_refs and raw_link and raw_link.lower() not in EMPTY_MARKERS:
            entry["drive_image_link"] = raw_link
            if note_text:
                entry["image_note"] = note_text

        topic_tag = (first_value(item, TOPIC_KEYS) or "").strip().lstrip("#").strip()
        if topic_tag and topic_tag not in EMPTY_MARKERS:
            entry["topic_tag"] = topic_tag
        scheduled_at = (schedule_overrides or {}).get(batch_id) or resolve_scheduled_at(
            item, start_date
        )
        if scheduled_at:
            entry["scheduled_at"] = scheduled_at
        require_imgs = (not skip_missing_images) and (not dry_run)
        errors = validate_entry(entry, require_local_images=require_imgs)
        if errors:
            validation_errors.extend(errors)
            continue

        new_entries.append(entry)
        added_ids.append(batch_id)
        existing_ids.add(batch_id)

    if validation_errors:
        print("\nDitemukan error validasi:", file=sys.stderr)
        for err in validation_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if not new_entries and not refreshed_existing:
        print("Tidak ada draf baru berstatus 'Disetujui' yang perlu ditambahkan.")
        return 0

    if dry_run:
        print(
            f"[DRY RUN] {len(new_entries)} entri baru dan {refreshed_existing} pembaruan gambar Drive siap ditulis ke {queue_path}:"
        )
        if new_entries:
            print(json.dumps(new_entries, indent=2, ensure_ascii=False))
        return 0

    updated_queue = existing_queue + new_entries
    with queue_path.open("w", encoding="utf-8") as f:
        json.dump(updated_queue, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(
        f"Berhasil menyimpan ke {queue_path}: {len(new_entries)} entri baru, "
        f"{refreshed_existing} entri pending diperbarui gambarnya dari Google Drive."
    )

    if mark_queued and added_ids and web_app_url and token:
        updated_count = mark_rows_queued(web_app_url, token, added_ids)
        print(f"Status Review untuk {updated_count} baris diperbarui ke 'Sudah Masuk Queue'.")

    return 0


def main() -> None:
    load_env_file()
    parser = argparse.ArgumentParser(
        description="Sinkronkan draf 'Disetujui' + gambar Google Drive dari Google Sheet ke threads_queue.json."
    )
    parser.add_argument("--url", default=os.getenv("APPS_SCRIPT_URL"), help="Web App URL dari Apps Script (opsional).")
    parser.add_argument("--token", default=os.getenv("APPS_SCRIPT_TOKEN"), help="API_TOKEN di Code.gs (opsional).")
    parser.add_argument(
        "--sheet-id",
        default=os.getenv("SPREADSHEET_ID", DEFAULT_SPREADSHEET_ID),
        help=f"Google Spreadsheet ID (default: {DEFAULT_SPREADSHEET_ID}).",
    )
    parser.add_argument(
        "--tab",
        default=None,
        help="Nama tab spesifik di Google Sheet, mis. 'Batch 7' (wajib bila tanpa Apps Script & tanpa gsheets CLI).",
    )
    parser.add_argument(
        "--no-download-drive",
        action="store_true",
        help="Jangan mengunduh otomatis gambar dari kolom Link Gambar (Google Drive).",
    )
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE_PATH)
    parser.add_argument("--images-dir", type=Path, default=DEFAULT_IMAGES_DIR)
    parser.add_argument("--dry-run", action="store_true", help="Preview hasil tanpa menulis file.")
    parser.add_argument(
        "--mark-queued",
        action="store_true",
        help="Ubah Status Review di Sheet menjadi 'Sudah Masuk Queue' setelah sukses (butuh Apps Script URL).",
    )
    parser.add_argument(
        "--skip-missing-images",
        action="store_true",
        help="Lewati error jika folder images/<Batch ID> belum ada di lokal.",
    )
    parser.add_argument(
        "--start-date",
        default=os.getenv("SCHEDULE_START_DATE"),
        help=(
            "Tanggal Hari 1 (YYYY-MM-DD) untuk kolom jadwal 'Hari N - HH:MM'. "
            "Default: env SCHEDULE_START_DATE, kolom tanggal baris, atau hari ini (WIB)."
        ),
    )
    parser.add_argument(
        "--schedule-file",
        type=Path,
        default=None,
        help=(
            "File JSON {batch_id: ISO waktu WIB} untuk menimpa jadwal dari Sheet. "
            "Dipakai bila kolom jadwal berisi nama slot tanpa jam."
        ),
    )
    parser.add_argument(
        "--prepare-folders",
        action="store_true",
        help="Buat folder images/<Batch ID> - <awal Post 1>/ beserta subfolder post1/reply1/reply2, tanpa menyentuh antrean.",
    )
    parser.add_argument(
        "--sort-images",
        action="store_true",
        help="Pindahkan gambar lepas ke subfolder post1/reply1/reply2 sesuai nama file (tanpa ganti nama).",
    )
    args = parser.parse_args()

    if args.prepare_folders or args.sort_images:
        items = (
            fetch_approved_rows(args.url, args.token)
            if (args.url and args.token)
            else fetch_approved_rows_direct(args.sheet_id, only_tab=args.tab)
        )
        prepare_image_folders(
            items,
            args.images_dir,
            sort_images=args.sort_images,
            dry_run=args.dry_run,
        )
        sys.exit(0)

    sys.exit(
        sync_sheet_to_queue(
            web_app_url=args.url,
            token=args.token,
            queue_path=args.queue,
            images_dir=args.images_dir,
            dry_run=args.dry_run,
            mark_queued=args.mark_queued,
            skip_missing_images=args.skip_missing_images,
            start_date=parse_start_date(args.start_date),
            schedule_overrides=(
                load_schedule_overrides(args.schedule_file) if args.schedule_file else None
            ),
            spreadsheet_id=args.sheet_id,
            only_tab=args.tab,
            download_drive=not args.no_download_drive,
        )
    )


if __name__ == "__main__":
    main()
