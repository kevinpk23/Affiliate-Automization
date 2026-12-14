import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import requests

from schedule_guard import WIB, parse_iso_wib, parse_target_schedule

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
    web_app_url: str,
    token: str,
    queue_path: Path,
    images_dir: Path,
    dry_run: bool,
    mark_queued: bool,
    skip_missing_images: bool,
    start_date: date | None = None,
    schedule_overrides: dict[str, str] | None = None,
) -> int:
    items = fetch_approved_rows(web_app_url, token)
    if items and not any(first_value(item, TOPIC_KEYS) for item in items):
        print(
            "Peringatan: payload Apps Script tidak memuat kolom 'Topic Tag', "
            "jadi topik tidak dipasang. Pastikan Code.gs mengirim 'topic_tag', "
            "lalu Deploy > Manage deployments > New version.",
            file=sys.stderr,
        )
    existing_queue = load_existing_queue(queue_path)
    existing_ids = {item["id"] for item in existing_queue if "id" in item}

    new_entries: list[dict[str, Any]] = []
    added_ids: list[str] = []
    validation_errors: list[str] = []

    for item in items:
        batch_id = item["batch_id"]
        if batch_id in existing_ids:
            print(f"Lewati '{batch_id}': sudah ada di {queue_path}.")
            continue

        raw_parts = [item.get("post_1", ""), item.get("reply_1", ""), item.get("reply_2", "")]
        image_map = resolve_image_paths(batch_id, images_dir)

        posts: list[dict[str, Any]] = []
        for idx, text in enumerate(raw_parts):
            text = text.strip()
            if not text:
                continue
            post_obj: dict[str, Any] = {"text": text}
            if idx in image_map:
                post_obj["image_paths"] = image_map[idx]
            posts.append(post_obj)

        entry = {
            "id": batch_id,
            "status": "pending",
            "posts": posts,
        }
        topic_tag = (first_value(item, TOPIC_KEYS) or "").strip().lstrip("#").strip()
        if topic_tag and topic_tag not in EMPTY_MARKERS:
            entry["topic_tag"] = topic_tag
        scheduled_at = (schedule_overrides or {}).get(batch_id) or resolve_scheduled_at(
            item, start_date
        )
        if scheduled_at:
            entry["scheduled_at"] = scheduled_at
        errors = validate_entry(entry, require_local_images=not skip_missing_images)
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

    if not new_entries:
        print("Tidak ada draf baru berstatus 'Disetujui' yang perlu ditambahkan.")
        return 0

    if dry_run:
        print(f"[DRY RUN] {len(new_entries)} entri siap ditambahkan ke {queue_path}:")
        print(json.dumps(new_entries, indent=2, ensure_ascii=False))
        return 0

    updated_queue = existing_queue + new_entries
    with queue_path.open("w", encoding="utf-8") as f:
        json.dump(updated_queue, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"Berhasil menambahkan {len(new_entries)} entri ke {queue_path}.")

    if mark_queued and added_ids:
        updated_count = mark_rows_queued(web_app_url, token, added_ids)
        print(f"Status Review untuk {updated_count} baris diperbarui ke 'Sudah Masuk Queue'.")

    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sinkronkan draf 'Disetujui' dari Google Sheet via Apps Script Web App."
    )
    parser.add_argument("--url", default=os.getenv("APPS_SCRIPT_URL"), help="Web App URL dari Apps Script.")
    parser.add_argument("--token", default=os.getenv("APPS_SCRIPT_TOKEN"), help="API_TOKEN di Code.gs.")
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE_PATH)
    parser.add_argument("--images-dir", type=Path, default=DEFAULT_IMAGES_DIR)
    parser.add_argument("--dry-run", action="store_true", help="Preview hasil tanpa menulis file.")
    parser.add_argument(
        "--mark-queued",
        action="store_true",
        help="Ubah Status Review di Sheet menjadi 'Sudah Masuk Queue' setelah sukses.",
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

    if not args.url or not args.token:
        print(
            "Error: --url dan --token wajib diisi (atau set env APPS_SCRIPT_URL & APPS_SCRIPT_TOKEN).",
            file=sys.stderr,
        )
        sys.exit(2)

    if args.prepare_folders or args.sort_images:
        items = fetch_approved_rows(args.url, args.token)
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
        )
    )


if __name__ == "__main__":
    main()
