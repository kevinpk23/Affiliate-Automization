"""Validasi threads_queue.json tanpa memposting apa pun ke Threads."""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from schedule_guard import MIN_GAP_MINUTES, WIB, parse_iso_wib

MAX_TEXT_LENGTH = 500

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
# Threads menolak/me-resize gambar yang terlalu besar; 8 MB adalah batas aman.
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGES_PER_POST = 10


def load_queue(path: str) -> list:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def collect_image_files(image_paths) -> tuple[list[str], list[str]]:
    """Ubah `image_paths` menjadi daftar file gambar + daftar path bermasalah.

    Setiap entri boleh berupa file gambar langsung, folder batch
    (`images/<batch-id>/`), atau subfolder per bagian
    (`images/<batch-id>/post1/`, `.../reply1/`, `.../reply2/`).
    Subfolder ditelusuri rekursif, urutan file dipertahankan dan duplikat dibuang.
    """
    files: list[str] = []
    problems: list[str] = []

    for raw in image_paths or []:
        if not isinstance(raw, str) or not raw.strip():
            problems.append(f"{raw!r} (path kosong/bukan string)")
            continue

        path = Path(raw.strip())
        if path.is_dir():
            found = sorted(
                f
                for f in path.rglob("*")
                if f.is_file() and f.suffix.lower() in IMAGE_EXTS
            )
            if not found:
                problems.append(f"{raw} (folder tanpa gambar {sorted(IMAGE_EXTS)})")
            files.extend(str(f) for f in found)
        elif path.is_file():
            if path.suffix.lower() in IMAGE_EXTS:
                files.append(str(path))
            else:
                problems.append(f"{raw} (ekstensi tidak didukung, hanya {sorted(IMAGE_EXTS)})")
        else:
            problems.append(f"{raw} (tidak ditemukan)")

    seen: set[str] = set()
    unique: list[str] = []
    for f in files:
        key = os.path.normcase(os.path.abspath(f))
        if key not in seen:
            seen.add(key)
            unique.append(f)

    return unique, problems


def validate_post(post, item_id: str, idx: int) -> list:
    errors = []
    label = f"{item_id} post #{idx}"
    if not isinstance(post, dict):
        return [f"{label}: harus berupa objek JSON"]

    text = post.get("text")
    if not isinstance(text, str):
        errors.append(f"{label}: 'text' wajib ada dan berupa string")
    elif not text.strip():
        errors.append(f"{label}: 'text' kosong")
    elif len(text.strip()) > MAX_TEXT_LENGTH:
        errors.append(
            f"{label}: 'text' {len(text.strip())} karakter, melebihi batas {MAX_TEXT_LENGTH}"
        )

    image_url = post.get("image_url")
    if image_url is not None and image_url != "":
        if not isinstance(image_url, str):
            errors.append(f"{label}: 'image_url' harus berupa string")
        else:
            parsed = urlparse(image_url.strip())
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                errors.append(f"{label}: 'image_url' bukan URL http(s) yang valid: {image_url}")

    image_paths = post.get("image_paths")
    if image_paths is not None:
        if not isinstance(image_paths, list):
            errors.append(f"{label}: 'image_paths' harus berupa array string")
        elif not all(isinstance(p, str) for p in image_paths):
            errors.append(f"{label}: 'image_paths' hanya boleh berisi string path")
        elif not image_paths:
            errors.append(f"{label}: 'image_paths' kosong; hapus field jika tanpa gambar")

    return errors


def image_warnings(post, item_id: str, idx: int) -> list:
    """Peringatan (bukan error) soal gambar: path hilang, ukuran, atau jumlah."""
    if not isinstance(post, dict):
        return []

    paths = post.get("image_paths")
    if not paths or not isinstance(paths, list):
        return []

    label = f"{item_id} post #{idx}"
    files, problems = collect_image_files(paths)
    warnings = [f"{label}: gambar tidak dipakai -> {problem}" for problem in problems]

    if len(files) > MAX_IMAGES_PER_POST:
        warnings.append(
            f"{label}: {len(files)} gambar, Threads maksimal {MAX_IMAGES_PER_POST} per bagian"
        )

    for f in files:
        try:
            size = os.path.getsize(f)
        except OSError as exc:
            warnings.append(f"{label}: {f} tidak bisa dibaca ({exc.__class__.__name__})")
            continue
        if size > MAX_IMAGE_BYTES:
            warnings.append(
                f"{label}: {f} {size / (1024 * 1024):.1f} MB, melebihi batas "
                f"{MAX_IMAGE_BYTES // (1024 * 1024)} MB"
            )

    return warnings


def validate_queue(queue) -> list:
    errors = []
    if not isinstance(queue, list):
        return ["Isi file harus berupa array JSON"]
    if not queue:
        return ["Antrean kosong: tidak ada utas sama sekali"]

    seen_ids = set()
    for i, item in enumerate(queue, start=1):
        if not isinstance(item, dict):
            errors.append(f"Item #{i}: harus berupa objek JSON")
            continue

        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id.strip():
            errors.append(f"Item #{i}: 'id' wajib ada dan berupa string tidak kosong")
            item_id = f"Item #{i}"
        elif item_id in seen_ids:
            errors.append(f"{item_id}: 'id' duplikat")
        else:
            seen_ids.add(item_id)

        status = item.get("status")
        if not isinstance(status, str) or not status.strip():
            errors.append(f"{item_id}: 'status' wajib ada (misal 'pending' atau 'posted')")

        posts = item.get("posts")
        if not isinstance(posts, list) or not posts:
            errors.append(f"{item_id}: 'posts' harus berupa array dengan minimal 1 post")
            continue

        for idx, post in enumerate(posts, start=1):
            errors.extend(validate_post(post, item_id, idx))

    return errors


def collect_warnings(queue) -> list:
    warnings = []
    for item in queue:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id") if isinstance(item.get("id"), str) else "Item"
        for idx, post in enumerate(item.get("posts") or [], start=1):
            warnings.extend(image_warnings(post, item_id, idx))
    return warnings


def schedule_warnings(queue, min_gap_minutes: int = MIN_GAP_MINUTES) -> list:
    """Peringatan bila jadwal membuat dua utas tayang terlalu rapat.

    Rantai yang diperiksa: waktu posting terakhir, lalu semua utas pending yang
    punya `scheduled_at`, berurutan. Jeda di bawah `min_gap_minutes` dianggap
    menumpuk dan bisa menurunkan performa akun.
    """
    if not isinstance(queue, list):
        return []

    upcoming: list[tuple[datetime, str]] = []
    last_posted: tuple[datetime, str] | None = None

    for item in queue:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id") if isinstance(item.get("id"), str) else "Item"
        status = item.get("status")
        if status == "pending":
            dt = parse_iso_wib(item.get("scheduled_at"))
            if dt is not None:
                upcoming.append((dt, item_id))
        elif status == "posted":
            dt = parse_iso_wib(item.get("posted_at"))
            if dt is not None and (last_posted is None or dt > last_posted[0]):
                last_posted = (dt, item_id)

    upcoming.sort(key=lambda pair: pair[0])
    chain = ([last_posted] if last_posted else []) + upcoming

    warnings = []
    for (a_dt, a_id), (b_dt, b_id) in zip(chain, chain[1:]):
        gap_minutes = (b_dt - a_dt).total_seconds() / 60
        if gap_minutes < min_gap_minutes:
            warnings.append(
                f"jadwal {a_id} -> {b_id} hanya {gap_minutes:.0f} menit "
                f"(minimal {min_gap_minutes} menit)"
            )
    return warnings


def describe_queue(queue: list) -> str:
    lines = [f"Total utas: {len(queue)}"]
    statuses = {}
    for item in queue:
        status = item.get("status") if isinstance(item, dict) else None
        statuses[status] = statuses.get(status, 0) + 1
    for status, count in sorted(statuses.items(), key=lambda kv: str(kv[0])):
        lines.append(f"  status {status!r}: {count}")

    pending_items = [
        i for i in queue if isinstance(i, dict) and i.get("status") == "pending"
    ]
    # Urutkan menurut jadwal; utas tanpa `scheduled_at` dianggap paling awal.
    pending = min(
        pending_items,
        key=lambda i: parse_iso_wib(i.get("scheduled_at"))
        or datetime(1970, 1, 1, tzinfo=WIB),
        default=None,
    )
    if pending:
        lines.append(f"Utas berikutnya yang akan diposting: {pending.get('id')}")
        for idx, post in enumerate(pending.get("posts", []), start=1):
            text = post.get("text", "").strip().replace("\n", " ")
            preview = text if len(text) <= 80 else text[:77] + "..."
            files, _problems = collect_image_files(post.get("image_paths") or [])
            image = post.get("image_url") or ""
            detail = f" + gambar {image}" if image else ""
            if files:
                detail += f" + {len(files)} file lokal"
            lines.append(f"  #{idx} [{len(text)} char]{detail} | {preview}")
    else:
        lines.append("Tidak ada utas berstatus 'pending'.")
    return "\n".join(lines)


def dry_run(queue_file: str, check_images: bool = True) -> int:
    """Cetak hasil validasi + ringkasan. Kembalikan 0 jika valid, 1 jika ada error."""
    print(f"[dry-run] Memvalidasi {queue_file} (tidak ada yang diposting)")

    if not os.path.exists(queue_file):
        print(f"[dry-run] GAGAL: file tidak ditemukan: {queue_file}")
        return 1

    try:
        queue = load_queue(queue_file)
    except json.JSONDecodeError as e:
        print(f"[dry-run] GAGAL: JSON tidak valid: {e}")
        return 1

    errors = validate_queue(queue)
    if errors:
        print(f"[dry-run] GAGAL: {len(errors)} masalah ditemukan")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("[dry-run] Valid: struktur antrean OK")

    rapat = schedule_warnings(queue)
    if rapat:
        print(f"[dry-run] Peringatan jeda jadwal: {len(rapat)}")
        for warn in rapat:
            print(f"  ! {warn}")
    else:
        print(f"[dry-run] Peringatan jeda jadwal: tidak ada (semua jeda >= {MIN_GAP_MINUTES} menit)")

    if check_images:
        warnings = collect_warnings(queue)
        if warnings:
            print(f"[dry-run] Peringatan gambar: {len(warnings)}")
            for warn in warnings:
                print(f"  ! {warn}")
        else:
            print("[dry-run] Peringatan gambar: tidak ada (semua path ada & ukuran wajar)")

    print(describe_queue(queue))
    return 0


def add_dry_run_arg(parser, default_queue: str) -> None:
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validasi antrean dan tampilkan ringkasan tanpa memposting ke Threads.",
    )
    parser.add_argument(
        "--queue",
        default=default_queue,
        help=f"Path file antrean (default: {default_queue}).",
    )
    parser.add_argument(
        "--no-check-images",
        dest="check_images",
        action="store_false",
        help="Lewati peringatan path/ukuran gambar saat --dry-run.",
    )
    parser.set_defaults(check_images=True)


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Validasi threads_queue.json tanpa memposting.")
    parser.add_argument("--queue", default="threads_queue.json", help="Path file antrean.")
    parser.add_argument(
        "--no-check-images",
        dest="check_images",
        action="store_false",
        help="Lewati peringatan path/ukuran gambar.",
    )
    parser.set_defaults(check_images=True)
    args = parser.parse_args()
    sys.exit(dry_run(args.queue, check_images=args.check_images))
