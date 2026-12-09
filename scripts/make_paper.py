"""Write every number, table and figure the paper uses into paper/generated/. Run again whenever the data change.

Usage: make_paper.py   (reads data/positions_v1_300.jsonl, data/engine_check_v1*.jsonl and data/runs/v1_*.jsonl)
In the paper, \\res{judge/metric} prints a number, e.g. \\res{opus/hit}. A missing number prints as a red "??".
"""
import collections, glob, json, pathlib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from metrics import baselines, judge_report, load_check, load_runs, reference_check

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "paper" / "generated"
OUT.mkdir(parents=True, exist_ok=True)
JUDGES = json.loads((ROOT / "judges.json").read_text())
POS = [json.loads(l) for l in open(ROOT / "data/positions_v1_300.jsonl")]
CHECK = load_check(sorted(glob.glob(str(ROOT / "data/engine_check_v1*.jsonl"))))
RUNS, FAILED = load_runs(sorted(glob.glob(str(ROOT / "data/runs/v1_*.jsonl"))))
PLANNED = 1200                                          # questions per judge
REF, STABLE = reference_check(POS, CHECK)
BASE = baselines(POS, CHECK)
MIN_POSITIONS = 250                                     # a judge enters the paper once it has answered most positions
used = [j for j in JUDGES if sum(k[0] == j and k[2:] == ("base", 0) for k in RUNS) >= MIN_POSITIONS]
REP = {j: judge_report(j, POS, RUNS, STABLE, FAILED) for j in used}
key = {j: j.split("-")[0] for j in used}                # opus, sonnet, haiku, deepseek, gemini
name = {j: JUDGES[j]["label"].replace(" (high)", "").replace("Claude ", "") for j in used}
answered = {j: sum(k[0] == j for k in RUNS) for j in used}
silent = {j: sum(k[0] == j for k in FAILED) for j in used}
partial = {j: answered[j] + silent[j] < PLANNED for j in used}

pc = lambda v: f"{100 * v:.0f}"
f2 = lambda v: f"{v:.2f}".replace("-", "$-$")
sg = lambda v: ("+" if round(100 * v, 1) >= 0 else "$-$") + f"{abs(100 * v):.1f}"   # one decimal: a rounded "-0" reads as a sign error
pt = lambda v: ("+" if v >= 0 else "$-$") + f"{abs(v):.1f}"
val = {}


def put(k, c, f=pc):
    """Store mean, lower and upper bound of one estimate."""
    if c:
        val[k] = f(c["mean"])
        if c.get("lo") is not None:
            val[k + "/lo"], val[k + "/hi"] = f(c["lo"]), f(c["hi"])


def cell(c, f=pc):
    if not c:
        return "--"
    return f(c["mean"]) + (f" {{\\scriptsize [{f(c['lo'])}, {f(c['hi'])}]}}" if c.get("lo") is not None else "")


for j, r in REP.items():
    k = key[j]
    for m, f in (("hit", pc), ("hit_strict", pc), ("pair", pc), ("tau", f2), ("brier", f2), ("confidence", pc), ("top_loss", lambda v: f"{v:.1f}")):
        put(f"{k}/{m}", r[m], f)
    val[f"{k}/n"], val[f"{k}/answered"], val[f"{k}/silent"] = str(r["n_positions"]), f"{answered[j]:,}", str(silent[j])
    val[f"{k}/silentpct"] = f"{100 * silent[j] / (silent[j] + answered[j]):.0f}"
    for i, g in enumerate(r["pair_by_gap"]):
        put(f"{k}/gap{i}", g if g["n"] else None)
    for s, v in r["strata"].items():
        put(f"{k}/{s.replace('_', '')}", v["hit"])
    if r["rerun"]:
        put(f"{k}/rerun", r["rerun"]["top_changed"])
    for c, v in r["conditions"].items():
        for m in ("top_changed", "hit", "base_hit"):
            put(f"{k}/{c}/{m}", v[m])
        put(f"{k}/{c}/gain", v["hit_change"], sg)
        put(f"{k}/{c}/excess", v["excess"], sg)
    put(f"{k}/early", r["early_gain"], pt)
    if r["probe"]:
        put(f"{k}/probe", r["probe"]["perfect"])
    if r["stable"]:
        put(f"{k}/stable", r["stable"]["hit"])
for c in ("deeper", "mirror"):
    put(f"ref/{c}/shift", REF[c]["shift"], f2)
    for m in ("band", "pairs", "best"):
        put(f"ref/{c}/{m}", REF[c][m], lambda v: f"{100 * v:.1f}")
val["ref/stable"] = str(REF["stable"])
for b in BASE:
    k = {"Counting": "capture", "Random": "random"}.get(b["label"].split()[0]) or f"sf{b['nodes']}"
    for m, f in (("hit", pc), ("pair", pc), ("tau", f2)):
        put(f"{k}/{m}", b[m], f)
R = list(REP.values())
span = lambda k, get, f=pc: val.update({f"all/{k}/min": f(min(map(get, R))), f"all/{k}/max": f(max(map(get, R)))})
span("hit", lambda r: r["hit"]["mean"])
span("confidence", lambda r: r["confidence"]["mean"])
span("rerun", lambda r: r["rerun"]["top_changed"]["mean"] if r["rerun"] else 0)
span("probe", lambda r: r["probe"]["perfect"]["mean"] if r["probe"] else 1)
# Every general statement in the paper's prose, checked against the data. A False here means the text must change.
ex = [(key[j], c, r["conditions"][c]["excess"]) for j, r in REP.items() for c in ("reverse", "uci", "mirror") if r["conditions"].get(c, {}).get("excess")]
K = {key[j]: r for j, r in REP.items()}
gain = {k: r["conditions"]["pv"]["hit_change"] for k, r in K.items() if "pv" in r["conditions"]}
low = lambda r: min(r["strata"], key=lambda s: r["strata"][s]["hit"]["mean"])
CLAIMS = {
    "Sonnet and DeepSeek state the same confidence (within 2 points) but differ by at least 7 points in accuracy": abs(K["sonnet"]["confidence"]["mean"] - K["deepseek"]["confidence"]["mean"]) < .02 and K["sonnet"]["hit"]["mean"] - K["deepseek"]["hit"]["mean"] >= .07,
    "Haiku is the weakest judge, states the lowest confidence, and has a better Brier score than DeepSeek": K["haiku"]["hit"]["mean"] == min(r["hit"]["mean"] for r in R) and K["haiku"]["confidence"]["mean"] == min(r["confidence"]["mean"] for r in R) and K["haiku"]["brier"]["mean"] < K["deepseek"]["brier"]["mean"],
    "every judge is most accurate in its highest confidence bin": all(c[-1]["hit"] == max(x["hit"] for x in c) for c in [[x for x in r["calibration"] if x["n"] >= 10] for r in R]),
    "Haiku's good top choices are within 3 points of capture counting": abs(K["haiku"]["hit"]["mean"] - next(b for b in BASE if b["label"].startswith("Counting"))["hit"]["mean"]) < .03,
    "the early-listing gain is above 0 for Opus, Sonnet and Haiku, not for DeepSeek, and below 5 points for every judge": {k for k, r in K.items() if r["early_gain"]["lo"] > 0} == {"opus", "sonnet", "haiku"} and all(r["early_gain"]["mean"] < 5 for r in R),
    "only Gemini's colour and order intervals lie above rerun noise, colour the wider of the two; only DeepSeek's order interval lies below it": sorted((k, c) for k, c, e in ex if e["lo"] > 0) == [("gemini", "mirror"), ("gemini", "reverse")] and [(k, c) for k, c, e in ex if e["hi"] < 0] == [("deepseek", "reverse")],
    "every judge reads the board perfectly in at least 90% of probes, and Haiku is no better where it does (within 3 points)": all(r["probe"]["perfect"]["mean"] >= .9 for r in R) and abs(K["haiku"]["probe"]["hit_if_perfect"]["mean"] - K["haiku"]["conditions"]["pv"]["base_hit"]["mean"]) < .03,
    "the continuation helps Sonnet, Haiku and DeepSeek, DeepSeek most, and not reliably Opus": {k for k, g in gain.items() if g["lo"] > 0} == {"sonnet", "haiku", "deepseek"} and max(gain, key=lambda k: gain[k]["mean"]) == "deepseek",
    "sacrifice is the weakest type and endgame the strongest for Haiku and DeepSeek": all(low(K[k]) == "sacrifice" and max(K[k]["strata"], key=lambda s: K[k]["strata"][s]["hit"]["mean"]) == "endgame" for k in ("haiku", "deepseek")),
    "pairwise accuracy of Opus and Sonnet rises with the gap; Haiku and DeepSeek are below 85% at the largest gap": all(all(x["mean"] < y["mean"] for x, y in zip(K[k]["pair_by_gap"], K[k]["pair_by_gap"][1:])) for k in ("opus", "sonnet")) and all(K[k]["pair_by_gap"][-1]["mean"] < .85 for k in ("haiku", "deepseek")),
    "the order of the judges is the same on stable positions only": sorted(REP, key=lambda j: REP[j]["hit"]["mean"]) == sorted(REP, key=lambda j: REP[j]["stable"]["hit"]["mean"]),
}
first = {j: set() for j in used}                        # questions with at least one unusable reply, answered later or not
for f in glob.glob(str(ROOT / "data/runs/v1_*.jsonl")):
    for r in map(json.loads, open(f)):
        if r["judge"] in first and r.get("error"):
            first[r["judge"]].add((r["id"], r["condition"], r.get("run", 0)))
STRATUM = {p["id"]: p["stratum"] for p in POS}
for j in used:
    val[f"{key[j]}/firstfail"] = f"{100 * len(first[j]) / PLANNED:.1f}"
    val[f"{key[j]}/silentpct1"] = f"{100 * silent[j] / PLANNED:.1f}"
    put(f"{key[j]}/probe/hit", REP[j]["probe"]["hit_if_perfect"])
    by_type = collections.Counter(STRATUM[i] for i, *_ in first[j] if i in STRATUM)
    if by_type:                                         # where a judge falls silent, it falls silent unevenly
        worst, least = by_type.most_common()[0], by_type.most_common()[-1]
        val[f"{key[j]}/fail/worst"] = worst[0].replace("_", " ")
        val[f"{key[j]}/fail/worstn"] = str(worst[1])
        val[f"{key[j]}/fail/least"] = least[0].replace("_", " ")
        val[f"{key[j]}/fail/leastn"] = str(least[1])
        val[f"{key[j]}/fail/total"] = str(len(first[j]))
val["strict/maxdiff"] = f"{100 * max(abs(r['hit_strict']['mean'] - r['hit']['mean']) for r in R):.1f}"
val["stable/maxdiff"] =f"{100 * max(abs(r['stable']['hit']['mean'] - r['hit']['mean']) for r in R):.1f}"
val["sonnet/overdeepseek"] = pc(next(REP[j] for j in REP if key[j] == "sonnet")["hit"]["mean"] - next(REP[j] for j in REP if key[j] == "deepseek")["hit"]["mean"])
val["excess/n"] = str(len(ex))
val["excess/maxabs"] = pc(max(abs(e["mean"]) for *_, e in ex))
val["excess/halfwidth"] = pc(max((e["hi"] - e["lo"]) / 2 for *_, e in ex))
JUST = ROOT / "data/justify_v1.json"                    # written by scripts/justify.py
if JUST.exists():
    just = json.loads(JUST.read_text())
    for j in used:
        if j in just:
            val[f"{key[j]}/contra"] = f"{just[j]['score_ranking_contradiction_pct']:.1f}"
            val[f"{key[j]}/unplayable"] = f"{just[j]['replies_with_ungrounded_pct']:.0f}"
    worst = max((j for j in used if j in just), key=lambda j: just[j]["score_ranking_contradiction_pct"])
    val["contra/max"] = f"{just[worst]['score_ranking_contradiction_pct']:.1f}"
    val["contra/worst"] = name[worst]
    val["contra/rest"] = f"{max([just[j]['score_ranking_contradiction_pct'] for j in used if j in just and j != worst] or [0]):.1f}"
model_hours, model_usd = {}, {}                         # what one judge's plan costs in time and money
for f in glob.glob(str(ROOT / "data/runs/v1_*.jsonl")):
    for r in map(json.loads, open(f)):
        if r["judge"] in used:
            model_hours[r["judge"]] = model_hours.get(r["judge"], 0) + (r.get("seconds") or 0) / 3600
            model_usd[r["judge"]] = model_usd.get(r["judge"], 0) + ((r.get("usage") or {}).get("usd_equiv") or 0)
full = [j for j in used if not partial[j]]
val["plan/hours/min"] = f"{min(model_hours[j] for j in full):.0f}"
val["plan/hours/max"] = f"{max(model_hours[j] for j in full):.0f}"
val["plan/usd/max"] = f"{max(model_usd.values()):.0f}"
val["calls"] = f"{sum(answered.values()) + sum(silent.values()):,}"
val["njudges"] = str(len(used))
(OUT / "numbers.tex").write_text("% written by scripts/make_paper.py\n" + "".join(
    f"\\expandafter\\def\\csname r@{k}\\endcsname{{{v}}}\n" for k, v in sorted(val.items())))

mark = lambda j: name[j] + ("$^\\dagger$" if partial[j] else "")
rows = [f"{mark(j)} & {cell(r['hit'])} & {cell(r['pair'])} & {cell(r['tau'], f2)} & {cell(r['confidence'])} & {f2(r['brier']['mean'])} & {100 * silent[j] / (silent[j] + answered[j]):.1f} \\\\"
        for j, r in REP.items()]
label = {"capture": "Capture counting", "sf1": "Stockfish, minimal search", "sf1000": "Stockfish, 1k nodes", "random": "Random guessing"}
for b in BASE:
    k = {"Counting": "capture", "Random": "random"}.get(b["label"].split()[0]) or f"sf{b['nodes']}"
    if k in label:
        rows.append(("\\midrule\n" if k == "capture" else "") + f"\\textit{{{label[k]}}} & {cell(b['hit'])} & {cell(b['pair'])} & {cell(b['tau'], f2)} & -- & -- & -- \\\\")
(OUT / "table_main.tex").write_text("\n".join(rows) + "\n\\bottomrule\n")

rows = []
for j, r in REP.items():
    c, rr = r["conditions"], r["rerun"]
    g = lambda n, m, f=pc: cell(c[n][m], f) if n in c else "--"
    rows.append(f"{mark(j)} & {cell(rr and rr['top_changed'])} & {g('reverse', 'top_changed')} & {g('uci', 'top_changed')} & {g('mirror', 'top_changed')} & "
                f"{g('pv', 'base_hit')} & {g('pv', 'hit')} & {g('pv', 'hit_change', sg)} & {cell(r['probe'] and r['probe']['perfect'])} \\\\")
(OUT / "table_effects.tex").write_text("\n".join(rows) + "\n\\bottomrule\n")

S = ["mate", "sacrifice", "quiet_move", "tactic", "positional", "endgame"]
(OUT / "table_strata.tex").write_text("\n".join(
    f"{mark(j)} & " + " & ".join(cell(r["strata"].get(s, {}).get("hit")) for s in S) + " \\\\" for j, r in REP.items()) + "\n\\bottomrule\n")
(OUT / "table_excess.tex").write_text("\n".join(
    f"{mark(j)} & " + " & ".join(cell(r["conditions"].get(c, {}).get("excess"), sg) for c in ("reverse", "uci", "mirror")) + f" & {cell(r['early_gain'], pt)} \\\\" for j, r in REP.items()) + "\n\\bottomrule\n")

plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Times", "Nimbus Roman"], "font.size": 8, "pdf.fonttype": 42,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": .6, "axes.edgecolor": "#566674",
                     "xtick.major.width": .6, "ytick.major.width": .6})
MARK = dict(zip(JUDGES, "osD^vP"))
fig, (a, b) = plt.subplots(1, 2, figsize=(6.3, 1.85), gridspec_kw={"wspace": .26})
for j, r in REP.items():
    st = dict(color=JUDGES[j].get("color", "#566674"), marker=MARK[j], ms=4.5, lw=1.4, mec="white", mew=.5, label=name[j])
    g = r["pair_by_gap"]
    a.plot(range(len(g)), [100 * x["mean"] if x["n"] else None for x in g], **st)
    cal = [x for x in r["calibration"] if x["n"] >= 10]  # bins with fewer judgements are too noisy to draw
    b.plot([100 * x["conf"] for x in cal], [100 * x["hit"] for x in cal], **st)
a.axhline(50, color="#566674", lw=.8, ls=":")
a.text(3.1, 51, "coin flip", ha="right", va="bottom", color="#566674", fontsize=7)
a.set(xticks=range(4), xticklabels=["5–15", "15–30", "30–60", "60–100"], ylim=(45, 102), xlabel="True gap between the two moves (win points)", ylabel="Pairs ordered correctly (%)")
b.plot([35, 100], [35, 100], color="#566674", lw=.8, ls=":")
b.set(xlim=(35, 101), ylim=(22, 102), xlabel="Stated confidence (%)", ylabel="Top choice is good (%)")
for x in (a, b):
    x.grid(axis="y", color="#e4ebf0", lw=.6)
    x.set_axisbelow(True)
h, l = a.get_legend_handles_labels()
fig.legend(h, l, loc="upper center", ncol=len(l), frameon=False, bbox_to_anchor=(.5, 1.06), handlelength=1.6, columnspacing=1.4)
fig.savefig(OUT / "fig_curves.pdf", bbox_inches="tight", pad_inches=.02)
print({name[j]: (answered[j], silent[j], "partial" if partial[j] else "complete") for j in used})
for c, ok in CLAIMS.items():
    print("holds " if ok else "FAILS ", c)
