# Panduan Apps Script (untuk yang tidak coding)

File `Code.gs` di folder ini menggantikan seluruh isi Apps Script lama. Ada dua
perbaikan besar:

1. **Tidak lagi memakai nama tab tetap.** Dulu skrip mencari tab `Batch Upload`.
   Tab itu sudah tidak ada, jadi web app error. Versi baru membaca semua tab
   yang namanya memuat kata "batch" (mis. `Batch 3`).
2. **Nama kolom dicocokkan dengan longgar.** `Topic Tag`, `topic tag`, `Topik`
   semuanya terbaca. Ini penyebab topic tag tidak pernah masuk ke antrean.
3. **Penjadwal 10 utas/hari.** Fungsi `pingGitHub` memicu GitHub Actions tepat
   di setiap slot jadwal (08:00, 09:30, 11:00, 12:30, 14:00, 15:30, 17:00,
   18:30, 20:00, 21:30 WIB).

## Langkah 1 — Ganti kode

1. Buka spreadsheet, menu **Extensions > Apps Script**.
2. Hapus semua isi file `Code.gs` di editor.
3. Buka file `apps_script/Code.gs` di repo ini, salin semua isinya, tempel ke editor.
4. Klik **Save** (ikon disket), lalu beri nama proyek mis. `Threads Automation`.

## Langkah 2 — Deploy ulang web app

1. Klik **Deploy > Manage deployments**.
2. Klik ikon pensil pada deployment yang ada, pilih **Version: New version**,
   lalu **Deploy**. URL tetap sama.
3. Kalau belum ada deployment: **Deploy > New deployment > Web app**,
   Execute as **Me**, Who has access **Anyone**.

## Langkah 3 — Buat token GitHub

Token ini hanya dipakai untuk memicu workflow. Tanpa token, penjadwal tidak
jalan (posting tetap bisa manual).

1. Buka https://github.com/settings/tokens → **Generate new token (classic)**.
2. Beri nama `threads-scheduler`, pilih masa berlaku 1 tahun.
3. Centang scope **workflow** dan **repo**.
4. Klik **Generate token**, salin token (`ghp_...`). Token hanya tampil sekali.

## Langkah 4 — Isi Script Properties

Di editor Apps Script: **Project Settings** (ikon roda gigi) → **Script
Properties** → **Add script property**. Isi empat baris ini:

| Property | Value |
| --- | --- |
| `GITHUB_TOKEN` | token dari Langkah 3 |
| `GITHUB_REPO` | `kevinpk23/Affiliate-Automization` |
| `GITHUB_WORKFLOW` | `autopost.yml` |
| `GITHUB_BRANCH` | `main` |

## Langkah 5 — Nyalakan penjadwal

1. Di editor, pilih fungsi `setupAutomation`, klik **Run**, setujui izin yang
   diminta (Review permissions → Advanced → Go to project → Allow).
2. Pilih fungsi `testDispatch`, klik **Run**. Buka tab Actions di GitHub; harus
   muncul satu run baru bertanda `workflow_dispatch`.
3. Selesai. Mulai sekarang penjadwal berjalan sendiri tiap 10 menit dan
   mengirim satu perintah posting di setiap slot.

## Kalau ingin berhenti

Pilih fungsi `stopAutomation`, klik **Run**.

## Catatan

- `SLOTS` bisa diubah di Script Properties, mis. `08:00,10:00,12:00,14:00,16:00,18:00,20:00,22:00`.
- Token GitHub jangan dibagikan. Kalau bocor, klik **Regenerate** di GitHub
  lalu ganti nilai `GITHUB_TOKEN`.
