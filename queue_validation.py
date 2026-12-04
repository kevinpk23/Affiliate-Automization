"""Validasi threads_queue.json tanpa memposting apa pun ke Threads."""

import json
import os
from urllib.parse import urlparse

MAX_TEXT_LENGTH = 500


def load_queue(path: str) -> list:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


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

    return errors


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


def describe_queue(queue: list) -> str:
    lines = [f"Total utas: {len(queue)}"]
    statuses = {}
    for item in queue:
        status = item.get("status") if isinstance(item, dict) else None
        statuses[status] = statuses.get(status, 0) + 1
    for status, count in sorted(statuses.items(), key=lambda kv: str(kv[0])):
        lines.append(f"  status {status!r}: {count}")

    pending = next((i for i in queue if isinstance(i, dict) and i.get("status") == "pending"), None)
    if pending:
        lines.append(f"Utas berikutnya yang akan diposting: {pending.get('id')}")
        for idx, post in enumerate(pending.get("posts", []), start=1):
            text = post.get("text", "").strip().replace("\n", " ")
            preview = text if len(text) <= 80 else text[:77] + "..."
            image = post.get("image_url") or ""
            lines.append(
                f"  #{idx} [{len(text)} char]"
                + (f" + gambar {image}" if image else "")
                + f" | {preview}"
            )
    else:
        lines.append("Tidak ada utas berstatus 'pending'.")
    return "\n".join(lines)


def dry_run(queue_file: str) -> int:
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


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Validasi threads_queue.json tanpa memposting.")
    parser.add_argument("--queue", default="threads_queue.json", help="Path file antrean.")
    args = parser.parse_args()
    sys.exit(dry_run(args.queue))
