import os

from playwright.sync_api import sync_playwright

# Profil browser permanen: terlihat seperti Chrome biasa (bukan tiap kali "perangkat baru"),
# sehingga captcha Threads lebih jarang menganggap ini bot.
PROFILE_DIR = ".threads-profile"

LAUNCH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-first-run",
    "--no-default-browser-check",
    "--lang=id-ID",
]


def main():
    os.makedirs(PROFILE_DIR, exist_ok=True)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            PROFILE_DIR,
            channel="chrome",
            headless=False,
            viewport={"width": 1280, "height": 800},
            locale="id-ID",
            timezone_id="Asia/Jakarta",
            args=LAUNCH_ARGS,
            ignore_default_args=["--enable-automation"],
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://www.threads.com/login")

        print("1. Silakan login ke akun Threads Anda di browser yang terbuka.")
        print("2. Pastikan sudah masuk ke halaman beranda Threads.")
        print("3. Jika sudah berhasil login, tekan ENTER di terminal ini...")
        input()

        context.storage_state(path="threads_session.json")
        print("Berhasil! Sesi tersimpan di 'threads_session.json'.")
        print("Salin seluruh isi file tersebut ke GitHub Secret: THREADS_SESSION_JSON")
        context.close()


if __name__ == "__main__":
    main()
