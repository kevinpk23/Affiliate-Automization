import argparse
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

from queue_validation import add_dry_run_arg, dry_run

QUEUE_FILE = "threads_queue.json"
LOCAL_SESSION_FILE = "threads_session.json"
VALID_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
BASE_URL = "https://www.threads.com"

TEXTBOX = 'div[role="textbox"], [contenteditable="true"]'
REPLY_BOX = 'div[role="textbox"][aria-placeholder*="Balas"], div[role="textbox"][aria-placeholder*="Reply"]'
COMPOSE_SELECTORS = [
    'div[role="button"]:has-text("Apa yang baru")',
    'div[role="button"]:has-text("What\'s new")',
    'div[role="button"]:has-text("Start a thread")',
    'div[role="button"]:has-text("Mulai utas")',
    'a[href="/new"]',
]
POST_BUTTON = re.compile(r"^(Kirim|Post|Posting|Bagikan)$", re.I)


def resolve_image_files(image_paths: list[str]) -> list[str]:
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


def launch_browser(p):
    """Pakai Chrome yang terinstall; fallback ke Chromium bawaan Playwright."""
    try:
        return p.chromium.launch(headless=True, channel="chrome")
    except Exception:
        return p.chromium.launch(headless=True)


def wait_until(page, predicate, timeout: float, interval: float = 0.5) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if predicate():
                return True
        except Exception:
            pass
        page.wait_for_timeout(int(interval * 1000))
    return False


def count_blob_images(dialog) -> int:
    return dialog.evaluate(
        "(d) => Array.from(d.querySelectorAll('img')).filter(i => i.src.startsWith('blob:')).length"
    )


def open_composer(page) -> bool:
    for selector in COMPOSE_SELECTORS:
        locator = page.locator(selector).first
        try:
            if page.locator(selector).count() and locator.is_visible():
                locator.click(timeout=10000)
                page.wait_for_timeout(2500)
                if page.locator('div[role="dialog"]').count():
                    return True
        except Exception:
            continue
    return False


def send_button(dialog):
    for name in ("Kirim", "Post", "Posting", "Bagikan"):
        candidate = dialog.get_by_role("button", name=re.compile(rf"^{name}$", re.I)).last
        try:
            if candidate.count() and candidate.is_visible():
                return candidate
        except Exception:
            continue
    return dialog.get_by_role("button", name=POST_BUTTON).last


def attach_images(page, dialog, files: list[str]) -> None:
    before = count_blob_images(dialog)
    dialog.locator('input[type="file"]').last.set_input_files(files)
    if not wait_until(page, lambda: count_blob_images(dialog) > before, timeout=45):
        raise RuntimeError("Gambar tidak muncul sebagai pratinjau di komposer.")
    wait_until(
        page,
        lambda: dialog.get_by_text(re.compile(r"mengunggah|uploading", re.I)).count() == 0,
        timeout=60,
    )
    page.wait_for_timeout(2000)


def type_and_verify(page, dialog, text: str) -> None:
    editor = dialog.locator(TEXTBOX).last
    editor.click()
    page.wait_for_timeout(300)
    page.keyboard.insert_text(text)
    if not wait_until(page, lambda: text[:30].lower() in editor.inner_text().lower(), timeout=15):
        raise RuntimeError("Teks tidak masuk ke editor Threads.")


def submit(page, dialog) -> None:
    button = send_button(dialog)
    if button.get_attribute("aria-disabled") == "true":
        raise RuntimeError("Tombol Kirim nonaktif, posting dibatalkan.")
    button.click(timeout=15000)
    dialog.wait_for(state="hidden", timeout=90000)
    page.wait_for_timeout(4000)


def find_post_url(page, needle: str, timeout: float = 30) -> str | None:
    """Cari permalink postingan yang memuat potongan teks tertentu di halaman profil."""
    end = time.time() + timeout
    while time.time() < end:
        found = page.evaluate(
            """(needle) => {
                const links = Array.from(document.querySelectorAll('a[href*="/post/"]'));
                for (const a of links) {
                    let box = a;
                    for (let i = 0; i < 8 && box.parentElement; i++) {
                        box = box.parentElement;
                        const text = (box.innerText || '');
                        if (text.includes(needle)) {
                            const href = a.getAttribute('href');
                            if (href && href.includes('/post/')) return href;
                        }
                    }
                }
                return null;
            }""",
            needle,
        )
        if found:
            return found if found.startswith("http") else BASE_URL + found
        page.mouse.wheel(0, 700)
        page.wait_for_timeout(2000)
    return None


def publish_root(page, post: dict) -> str | None:
    """Publikasikan bagian pertama lewat komposer, kembalikan permalink-nya."""
    if not open_composer(page):
        raise RuntimeError(
            "Tombol tulis utas tidak ditemukan. Kemungkinan sesi tampil sebagai guest "
            "atau UI Threads berubah. Jalankan ulang save_session.py."
        )

    dialog = page.locator('div[role="dialog"]').last
    dialog.wait_for(state="visible", timeout=15000)
    page.wait_for_timeout(1500)

    type_and_verify(page, dialog, post["text"].strip())
    image_files = resolve_image_files(post.get("image_paths", []))
    if image_files:
        attach_images(page, dialog, image_files)
    submit(page, dialog)

    page.goto(f"{BASE_URL}/", wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(4000)

    profile = page.evaluate(
        """() => { const a = Array.from(document.querySelectorAll('a[href^="/@"]'))
                     .find(x => /^\\/@[^/]+$/.test(x.getAttribute('href')));
                   return a ? a.getAttribute('href') : null; }"""
    )
    if profile:
        page.goto(BASE_URL + profile, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(5000)
    return find_post_url(page, post["text"].strip()[:30])


def publish_reply(page, parent_url: str, post: dict) -> str | None:
    """Balas postingan induk dengan satu bagian, kembalikan permalink balasan."""
    page.goto(parent_url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(5000)

    box = page.locator(REPLY_BOX).first
    box.wait_for(state="visible", timeout=20000)
    box.click()
    page.wait_for_timeout(1200)
    page.keyboard.insert_text(post["text"].strip())
    page.wait_for_timeout(1500)

    expand = page.get_by_role("button", name=re.compile(r"Perluas komposer|Expand composer", re.I))
    if expand.count():
        expand.first.click()
        page.wait_for_timeout(2500)

    dialog = page.locator('div[role="dialog"]').last
    dialog.wait_for(state="visible", timeout=15000)
    page.wait_for_timeout(1500)

    if post["text"].strip()[:30].lower() not in dialog.locator(TEXTBOX).last.inner_text().lower():
        type_and_verify(page, dialog, post["text"].strip())

    image_files = resolve_image_files(post.get("image_paths", []))
    if image_files:
        attach_images(page, dialog, image_files)

    submit(page, dialog)

    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(5000)
    return find_post_url(page, post["text"].strip()[:30]) or parent_url


def pick_target_item(queue: list[dict], item_id: str | None = None) -> dict | None:
    """Ambil TEPAT satu item: `--item` tertentu, atau item 'pending' pertama.

    Fungsi ini sengaja tidak pernah mengembalikan lebih dari satu item, supaya
    satu eksekusi skrip hanya mungkin mempublikasikan satu utas.
    """
    if item_id:
        return next((item for item in queue if item.get("id") == item_id), None)
    return next((item for item in queue if item.get("status") == "pending"), None)


def main():
    parser = argparse.ArgumentParser(description="Posting utas Threads lewat Playwright.")
    add_dry_run_arg(parser, QUEUE_FILE)
    parser.add_argument("--item", help="ID utas tertentu (default: item 'pending' pertama).")
    parser.add_argument(
        "--post-url",
        help="Permalink bagian #1 yang sudah tayang; bagian berikutnya dikirim sebagai balasan.",
    )
    args = parser.parse_args()

    if args.dry_run:
        sys.exit(dry_run(args.queue))

    with open(args.queue, "r", encoding="utf-8") as f:
        queue = json.load(f)

    target_item = pick_target_item(queue, args.item)
    if not target_item:
        if args.item:
            print(f"Utas dengan id {args.item!r} tidak ada di antrean.")
        else:
            print("Tidak ada utas berstatus 'pending' di antrean.")
        return

    posts = target_item.get("posts", [])
    for idx, p in enumerate(posts, start=1):
        if len(p["text"].strip()) > 500:
            raise ValueError(f"Post #{idx} pada {target_item.get('id')} melebihi 500 karakter.")

    session_path = get_session_path()
    print(f"Memproses utas: {target_item.get('id')} ({len(posts)} bagian)")

    with sync_playwright() as p:
        browser = launch_browser(p)
        context = browser.new_context(
            storage_state=session_path,
            viewport={"width": 1280, "height": 900},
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
            page.goto(f"{BASE_URL}/", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(5000)

            if "login" in page.url.lower():
                raise RuntimeError("Sesi login kadaluwarsa. Jalankan ulang save_session.py.")

            if args.post_url:
                parent_url = args.post_url
                print(f"  #1: sudah tayang ({parent_url})")
                remaining = list(enumerate(posts[1:], start=2))
            else:
                root_url = publish_root(page, posts[0])
                print(f"  #1: tayang" + (f" ({root_url})" if root_url else ""))
                parent_url = root_url
                remaining = list(enumerate(posts[1:], start=2))

            for idx, post in remaining:
                if not parent_url:
                    raise RuntimeError(f"Permalink bagian #{idx - 1} tidak ditemukan, percabangan dihentikan.")
                images = resolve_image_files(post.get("image_paths", []))
                new_url = publish_reply(page, parent_url, post)
                print(f"  #{idx}: tayang sebagai balasan" + (f" ({new_url})" if new_url else ""))
                parent_url = new_url
                if images:
                    print(f"     + {len(images)} gambar")

        except Exception as e:
            shot = Path(tempfile.gettempdir()) / "threads_post_error.png"
            try:
                page.screenshot(path=str(shot))
            except Exception:
                pass
            print(f"Terjadi error: {e}")
            print(f"Screenshot: {shot}")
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
