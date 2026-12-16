"""Siapkan folder gambar untuk setiap utas pending.

Folder dibuat dengan pola yang sama seperti sync Sheet:
`images/<Batch ID> - <potongan awal Post 1>/post1|reply1|reply2/`.
Folder yang belum ada dibuat; folder yang sudah ada tidak diubah.

Dengan default `--attach`, bagian yang sudah berisi file gambar dan belum punya
`image_paths` diberi path foldernya. Folder kosong sengaja tidak dipasang:
poster menolak path folder tanpa gambar. Jalankan skrip ini lagi setelah Anda
menambah gambar, lalu `image_paths` terisi otomatis.
"""

import argparse
import json
from pathlib import Path

from sync_sheet_to_queue import make_folder_name

PARTS = ("post1", "reply1", "reply2")
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def has_images(path: Path) -> bool:
    return any(f.is_file() and f.suffix.lower() in IMAGE_EXTS for f in path.rglob("*"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Buat folder gambar untuk utas pending.")
    parser.add_argument("--queue", default="threads_queue.json", help="Path file antrean.")
    parser.add_argument("--images", default="images", help="Folder induk gambar.")
    parser.add_argument(
        "--batch-prefix",
        default="",
        help="Hanya proses utas pending yang ID-nya diawali prefix ini, mis. b4- atau b3-.",
    )
    parser.add_argument(
        "--no-attach",
        action="store_true",
        help="Hanya buat folder, jangan tambahkan image_paths ke antrean.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Tampilkan rencana tanpa membuat folder atau mengubah antrean.",
    )
    args = parser.parse_args()

    queue_path = Path(args.queue)
    queue = json.loads(queue_path.read_text(encoding="utf-8"))
    images_dir = Path(args.images)

    created: list[str] = []
    attached = 0

    for item in queue:
        if item.get("status") != "pending" or not item.get("posts"):
            continue
        if args.batch_prefix and not item.get("id", "").startswith(args.batch_prefix):
            continue

        folder = make_folder_name(item["id"], item["posts"][0]["text"])
        base = images_dir / folder
        print(f"{item['id']}: {base.as_posix()}")

        for part in PARTS:
            path = base / part
            if path.is_dir():
                continue
            created.append(path.as_posix())
            if not args.dry_run:
                path.mkdir(parents=True, exist_ok=True)

        if args.no_attach:
            continue
        for idx, part in enumerate(PARTS):
            if idx >= len(item["posts"]):
                continue
            post = item["posts"][idx]
            if post.get("image_paths"):
                continue
            if not has_images(base / part):
                continue
            post["image_paths"] = [(base / part).as_posix()]
            attached += 1

    if not args.dry_run:
        queue_path.write_text(
            json.dumps(queue, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    print(f"\nFolder baru: {len(created)}")
    print(f"Bagian diberi image_paths: {attached}")
    if args.dry_run:
        print("[DRY RUN] tidak ada yang diubah.")


if __name__ == "__main__":
    main()
