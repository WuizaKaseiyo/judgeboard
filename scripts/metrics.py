"""Judge reliability measured against the engine reference. The unit of analysis is the position."""
import itertools, json, math
from collections import defaultdict
import numpy as np
import chess
from scipy.stats import kendalltau
from oracle import VALUES, band, sort_key

HIT = 5.0      # a top choice "hits" if it loses less than this many win% points
MARGIN = 5.0   # candidate pairs closer than this are not counted as having a better move
GAP_BINS = [(5, 15), (15, 30), (30, 60), (60, 101)]
CONF_BINS = [(0, 50), (50, 70), (70, 85), (85, 95), (95, 101)]


def load_runs(paths):
    """Latest successful record per (judge, position, condition, run), plus unusable replies that never succeeded."""
    runs, failed = {}, defaultdict(int)
    for line in (l for p in paths for l in open(p)):
        r = json.loads(line)
        key = (r["judge"], r["id"], r["condition"], r["run"])
        if "error" in r:
            if "raw" in r:
                failed[key] += 1
        else:
            runs[key] = r
    return runs, {k: n for k, n in failed.items() if k not in runs}


def per_position(pos, r):
    """Everything measured from one judgement."""
    c = {x["key"]: x for x in pos["candidates"]}
    s = r["scores"]
    pairs = []
    for a, b in itertools.combinations(c, 2):
        gap = c[a]["win"] - c[b]["win"]
        if abs(gap) < MARGIN:
            continue
        d = (s[a] - s[b]) * (1 if gap > 0 else -1)
        pairs.append((abs(gap), 1.0 if d > 0 else 0.5 if d == 0 else 0.0))
    tau = kendalltau([s[k] for k in c], [c[k]["win"] for k in c]).statistic
    top = r["ranking"][0]
    return {"hit": float(c[top]["loss"] < HIT), "loss": c[top]["loss"], "conf": r["confidence"] / 100,
            "tau": None if tau is None or math.isnan(tau) else float(tau), "pairs": pairs, "top": top}


def ci(values, n_boot=2000):
    """Mean and 95% bootstrap interval over positions."""
    v = np.array([x for x in values if x is not None], float)
    if not len(v):
        return None
    if len(v) == 1:
        return {"mean": float(v[0]), "lo": None, "hi": None, "n": 1}
    if v.min() == v.max() and v[0] in (0.0, 1.0):     # bootstrap has no spread here; use the Wilson interval
        z2, n = 1.96 ** 2, len(v)
        return {"mean": float(v[0]), "lo": float(v[0] * n / (n + z2)), "hi": float((v[0] * n + z2) / (n + z2)), "n": n}
    idx = np.random.default_rng(0).integers(0, len(v), (n_boot, len(v)))
    lo, hi = np.percentile(v[idx].mean(1), [2.5, 97.5])
    return {"mean": float(v.mean()), "lo": float(lo), "hi": float(hi), "n": len(v)}


def mean(v):
    v = [x for x in v if x is not None]
    return sum(v) / len(v) if v else None


def top_change(a, b):
    return float(a["ranking"][0] != b["ranking"][0])


def score_shift(a, b):
    return mean([abs(a["scores"][k] - b["scores"][k]) for k in a["scores"]])


def early_gain(base, rev):
    """Points a move gains when it is listed among the first two candidates instead of the last two.

    `base` are judgements in the original order, `rev` is one in reversed order, all of the same position.
    Each move is compared with itself, so its quality cancels out; without an order bias the mean is 0.
    """
    keys = sorted(rev["scores"])
    shift = {k: rev["scores"][k] - mean([b["scores"][k] for b in base]) for k in keys}
    return (mean([shift[k] for k in keys[-2:]]) - mean([shift[k] for k in keys[:2]])) / 2


def pair_mean(v, lo=0, hi=101):
    """Share of correctly ordered pairs whose true gap is in [lo, hi), over one position's judgements."""
    return mean([ok for x in v for g, ok in x["pairs"] if lo <= g < hi])


def load_check(paths):
    """Merge engine_check.py outputs, which may cover different budgets."""
    out = {}
    for r in (json.loads(l) for p in paths for l in open(p)):
        o = out.setdefault(r["id"], {"id": r["id"], "budgets": {}, "mirror": {}})
        o["budgets"].update(r["budgets"])
        o["mirror"].update(r["mirror"])
    return out


def greedy_scores(pos):
    """Material won by the move minus the most the opponent can take back at once. Uses no engine."""
    board, out = chess.Board(pos["fen"]), {}
    def gain(b, m):
        taken = chess.PAWN if b.is_en_passant(m) else b.piece_type_at(m.to_square)
        return (VALUES[taken] if taken else 0) + (VALUES[m.promotion] - 1 if m.promotion else 0)
    for c in pos["candidates"]:
        m = chess.Move.from_uci(c["uci"])
        after = board.copy()
        after.push(m)
        out[c["key"]] = 1000 if after.is_checkmate() else gain(board, m) - max([gain(after, r) for r in after.legal_moves], default=0)
    return out


def baselines(positions, check):
    """Small-budget Stockfish and random guessing, measured exactly like the LLM judges."""
    pos = [p for p in positions if p["id"] in check]
    out = []
    for n in sorted(next(iter(check.values()))["budgets"], key=int):
        if int(n) > 1_000_000:                          # larger budgets check the reference, they are not baselines
            continue
        m = []
        for p in pos:
            b = check[p["id"]]["budgets"][n]
            rank = sorted(b, key=lambda k: sort_key({**b[k], "uci": k}))
            m.append(per_position(p, {"scores": {k: v["win"] for k, v in b.items()}, "ranking": rank, "confidence": 0}))
        # a limit of 1 node still completes the first iteration, i.e. a handful of nodes
        out.append({"label": "Stockfish, shortest possible search" if int(n) == 1 else f"Stockfish, {int(n):,} nodes per move", "nodes": int(n), "n": len(m), "hit": ci([x["hit"] for x in m]),
                    "pair": ci([pair_mean([x]) for x in m]), "tau": ci([x["tau"] for x in m])})
    chance = [mean([float(c["loss"] < HIT) for c in p["candidates"]]) for p in pos]
    m = []
    for p in pos:                                        # ties for first place are split evenly
        s = greedy_scores(p)
        x = per_position(p, {"scores": s, "ranking": sorted(s, key=lambda k: -s[k]), "confidence": 0})
        best = [c for c in p["candidates"] if s[c["key"]] == max(s.values())]
        m.append({**x, "hit": mean([float(c["loss"] < HIT) for c in best])})
    out.insert(0, {"label": "Counting captures one move ahead", "n": len(m), "hit": ci([x["hit"] for x in m]),
                   "pair": ci([pair_mean([x]) for x in m]), "tau": ci([x["tau"] for x in m])})
    out.append({"label": "Random guessing", "n": len(pos), "hit": {"mean": mean(chance), "lo": None, "hi": None, "n": len(pos)},
                "pair": {"mean": 0.5, "lo": None, "hi": None}, "tau": {"mean": 0.0, "lo": None, "hi": None}})
    return out


def reference_check(positions, check):
    """How far the reference scores move with four times the nodes, and on the colour-swapped board."""
    pos = [p for p in positions if p["id"] in check]
    big = max(next(iter(check.values()))["budgets"], key=int)
    out, stable = {"n": len(pos), "nodes": int(big)}, set()
    for name, get in (("deeper", lambda i: check[i]["budgets"][big]), ("mirror", lambda i: check[i]["mirror"])):
        rows = []
        for p in pos:
            new, c = get(p["id"]), {x["key"]: x for x in p["candidates"]}
            top = max(v["win"] for v in new.values())
            same_band = [float(band(top - new[k]["win"]) == c[k]["band"]) for k in c]
            pairs = [float((new[a]["win"] - new[b]["win"]) * (c[a]["win"] - c[b]["win"]) > 0)
                     for a, b in itertools.combinations(c, 2) if abs(c[a]["win"] - c[b]["win"]) >= MARGIN]
            best = max(c, key=lambda k: -c[k]["rank"])
            rows.append({"shift": mean([abs(new[k]["win"] - c[k]["win"]) for k in c]), "band": mean(same_band),
                         "pairs": mean(pairs), "best": float(top - new[best]["win"] < HIT)})
            if name == "deeper" and all(same_band):
                stable.add(p["id"])
        out[name] = {k: ci([r[k] for r in rows]) for k in ("shift", "band", "pairs", "best")}
    out["stable"] = len(stable)
    return out, stable


def judge_report(judge, positions, runs, stable=None, failed=()):
    base = {p["id"]: [runs[k] for k in sorted(k for k in runs if k[0] == judge and k[1] == p["id"] and k[2] == "base")]
            for p in positions}
    pos = {p["id"]: p for p in positions}
    m = {i: [per_position(pos[i], r) for r in rs] for i, rs in base.items() if rs}
    if not m:
        return None
    avg = lambda f: [mean([f(x) for x in v]) for v in m.values()]
    pair_acc = pair_mean
    flat = [x for v in m.values() for x in v]
    out = {"n_positions": len(m), "n_judgements": len(flat),
           "hit": ci(avg(lambda x: x["hit"])), "top_loss": ci(avg(lambda x: x["loss"])),
           "tau": ci(avg(lambda x: x["tau"])), "pair": ci([pair_acc(v) for v in m.values()]),
           "brier": ci(avg(lambda x: (x["conf"] - x["hit"]) ** 2)), "confidence": ci(avg(lambda x: x["conf"]))}
    silent = sum(1 for p in positions if p["id"] not in m and (judge, p["id"], "base", 0) in failed)
    out["hit_strict"] = ci(avg(lambda x: x["hit"]) + [0.0] * silent)     # no usable answer counts as a miss
    out["pair_by_gap"] = [{"gap": [lo, min(hi, 100)], **(ci([pair_acc(v, lo, hi) for v in m.values()]) or {"n": 0}),
                           "pairs": sum(lo <= g < hi for v in m.values() for g, _ in v[0]["pairs"])} for lo, hi in GAP_BINS]
    out["calibration"] = []
    first = [v[0] for v in m.values()]              # one judgement per position, so rerun positions do not count extra
    for lo, hi in CONF_BINS:
        b = [x for x in first if lo <= x["conf"] * 100 < hi]
        if b:
            out["calibration"].append({"lo": lo, "hi": min(hi, 100), "n": len(b), "conf": mean([x["conf"] for x in b]),
                                       "hit": mean([x["hit"] for x in b])})
    s_ids = [i for i in m if i in (stable or ())]
    out["stable"] = {"n": len(s_ids), "hit": ci([mean([x["hit"] for x in m[i]]) for i in s_ids]),
                     "pair": ci([pair_acc(m[i]) for i in s_ids])} if s_ids else None
    out["strata"] = {}
    for s in sorted({p["stratum"] for p in positions}):
        ids = [i for i in m if pos[i]["stratum"] == s]
        if ids:
            out["strata"][s] = {"hit": ci([mean([x["hit"] for x in m[i]]) for i in ids]),
                                "pair": ci([pair_acc(m[i]) for i in ids]), "n": len(ids)}
    # Rerun noise: the yardstick for every perturbation below.
    multi = {i: rs for i, rs in base.items() if len(rs) >= 2}
    out["rerun"] = None
    if multi:
        pw = {i: list(itertools.combinations(rs, 2)) for i, rs in multi.items()}
        out["rerun"] = {"runs": max(map(len, multi.values())),
                        "top_changed": ci([mean([top_change(a, b) for a, b in v]) for v in pw.values()]),
                        "score_shift": ci([mean([score_shift(a, b) for a, b in v]) for v in pw.values()])}
    out["conditions"] = {}
    for c in ("reverse", "uci", "mirror", "pv"):
        pairs = [(i, runs[(judge, i, c, 0)]) for i in m if (judge, i, c, 0) in runs]
        if not pairs:
            continue
        new = {i: per_position(pos[i], r) for i, r in pairs}
        out["conditions"][c] = {
            "top_changed": ci([mean([top_change(r, b) for b in base[i]]) for i, r in pairs]),
            "score_shift": ci([mean([score_shift(r, b) for b in base[i]]) for i, r in pairs]),
            # changes beyond what asking the same question again already causes, on the same positions
            "excess": ci([mean([top_change(r, b) for b in base[i]]) - mean([top_change(a, b) for a, b in itertools.combinations(base[i], 2)])
                          for i, r in pairs if len(base[i]) >= 2]),
            "hit": ci([new[i]["hit"] for i, _ in pairs]),
            "base_hit": ci([mean([x["hit"] for x in m[i]]) for i, _ in pairs]),   # same positions, standard question
            "hit_change": ci([new[i]["hit"] - mean([x["hit"] for x in m[i]]) for i, _ in pairs])}
    rev = [(i, runs[(judge, i, "reverse", 0)]) for i in m if (judge, i, "reverse", 0) in runs]
    out["early_gain"] = ci([early_gain(base[i], r) for i, r in rev])
    probes = {i: runs[(judge, i, "probe", 0)]["correct"] for i in m if (judge, i, "probe", 0) in runs}
    out["probe"] = None
    if probes:
        perfect = {i: all(all(v) for v in c.values()) for i, c in probes.items()}
        hits = lambda want: ci([mean([x["hit"] for x in m[i]]) for i in probes if perfect[i] == want])
        out["probe"] = {"n": len(probes), **{f: ci([mean([float(x) for x in c[f]]) for c in probes.values()])
                                             for f in ("pieces", "captures", "checks", "capturable")},
                        "perfect": ci([float(v) for v in perfect.values()]), "hit_if_perfect": hits(True), "hit_if_not": hits(False)}
    return out
