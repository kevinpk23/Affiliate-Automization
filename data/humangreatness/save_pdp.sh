#!/bin/bash
# Simpan clipboard ke data/humangreatness/pdp/<id>.txt lalu cek judul & deskripsi.
cd "$(dirname "$0")/../.." || exit 1
ID="$1"
OUT="data/humangreatness/pdp/$ID.txt"
powershell.exe -NoProfile -Command '[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw' > "$OUT"
SIZE=$(wc -c < "$OUT")
DESC=$(grep -c "Deskripsi Produk" "$OUT" || true)
TITLE=$(sed -n '17p' "$OUT" | tr -d '\r')
echo "$ID bytes=$SIZE deskripsi=$DESC title=$TITLE"
