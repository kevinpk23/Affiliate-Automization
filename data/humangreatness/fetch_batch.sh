#!/bin/bash
# Print next product IDs to capture (from all_links.json minus already captured).
cd "$(dirname "$0")/../.." || exit 1
.venv/Scripts/python.exe - <<'EOF'
import json, os
rows = json.load(open('data/humangreatness/all_links.json', encoding='utf-8'))
done = {f[:-4] for f in os.listdir('data/humangreatness/pdp') if f.endswith('.txt')}
for i, x in enumerate(rows, 1):
    if x['ID Produk'] in done:
        continue
    print(i, x['ID Produk'], x['Nama Produk'])
EOF
