import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

from queue_validation import add_dry_run_arg, dry_run

QUEUE_FILE = "threads_queue.json"
LOCAL_SESSION_FILE = "threads_session.json"
VALID_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def resolve_image_files(image_paths: list[str]) -> list[str]:
    """Kumpulkan file gambar valid dari daftar path file atau direktori."""
    files = []
    for item in image_paths or []:
        p = Path(item)
        if p.is_dir():
            for f in sorted(p.iterdir()):
                if f.is_file() and f.suffix.lower() in VALID_EXTS:
                    files.append(str(f))
        elif p.is_file() and p.suffix.lower() in VALID_EXTS:
            files.append(str(p))
    return files


def get_session_path() -> str:
    env_session = os.getenv("THREADS_SESSION_JSON")
    if env_session:
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8")
        tmp.write(env_session)
        tmp.close()
        return tmp.name
    if os.path.exists(LOCAL_SESSION_FILE):
        return LOCAL_SESSION_FILE
    raise FileNotFoundError("Session tidak ditemukan. Set THREADS_SESSION_JSON atau jalankan save_session.py.")


def main():
    parser = argparse.ArgumentParser(description="Posting utas Threads lewat Playwright.")
    add_dry_run_arg(parser, QUEUE_FILE)
    args = parser.parse_args()

    if args.dry_run:
        sys.exit(dry_run(args.queue))

    with open(args.queue, "r", encoding="utf-8") as f:
        queue = json.load(f)

    target_item = next((item for item in queue if item.get("status") == "pending"), None)
    if not target_item:
        print("Tidak ada utas berstatus 'pending' di antrean.")
        return

    posts = target_item.get("posts", [])
    for idx, p in enumerate(posts, start=1):
        if len(p["text"].strip()) > 500:
            raise ValueError(f"Post #{idx} pada {target_item.get('id')} melebihi 500 karakter.")

    session_path = get_session_path()
    print(f"Memproses utas: {target_item.get('id')} ({len(posts)} bagian)")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            storage_state=session_path,
            viewport={"width": 1280, "height": 800},
            locale="id-ID",
            timezone_id="Asia/Jakarta",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()

        try:
            page.goto("https://www.threads.com/", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(4000)

            if "login" in page.url.lower() or page.get_by_text(
                re.compile(r"Katakan lebih banyak dengan Threads|Log in|Masuk", re.I)
            ).first.is_visible():
                raise RuntimeError(
                    "Sesi login kadaluwarsa atau ditolak (tampil sebagai guest). "
                    "Jalankan ulang save_session.py."
                )

            # Buka kotak tulis utas (mendukung UI bahasa Inggris & Indonesia)
            compose_trigger = page.get_by_role(
                "button", name=re.compile(r"Start a thread|Mulai utas|Create|Buat", re.I)
            ).first
            compose_trigger.click(timeout=15000)

            dialog = page.get_by_role("dialog").first
            dialog.wait_for(state="visible", timeout=15000)
            page.wait_for_timeout(1500)

            for idx, post in enumerate(posts):
                if idx > 0:
                    add_btn = dialog.get_by_role(
                        "button", name=re.compile(r"Add to thread|Tambahkan ke utas", re.I)
                    ).first
                    add_btn.click(timeout=10000)
                    page.wait_for_timeout(1000)

                textbox = dialog.get_by_role("textbox").last
                textbox.click()
                # press_sequentially agar editor React Threads mendeteksi ketikan dengan akurat
                textbox.press_sequentially(post["text"].strip(), delay=15)
                page.wait_for_timeout(1000)

                image_files = resolve_image_files(post.get("image_paths", []))
                if image_files:
                    file_input = dialog.locator('input[type="file"]').nth(idx)
                    file_input.set_input_files(image_files)
                    # Tunggu proses unggah & pratinjau gambar selesai
                    page.wait_for_timeout(4000)

            post_btn = dialog.get_by_role("button", name=re.compile(r"^Post$|^Posting$", re.I)).last
            post_btn.click(timeout=15000)

            # Tunggu dialog tertutup sebagai tanda terkirim
            dialog.wait_for(state="hidden", timeout=20000)
            page.wait_for_timeout(3000)

        except Exception as e:
            page.screenshot(path="debug_error.png")
            print(f"Terjadi error: {e}")
            browser.close()
            sys.exit(1)

        browser.close()

    target_item["status"] = "posted"
    target_item["posted_at"] = datetime.now(timezone.utc).isoformat()

    with open(args.queue, "w", encoding="utf-8") as f:
        json.dump(queue, f, indent=2, ensure_ascii=False)

    print(f"Selesai! Utas {target_item.get('id')} berhasil dipublikasikan.")


if __name__ == "__main__":
    main()
