import json

rows = json.load(open("data/humangreatness/all_links.json", encoding="utf-8"))
by_id = {x["ID Produk"]: x for x in rows}

# Curated selection: mix of OS/regular tees, heavy cotton tees, polos, crewnecks,
# hoodies, jackets, and pants/shorts from Human Greatness Official Shop.
PICK = [
    # Oversized / regular T-shirt
    "26062166342",  # Otter OS T-Shirt Black
    "28427362538",  # Ferret OS T-Shirt
    "26231168338",  # Martes Os
    "51606081387",  # Raised Os T-Shirt
    "54260763020",  # Roxel Os
    "56706557369",  # Otter OS T-Shirt Dark Brown
    "51716804916",  # Trace T-Shirt
    # Heavy cotton T-shirt
    "6749539726",   # Black
    "17147508477",  # Dark Grey
    "5149541892",   # Beige
    "16542795109",  # Navy
    "5949540441",   # White
    "3449637851",   # Olive
    "14296323192",  # Coca Mocha
    "14996322258",  # Classic Blue
    # Polo / waffle shirt
    "41061018806",  # Fairway Polo
    "28212977286",  # Polo Humbold Black
    "40901184832",  # Polo Stockholm
    "54364739546",  # Polo Popcorn
    "7157016434",   # Polo Shirt Black
    "19881389246",  # Tipping Polo Shirt White
    "21588377023",  # Polo Slim Black
    "24386685114",  # Polo Humbold Mocca
    "25019629250",  # Waffle Wimbledon Khaky Shirt
    # Crewneck
    "6210994453",   # Crewneck Navy
    "5907652950",   # Crewneck Black
    # Hoodie
    "4751259537",   # Midweight Hoodie Black
    "3164802876",   # Midweight Hoodie Misty
    # Jacket
    "54473111497",  # Stealth Jacket
    "20388775783",  # Twill Jacket Coca Brown
    "22542320714",  # Twill Jacket Beige
    "27782401168",  # Held Jacket
    "25822485751",  # Bergen Jacket Black
    # Pants / shorts
    "25488848232",  # Option Short Pant Black
    "5839242563",   # Active Short Pant Black
    "6065303009",   # Sweat Pant Navy
]

pick = []
for pid in PICK:
    x = by_id[pid]
    pick.append(
        {
            "id": pid,
            "nama": x["Nama Produk"],
            "harga": x["Harga"],
            "terjual": x["Penjualan"],
            "toko": x["Nama Toko"],
            "link_produk": x["Link Produk"],
            "link_affiliate": x["Link Komisi Ekstra"],
        }
    )

json.dump(pick, open("data/humangreatness/pick.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(len(pick), "picked")
for x in pick:
    print(x["id"], x["nama"], "|", x["harga"], "|", x["link_affiliate"])
