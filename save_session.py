"""Simpan sesi login Threads ke threads_session.json.

Chrome dijalankan sebagai browser biasa (bukan diluncurkan oleh Playwright), lalu
Playwright menempel lewat CDP hanya untuk membaca cookies. Ini menghindari halaman
reCAPTCHA kosong yang muncul saat Chrome dijalankan oleh Playwright.

Skrip memantau login terus-menerus: begitu cookie sesi Threads muncul, sesi
langsung disimpan. Kalau jendela Chrome tertutup, Chrome dibuka ulang otomatis.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent
PROFILE_DIR = Path(os.getenv("CHROME_AI_PROFILE", str(BASE_DIR / ".threads-profile")))
SESSION_FILE = BASE_DIR / "threads_session.json"
LOG_FILE = Path(tempfile.gettempdir()) / "threads_chrome_launch.log"
CDP_PORT = int(os.getenv("CHROME_CDP_PORT", "9222"))
CDP_URL = os.getenv("CHROME_CDP_URL", f"http://127.0.0.1:{CDP_PORT}").rstrip("/")
LOGIN_TIMEOUT = 900  # detik
MAX_RELAUNCH = 5

CHROME_PATHS = [
    os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
    os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]
EDGE_PATHS = [
    os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
    os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
]


def find_browser() -> str:
    for path in CHROME_PATHS + EDGE_PATHS:
        if path and os.path.exists(path):
            return path
    raise SystemExit("Chrome/Edge tidak ditemukan. Install Google Chrome terlebih dahulu.")


def port_open(timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(f"{CDP_URL}/json/version", timeout=timeout):
            return True
    except Exception:
        return False


def wait_port(timeout: float = 45.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open():
            return True
        time.sleep(0.5)
    return False


def launch_browser(browser_path: str) -> subprocess.Popen:
    PROFILE_DIR.mkdir(exist_ok=True)
    log = open(LOG_FILE, "a", encoding="utf-8", errors="replace")
    log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} launch ===\n")
    log.flush()
    return subprocess.Popen(
        [
            browser_path,
            f"--remote-debugging-port={CDP_PORT}",
            f"--user-data-dir={PROFILE_DIR}",
            "--no-first-run",
            "--no-default-browser-check",
            "--enable-logging=stderr",
            "https://www.threads.com/login",
        ],
        stdout=log,
        stderr=log,
    )


def has_session_cookie(cookies) -> bool:
    return any(
        cookie.get("name") == "sessionid"
        and ("threads" in cookie.get("domain", "") or "instagram" in cookie.get("domain", ""))
        for cookie in cookies
    )


def save_state(context, cookies) -> bool:
    try:
        context.storage_state(path=str(SESSION_FILE))
        return True
    except Exception as exc:
        print(f"storage_state gagal ({exc}); menyimpan cookies mentah.")
        SESSION_FILE.write_text(
            json.dumps({"cookies": cookies, "origins": []}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return bool(cookies)


def main():
    browser_path = find_browser()
    already_open = port_open()
    print(f"Browser : {browser_path}")
    print(f"Profil  : {PROFILE_DIR}")
    print(f"CDP     : {CDP_URL} ({'sudah aktif / Chrome AI Assist' if already_open else 'akan dibuka'})")
    if not already_open:
        print(f"Log     : {LOG_FILE}")

    proc = None
    relaunch = 0
    deadline = time.time() + LOGIN_TIMEOUT

    with sync_playwright() as p:
        browser = None
        context = None
        last_notice = 0.0

        while time.time() < deadline:
            # Pastikan Chrome hidup dan port debugging terbuka
            if browser is None:
                if not port_open():
                    if proc is not None and proc.poll() is not None:
                        print("Jendela Chrome tertutup. Membuka ulang ...")
                        relaunch += 1
                        if relaunch > MAX_RELAUNCH:
                            print(f"Chrome sudah tertutup {relaunch} kali, menyerah.")
                            print(f"Cek log: {LOG_FILE}")
                            sys.exit(1)
                    if proc is None or proc.poll() is not None:
                        proc = launch_browser(browser_path)

                if not wait_port(45):
                    print(f"Chrome tidak membuka port {CDP_PORT}.")
                    print(f"Cek log: {LOG_FILE}")
                    print("Kemungkinan profil .threads-profile sedang dipakai Chrome lain tanpa port CDP.")
                    sys.exit(1)

                try:
                    browser = p.chromium.connect_over_cdp(CDP_URL)
                    context = browser.contexts[0] if browser.contexts else browser.new_context()
                except Exception as exc:
                    print(f"Gagal menempel ke Chrome ({exc}). Mencoba lagi ...")
                    browser = None
                    context = None
                    if proc is not None:
                        proc.terminate()
                        proc = None
                    time.sleep(3)
                    continue

                print()
                print("=" * 62)
                print(" Login ke Threads di jendela Chrome AI Assist yang terbuka.")
                print(" Kalau muncul captcha, centang 'Saya bukan robot'.")
                print(" Sesi tersimpan otomatis begitu login berhasil.")
                print("=" * 62)
                print()

            try:
                cookies = context.cookies()
            except Exception:
                print("Koneksi ke Chrome terputus, menyambung ulang ...")
                browser = None
                context = None
                continue

            if has_session_cookie(cookies):
                if not save_state(context, cookies):
                    print("Gagal menyimpan sesi.")
                    if proc is not None:
                        proc.terminate()
                    sys.exit(1)
                print(f"Berhasil! Sesi tersimpan di '{SESSION_FILE.name}' ({len(cookies)} cookie).")
                if proc is not None:
                    proc.terminate()
                else:
                    print("Chrome AI Assist dibiarkan tetap terbuka.")
                return

            now = time.time()
            if now - last_notice > 20:
                sisa = int(deadline - now)
                print(f"  ... menunggu login (sisa waktu {sisa // 60}m {sisa % 60}s)")
                last_notice = now

            time.sleep(3)

    print("Waktu habis: login tidak terdeteksi, sesi tidak disimpan.")
    if proc is not None:
        proc.terminate()
    sys.exit(1)


if __name__ == "__main__":
    main()
