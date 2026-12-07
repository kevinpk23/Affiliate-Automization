"""Contoh minimal memakai browser Browserless lewat Playwright.

Butuh env `BROWSERLESS_TOKEN` (lihat `.env.example`). Jalankan:

    python browserless_example.py
    python browserless_example.py https://www.threads.com
"""

import sys

from playwright.sync_api import sync_playwright

from post_threads_playwright import browserless_endpoint, load_env_file

DEFAULT_URL = "https://example.com"


def main() -> int:
    load_env_file()
    endpoint = browserless_endpoint()
    if not endpoint:
        print(
            "BROWSERLESS_TOKEN belum diset. Salin .env.example ke .env, isi token dari "
            "https://browserless.io/account/ lalu jalankan ulang."
        )
        return 1

    url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(endpoint)
        # Pakai konteks default: new_context() tidak mewarisi setelan browser remote.
        context = browser.contexts[0]
        page = context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            print(f"URL   : {page.url}")
            print(f"Judul : {page.title()}")
        finally:
            browser.close()

    print("Browserless menjawab: koneksi browser remote berhasil.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
