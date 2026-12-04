from playwright.sync_api import sync_playwright


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            locale="id-ID",
            timezone_id="Asia/Jakarta",
        )
        page = context.new_page()
        page.goto("https://www.threads.com/login")

        print("1. Silakan login ke akun Threads Anda di browser yang terbuka.")
        print("2. Pastikan sudah masuk ke halaman beranda Threads.")
        input("3. Jika sudah berhasil login, tekan ENTER di terminal ini...")

        context.storage_state(path="threads_session.json")
        print("Berhasil! Sesi tersimpan di 'threads_session.json'.")
        print("Salin seluruh isi file tersebut ke GitHub Secret: THREADS_SESSION_JSON")
        browser.close()


if __name__ == "__main__":
    main()
