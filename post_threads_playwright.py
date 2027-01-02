import argparse
import atexit
import json
import os
import re
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import requests
from playwright.sync_api import sync_playwright

from drive_images import extract_drive_refs, sync_drive_images_for_item
from queue_validation import (
    MAX_IMAGES_PER_POST,
    add_dry_run_arg,
    collect_image_files,
    dry_run,
)
from schedule_guard import (
    DEFAULT_COOLDOWN_MINUTES,
    MIN_GAP_MINUTES,
    WIB,
    is_cooldown_active,
    manual_post_block_reason,
    pick_next_due_thread,
)

QUEUE_FILE = "threads_queue.json"
LOCAL_SESSION_FILE = "threads_session.json"
BASE_URL = "https://www.threads.com"

# Browser remote Browserless (https://docs.browserless.io/baas/quick-start).
# Token dibaca dari env / .env, tidak pernah ditulis di kode.
BROWSERLESS_TOKEN_ENV = "BROWSERLESS_TOKEN"
BROWSERLESS_ENDPOINT_ENV = "BROWSERLESS_ENDPOINT"
DEFAULT_BROWSERLESS_ENDPOINT = "wss://production-sfo.browserless.io"
# Jalur protokol Playwright native, dipakai bila koneksi CDP gagal.
BROWSERLESS_NATIVE_PATH = "/chromium/playwright"

# Browser terpisah lokal "Chrome AI Assist" (CDP port 9222).
CHROME_CDP_URL_ENV = "CHROME_CDP_URL"
DEFAULT_CHROME_CDP_URL = "http://127.0.0.1:9222"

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
    """File gambar untuk satu bagian (Post 1 / Reply 1 / Reply 2).

    Menerima file langsung, folder batch (`images/<batch-id>/`), maupun
    subfolder per bagian (`images/<batch-id>/post1/`, `.../reply2/`).
    """
    files, _problems = collect_image_files(image_paths)
    if len(files) > MAX_IMAGES_PER_POST:
        raise RuntimeError(
            f"{len(files)} gambar pada satu bagian, Threads maksimal "
            f"{MAX_IMAGES_PER_POST}. Periksa image_paths."
        )
    return files


# Berkas sementara (mis. salinan sesi dari env) yang harus dihapus saat proses selesai.
_TEMP_FILES: list[str] = []


def _remove_file(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _cleanup_temp_files() -> None:
    """Bersihkan berkas sementara agar sesi tidak tertinggal di disk."""
    while _TEMP_FILES:
        _remove_file(_TEMP_FILES.pop())


atexit.register(_cleanup_temp_files)


def get_session_path() -> str:
    env_session = os.getenv("THREADS_SESSION_JSON")
    if env_session:
        fd, path = tempfile.mkstemp(prefix="threads_session_", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(env_session)
        except Exception:
            _remove_file(path)
            raise
        _TEMP_FILES.append(path)
        return path
    if os.path.exists(LOCAL_SESSION_FILE):
        return LOCAL_SESSION_FILE
    raise FileNotFoundError("Session tidak ditemukan. Set THREADS_SESSION_JSON atau jalankan save_session.py.")


def load_env_file(path: str = ".env") -> None:
    """Muat `KEY=VALUE` dari file .env bila ada (env yang sudah diset tidak ditimpa)."""
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            if key and key not in os.environ:
                os.environ[key] = value.strip().strip('"').strip("'")


def browserless_endpoint() -> str | None:
    """Endpoint CDP Browserless (token di query string), atau None bila token kosong."""
    token = os.getenv(BROWSERLESS_TOKEN_ENV, "").strip()
    if not token:
        return None
    endpoint = os.getenv(BROWSERLESS_ENDPOINT_ENV, "").strip() or DEFAULT_BROWSERLESS_ENDPOINT
    separator = "&" if "?" in endpoint else "?"
    return f"{endpoint}{separator}token={quote(token, safe='')}"


def browserless_native_endpoint(endpoint: str) -> str:
    """Versi protokol Playwright native dari endpoint CDP (token tetap di query)."""
    head, _, query = endpoint.partition("?")
    return f"{head.rstrip('/')}{BROWSERLESS_NATIVE_PATH}?{query}"


def connect_browserless(p):
    """Sambung ke browser Browserless: CDP dulu, lalu protokol Playwright native."""
    endpoint = browserless_endpoint()
    if not endpoint:
        return None
    # Jangan cetak endpoint utuh: query string-nya berisi token.
    print(f"Menggunakan Browserless ({endpoint.split('?')[0]})")
    try:
        # CDP tidak bergantung versi Playwright client (cara yang direkomendasikan).
        return p.chromium.connect_over_cdp(endpoint)
    except Exception as cdp_error:
        print(f"  CDP gagal ({type(cdp_error).__name__}); mencoba protokol Playwright native.")
        try:
            return p.chromium.connect(browserless_native_endpoint(endpoint))
        except Exception as native_error:
            # Pesan exception bisa memuat URL + token, jadi hanya jenisnya yang dilaporkan.
            raise RuntimeError(
                "Gagal menyambung ke Browserless lewat CDP maupun protokol Playwright "
                f"({type(cdp_error).__name__} / {type(native_error).__name__}). "
                "Periksa BROWSERLESS_TOKEN dan koneksi jaringan."
            ) from native_error


def local_cdp_url() -> str | None:
    """URL CDP Chrome AI Assist lokal, atau None bila dimatikan dengan USE_CHROME_CDP=0."""
    if os.getenv("USE_CHROME_CDP", "1").strip().lower() in ("0", "false", "no"):
        return None
    port = os.getenv("CHROME_CDP_PORT", "9222").strip() or "9222"
    return (os.getenv(CHROME_CDP_URL_ENV, "").strip() or f"http://127.0.0.1:{port}").rstrip("/")


def is_local_cdp_open(cdp_url: str | None = None, timeout: float = 1.5) -> bool:
    url = cdp_url or local_cdp_url()
    if not url:
        return False
    try:
        with urllib.request.urlopen(f"{url}/json/version", timeout=timeout):
            return True
    except Exception:
        return False


def connect_local_chrome_ai(p):
    """Sambung ke browser terpisah Chrome AI Assist bila sedang terbuka di port CDP lokal."""
    url = local_cdp_url()
    if not is_local_cdp_open(url):
        return None
    try:
        browser = p.chromium.connect_over_cdp(url)
        print(f"Menggunakan browser terpisah Chrome AI Assist ({url})")
        return browser
    except Exception as exc:
        print(f"  Info: gagal menempel ke Chrome AI Assist ({type(exc).__name__}), lanjut mode headless.")
        return None


def notify_telegram_error(message: str) -> None:
    """Kirim peringatan singkat ke Telegram bila autopost gagal dan kredensial diset."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message},
            timeout=10,
        )
    except Exception:
        pass


def sync_session_from_context(context) -> None:
    """Perbarui threads_session.json dari sesi aktif Chrome AI Assist agar mode headless ikut segar."""
    try:
        cookies = context.cookies()
        has_threads = any(
            c.get("name") == "sessionid"
            and ("threads" in c.get("domain", "") or "instagram" in c.get("domain", ""))
            for c in cookies
        )
        if has_threads:
            context.storage_state(path=LOCAL_SESSION_FILE)
    except Exception:
        pass


def check_session_readonly() -> int:
    """Cek status login Threads secara read-only tanpa memposting apa pun."""
    with sync_playwright() as p:
        attached_local = False
        remote = connect_browserless(p)
        if remote:
            browser = remote
            session_path = get_session_path()
            context = browser.new_context(
                storage_state=session_path,
                viewport={"width": 1280, "height": 900},
                locale="id-ID",
                timezone_id="Asia/Jakarta",
            )
        else:
            local_browser = connect_local_chrome_ai(p)
            if local_browser:
                attached_local = True
                browser = local_browser
                context = browser.contexts[0] if browser.contexts else browser.new_context()
            else:
                session_path = get_session_path()
                browser = launch_browser(p)
                context = browser.new_context(
                    storage_state=session_path,
                    viewport={"width": 1280, "height": 900},
                    locale="id-ID",
                    timezone_id="Asia/Jakarta",
                )

        page = context.new_page()
        try:
            page.goto(f"{BASE_URL}/", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(4500)
            if "login" in page.url.lower():
                print("[check-session] GAGAL: mengarah ke halaman login.")
                return 1
            profile = page.evaluate(
                """() => { const a = Array.from(document.querySelectorAll('a[href^="/@"]'))
                             .find(x => /^\\/@[^/]+$/.test(x.getAttribute('href')));
                           return a ? a.getAttribute('href') : null; }"""
            )
            composer_visible = any(
                page.locator(sel).count() and page.locator(sel).first.is_visible()
                for sel in COMPOSE_SELECTORS
            )
            if not profile and not composer_visible:
                print("[check-session] GAGAL: sesi tampil sebagai guest (belum login).")
                return 1
            if attached_local:
                sync_session_from_context(context)
            print(
                f"[check-session] OK: sesi Threads aktif"
                + (f" ({profile})" if profile else "")
                + (" [tersinkron ke threads_session.json]" if attached_local else "")
            )
            return 0
        finally:
            try:
                page.close()
            except Exception:
                pass
            if not attached_local:
                try:
                    browser.close()
                except Exception:
                    pass


def launch_browser(p):
    """Browser Browserless bila BROWSERLESS_TOKEN diset; jika tidak Chrome lokal."""
    remote = connect_browserless(p)
    if remote:
        return remote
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


def count_ready_previews(dialog) -> int:
    """Pratinjau blob yang gambarnya sudah benar-benar termuat."""
    return dialog.evaluate(
        """(d) => Array.from(d.querySelectorAll('img'))
            .filter(i => i.src.startsWith('blob:') && i.complete && i.naturalWidth > 0).length"""
    )


def upload_in_progress(dialog) -> bool:
    return (
        dialog.get_by_text(re.compile(r"mengunggah|uploading|memproses|processing", re.I)).count()
        > 0
    )


def file_input_for_active_block(dialog):
    """Input file milik blok komposer yang sedang aktif.

    Threads merender satu `input[type=file]` per blok post/reply di dalam dialog,
    dan blok aktif selalu berada paling akhir di DOM. Karena itu `.last` adalah
    input untuk bagian yang sedang kita isi (Post 1, Reply 1, atau Reply 2) —
    bukan `nth(idx)`, yang akan menunjuk input blok lain ketika Threads merender
    lebih dari satu blok sekaligus.
    """
    inputs = dialog.locator('input[type="file"]')
    if not inputs.count():
        return None
    return inputs.last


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


def find_send_button(dialog):
    """Locator tombol Kirim yang sedang terlihat, atau ``None`` jika tidak ada."""
    for name in ("Kirim", "Post", "Posting", "Bagikan"):
        candidate = dialog.get_by_role("button", name=re.compile(rf"^{name}$", re.I)).last
        try:
            if candidate.count() and candidate.is_visible():
                return candidate
        except Exception:
            continue

    fallback = dialog.get_by_role("button", name=POST_BUTTON)
    try:
        if fallback.count():
            return fallback.last
    except Exception:
        pass
    return None


def attach_images(page, dialog, files: list[str], label: str = "") -> None:
    """Unggah gambar ke blok yang aktif dan tunggu sampai pratinjau siap."""
    if not files:
        return
    if len(files) > MAX_IMAGES_PER_POST:
        raise RuntimeError(
            f"{label or 'Bagian ini'}: {len(files)} gambar, Threads maksimal "
            f"{MAX_IMAGES_PER_POST}."
        )

    target = file_input_for_active_block(dialog)
    if target is None:
        # Sebagian varian UI menyembunyikan input sampai tombol lampiran diklik.
        attachment = dialog.get_by_role(
            "button",
            name=re.compile(r"Lampirkan|Attach|Media|Foto|Photo", re.I),
        )
        if attachment.count():
            try:
                attachment.first.click(timeout=5000)
                page.wait_for_timeout(1200)
            except Exception:
                pass
        target = file_input_for_active_block(dialog)
    if target is None:
        raise RuntimeError(
            f"{label or 'Bagian ini'}: input unggah gambar tidak ditemukan di komposer aktif."
        )

    before = count_blob_images(dialog)
    expected = before + len(files)
    target.set_input_files(files)

    if not wait_until(page, lambda: count_blob_images(dialog) >= expected, timeout=60):
        raise RuntimeError(
            f"{label or 'Bagian ini'}: pratinjau gambar tidak muncul "
            f"({count_blob_images(dialog) - before} dari {len(files)})."
        )
    if not wait_until(
        page,
        lambda: count_ready_previews(dialog) >= expected and not upload_in_progress(dialog),
        timeout=120,
    ):
        raise RuntimeError(
            f"{label or 'Bagian ini'}: unggahan gambar belum selesai; posting dibatalkan."
        )
    page.wait_for_timeout(2000)


def type_and_verify(page, dialog, text: str) -> None:
    editor = dialog.locator(TEXTBOX).last
    editor.click()
    page.wait_for_timeout(300)
    page.keyboard.insert_text(text)
    if not wait_until(page, lambda: text[:30].lower() in editor.inner_text().lower(), timeout=15):
        raise RuntimeError("Teks tidak masuk ke editor Threads.")


# Kolom topik ada di dalam komposer (dialog), bukan di halaman. Di Threads web
# Indonesia placeholder-nya "Komunitas atau topik"; versi Inggris
# "Community or topic". Dulu skrip hanya mencari "Tambahkan topik" sehingga
# kolom ini tidak pernah ditemukan.
TOPIC_SELECTORS = [
    'input[placeholder*="Komunitas atau topik" i]',
    'input[placeholder*="Community or topic" i]',
    'input[placeholder*="Tambahkan topik" i]',
    'input[placeholder*="Add a topic" i]',
    'input[aria-label*="topik" i]',
    'input[aria-label*="topic" i]',
]

TOPIC_OPTION_SELECTORS = (
    '[role="listbox"] [role="option"], [role="menu"] [role="menuitem"]'
)


def find_topic_input(dialog):
    """Locator kolom topik di dalam dialog komposer, atau ``None``."""
    for sel in TOPIC_SELECTORS:
        loc = dialog.locator(sel).first
        try:
            if loc.count() > 0 and loc.is_visible():
                return loc
        except Exception:
            continue
    return None


def set_topic_tag(page, dialog, topic_tag: str) -> bool:
    """Pasang topic tag pada Post 1 dan pastikan nilainya benar-benar terisi."""
    tag = (topic_tag or "").strip().lstrip("#").strip()
    if not tag:
        return True

    topic_input = find_topic_input(dialog)

    # Sebagian versi UI menyembunyikan kolom di balik tombol teks.
    if topic_input is None:
        trigger = dialog.get_by_text("Tambahkan topik", exact=False).or_(
            dialog.get_by_text("Add a topic", exact=False)
        ).first
        try:
            if trigger.count() > 0 and trigger.is_visible():
                trigger.click()
                page.wait_for_timeout(600)
                topic_input = find_topic_input(dialog)
        except Exception:
            topic_input = None

    if topic_input is None:
        print(f"Peringatan: kolom topik tidak ditemukan, tag '{tag}' tidak dipasang.")
        return False

    topic_input.click()
    page.wait_for_timeout(400)
    page.keyboard.type(tag, delay=80)
    page.wait_for_timeout(2000)

    # Pilih saran yang teksnya paling cocok; kalau tidak ada, pakai saran pertama.
    options = dialog.locator(TOPIC_OPTION_SELECTORS)
    picked = False
    try:
        total = min(options.count(), 12)
        for i in range(total):
            text = (options.nth(i).inner_text() or "").strip().splitlines()[0].strip()
            if text.lower() == tag.lower():
                options.nth(i).click()
                picked = True
                break
        if not picked and options.count() > 0:
            options.first.click()
            picked = True
    except Exception:
        picked = False

    if not picked:
        topic_input.press("Enter")

    page.wait_for_timeout(1200)

    try:
        value = topic_input.input_value().strip()
    except Exception:
        value = ""

    if value.lstrip("#").strip().lower() != tag.lower():
        print(
            f"Peringatan: tag '{tag}' belum terpasang "
            f"(isi kolom topik: {value!r})."
        )
        return False
    return True


def submit(page, dialog, label: str = "Bagian ini") -> None:
    # Jangan pernah klik Kirim selagi gambar masih diunggah.
    if not wait_until(page, lambda: not upload_in_progress(dialog), timeout=120):
        raise RuntimeError(f"{label}: unggahan gambar belum selesai; posting dibatalkan.")

    # Kasus 1: tombol tidak ada sama sekali (UI berubah / komposer tertutup).
    button = find_send_button(dialog)
    if button is None:
        raise RuntimeError(
            f"{label}: tombol Kirim tidak ditemukan di komposer "
            "(kemungkinan UI Threads berubah atau komposer tertutup); posting dibatalkan."
        )

    # Kasus 2: tombol ada tapi masih nonaktif.
    def send_ready() -> bool:
        current = find_send_button(dialog)
        return current is not None and current.get_attribute("aria-disabled") != "true"

    if not wait_until(page, send_ready, timeout=45):
        if find_send_button(dialog) is None:
            raise RuntimeError(
                f"{label}: tombol Kirim hilang saat menunggu aktif; posting dibatalkan."
            )
        raise RuntimeError(
            f"{label}: tombol Kirim nonaktif (aria-disabled=true); posting dibatalkan."
        )

    button = find_send_button(dialog) or button
    button.click(timeout=15000)
    dialog.wait_for(state="hidden", timeout=90000)
    page.wait_for_timeout(4000)


def _compact(text: str) -> str:
    """Buang semua spasi dan samakan huruf kecil untuk pencocokan teks."""
    return re.sub(r"\s+", "", text).lower()


def find_post_url(page, needle: str, timeout: float = 45) -> str | None:
    """Cari permalink postingan yang memuat potongan teks tertentu di halaman profil.

    Spasi diabaikan saat mencocokkan, karena Threads memecah mention/hashtag ke
    baris sendiri sehingga teks utuh tidak lagi berurutan persis.
    """
    needle = _compact(needle)[:40]
    end = time.time() + timeout
    while time.time() < end:
        found = page.evaluate(
            """(needle) => {
                const links = Array.from(document.querySelectorAll('a[href*="/post/"]'));
                for (const a of links) {
                    let box = a;
                    for (let i = 0; i < 8 && box.parentElement; i++) {
                        box = box.parentElement;
                        const text = (box.innerText || '').replace(/\\s+/g, '').toLowerCase();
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


def publish_root(page, post: dict, topic_tag: str | None = None) -> str | None:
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
        attach_images(page, dialog, image_files, label="Post 1")
        print(f"  #1: {len(image_files)} gambar diunggah")
    if topic_tag:
        if set_topic_tag(page, dialog, topic_tag):
            print(f"  #1: topik '{topic_tag.lstrip('#')}' dipasang")
        else:
            print(f"  #1: topik '{topic_tag.lstrip('#')}' GAGAL dipasang, lanjut tanpa tag.")
    submit(page, dialog, label="Post 1")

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


def publish_reply(page, parent_url: str, post: dict, label: str = "Reply") -> str | None:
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
        attach_images(page, dialog, image_files, label=label)

    submit(page, dialog, label=label)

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
    parser.add_argument(
        "--min-cooldown",
        type=int,
        default=DEFAULT_COOLDOWN_MINUTES,
        help=(
            "Jeda minimal (menit) setelah posting terakhir pada mode otomatis "
            f"(default: {DEFAULT_COOLDOWN_MINUTES})."
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help=(
            "Tetap posting walau jadwalnya belum tiba atau jeda "
            f"{MIN_GAP_MINUTES} menit sejak utas sebelumnya belum lewat."
        ),
    )
    parser.add_argument(
        "--check-session",
        action="store_true",
        help="Cek validitas sesi login Threads secara read-only tanpa memposting apa pun.",
    )
    args = parser.parse_args()
    load_env_file()

    if args.dry_run:
        sys.exit(dry_run(args.queue, check_images=args.check_images))

    if args.check_session:
        sys.exit(check_session_readonly())

    with open(args.queue, "r", encoding="utf-8") as f:
        queue = json.load(f)

    if args.item:
        # Mode manual: jadwal diabaikan untuk satu ID tertentu, tetapi jeda antar
        # utas tetap dijaga supaya postingan tidak menumpuk dalam satu waktu.
        target_item = pick_target_item(queue, args.item)
        if not target_item:
            print(f"Utas dengan id {args.item!r} tidak ada di antrean.")
            return

        lanjutan_utas = bool(args.post_url) or target_item.get("status") == "posted"
        if not args.force and not lanjutan_utas:
            reason = manual_post_block_reason(queue, target_item)
            if reason:
                print(f"{reason} Tambahkan --force kalau tetap mau posting sekarang.")
                sys.exit(0)
    else:
        blocked, reason = is_cooldown_active(queue, min_cooldown_minutes=args.min_cooldown)
        if blocked:
            print(reason)
            sys.exit(0)

        target_item = pick_next_due_thread(queue)
        if not target_item:
            print("Belum ada antrean yang jatuh tempo.")
            sys.exit(0)

    posts = target_item.get("posts", [])
    for idx, p in enumerate(posts, start=1):
        if len(p["text"].strip()) > 500:
            raise ValueError(f"Post #{idx} pada {target_item.get('id')} melebihi 500 karakter.")

    # Bila entri punya link gambar Google Drive tetapi file lokalnya belum ada di
    # device ini (mis. baru pindah PC/laptop), unduh otomatis tepat sebelum pre-flight.
    drive_link = (target_item.get("drive_image_link") or "").strip()
    if drive_link:
        needs_drive_fetch = not any(p.get("image_paths") for p in posts) or any(
            collect_image_files(p.get("image_paths") or [])[1]
            for p in posts
            if p.get("image_paths")
        )
        if needs_drive_fetch:
            refs = extract_drive_refs(drive_link)
            if refs:
                batch_dir = Path("images") / str(target_item.get("id"))
                fetched_map = sync_drive_images_for_item(
                    str(target_item.get("id")),
                    batch_dir,
                    refs,
                    note=target_item.get("image_note"),
                )
                for slot_idx, slot_paths in fetched_map.items():
                    if slot_idx < len(posts):
                        posts[slot_idx]["image_paths"] = slot_paths

    # Pre-flight gambar: jangan mulai posting root kalau ada gambar hilang,
    # supaya tidak ada utas yang tayang setengah jadi.
    for idx, p in enumerate(posts, start=1):
        files, problems = collect_image_files(p.get("image_paths") or [])
        if problems:
            raise ValueError(
                f"Post #{idx} pada {target_item.get('id')}: path gambar bermasalah -> "
                + "; ".join(problems)
            )
        if files:
            print(f"  #{idx}: {len(files)} gambar")
        if len(files) > MAX_IMAGES_PER_POST:
            raise ValueError(
                f"Post #{idx} pada {target_item.get('id')}: {len(files)} gambar, "
                f"maksimal {MAX_IMAGES_PER_POST}."
            )

    use_local_cdp = not browserless_endpoint() and is_local_cdp_open()
    session_path = None if use_local_cdp else get_session_path()
    print(f"Memproses utas: {target_item.get('id')} ({len(posts)} bagian)")

    with sync_playwright() as p:
        attached_local = False
        local_browser = connect_local_chrome_ai(p) if use_local_cdp else None
        if local_browser is not None:
            attached_local = True
            browser = local_browser
            context = browser.contexts[0] if browser.contexts else browser.new_context()
        else:
            if session_path is None:
                session_path = get_session_path()
            browser = launch_browser(p)
            context = browser.new_context(
                storage_state=session_path,
                viewport={"width": 1280, "height": 900},
                locale="id-ID",
                timezone_id="Asia/Jakarta",
            )
        page = context.new_page()

        try:
            page.goto(f"{BASE_URL}/", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(5000)

            if "login" in page.url.lower():
                raise RuntimeError(
                    "Sesi login kadaluwarsa. Login ulang di Chrome AI Assist atau jalankan save_session.py."
                )

            if attached_local:
                sync_session_from_context(context)

            if args.post_url:
                parent_url = args.post_url
                print(f"  #1: sudah tayang ({parent_url})")
                remaining = list(enumerate(posts[1:], start=2))
            else:
                root_url = publish_root(page, posts[0], target_item.get("topic_tag"))
                print(f"  #1: tayang" + (f" ({root_url})" if root_url else ""))
                parent_url = root_url
                remaining = list(enumerate(posts[1:], start=2))

            for idx, post in remaining:
                if not parent_url:
                    raise RuntimeError(f"Permalink bagian #{idx - 1} tidak ditemukan, percabangan dihentikan.")
                images = resolve_image_files(post.get("image_paths", []))
                new_url = publish_reply(page, parent_url, post, label=f"Reply {idx - 1}")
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
            notify_telegram_error(f"[Threads AutoPost GAGAL]\nUtas: {target_item.get('id')}\nError: {e}")
            try:
                page.close()
            except Exception:
                pass
            if not attached_local:
                try:
                    browser.close()
                except Exception:
                    pass
            sys.exit(1)

        try:
            page.close()
        except Exception:
            pass
        if not attached_local:
            browser.close()

    target_item["status"] = "posted"
    target_item["posted_at"] = datetime.now(WIB).isoformat()
    if parent_url:
        target_item["post_url"] = parent_url

    with open(args.queue, "w", encoding="utf-8") as f:
        json.dump(queue, f, indent=2, ensure_ascii=False)

    print(f"Selesai! Utas {target_item.get('id')} berhasil dipublikasikan.")


if __name__ == "__main__":
    main()
