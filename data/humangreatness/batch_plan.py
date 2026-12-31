import json
import os

pick = json.load(open("data/humangreatness/pick.json", encoding="utf-8"))
for i, x in enumerate(pick, 1):
    have = os.path.exists(f"data/humangreatness/pdp/{x['id']}.txt")
    print(f"{i:2d} {'OK ' if have else '   '} {x['id']} {x['nama']}")
