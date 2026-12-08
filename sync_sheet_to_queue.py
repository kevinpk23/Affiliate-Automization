import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import requests

DEFAULT_QUEUE_PATH = Path("threads_queue.json")
DEFAULT_IMAGES_DIR = Path("images")

MAX_TEXT_LENGTH = 500
MAX_IMAGE_BYTES = 8 * 1024 * 1024
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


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


def prepare_image_folders(
    items: list[dict[str, Any]], images_dir: Path, only_affiliate: bool = False
) -> None:
    """Buatkan folder lokal di images/ untuk setiap draf yang Disetujui."""
    images_dir.mkdir(parents=True, exist_ok=True)
    created = 0
    for item in items:
        batch_id = item["batch_id"]
        if only_affiliate and item.get("tipe", "").lower() != "affiliate":
            continue
        if find_batch_dir(batch_id, images_dir) is not None:
            continue

        folder_name = make_folder_name(batch_id, item.get("post_1", ""))
        target_dir = images_dir / folder_name
        target_dir.mkdir(parents=True, exist_ok=True)
        created += 1
        print(f"Folder dibuat: {target_dir.as_posix()}/")

    print(f"Selesai: {created} folder baru disiapkan di {images_dir.as_posix()}/.")


def resolve_image_paths(batch_id: str, images_dir: Path) -> dict[int, list[str]]:
    """Petakan folder images/<batch_id>... ke Post 1 atau subfolder post1/reply1/reply2."""
    mapping: dict[int, list[str]] = {}
    batch_dir = find_batch_dir(batch_id, images_dir)

    if batch_dir is not None:
        subfolder_map = {"post1": 0, "reply1": 1, "reply2": 2}
        found_subfolder = False
        for folder_name, post_idx in subfolder_map.items():
            sub_dir = batch_dir / folder_name
            if sub_dir.is_dir() and any(sub_dir.iterdir()):
                mapping[post_idx] = [sub_dir.as_posix()]
                found_subfolder = True

        if not found_subfolder and any(batch_dir.iterdir()):
            mapping[0] = [batch_dir.as_posix()]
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
) -> int:
    items = fetch_approved_rows(web_app_url, token)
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
        "--prepare-folders",
        action="store_true",
        help="Buat folder images/<Batch ID> - <awal Post 1>/ untuk draf Disetujui, tanpa menyentuh antrean.",
    )
    args = parser.parse_args()

    if not args.url or not args.token:
        print(
            "Error: --url dan --token wajib diisi (atau set env APPS_SCRIPT_URL & APPS_SCRIPT_TOKEN).",
            file=sys.stderr,
        )
        sys.exit(2)

    if args.prepare_folders:
        items = fetch_approved_rows(args.url, args.token)
        prepare_image_folders(items, args.images_dir)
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
        )
    )


if __name__ == "__main__":
    main()
