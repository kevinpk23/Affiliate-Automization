# Affiliate Automization — Autopost Threads

Mempublikasikan utas (thread) Threads @mas.sundaaa dari antrean JSON, otomatis
lewat Windows Task Scheduler di PC lokal.

Ada dua skrip publikasi di repo, dengan **Playwright + Chrome AI Assist** sebagai
jalur aktif utama (karena pendaftaran Meta Developer API masih tertahan):

| Skrip | Cara kerja | Status |
| --- | --- | --- |
| `post_threads_playwright.py` | Mengendalikan UI Threads via Playwright — otomatis menempel ke browser terpisah **Chrome AI Assist** (CDP port `9222`) bila terbuka, atau jalan headless memakai `threads_session.json` | **Aktif (Utama)** |
| `post_threads.py` | Meta Graph API resmi (`THREADS_ACCESS_TOKEN`) | Cadangan |

Workflow `.github/workflows/autopost.yml` hanya untuk dispatch manual (`workflow_dispatch`).

## Pasang di device lain

Ikuti urutan ini di PC baru (Windows 10/11):

1. **Pasang prasyarat:** Git, Python 3.11 atau lebih baru, dan Google Chrome
   (dipakai `save_session.py`). Cek dengan `python --version`.
2. **Clone repo:**

   ```bash
   git clone https://github.com/kevinpk23/Affiliate-Automization.git
   cd Affiliate-Automization
   ```

3. **Buat venv dan pasang dependensi:**

   ```bash
   python -m venv .venv
   .venv/Scripts/activate        # Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   playwright install chromium
   ```

4. **Buka browser terpisah "Chrome AI Assist" & login akun:**

   ```bash
   python chrome_ai_assist.py --create-desktop-shortcut
   ```

   Perintah ini membuat shortcut **Chrome AI Assist** di Desktop dan membuka
   jendela Chrome terpisah (profil `.threads-profile`, port CDP `9222`) tanpa
   mengganggu Chrome pribadi. Login manual ke akun **Threads** dan **Shopee Affiliate**
   di browser tersebut, lalu sinkronkan & cek sesi secara read-only:

   ```bash
   python post_threads_playwright.py --check-session
   ```

   *(Atau jalankan `python save_session.py` — bila Chrome AI Assist sudah terbuka,
   skrip langsung menyimpan `threads_session.json` tanpa menutup browser.)*

5. **Opsional — file `.env` & Notifikasi Telegram:** salin `.env.example` menjadi
   `.env`. Untuk mengaktifkan alert Telegram (stok menipis / autopost error):
   - Buat bot baru lewat `@BotFather` di Telegram, salin tokennya.
   - Buka bot baru tersebut di Telegram dan klik **Start**.
   - Jalankan `python queue_health_check.py --setup-telegram --token <TOKEN_BOT>`
     (otomatis mendeteksi `TELEGRAM_CHAT_ID`, menyimpannya ke `.env`, dan mengirim pesan tes).

6. **Daftarkan tugas autopost** (jalan tiap 10 menit, memanggil
   `shortcuts/autopost_once.cmd`). Jalankan dari Git Bash atau Command Prompt,
   ganti path sesuai folder repo:

   ```bat
   schtasks /Create /TN "ThreadsAutoPost" /SC MINUTE /MO 10 /TR "C:\path\ke\Affiliate-Automization\shortcuts\autopost_once.cmd" /F
   ```

   Bila path mengandung spasi, escapade tanda kutip di dalam `/TR`, mis.
   `/TR "\"C:\path dengan spasi\Affiliate-Automization\shortcuts\autopost_once.cmd\""`.
   Lebih aman memakai folder tanpa spasi.

7. **Uji tanpa memposting:**

   ```bash
   python queue_validation.py
   python post_threads_playwright.py --dry-run
   ```

8. **Uji tugas sekali jalan**, lalu cek log:

   ```bat
   schtasks /Run /TN "ThreadsAutoPost"
   ```

   ```bash
   tail -n 30 logs/autopost.log
   ```

   Bila ada utas yang jatuh tempo, tugas ini benar-benar memposting. Pastikan
   jadwal dan antrean sudah benar sebelum menjalankannya.

9. **Cek tugas terdaftar:**

   ```bat
   schtasks /Query /TN "ThreadsAutoPost" /V /FO LIST
   ```

   Tugas hanya jalan saat PC menyala dan user login. Ubah jadwal tayang di
   `threads_queue.json` atau `schedule_batch*.json` sebelum waktu tayang.

**Penting untuk pemakaian 2 device (PC Margahayu & Laptop Kantor):**
- `shortcuts/autopost_once.cmd` kini otomatis menjalankan `git pull --rebase --autostash origin main`
  sebelum memeriksa antrean, lalu `git push origin main` setelah memposting.
- Meski sudah ada sinkronisasi Git otomatis, tetap disarankan hanya menjalankan
  Task Scheduler `ThreadsAutoPost` di **satu device aktif** agar tidak balapan di
  menit yang sama:

```bat
schtasks /Delete /TN "ThreadsAutoPost" /F
```

**File yang tidak ikut repo** (harus dibuat ulang di device baru):
`threads_session.json`, `.env`, `.venv/`, `.threads-profile/`,
`.chromium-profile/`, dan `logs/`. Semua gambar, antrean, jadwal, dan laporan
riset ada di repo.

## Menyiapkan sesi login (ringkas)

```bash
python save_session.py
```

Sesi disimpan ke `threads_session.json`. Untuk GitHub Actions, isi isi file
tersebut ke secret `THREADS_SESSION_JSON` — file lokalnya di-*gitignore*.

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
- `scheduled_at` (opsional) berisi waktu ISO WIB, mis. `2026-12-11T11:30:00+07:00`.
  Item `pending` tanpa `scheduled_at` dianggap sudah jatuh tempo.
- `topic_tag` (opsional) diisi dari kolom `Topic Tag` di Sheet. Tag dipasang di
  Post 1 saja, tanda `#` di awal dibuang; sel `-` dianggap kosong.
- `drive_image_link` (opsional) diisi otomatis dari kolom `Link Gambar` di Google
  Sheet. Bila pindah device dan file lokal belum ada, publisher akan mengunduh
  gambar dari Google Drive tepat sebelum memposting.
- Satu eksekusi memproses **satu** item: `--item <id>` (manual) atau satu item
  `pending` yang sudah jatuh tempo dan paling awal jadwalnya.

### Gambar dari Google Drive & Google Sheet (Alur Utama)

Gambar affiliate kini disimpan di **Google Drive** dan link-nya ditaruh langsung
pada kolom **`Link Gambar`** di tab copywriting (`Batch 7`, dst.) pada Google
Sheet yang sama (`Affiliate Link For Threads Automation`):

1. **Siapkan folder gambar di Google Drive** (disarankan set akses folder induk ke
   **"Siapa saja yang memiliki link" / Viewer** agar kedua device bisa mengunduh
   langsung tanpa kendala izin).
2. **Tempel link Drive di kolom `Link Gambar` pada tab copywriting (`Batch *`):**
   - **Link Folder Drive (`https://drive.google.com/drive/folders/<ID>`):**
     - Bila di dalam folder Drive ada subfolder `post1/`, `reply1/`, `reply2/`,
       gambar otomatis ditempatkan sesuai subfoldernya.
     - Bila gambar ditaruh langsung tanpa subfolder, bagian tujuan dibaca otomatis
       dari nama file (`Reply 1` / `Reply 2`), atau dari petunjuk di kolom
       `Catatan` (mis. `Gambar di Reply 1`), atau default ke `Post 1`.
   - **Link File Drive (`https://drive.google.com/file/d/<ID>/view`):**
     Bisa satu atau beberapa link (dipisah baris baru atau `|`), bahkan bisa diberi
     awalan bagian di dalam satu sel:
     ```text
     post1: https://drive.google.com/file/d/FILE_A/view
     reply1: https://drive.google.com/file/d/FILE_B/view
     ```
   - *(Opsional)* Mendukung juga kolom terpisah `Link Gambar Post 1`,
     `Link Gambar Reply 1`, `Link Gambar Reply 2` bila diperlukan.
3. **Sinkronkan draf `Disetujui` + unduh gambar Drive otomatis:**

   ```bash
   python sync_sheet_to_queue.py --tab "Batch 7" --dry-run   # preview dulu
   python sync_sheet_to_queue.py --tab "Batch 7"             # unduh gambar Drive + isi queue
   ```

   *(Atau jalankan `shortcuts/sync_sheet_drive.cmd --tab "Batch 7"`.)* Bila entri
   sudah berstatus `pending` di `threads_queue.json` tetapi link Drive baru saja
   ditambahkan di Sheet, menjalankan perintah yang sama akan otomatis melengkapi
   gambarnya.

*(Opsional — cara lama bila ingin menaruh gambar manual dari lokal)*: folder gambar
kosong tetap bisa disiapkan dengan `prepare_images.py`:

```bash
python prepare_images.py --dry-run   # lihat rencana
python prepare_images.py             # buat folder + isi image_paths
```

Untuk satu batch saja, pakai `--batch-prefix`, mis. `python prepare_images.py
--batch-prefix b5-` (hanya utas pending ber-ID `b5-...`). Di Windows, klik dua
kali file di folder `shortcuts/` sesuai batch, mis. `shortcuts/isi_gambar_batch5.cmd`.
Untuk batch berikutnya, salin file itu lalu ganti prefix batch-nya.

## Jadwal dan pengaman

`sync_sheet_to_queue.py` mengisi `scheduled_at` dari kolom jadwal di Sheet:

- Nilai ISO dipakai langsung.
- Nilai `Hari 2 - 11:30` dihitung dari tanggal Hari 1: `--start-date YYYY-MM-DD`,
  lalu env `SCHEDULE_START_DATE`, lalu kolom tanggal baris, lalu hari ini (WIB).

```bash
python sync_sheet_to_queue.py --start-date 2026-12-10
```

Ritme tayang sejak 14 Des 2026: **10 utas per hari**, jadi satu batch 30 draf =
konten untuk 3 hari. Jam tetap (WIB): 08:00, 09:30, 11:00, 12:30, 14:00, 15:30,
17:00, 18:30, 20:00, 21:30. Jarak antar-slot 90 menit, jadi tidak ada dua utas
yang tayang berdekatan.

Jeda antar utas dijaga dua lapis:

- `MIN_GAP_MINUTES = 30` di `schedule_guard.py` — batas bawah keras. Berlaku juga
  untuk `--item` (posting manual): skrip menolak jalan bila utas sebelumnya baru
  tayang kurang dari 30 menit lalu. Pakai `--force` untuk menimpa.
- `--item` juga menolak utas yang `scheduled_at`-nya masih di masa depan, supaya
  postingan tidak tayang lebih awal dari jadwal. Pakai `--force` untuk menimpa.
- Mode otomatis memakai cooldown 60 menit, lebih longgar dari batas bawah itu.

`queue_validation.py` memberi peringatan bila ada dua utas yang dijadwalkan
kurang dari 30 menit berdekatan, supaya jadwal konten baru bisa diperbaiki
sebelum masuk antrean.

Cron GitHub tidak cukup andal untuk 10 tayang/hari: jadwal `schedule` di GitHub
Actions hanya jalan ~2 kali sehari dengan jam acak dan pernah membuat satu utas
tayang ganda. Karena itu cron di `autopost.yml` sudah dihapus, dan autopost
berjalan di PC lewat Windows Task Scheduler:

- Tugas `ThreadsAutoPost` menjalankan `shortcuts/autopost_once.cmd` tiap 10 menit
  (memanggil `run_scheduler.py --once`). Log ada di `logs/autopost.log`.
- Perintah daftar/cek/hapus tugas ada di bagian **Pasang di device lain**.
- PC harus menyala dan user harus login agar tugas jalan. `autopost.yml` tetap
  bisa dipicu manual lewat `workflow_dispatch`.
- Apps Script (`apps_script/Code.gs`, `apps_script/PANDUAN.md`) tidak dipakai
  lagi untuk memicu autopost.

Bila kolom jadwal berisi nama slot tanpa jam (mis. `Batch 3 - Slot 1`), pakai
file jadwal manual: JSON `{batch_id: waktu ISO WIB}` (boleh dibungkus kunci
`entries`). Nilai di file ini menimpa jadwal dari Sheet.

```bash
python sync_sheet_to_queue.py --schedule-file schedule_batch3.json
```

`post_threads_playwright.py` tanpa `--item` memakai `schedule_guard.py`:

- Berhenti tanpa posting bila jarak dari posting terakhir masih di bawah
  `--min-cooldown` menit (default 60).
- Hanya memposting satu utas yang jatuh tempo, lalu menandainya `posted` dengan
  `posted_at` WIB.
- Bila belum ada yang jatuh tempo, mencetak `Belum ada antrean yang jatuh tempo.`

Untuk PC lokal tanpa GitHub Actions, jalankan penjadwal yang memanggil poster tiap
60 detik:

```bash
python run_scheduler.py                # Ctrl+C untuk berhenti
python run_scheduler.py --once         # coba satu kali
```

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
sehingga bisa dijalankan ulang. Bila gagal karena sesi login habis, ulangi
langkah **Simpan sesi login** di device tersebut.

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

## Riset

Laporan riset ada di folder `research/` dan ikut repo:

- `research/copywriting_latest.md` — riset copywriting mingguan + gaya figur publik
  (versi bertanggal: `copywriting_2026-12-18.md`).
- `research/popculture_latest.md` — topik pop culture di Threads, pola ramai, ide
  (versi bertanggal: `popculture_2026-12-22.md`).
- `research/produk_dicari_latest.md` — produk yang dicari orang di Threads
  (versi bertanggal: `produk_dicari_2026-12-22.md`).

File `_latest.md` adalah salinan identik dari versi bertanggal, untuk dibagikan ke
agen lain.

## Struktur

- `queue_validation.py` — validasi antrean + peringatan gambar (dipakai kedua publisher).
- `schedule_guard.py` — cooldown dan pemilihan satu utas yang jatuh tempo.
- `run_scheduler.py` — penjadwal lokal yang memanggil publisher tiap N menit.
- `status_widget.py` — widget desktop kecil: jumlah tayang hari ini dan stok utas pending.
  Jalankan dengan `pythonw status_widget.py`, atau lewat `status_widget.vbs`
  (tanpa jendela hitam). Diperbarui tiap 30 detik dari `threads_queue.json`.
- `post_threads_playwright.py` — publisher berbasis Playwright.
- `post_threads.py` — publisher berbasis Meta Graph API.
- `save_session.py` — login manual + penyimpanan sesi via CDP.
- `browserless_example.py` — contoh minimal koneksi ke browser Browserless.
- `prepare_images.py` — pembuat folder gambar + pengisi `image_paths`.
- `.env.example` — daftar env var opsional (token Browserless), tanpa nilai.
- `shortcuts/` — shortcut Windows: `autopost_once.cmd` (dipanggil Task Scheduler)
  dan `isi_gambar_batch*.cmd`.
- `schedule_batch*.json` — jadwal manual per batch.
- `research/` — laporan riset.
- `AGENT_SHOPEE_AFFILIATE.md` — panduan agent operasi Shopee Affiliate (isi tab
  `Produk Affiliate` di Sheet dari toko Shopee). Data kerja batch pertama ada di
  `data/humangreatness/`.
- `tests/` — unit test untuk validasi antrean.
