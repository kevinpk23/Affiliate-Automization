"""Peluncur browser terpisah 'Chrome AI Assist' (profil terisolasi + port CDP 9222).

Browser ini terpisah penuh dari Chrome pribadi supaya:
1. Akun Threads (@mas.sundaaa) & Shopee Affiliate punya sesi sendiri.
2. Playwright (`post_threads_playwright.py`, `save_session.py`) dan AI agent bisa
   menempel langsung lewat CDP (`http://127.0.0.1:9222`) tanpa menutup atau
   mengganggu tab Chrome pribadi.
"""

import argparse
import os
import subprocess
import time
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_URLS = [
    "https://www.threads.com/",
    "https://affiliate.shopee.co.id/",
]

CHROME_PATHS = [
    os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
    os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]
EDGE_PATHS = [
    os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
    os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
]


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = val.strip().strip('"').strip("'")


def find_browser() -> str:
    for path in CHROME_PATHS + EDGE_PATHS:
        if path and os.path.exists(path):
            return path
    raise SystemExit("Chrome/Edge tidak ditemukan. Install Google Chrome terlebih dahulu.")


def cdp_ready(cdp_url: str, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(f"{cdp_url.rstrip('/')}/json/version", timeout=timeout):
            return True
    except Exception:
        return False


def resolve_desktop_dir() -> Path:
    """Ambil folder Desktop Windows yang benar-benar aktif dipakai Explorer."""
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        detected = (proc.stdout or "").strip()
        if detected and Path(detected).is_dir():
            return Path(detected)
    except Exception:
        pass

    candidates = [
        Path(os.path.expandvars(r"%USERPROFILE%\Desktop")),
        Path(os.path.expandvars(r"%USERPROFILE%\OneDrive\Desktop")),
    ]
    for folder in candidates:
        if folder.is_dir():
            return folder
    return candidates[0]


def create_desktop_shortcut(browser_path: str, cmd_path: Path) -> Path:
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        "$desk = $ws.SpecialFolders('Desktop'); "
        "if (-not $desk) { $desk = Join-Path $env:USERPROFILE 'Desktop' }; "
        "$lnk = Join-Path $desk 'Chrome AI Assist.lnk'; "
        "$s = $ws.CreateShortcut($lnk); "
        f"$s.TargetPath = '{cmd_path}'; "
        f"$s.WorkingDirectory = '{BASE_DIR}'; "
        f"$s.IconLocation = '{browser_path},0'; "
        "$s.Description = 'Browser terpisah Chrome AI Assist (Threads + Shopee Affiliate)'; "
        "$s.Save(); "
        "Write-Output $lnk"
    )
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    saved = (proc.stdout or "").strip().splitlines()[-1]
    return Path(saved)


def main() -> None:
    load_env_file(BASE_DIR / ".env")
    default_port = int(os.getenv("CHROME_CDP_PORT", "9222"))
    default_profile = Path(os.getenv("CHROME_AI_PROFILE", str(BASE_DIR / ".threads-profile")))

    parser = argparse.ArgumentParser(description="Buka browser terpisah Chrome AI Assist.")
    parser.add_argument("--port", type=int, default=default_port, help="Port CDP lokal (default: 9222).")
    parser.add_argument("--profile", type=Path, default=default_profile, help="Folder profil Chrome AI Assist.")
    parser.add_argument(
        "--create-desktop-shortcut",
        action="store_true",
        help="Buat shortcut 'Chrome AI Assist' di Desktop Windows.",
    )
    parser.add_argument("urls", nargs="*", help="URL yang dibuka saat browser diluncurkan.")
    args = parser.parse_args()

    browser_path = find_browser()
    cmd_path = BASE_DIR / "shortcuts" / "chrome_ai_assist.cmd"

    if args.create_desktop_shortcut:
        lnk = create_desktop_shortcut(browser_path, cmd_path)
        print(f"Shortcut Desktop berhasil dibuat: {lnk}")

    cdp_url = f"http://127.0.0.1:{args.port}"
    if cdp_ready(cdp_url):
        print(f"Chrome AI Assist sudah aktif di {cdp_url}")
        return

    args.profile.mkdir(parents=True, exist_ok=True)
    urls = args.urls or DEFAULT_URLS

    subprocess.Popen(
        [
            browser_path,
            f"--remote-debugging-port={args.port}",
            f"--user-data-dir={args.profile.resolve()}",
            "--no-first-run",
            "--no-default-browser-check",
            *urls,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    deadline = time.time() + 20.0
    while time.time() < deadline:
        if cdp_ready(cdp_url):
            print(f"Chrome AI Assist siap di {cdp_url}")
            print(f"Profil terpisah: {args.profile.resolve()}")
            print("Silakan login akun Threads & Shopee Affiliate di jendela yang terbuka.")
            print("Setelah login Threads, jalankan `python save_session.py` (atau `python post_threads_playwright.py --check-session`) untuk menyinkronkan threads_session.json.")
            return
        time.sleep(0.5)

    print(f"Peringatan: Chrome dibuka, tetapi port CDP {args.port} belum merespons.")


if __name__ == "__main__":
    main()
