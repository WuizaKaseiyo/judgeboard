"""Build the data files the static site needs, from the app's own export.

    python app/server.py --positions data/positions_v1_300.jsonl \
        --runs data/runs/v1_*.jsonl \
        --engine-check data/engine_check_v1.jsonl data/engine_check_v1_low.jsonl \
        --export /tmp/export_full.json
    python scripts/make_site.py /tmp/export_full.json site

The site is a replay of a small, fixed selection of positions: the whole export is
four megabytes, which is too much for a landing page. Aggregate numbers (the
reliability report, the yardsticks, the reference check) are copied whole, so they
still describe all 300 positions and all 6,000 judgements.
"""
import argparse, collections, json, pathlib, sys

HIT = 5                      # a top choice losing less than this many win% points is "good"
PER_STRATUM = 4              # positions kept per position type
POS_KEEP = ("id", "stratum", "fen", "turn", "best", "url", "puzzle_rating")
CAND_KEEP = ("key", "uci", "san", "cp", "mate", "win", "loss", "band", "rank", "pv_san")
RUN_KEEP = ("judge", "id", "condition", "run", "scores", "ranking", "justification", "confidence", "unplayable")

ap = argparse.ArgumentParser()
ap.add_argument("export", help="JSON written by app/server.py --export")
ap.add_argument("out", help="site directory")
ap.add_argument("--subset", default="data/positions_v1_sub100.jsonl",
                help="positions asked under every condition; only these can show the condition selector")
A = ap.parse_args()

root = pathlib.Path(__file__).resolve().parent.parent
d = json.loads(pathlib.Path(A.export).read_text())
subset = {json.loads(l)["id"] for l in open(root / A.subset)}
by_id = {p["id"]: p for p in d["positions"]}

# Runs we can show: first asking only, on a position that has every condition.
runs = [r for r in d["runs"] if r["run"] == 0 and r["id"] in subset]
tops = collections.defaultdict(dict)
for r in runs:
    if r["condition"] == "base":
        cand = next(c for c in by_id[r["id"]]["candidates"] if c["key"] == r["ranking"][0])
        tops[r["id"]][r["judge"]] = cand["loss"]

njudges = len(d["judges"])
have_all = [i for i, t in tops.items() if len(t) == njudges]


def interest(i):
    """How many judges put an inferior move first, then how far apart they are."""
    losses = tops[i].values()
    return sum(l >= HIT for l in losses), max(losses) - min(losses)


chosen = []
for stratum in ("mate", "sacrifice", "tactic", "quiet_move", "positional", "endgame"):
    pool = sorted((i for i in have_all if by_id[i]["stratum"] == stratum), key=interest, reverse=True)
    if not pool:
        continue
    # the sharpest disagreement, one the judges all get right, and the rest in between
    agreed = [i for i in pool if interest(i)[0] == 0]
    pick = pool[:1] + agreed[-1:]
    pick += [i for i in pool[1:] if i not in pick][:max(0, PER_STRATUM - len(pick))]
    chosen += pick
keep = set(chosen)
if not keep:
    sys.exit("no position has an answer from every judge under every condition")

positions = [{**{k: by_id[i][k] for k in POS_KEEP if k in by_id[i]},
              "candidates": [{k: c[k] for k in CAND_KEEP if k in c} for c in by_id[i]["candidates"]]}
             for i in chosen]
site_runs = [{k: r[k] for k in RUN_KEEP if k in r} for r in runs if r["id"] in keep]

demo = {"engine": d["engine"], "conditions": d["conditions"], "judges": d["judges"], "colors": d["colors"],
        "positions": positions, "runs": site_runs,
        "totals": {"positions": len(d["positions"]), "judgements": sum(d["asked"].values()),
                   "shown": len(positions), "hit_threshold": HIT}}
report = {"reports": d["reports"], "baselines": d["baselines"], "reference": d["reference"],
          "asked": d["asked"], "no_answer": d["no_answer"], "judges": d["judges"], "colors": d["colors"]}

out = pathlib.Path(A.out) / "data"
out.mkdir(parents=True, exist_ok=True)
for name, obj in (("demo.json", demo), ("report.json", report)):
    (out / name).write_text(json.dumps(obj, separators=(",", ":")))
    print(f"{out / name}: {(out / name).stat().st_size / 1024:.0f} KB")
print("positions:", ", ".join(f"{p['id']} ({p['stratum']})" for p in positions))

# The board needs piece images; python-chess draws them, so the site owns no fonts.
import chess, chess.svg                                                    # noqa: E402

pieces = pathlib.Path(A.out) / "assets" / "pieces"
pieces.mkdir(parents=True, exist_ok=True)
for sym in "PNBRQKpnbrqk":
    name = ("w" if sym.isupper() else "b") + sym.upper()
    (pieces / f"{name}.svg").write_text(chess.svg.piece(chess.Piece.from_symbol(sym)))
print(f"{pieces}: 12 piece images")
