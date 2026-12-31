import json

pick = json.load(open("data/humangreatness/pick.json", encoding="utf-8"))

HARGA = {
    "136,5RB": "Rp136.500", "126,0RB": "Rp126.000", "147,0RB": "Rp147.000",
    "155,0RB": "Rp155.000", "145,0RB": "Rp145.000", "120,0RB": "Rp120.000",
    "162,8RB": "Rp162.750", "157,5RB": "Rp157.500", "189,0RB": "Rp189.000",
    "180,0RB": "Rp180.000", "278,3RB": "Rp278.250", "299,0RB": "Rp299.000",
    "362,3RB": "Rp362.250", "393,8RB": "Rp393.750", "351,8RB": "Rp351.750",
    "99,8RB": "Rp99.750", "176,4RB": "Rp176.400", "246,8RB": "Rp246.750",
}

KATEGORI = {
    "26062166342": "Kaos Oversized", "28427362538": "Kaos Oversized",
    "26231168338": "Kaos Oversized", "51606081387": "Kaos Oversized",
    "54260763020": "Kaos Oversized", "56706557369": "Kaos Oversized",
    "51716804916": "Kaos Pria",
    "6749539726": "Kaos Heavy Cotton", "17147508477": "Kaos Heavy Cotton",
    "5149541892": "Kaos Heavy Cotton", "16542795109": "Kaos Heavy Cotton",
    "5949540441": "Kaos Heavy Cotton", "3449637851": "Kaos Heavy Cotton",
    "14296323192": "Kaos Heavy Cotton", "14996322258": "Kaos Heavy Cotton",
    "41061018806": "Kaos Polo", "28212977286": "Kaos Polo",
    "40901184832": "Kaos Polo", "54364739546": "Kaos Polo",
    "7157016434": "Kaos Polo", "19881389246": "Kaos Polo",
    "21588377023": "Kaos Polo", "24386685114": "Kaos Polo",
    "25019629250": "Kaos Waffle",
    "6210994453": "Crewneck", "5907652950": "Crewneck",
    "4751259537": "Hoodie", "3164802876": "Hoodie",
    "54473111497": "Jaket", "20388775783": "Jaket", "22542320714": "Jaket",
    "27782401168": "Jaket", "25822485751": "Jaket",
    "25488848232": "Celana Pendek", "5839242563": "Celana Pendek",
    "6065303009": "Celana Panjang",
}

KEUNGGULAN = {
    "26062166342": "Rating 4.9 (12RB penilaian), 10RB+ terjual, Shopee Mall ORI; bahan 68% Micro Fiber Polyester & 32% Cotton 290 Gsm, kain lembut & tebal (lebih tebal dari Heavy Cotton); potongan oversize unisex; ukuran S-XXL",
    "28427362538": "Rating 4.9 (24,7RB penilaian), 10RB+ terjual, Shopee Mall ORI; kaos oversize unisex dengan 14 pilihan warna (Black, White, Brown, Steel Blue, Pastel Green, Khaky, Beige, Greeny Grey, Misty, Dark Brown, Green, Maroon, Royal Blue, Anthracite Blue); ukuran S-XXL",
    "26231168338": "Rating 4.9 (8,4RB penilaian), 10RB+ terjual, Shopee Mall ORI; bahan Micro Cotton 30S 290 Gsm; potongan oversize unisex; ukuran S-XXL",
    "51606081387": "Rating 4.9 (3,8RB penilaian), 10RB+ terjual, Shopee Mall ORI; bahan CVC Danbowl 270 Gsm, cutting boxy oversize; tulisan \"HumanGreatness\" teknik emboss (efek timbul) di bagian depan; ukuran S-XXL",
    "54260763020": "Rating 5.0 (742 penilaian), 2RB+ terjual, Shopee Mall ORI; bahan Micro Cotton Biowash 260 Gsm; potongan oversize unisex; ukuran S-XXL",
    "56706557369": "Model Otter OS varian Dark Brown; bahan 68% Micro Fiber Polyester & 32% Cotton 290 Gsm, kain lembut & tebal (lebih tebal dari Heavy Cotton); potongan oversize unisex; ukuran S-XXL",
    "51716804916": "Rating 4.9 (429 penilaian), 1RB+ terjual, Shopee Mall ORI; bahan Cotton Combed 215 Gsm; unisex; ukuran S-XXL",
    "6749539726": "Rating 4.9 (5,4RB penilaian), 10RB+ terjual, Shopee Mall ORI; bahan 100% Cotton Japan (16S) 230 Gsm, lebih tebal dari midweight; ada kantong/pocket; potongan oversize unisex; ukuran S-XXL",
    "17147508477": "Rating 4.9 (1,7RB penilaian), 3RB+ terjual, Shopee Mall ORI; bahan 100% Cotton Japan (16S) 230 Gsm, lebih tebal dari midweight; ada kantong/pocket; potongan oversize unisex; ukuran S-XXL",
    "5149541892": "Model Heavy Cotton varian Beige; bahan 100% Cotton Japan (16S) 230 Gsm, lebih tebal dari midweight; ada kantong/pocket; potongan oversize unisex; ukuran S-XXL",
    "16542795109": "Model Heavy Cotton varian Navy; bahan 100% Cotton Japan (16S) 230 Gsm, lebih tebal dari midweight; ada kantong/pocket; potongan oversize unisex; ukuran S-XXL",
    "5949540441": "Model Heavy Cotton varian White; bahan 100% Cotton Japan (16S) 230 Gsm, lebih tebal dari midweight; ada kantong/pocket; potongan oversize unisex; ukuran S-XXL",
    "3449637851": "Model Heavy Cotton varian Olive; bahan 100% Cotton Japan (16S) 230 Gsm, lebih tebal dari midweight; ada kantong/pocket; potongan oversize unisex; ukuran S-XXL",
    "14296323192": "Model Heavy Cotton varian Coca Mocha; bahan 100% Cotton Japan (16S) 230 Gsm, lebih tebal dari midweight; ada kantong/pocket; potongan oversize unisex; ukuran S-XXL",
    "14996322258": "Model Heavy Cotton varian Classic Blue; bahan 100% Cotton Japan (16S) 230 Gsm, lebih tebal dari midweight; ada kantong/pocket; potongan oversize unisex; ukuran S-XXL",
    "41061018806": "Rating 4.9 (2,2RB penilaian), 6RB+ terjual, Shopee Mall ORI; bahan Cross Knit 225 Gsm; unisex; ukuran S-XXL",
    "28212977286": "Rating 4.9 (793 penilaian), 1RB+ terjual, Shopee Mall ORI; bahan Double Knit Cotton 60% & Poly 40% 220 Gsm; potongan regular dengan corak rajutan khas; unisex; ukuran S-XXL",
    "40901184832": "Rating 4.9 (1,5RB penilaian), 4RB+ terjual, Shopee Mall ORI; bahan CVC (70% Cotton, 30% Polyester) 260 Gsm; unisex; ukuran S-XXL",
    "54364739546": "Rating 4.9 (179 penilaian), 511 terjual, Shopee Mall ORI; bahan CVC Coolbreeze 24s 230 Gsm; potongan oversize unisex; ukuran S-XXL",
    "7157016434": "Rating 4.9 (2,8RB penilaian), 5RB+ terjual, Shopee Mall ORI; bahan Cotton 24s 210 Gsm, corak rajutan khas; potongan regular unisex; ukuran S-XXL",
    "19881389246": "Rating 4.9 (991 penilaian), 2RB+ terjual, Shopee Mall ORI; bahan Cotton 24s 210 Gsm, corak rajutan khas; potongan regular unisex; ukuran S-XXL",
    "21588377023": "Rating 4.8 (779 penilaian), 1RB+ terjual, Shopee Mall ORI; bahan Pique 55% Cotton & 45% Polyester 160 Gsm; potongan regular unisex; ukuran S-XXL",
    "24386685114": "Model Polo Humbold varian Mocca; bahan Double Knit Cotton 60% & Poly 40% 220 Gsm; potongan regular dengan corak rajutan khas; unisex; ukuran S-XXL",
    "25019629250": "Rating 4.9 (621 penilaian), 1RB+ terjual, Shopee Mall ORI; bahan Waffle 24S Cotton Micro 230 Gsm, permukaan bertekstur seperti kue waffle; unisex; ukuran S-XXL",
    "6210994453": "Rating 4.9 (1,6RB penilaian), 2RB+ terjual, Shopee Mall ORI; bahan 100% Cotton Fleece 280 Gsm, bagian dalam bulu halus & tebal; potongan regular unisex; ukuran S-XXL",
    "5907652950": "Model Crewneck varian Black; bahan 100% Cotton Fleece 280 Gsm, bagian dalam bulu halus & tebal; potongan regular unisex; ukuran S-XXL",
    "4751259537": "Rating 4.9 (2,3RB penilaian), 4RB+ terjual, Shopee Mall ORI; bahan 100% Cotton Fleece 330 Gsm, lebih tebal dari basic hoodie, bagian dalam bulu halus & tebal; potongan regular unisex; ukuran S-XXL",
    "3164802876": "Model Midweight Hoodie varian Misty; bahan 100% Cotton Fleece 330 Gsm, lebih tebal dari basic hoodie, bagian dalam bulu halus & tebal; potongan regular unisex; ukuran S-XXL",
    "54473111497": "Rating 4.9 (17 penilaian), 54 terjual, Shopee Mall ORI; bahan Micro Danbowl 330 Gsm; jaket unisex; 6 pilihan warna (Brown Wood, Khaki, Black, Grey, Blue, Light Blue); ukuran S-XXL",
    "20388775783": "Rating 5.0 (1,8RB penilaian), 3RB+ terjual, Shopee Mall ORI; bahan Cotton Knit Twill 305 Gsm; potongan regular unisex; ukuran S-XXL",
    "22542320714": "Model Twill Jacket varian Beige; bahan Cotton Knit Twill 305 Gsm; potongan regular unisex; ukuran S-XXL",
    "27782401168": "Rating 4.9 (536 penilaian), 1RB+ terjual, Shopee Mall ORI; bahan Cotton Knit Twill 315 Gsm; potongan regular unisex; warna Black/Coca Mocha/Khaky/Brown Wood; ukuran S-XXL",
    "25822485751": "Rating 5.0 (577 penilaian), 1RB+ terjual, Shopee Mall ORI; model Bergen Shacket Jacket, bahan Micro Cotton 305 Gsm; potongan regular unisex; ukuran S-XXL",
    "25488848232": "Rating 5.0 (285 penilaian), 715 terjual, Shopee Mall ORI; bahan Rib Knit; celana pendek unisex; ukuran S-XXL",
    "5839242563": "Rating 4.9 (1,7RB penilaian), 3RB+ terjual, Shopee Mall ORI; bahan 100% Cotton French Terry 345 Gsm, struktur bagian dalam loop; celana pendek unisex; ukuran S-XXL",
    "6065303009": "Rating 4.9 (720 penilaian), 1RB+ terjual, Shopee Mall ORI; bahan Cotton French Terry 345 Gsm, struktur bagian dalam loop; sweatpant/jogger unisex; ukuran S-XXL",
}

HEADER = ["ID Produk", "Nama Produk", "Kategori", "Harga", "Link Affiliate",
          "Link Gambar", "Keunggulan Utama", "Status Konten",
          "Tanggal Terakhir Diposting", "Catatan", "Toko"]

rows = []
for i, x in enumerate(pick, 32):
    pid = x["id"]
    assert pid in HARGA or x["harga"] in HARGA, x["harga"]
    rows.append([
        f"PRD-{i:03d}", x["nama"], KATEGORI[pid], HARGA[x["harga"]],
        x["link_affiliate"], "", KEUNGGULAN[pid], "Aktif", "",
        "Produk baru (toko Human Greatness)", "Human Greatness Official Shop",
    ])

assert len(rows) == 36
json.dump({"header": HEADER, "rows": rows}, open("data/humangreatness/rows.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for r in rows:
    print(r[0], "|", r[1], "|", r[2], "|", r[3], "|", r[4])
    print("    ", r[6])
