"""Write a fixed subset of a position file, balanced over strata and side to move."""
import json, random, sys
from collections import defaultdict

src, dst, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
cells = defaultdict(list)
for line in open(src):
    r = json.loads(line)
    cells[(r["stratum"], r["turn"])].append(r)
rng = random.Random(2027)
for v in cells.values():
    rng.shuffle(v)
order, picked = sorted(cells, key=lambda c: (c[1], c[0])), []     # round robin over the cells
while len(picked) < n and any(cells.values()):
    for c in order:
        if cells[c] and len(picked) < n:
            picked.append(cells[c].pop())
ids = {r["id"] for r in picked}
with open(dst, "w") as f:
    f.writelines(l for l in open(src) if json.loads(l)["id"] in ids)
print(len(ids), "positions written to", dst)
