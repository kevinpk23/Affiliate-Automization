import csv
import json
import os

FILES = [
    "data/humangreatness/page1.csv",
    "data/humangreatness/polo.csv",
    "data/humangreatness/heavycotton.csv",
]

rows = []
for f in FILES:
    with open(f, encoding="utf-8-sig", newline="") as fh:
        for x in csv.DictReader(fh):
            x["_src"] = os.path.basename(f)
            rows.append(x)

print(len(rows), "rows")
seen = set()
out = []
for i, x in enumerate(rows, 1):
    key = x["ID Produk"]
    dup = key in seen
    seen.add(key)
    print(
        f"{i:2d} {'DUP' if dup else '   '} {x['ID Produk']:>12} | {x['Nama Produk'][:55]:55} | "
        f"{x['Harga']:>9} | {x['Penjualan']:>7} | {x['Link Produk']} | {x['Link Komisi Ekstra']}"
    )
    if not dup:
        out.append(x)

with open("data/humangreatness/all_links.json", "w", encoding="utf-8") as fh:
    json.dump(out, fh, indent=2, ensure_ascii=False)
print("unique:", len(out))
