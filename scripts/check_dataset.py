"""Integrity checks and summary for a positions file."""
import json, sys
from collections import Counter, defaultdict
import chess
from oracle import band, is_quiet, win_percent

rows = [json.loads(l) for l in open(sys.argv[1])]
errs = []
for r in rows:
    b, c = chess.Board(r["fen"]), r["candidates"]
    def need(ok, what):
        if not ok:
            errs.append((r["id"], what))
    need(b.is_valid(), "invalid board")
    need(len(c) == 5 and len({x["uci"] for x in c}) == 5, "not 5 distinct candidates")
    need(all(chess.Move.from_uci(x["uci"]) in b.legal_moves for x in c), "illegal candidate")
    need(all(b.san(chess.Move.from_uci(x["uci"])) == x["san"] for x in c), "SAN mismatch")
    need(min(x["loss"] for x in c) == 0, "no zero-loss candidate")
    need(all(abs(win_percent(x["cp"]) - x["win"]) < 0.01 and band(x["loss"]) == x["band"] for x in c), "score mismatch")
    need(sorted(x["rank"] for x in c) == [1, 2, 3, 4, 5], "bad ranks")
    need(r["best"] in {x["uci"] for x in c} and r["free_choice"] in {x["uci"] for x in c}, "best missing")
    need(("w" if r["turn"] == "white" else "b") == r["fen"].split()[1], "turn mismatch")
    if r["stratum"] in ("quiet_move", "positional"):
        need(is_quiet(b, chess.Move.from_uci(r.get("solution") or r["best"])), "key move not quiet")
need_unique = [("id", [r["id"] for r in rows]), ("fen", [r["fen"] for r in rows]),
               ("game", [r["url"].split("#")[0].split("/")[3] for r in rows])]
for name, v in need_unique:
    d = [k for k, n in Counter(v).items() if n > 1]
    if d:
        errs.append((name, f"{len(d)} duplicates: {d[:3]}"))

print(f"positions {len(rows)}  errors {len(errs)}", *errs[:10], sep="\n  ")
g = defaultdict(list)
for r in rows:
    g[r["stratum"]].append(r)
print(f"{'stratum':11} {'n':>3} {'white':>5} {'stable':>6} {'>=3bands':>8} {'bestA-E':>14}  candidate bands (good/inacc/mist/blun)  pairs by win% gap <5/5-15/15-30/>30")
for s, v in sorted(g.items()):
    bands = Counter(x["band"] for r in v for x in r["candidates"])
    gaps = [abs(x["win"] - y["win"]) for r in v for i, x in enumerate(r["candidates"]) for y in r["candidates"][i+1:]]
    pos = Counter(x["key"] for r in v for x in r["candidates"] if x["uci"] == r["best"])
    print(f"{s:11} {len(v):3} {sum(r['turn']=='white' for r in v):5} {sum(r['stable'] for r in v):6} "
          f"{sum(len({x['band'] for x in r['candidates']})>=3 for r in v):8} {'/'.join(str(pos[k]) for k in 'ABCDE'):>14}  "
          f"{'/'.join(str(bands[b]) for b in ('good','inaccuracy','mistake','blunder')):38}  "
          f"{sum(x<5 for x in gaps)}/{sum(5<=x<15 for x in gaps)}/{sum(15<=x<30 for x in gaps)}/{sum(x>=30 for x in gaps)}")
print("free choice = best at full nodes:", sum(r["free_choice"] == r["best"] for r in rows), "/", len(rows))
sys.exit(bool(errs))
