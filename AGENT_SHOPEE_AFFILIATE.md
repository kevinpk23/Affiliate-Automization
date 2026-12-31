# Panduan Agent — Shopee Affiliate Operation

Panduan ini dipakai agent yang mengisi tab **Produk Affiliate** di Google Sheet
dari toko Shopee. Isinya langkah, aturan, dan format yang sudah dipakai untuk
toko Human Greatness (36 produk, PRD-032 s.d. PRD-067, 31 Des 2026).

## 1. Aset dan lokasi

| Aset | Lokasi |
| --- | --- |
| Spreadsheet | `15CJohdnQIore-YT4-OEkWLdLUSJbEFEJF7q_cQDzw7I` |
| Tab | `Produk Affiliate` (gid 0) |
| Kolom | A ID Produk, B Nama Produk, C Kategori, D Harga, E Link Affiliate, F Link Gambar, G Keunggulan Utama, H Status Konten, I Tanggal Terakhir Diposting, J Catatan, K Toko |
| Sumber link | Shopee Affiliate → **Penawaran Produk → Buat Link Massal** (unduh CSV) |
| Data kerja | `data/humangreatness/` |
| Bahasa | Indonesia |

## 2. Aturan wajib

1. **Ambil link hanya dari CSV "Buat Link Massal".** Jangan mengarang link,
   angka, rating, atau deskripsi. Link yang tidak ada di CSV tidak dipakai.
2. **Tanpa tag.** Link dari "Buat Link Massal" tanpa parameter tag; jangan
   menambah tag sendiri.
3. **Verifikasi setiap link** dengan redirect sebelum masuk Sheet:
   `curl -sIL <link>` harus HTTP 200 dan berakhir di
   `shopee.co.id/opaanlp/<shop_id>/<item_id>` yang cocok dengan ID produk.
4. **Lewati baris reseller / toko lain.** Contoh: shop 475501590 (12974045976,
   14546800915) bukan Human Greatness.
5. **Cek duplikat** terhadap produk yang sudah ada di Sheet. ID item yang sudah
   terdaftar (mis. 28762007106 = PRD-027) tidak ditambah lagi.
6. **Jangan sentuh baris lama.** 31 produk lama dibiarkan apa adanya; kolom Toko
   mereka dibiarkan kosong karena toko asalnya tidak diketahui.
7. **Jangan ubah counter tanpa dasar.** Counter "Total Produk" dan "Produk Aktif"
   hanya diupdate setelah semua baris tersimpan.
8. **Tulis data ke Sheet lewat Google Sheets tools**, bukan file salinan lokal.
   Baca ulang setelah menulis untuk memastikan.

## 3. Langkah kerja

### 3.1 Siapkan link

1. Di Shopee Affiliate, buka **Penawaran Produk → Buat Link Massal**, pilih
   produk toko (mis. `https://shopee.co.id/humangreatness`, shop_id 188560973),
   unduh CSV.
2. Simpan CSV (UTF-8, BOM boleh) di `data/<toko>/`, mis. `page1.csv`,
   `polo.csv`, `heavycotton.csv`. Kolom CSV dicontohkan di
   `data/humangreatness/page1.csv`.
3. Gabungkan dan buang duplikat: `parse_links.py` (atur daftar `FILES`) menulis
   `all_links.json`. Output baris yang duplikat ditandai `DUP`.
4. Pilih produk dengan `make_pick.py` (daftar `PICK`). Campur tipe produk:
   kaos oversized, kaos reguler, heavy cotton, polo, waffle, crewneck, hoodie,
   jaket, celana pendek/panjang. Minimal 30 produk.

### 3.2 Ambil deskripsi halaman produk

API PDP Shopee (`/api/v4/pdp/get_pc`) menolak permintaan dari curl (403). Satu-
satunya cara yang terverifikasi: buka halaman di Chrome, salin teks, lalu simpan
lewat `save_pdp.sh <item_id>` ke `data/<toko>/pdp/<item_id>.txt`.

Pola per item:
1. Klik address bar Chrome, `Ctrl+A`, ketik
   `https://shopee.co.id/opaanlp/188560973/<item_id>`, Enter.
2. Tunggu judul lama hilang, `Ctrl+A`, tunggu teks `Deskripsi Produk` muncul.
3. `Ctrl+C`, lalu jalankan `bash data/humangreatness/save_pdp.sh <item_id>`.
4. Skrip mencetak `bytes=`, `deskripsi=1`, dan `title=`. Pastikan `deskripsi=1`.

`batch_plan.py` menghitung item yang belum diambil; `fetch_batch.sh` mencetak
item yang belum punya `.txt`.

Catatan:
- **Varian warna satu model** (mis. Otter OS Dark Brown, Heavy Cotton Beige)
  tidak perlu diambil ulang. Pakai deskripsi model, beri awalan
  `Model <nama> varian <warna>;`. Jangan mengklaim rating/terjual per varian.
- **Halaman tanpa "Deskripsi Produk"** (contoh: Ferret OS 28427362538): isi
  hanya fakta yang terlihat di halaman (rating, penilaian, terjual, warna,
  ukuran). Jangan menambah klaim bahan.
- Rating, jumlah penilaian, terjual, Shopee Mall/ORI, bahan, ukuran, dan warna
  hanya ditulis bila ada di teks halaman yang tersimpan.

### 3.3 Susun baris

`build_rows.py` mengubah `pick.json` menjadi `rows.json`:
- `HARGA`: harga CSV Shopee dipotong (mis. `136,5RB` → `Rp136.500`,
  `278,3RB` → `Rp278.250`, `99,8RB` → `Rp99.750`).
- `KATEGORI`: map id item → kategori.
- `KEUNGGULAN`: map id item → deskripsi ringkas, salinan fakta halaman.
- ID Produk lanjut dari nomor terakhir (PRD-032 … PRD-067 untuk batch ini).
- `Status Konten` = `Aktif`; `Catatan` = `Produk baru (toko Human Greatness)`;
  `Tanggal Terakhir Diposting` dan `Link Gambar` kosong.

Jalankan: `.venv/Scripts/python.exe data/humangreatness/build_rows.py` lalu
periksa `rows.json` (36 baris, tidak ada yang kosong di A–E, G, H, K).

### 3.4 Tulis ke Sheet

1. Header `Toko` di kolom K ditambahkan ke semua baris header tabel
   (7, 16, 30, 39, 43, 55).
2. Tulis tabel baru di bawah tabel terakhir, dengan satu baris kosong pemisah.
   Batch ini: baris 53 kosong, baris 54 judul `Tabel 6: Pakaian Human Greatness`,
   baris 55 header A–K, baris 56–91 data. Baris 52 yang berisi link nyasar di
   kolom E dibiarkan.
3. Kirim dengan `GOOGLESHEETS_UPDATE_VALUES_BATCH` (akun `googlesheets_tat-frike`,
   input `RAW`), satu range per blok: judul, header, data.
4. Baca ulang A1:K91 dan A1:F6 dengan `GOOGLESHEETS_VALUES_GET`; pastikan semua
   baris ada, header benar, dan counter benar (batch ini 67 / 67).

## 4. Verifikasi sebelum selesai

- 12 link acak dicek dengan `curl -sIL`; semua 200 dan cocok dengan ID produk.
  Bisa juga cek semuanya bila ragu.
- Jumlah baris di `rows.json` sama dengan jumlah baris data di Sheet.
- Tidak ada perubahan di luar tab `Produk Affiliate`.
- Pipeline Threads (`sync_sheet_to_queue.py`, `apps_script/Code.gs`) hanya membaca
  tab `batch*`, jadi tab ini tidak memengaruhi antrean.

## 5. Hasil batch 31 Des 2026

- 51 link diambil dari 3 CSV; 36 produk dipilih (PRD-032 … PRD-067).
- Kategori: Kaos Oversized 6, Kaos Pria 1, Kaos Heavy Cotton 8, Kaos Polo 8,
  Kaos Waffle 1, Crewneck 2, Hoodie 2, Jaket 5, Celana Pendek 2, Celana Panjang 1.
- 25 file PDP tersimpan; 11 varian memakai deskripsi model; Ferret OS memakai
  fakta halaman tanpa bagian deskripsi.
- 426 sel diupdate; counter 31 → 67 dan 31 → 67.
- Data kerja ada di `data/humangreatness/`.
