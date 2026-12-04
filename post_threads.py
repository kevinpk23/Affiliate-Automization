import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
import requests

from queue_validation import add_dry_run_arg, dry_run

BASE_URL = "https://graph.threads.net/v1.0"
QUEUE_FILE = "threads_queue.json"
ACCESS_TOKEN = os.getenv("THREADS_ACCESS_TOKEN")


def create_container(text: str, reply_to_id: str = None, image_url: str = None) -> str:
    if len(text) > 500:
        raise ValueError(f"Teks melebihi 500 karakter ({len(text)} karakter): {text[:50]}...")

    payload = {
        "text": text,
        "access_token": ACCESS_TOKEN,
    }

    if image_url:
        payload["media_type"] = "IMAGE"
        payload["image_url"] = image_url
    else:
        payload["media_type"] = "TEXT"

    if reply_to_id:
        payload["reply_to_id"] = reply_to_id

    resp = requests.post(f"{BASE_URL}/me/threads", data=payload, timeout=30)
    data = resp.json()
    if "id" not in data:
        raise RuntimeError(f"Gagal membuat container: {data}")
    return data["id"]


def publish_container(creation_id: str) -> str:
    payload = {
        "creation_id": creation_id,
        "access_token": ACCESS_TOKEN,
    }
    resp = requests.post(f"{BASE_URL}/me/threads_publish", data=payload, timeout=30)
    data = resp.json()
    if "id" not in data:
        raise RuntimeError(f"Gagal publish container {creation_id}: {data}")
    return data["id"]


def main():
    parser = argparse.ArgumentParser(description="Posting utas Threads lewat Meta Graph API.")
    add_dry_run_arg(parser, QUEUE_FILE)
    args = parser.parse_args()

    if args.dry_run:
        sys.exit(dry_run(args.queue))

    if not ACCESS_TOKEN:
        print("Error: THREADS_ACCESS_TOKEN belum diset di environment/secrets.")
        sys.exit(1)

    with open(args.queue, "r", encoding="utf-8") as f:
        queue = json.load(f)

    target_item = next((item for item in queue if item.get("status") == "pending"), None)
    if not target_item:
        print("Tidak ada utas berstatus 'pending' di antrean.")
        return

    print(f"Memproses utas: {target_item.get('id')}")
    parent_post_id = None
    published_ids = []

    for idx, post in enumerate(target_item["posts"], start=1):
        text = post["text"].strip()
        image_url = post.get("image_url", "").strip() or None

        creation_id = create_container(
            text=text,
            reply_to_id=parent_post_id,
            image_url=image_url,
        )

        # Jeda agar container siap dipublikasikan oleh server Meta
        time.sleep(10 if image_url else 4)

        post_id = publish_container(creation_id)
        published_ids.append(post_id)
        parent_post_id = post_id
        print(f"  - Post #{idx} berhasil tayang (ID: {post_id})")

        # Jeda kecil sebelum membuat reply berikutnya
        if idx < len(target_item["posts"]):
            time.sleep(3)

    target_item["status"] = "posted"
    target_item["posted_at"] = datetime.now(timezone.utc).isoformat()
    target_item["published_ids"] = published_ids

    with open(args.queue, "w", encoding="utf-8") as f:
        json.dump(queue, f, indent=2, ensure_ascii=False)

    print(f"Selesai! Utas {target_item.get('id')} berhasil diunggah.")


if __name__ == "__main__":
    main()
