# Affiliate Automization — Autopost Threads

Mempublikasikan utas (thread) Threads dari antrean JSON, otomatis lewat GitHub Actions.
Ada dua jalur publikasi:

| Skrip | Cara kerja | Butuh |
| --- | --- | --- |
| `post_threads_playwright.py` | Mengendalikan UI Threads (komposer + balasan) dengan Playwright, mendukung unggah gambar lokal per bagian | `threads_session.json` / secret `THREADS_SESSION_JSON` |
| `post_threads.py` | Meta Graph API resmi | `THREADS_ACCESS_TOKEN` |

Workflow `.github/workflows/autopost.yml` memakai jalur Playwright (satu run = satu utas).

## Instalasi

```bash
python -m venv .venv
.venv/Scripts/activate        # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
playwright install chromium
```

## Menyiapkan sesi login

```bash
python save_session.py
```

Chrome/Edge dibuka dengan profil `.threads-profile` dan port CDP 9222. Login manual
(termasuk captcha) di jendela itu; begitu cookie `sessionid` terdeteksi, sesi disimpan
ke `threads_session.json`. Untuk GitHub Actions, isi isi file tersebut ke secret
`THREADS_SESSION_JSON` — file lokalnya di-*gitignore*.

## Antrean (`threads_queue.json`)

```json
[
  {
    "id": "day1-outfit",
    "status": "pending",
    "posts": [
      { "text": "Post 1 ...", "image_paths": ["images/day1-outfit/post1/"] },
      { "text": "Reply 1 ...", "image_paths": ["images/day1-outfit/reply1/"] },
      { "text": "Reply 2 ...", "image_paths": ["images/day1-outfit/reply2/"] }
    ]
  }
]
```

- `id` unik, `status` `pending` atau `posted`.
- `text` maksimal 500 karakter per bagian.
- `image_paths` (opsional) berisi file gambar (`.jpg/.jpeg/.png/.webp`) atau folder;
  folder ditelusuri rekursif, maksimal 10 gambar dan 8 MB per file per bagian.
- `image_url` (opsional, hanya untuk `post_threads.py`) berisi URL http(s).
- Satu eksekusi memproses **satu** item: `--item <id>` atau item `pending` pertama.

## Menjalankan

```bash
# Validasi dulu — tidak memposting apa pun
python queue_validation.py
python post_threads_playwright.py --dry-run
python post_threads_playwright.py --dry-run --no-check-images   # lewati cek gambar

# Publikasi (jalur UI)
python post_threads_playwright.py                  # item pending pertama
python post_threads_playwright.py --item day1-outfit
python post_threads_playwright.py --post-url <permalink-post-1>   # lanjutkan balasan saja

# Publikasi (Graph API)
python post_threads.py --dry-run
THREADS_ACCESS_TOKEN=... python post_threads.py
```

Saat gagal, skrip Playwright menyimpan screenshot ke `<tempdir>/threads_post_error.png`
(diunggah sebagai artifact oleh workflow) dan tidak menandai utas sebagai `posted`,
sehingga bisa dijalankan ulang.

## Browser remote (Browserless)

`post_threads_playwright.py` dan `browserless_example.py` bisa memakai browser
terkelola [Browserless](https://docs.browserless.io/baas/quick-start) lewat CDP
alih-alih Chrome lokal. Tanpa token, keduanya tetap memakai browser lokal.

1. Ambil API token dari [dashboard Browserless](https://browserless.io/account/).
2. Simpan token di environment, jangan di kode:

```bash
cp .env.example .env      # lalu isi BROWSERLESS_TOKEN=... (file .env di-gitignore)

# atau langsung di shell:
export BROWSERLESS_TOKEN="isi-token-disini"     # Linux/macOS/GitHub Actions
$env:BROWSERLESS_TOKEN = "isi-token-disini"     # PowerShell
```

   Untuk GitHub Actions, tambahkan secret `BROWSERLESS_TOKEN` (Settings → Secrets
   and variables → Actions); `autopost.yml` meneruskannya ke skrip. Bila secret
   belum ada, workflow tetap jalan dengan Chromium lokal.

3. Coba koneksinya ke halaman publik:

```bash
python browserless_example.py                                   # https://example.com
python browserless_example.py https://www.threads.com
```

Saat `BROWSERLESS_TOKEN` terisi, publisher memanggil `chromium.connect_over_cdp()`
ke `wss://production-sfo.browserless.io?token=...`; kalau koneksi CDP gagal, skrip
mencoba protokol Playwright native lewat `chromium.connect()` ke
`.../chromium/playwright` (butuh versi client yang cocok dengan server Browserless).
Region lain bisa dipakai lewat `BROWSERLESS_ENDPOINT` (mis.
`wss://production-ams.browserless.io`). Token hanya dipakai di query string koneksi
dan tidak pernah dicetak ke log.

## Test

```bash
python -m unittest discover -s tests -t . -v
```

## Struktur

- `queue_validation.py` — validasi antrean + peringatan gambar (dipakai kedua publisher).
- `post_threads_playwright.py` — publisher berbasis Playwright.
- `post_threads.py` — publisher berbasis Meta Graph API.
- `save_session.py` — login manual + penyimpanan sesi via CDP.
- `browserless_example.py` — contoh minimal koneksi ke browser Browserless.
- `.env.example` — daftar env var opsional (token Browserless), tanpa nilai.
- `tests/` — unit test untuk validasi antrean.
