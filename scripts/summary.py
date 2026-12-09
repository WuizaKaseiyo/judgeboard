"""Print baselines, the reference check and judge results. Usage: summary.py positions engine_check[,engine_check2] runs..."""
import json, sys
from collections import defaultdict
from metrics import baselines, judge_report, load_check, load_runs, reference_check
pos = [json.loads(l) for l in open(sys.argv[1])]
check = load_check(sys.argv[2].split(","))
f = lambda c: "n/a" if not c else f"{c['mean']:.3f}" + (f" [{c['lo']:.2f},{c['hi']:.2f}]" if c.get("lo") is not None else "")
missing = [p["id"] for p in pos if p["id"] not in check]
print(f"{len(pos)} positions, {len(missing)} without engine check")
for s in [None] + sorted({p["stratum"] for p in pos}):
    sub = [p for p in pos if s in (None, p["stratum"])]
    ref, stable = reference_check(sub, check)
    print(f"\n== {s or 'all'}: stable {ref['stable']}/{ref['n']}")
    for k in ("deeper", "mirror"):
        print(f"  {k:7}", {m: f(v) for m, v in ref[k].items()})
    for b in baselines(sub, check):
        print(f"  {b['label']:36} hit {f(b['hit']):20} pair {f(b['pair']):20} tau {f(b['tau'])}")
runs, failed = load_runs(sys.argv[3:])
_, stable = reference_check(pos, check)
print()
for j in sorted({k[0] for k in runs}):
    r = judge_report(j, pos, runs, stable, failed)
    print(j, "n", r["n_positions"], "hit", f(r["hit"]), "strict", f(r["hit_strict"]), "pair", f(r["pair"]), "tau", f(r["tau"]), "conf", f(r["confidence"]), "| no answer", sum(k[0] == j for k in failed))
    print("  by type:", {s: f"{v['hit']['mean']:.2f} (n={v['n']})" for s, v in r["strata"].items()})
    print("  stable only:", r["stable"] and (r["stable"]["n"], f(r["stable"]["hit"]), f(r["stable"]["pair"])))
