# Panduan Agent — Shopee Affiliate Operation

Panduan ini dipakai agent yang mengisi tab **Produk Affiliate** di Google Sheet
dari toko Shopee serta menyiapkan aset untuk autopost Threads via Playwright.
Isinya langkah, aturan, strategi seleksi komisi, dan format yang sudah dipakai
mulai dari toko Human Greatness (36 produk, PRD-032 s.d. PRD-067, 31 Des 2026).

## 1. Aset, browser kerja, dan lokasi

| Aset | Lokasi |
| --- | --- |
| Browser kerja wajib | **Chrome AI Assist** (`shortcuts/chrome_ai_assist.cmd` / shortcut Desktop `Chrome AI Assist`, port CDP `http://127.0.0.1:9222`, profil terpisah `.threads-profile`) |
| Device operasi | **PC Margahayu** (Sabtu–Minggu & hari libur) dan **Laptop Kantor** (hari kerja) |
| Spreadsheet | `15CJohdnQIore-YT4-OEkWLdLUSJbEFEJF7q_cQDzw7I` |
| Tab | `Produk Affiliate` (gid 0) |
| Kolom | A ID Produk, B Nama Produk, C Kategori, D Harga, E Link Affiliate, F Link Gambar, G Keunggulan Utama, H Status Konten, I Tanggal Terakhir Diposting, J Catatan, K Toko |
| Sumber link | Shopee Affiliate → **Penawaran Produk → Buat Link Massal** (unduh CSV) |
| Data kerja | `data/<toko>/` (contoh: `data/humangreatness/`) |
| Bahasa | Indonesia |

### Aturan Browser Terpisah ("Chrome AI Assist") & 2 Device

1. **Jangan gunakan atau menutup Chrome pribadi user.** Seluruh akses ke
   `affiliate.shopee.co.id`, `shopee.co.id`, dan `threads.com` dilakukan di
   jendela terpisah **Chrome AI Assist** (`python chrome_ai_assist.py` atau
   `shortcuts/chrome_ai_assist.cmd`, port CDP `9222`).
2. **Alur login:** Bila akun Shopee Affiliate atau Threads belum login di
   Chrome AI Assist pada device yang sedang dipakai, buka Chrome AI Assist lebih
   dulu lalu minta user login manual (dan menyelesaikan captcha/OTP bila muncul).
   Setelah login Threads aktif, jalankan `python post_threads_playwright.py --check-session`
   (atau `python save_session.py`) agar `threads_session.json` lokal ikut tersinkron.
3. **Sinkronisasi 2 device:** Selalu jalankan `git pull --rebase origin main`
   sebelum memulai kurasi produk atau memperbarui antrean, dan `git push origin main`
   setelah pekerjaan selesai agar **PC Margahayu** dan **Laptop Kantor** selalu sinkron.

## 2. Aturan wajib

1. **Ambil link hanya dari CSV "Buat Link Massal".** Jangan mengarang link,
   angka, rating, komisi, atau deskripsi. Link yang tidak ada di CSV tidak dipakai.
2. **Gunakan `Sub_ID` resmi Shopee, jangan modifikasi URL manual.**
   - **Dilarang** menambah parameter query manual (`?utm_...` atau tag buatan)
     di belakang shortlink `https://s.shopee.co.id/...` karena dapat merusak
     redirect afiliasi.
   - **Direkomendasikan:** Saat mengunduh CSV di menu **Buat Link Massal** Shopee
     Affiliate, isi kolom resmi **`Sub_ID`** dari Shopee (mis. `Sub_ID 1` = kode
     toko/batch seperti `hgbatch1`, `Sub_ID 2` = tipe produk) agar performa klik
     dan checkout tiap batch bisa dilacak di laporan komisi Shopee.
3. **Prioritaskan produk dengan Komisi Ekstra tinggi (optimasi cuan).**
   - Baca kolom `Komisi hingga`, `Komisi`, dan `Penjualan` pada CSV Shopee.
   - Arahkan minimal **60–70% produk baru** ke toko/produk berlabel **Komisi Ekstra**
     (idealnya `>= 5%` atau nominal komisi Rp per penjualan tinggi) dengan
     penjualan terbukti dan rating `>= 4.8` (Shopee Mall / Star+).
   - Produk brand populer dengan komisi dasar tipis (mis. `1,5%`) tetap boleh
     diambil secukupnya sebagai pancingan trafik/variasi.
   - Catat besaran komisi dari CSV di kolom **J (`Catatan`)**, misalnya:
     `Komisi 8% (Rp14.500) | Produk baru (toko <Nama Toko>)`, agar struktur
     11 kolom `A–K` tetap utuh dan penulis utas tahu produk mana yang paling cuan.
4. **Verifikasi setiap link** dengan redirect sebelum masuk Sheet:
   `curl -sIL <link>` harus HTTP 200 dan berakhir di
   `shopee.co.id/opaanlp/<shop_id>/<item_id>` yang cocok dengan ID produk.
5. **Lewati baris reseller / toko lain.** Contoh: shop 475501590 (12974045976,
   14546800915) bukan Human Greatness.
6. **Cek duplikat** terhadap produk yang sudah ada di Sheet. ID item yang sudah
   terdaftar (mis. 28762007106 = PRD-027) tidak ditambah lagi.
7. **Jangan sentuh baris lama.** Produk lama dibiarkan apa adanya; kolom Toko
   pada produk lama sebelum `PRD-032` dibiarkan kosong bila toko asalnya tidak diketahui.
8. **Jangan ubah counter tanpa dasar.** Counter "Total Produk" dan "Produk Aktif"
   hanya diupdate setelah semua baris tersimpan.
9. **Tulis data ke Sheet lewat Google Sheets tools (`gsheets`)**, bukan hanya
   file salinan lokal. Baca ulang setelah menulis untuk memastikan.

## 3. Langkah kerja

### 3.1 Siapkan link

1. Buka **Chrome AI Assist** (`shortcuts/chrome_ai_assist.cmd`). Di Shopee
   Affiliate, buka **Penawaran Produk → Buat Link Massal**, pilih produk toko
   (mis. `https://shopee.co.id/humangreatness`, shop_id 188560973), isi `Sub_ID`
   resmi bila diperlukan, lalu unduh CSV.
2. Simpan CSV (UTF-8, BOM boleh) di `data/<toko>/`, mis. `page1.csv`,
   `polo.csv`, `heavycotton.csv`. Kolom CSV dicontohkan di
   `data/humangreatness/page1.csv` (`ID Produk,Nama Produk,Harga,Penjualan,Nama Toko,Komisi hingga,Komisi,Link Produk,Link Komisi Ekstra`).
3. Gabungkan dan buang duplikat: `parse_links.py` (atur daftar `FILES`) menulis
   `all_links.json`. Output baris yang duplikat ditandai `DUP`.
4. Pilih produk dengan `make_pick.py` (daftar `PICK`). Prioritaskan item dengan
   komisi Rp tertinggi & penjualan kuat, serta campur variasi kategori produk.
   Target minimal ~30 produk per toko/batch kurasi.

### 3.2 Ambil deskripsi halaman produk (via Chrome AI Assist)

API PDP Shopee (`/api/v4/pdp/get_pc`) menolak permintaan dari curl (403). Ambil
teks halaman lewat **Chrome AI Assist** yang sudah login akun Shopee:

- **Jalur A — Otomatis lewat CDP (`http://127.0.0.1:9222`, direkomendasikan):**
  Sambungkan Playwright (`connect_over_cdp("http://127.0.0.1:9222")`) ke Chrome
  AI Assist yang sedang terbuka, navigasi tab kerja ke
  `https://shopee.co.id/opaanlp/<shop_id>/<item_id>`, tunggu bagian
  `Deskripsi Produk` termuat, lalu simpan `document.body.innerText` ke
  `data/<toko>/pdp/<item_id>.txt`. Beri jeda manusiawi antar-halaman agar tidak
  memicu captcha Shopee.
- **Jalur B — Fallback clipboard (`save_pdp.sh`):**
  1. Di Chrome AI Assist, buka `https://shopee.co.id/opaanlp/<shop_id>/<item_id>`.
  2. Tunggu judul lama hilang dan teks `Deskripsi Produk` muncul, tekan `Ctrl+A`
     lalu `Ctrl+C`.
  3. Jalankan `bash data/<toko>/save_pdp.sh <item_id>`.
  4. Skrip mencetak `bytes=`, `deskripsi=1`, dan `title=`. Pastikan `deskripsi=1`.

`batch_plan.py` menghitung item yang belum diambil; `fetch_batch.sh` mencetak
item yang belum punya `.txt`.

Catatan fakta produk:
- **Varian warna satu model** (mis. Otter OS Dark Brown, Heavy Cotton Beige)
  tidak perlu diambil ulang. Pakai deskripsi model, beri awalan
  `Model <nama> varian <warna>;`. Jangan mengklaim rating/terjual per varian.
- **Halaman tanpa "Deskripsi Produk"** (contoh: Ferret OS 28427362538): isi
  hanya fakta yang terlihat di halaman (rating, penilaian, terjual, warna,
  ukuran). Jangan menambah klaim bahan.
- Rating, jumlah penilaian, terjual, Shopee Mall/ORI, bahan, ukuran, dan warna
  hanya ditulis bila benar-benar ada di teks halaman yang tersimpan.

### 3.3 Susun baris

`build_rows.py` mengubah `pick.json` menjadi `rows.json`:
- `HARGA`: harga CSV Shopee dikonversi rapi (mis. `136,5RB` → `Rp136.500`,
  `278,3RB` → `Rp278.250`, `99,8RB` → `Rp99.750`).
- `KATEGORI`: map id item → kategori.
- `KEUNGGULAN`: map id item → deskripsi ringkas berisi fakta terverifikasi dari PDP.
- ID Produk lanjut dari nomor terakhir di Sheet (`PRD-XXX`).
- `Status Konten` = `Aktif`; `Catatan` = `Komisi <X%> (<RpY>) | Produk baru (toko <Nama>)`;
  `Tanggal Terakhir Diposting` dikosongkan saat kurasi awal.
- `Link Gambar` (Kolom F): boleh diisi link folder/file **Google Drive** aset foto
  produk tersebut (set akses folder induk di Drive ke *"Siapa saja yang memiliki link"*),
  supaya saat menyusun tab copywriting (`Batch *`), link Drive gambar produk tinggal
  disalin ke kolom **`Link Gambar`** pada baris utas affiliate dan langsung terunduh
  otomatis oleh `sync_sheet_to_queue.py`.

Jalankan `.venv/Scripts/python.exe data/<toko>/build_rows.py` lalu periksa
`rows.json` (pastikan tidak ada kolom wajib A–E, G, H, J, K yang kosong).

### 3.4 Tulis ke Sheet

1. Pastikan header `Toko` ada di kolom K pada baris header tabel.
2. Tulis tabel baru di bawah tabel terakhir dengan satu baris kosong pemisah
   (judul tabel, baris header A–K, lalu baris data).
3. Tulis menggunakan CLI `gsheets` (atau tool Google Sheets yang terautentikasi)
   dengan nilai mentah/terformat rapi, lalu baca ulang range tabel baru dan
   sel counter (`Total Produk` & `Produk Aktif`) untuk memastikan jumlahnya cocok.

## 4. Verifikasi sebelum selesai

- Cek minimal 12 link acak (atau seluruh link) dengan `curl -sIL`; semuanya harus
  HTTP 200 dan berujung ke `<shop_id>/<item_id>` yang sesuai.
- Jumlah baris di `rows.json` sama dengan jumlah baris baru di Sheet.
- Tidak ada perubahan tak sengaja di luar tab `Produk Affiliate`.
- Pipeline Threads (`sync_sheet_to_queue.py`, `apps_script/Code.gs`) hanya membaca
  tab `batch*`, sehingga penambahan katalog di `Produk Affiliate` aman dilakukan
  kapan saja.
- Commit dan `git push origin main` file kerja di `data/<toko>/` agar tersedia di
  device satunya.

## 5. Riwayat batch kurasi

### Batch 1 — Human Greatness (31 Des 2026)
- 51 link diambil dari 3 CSV; 36 produk dipilih (`PRD-032` … `PRD-067`).
- Kategori: Kaos Oversized 6, Kaos Pria 1, Kaos Heavy Cotton 8, Kaos Polo 8,
  Kaos Waffle 1, Crewneck 2, Hoodie 2, Jaket 5, Celana Pendek 2, Celana Panjang 1.
- 25 file PDP tersimpan; 11 varian memakai deskripsi model; Ferret OS memakai
  fakta halaman tanpa bagian deskripsi.
- Counter Sheet diperbarui `31 → 67`; data kerja tersimpan di `data/humangreatness/`.
