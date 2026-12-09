"""Build the stratified position set with Stockfish reference scores.

Strata (balanced by side to move):
  mate, sacrifice, quiet_move    Lichess puzzles; the FIRST solver move must fit the label.
                                 Puzzles have one good move, so these test finding the only move.
  tactic, positional, endgame    positions from rated Lichess games.
    tactic:     best move is a capture/check/promotion (not a recapture), at most 2 moves within 5 win%
    positional: best move is quiet, at least 3 moves within 5 win%
    Both need best win% in 25-75 and candidates in >= 3 loss bands, so they differ in type, not in gap size.
Each position gets 5 candidate moves: the best one plus moves spread over win%-loss bands.
"""
import argparse, csv, io, json, os, random, subprocess, time
from collections import Counter, defaultdict
from multiprocessing import Pool
import chess, chess.pgn
from oracle import Oracle, band, is_quiet, material, sort_key

GAME_POOLS = ["middlegame", "endgame"]   # middlegame splits into tactic / positional after the scan
N_CAND = 5
ORACLE = None
ARGS = None


def puzzle_stratum(themes, board, sol):
    first = sol[0]
    if "mate" in themes:
        return "mate"
    after = board.copy()
    for m in sol[:2]:
        after.push(m)
    sacrificed = len(sol) >= 3 and material(after, board.turn) <= material(board, board.turn) - 2
    if "sacrifice" in themes:
        return "sacrifice" if sacrificed and not first.promotion else None
    return "quiet_move" if is_quiet(board, first) else None


def sample_puzzles(path, per_cell, rng):
    """Reservoir-sample `per_cell` well-tested puzzles for each (stratum, colour)."""
    pools, seen = defaultdict(list), Counter()
    proc = subprocess.Popen(["zstd", "-dc", path], stdout=subprocess.PIPE, text=True)
    for row in csv.DictReader(proc.stdout):
        if int(row["NbPlays"]) < 500 or int(row["Popularity"]) < 80 or int(row["RatingDeviation"]) > 100:
            continue
        if not 1000 <= int(row["Rating"]) <= 2400:
            continue
        themes = set(row["Themes"].split())
        if not themes & {"mate", "sacrifice", "quietMove"}:
            continue
        board = chess.Board(row["FEN"])
        moves = [chess.Move.from_uci(u) for u in row["Moves"].split()]
        board.push(moves[0])
        s = puzzle_stratum(themes, board, moves[1:])
        if not s or board.legal_moves.count() < N_CAND:
            continue
        cell = (s, board.turn)
        seen[cell] += 1
        item = {"id": f"pz_{row['PuzzleId']}", "stratum": s, "fen": board.fen(), "source": "lichess_puzzle",
                "url": row["GameUrl"], "puzzle_rating": int(row["Rating"]), "themes": sorted(themes),
                "solution": moves[1].uci()}
        if len(pools[cell]) < per_cell:
            pools[cell].append(item)
        else:
            j = rng.randrange(seen[cell])
            if j < per_cell:
                pools[cell][j] = item
    proc.wait()
    return pools


def is_endgame(board):
    return sum(p.piece_type not in (chess.PAWN, chess.KING) for p in board.piece_map().values()) <= 6


def sample_games(path, per_pool, rng, used=()):
    """One random position per game, from games found at random file offsets; `used` game URLs are skipped."""
    pools, used, size = defaultdict(list), set(used), os.path.getsize(path)
    want = [(s, c) for s in GAME_POOLS for c in (True, False)]
    with open(path, "rb") as f:
        while any(len(pools[c]) < per_pool[c[0]] for c in want):
            f.seek(rng.randrange(size))
            lines, started = [], False
            for raw in f:
                if raw.startswith(b"[Event "):
                    if started:
                        break
                    started = True
                if started:
                    lines.append(raw.decode("utf-8", "replace"))
            game = chess.pgn.read_game(io.StringIO("".join(lines))) if lines else None
            if game is None:
                continue
            h = game.headers
            url = h.get("Site", "")
            try:
                strong = min(int(h["WhiteElo"]), int(h["BlackElo"])) >= 1600
            except (KeyError, ValueError):
                continue
            moves = list(game.mainline_moves())
            if not strong or url in used or len(moves) < 24 or h.get("Variant", "Standard") != "Standard":
                continue
            used.add(url)
            ply = rng.randrange(20, len(moves))
            board = game.board()
            for m in moves[:ply]:
                was_capture = board.is_capture(m)
                board.push(m)
            s = "endgame" if is_endgame(board) else "middlegame"
            cell = (s, board.turn)
            if len(pools[cell]) >= per_pool[s] or board.legal_moves.count() < N_CAND or board.is_check():
                continue
            pools[cell].append({"id": f"gm_{url.rsplit('/', 1)[-1]}_{ply}", "stratum": s, "fen": board.fen(),
                                "source": "lichess_game", "url": f"{url}#{ply}", "played": moves[ply].uci(),
                                "last_capture": chess.square_name(moves[ply-1].to_square) if was_capture else None})
    return pools


def pick_candidates(scan, rng):
    """Best move plus one per loss band, topped up at random."""
    best = scan[0]
    groups = defaultdict(list)
    for r in scan[1:]:
        groups[band(best["win"] - r["win"])].append(r["uci"])
    chosen = [best["uci"]]
    for name in ("good", "inaccuracy", "mistake", "blunder"):
        if groups[name]:
            chosen.append(rng.choice(groups[name]))
    rest = [r["uci"] for r in scan if r["uci"] not in chosen]
    rng.shuffle(rest)
    return (chosen + rest)[:N_CAND]


def middlegame_type(board, uci, near, last_capture):
    m = chess.Move.from_uci(uci)
    if is_quiet(board, m):
        return "positional" if near >= 3 else None
    recapture = last_capture == chess.square_name(m.to_square)
    return "tactic" if near <= 2 and not recapture else None


def init(args):
    global ORACLE, ARGS
    ARGS, ORACLE = args, Oracle(args.engine)


def label(item):
    """Return the labelled position, or the item with a `reject` reason."""
    a, rng = ARGS, random.Random(f"{ARGS.seed}:{item['id']}")
    board = chess.Board(item["fen"])
    scan = ORACLE.scan(board, a.scan_nodes)
    best = scan[0]
    item = dict(item)
    if item["source"] == "lichess_game" and not 10 <= best["win"] <= 90:
        return {**item, "reject": "decided_position"}
    middlegame = item["stratum"] == "middlegame"
    if middlegame:
        near = sum(best["win"] - r["win"] < 5 for r in scan)
        kind = middlegame_type(board, best["uci"], near, item["last_capture"])
        if not kind or not 25 <= best["win"] <= 75:
            return {**item, "reject": "neither_tactic_nor_positional" if not kind else "outside_25_75"}
        item["stratum"] = kind
        if kind in a.full_strata:                       # top-up: do not spend engine time on strata that are complete
            return {**item, "reject": "stratum_already_full"}
    ucis = pick_candidates(scan, rng)
    top = ORACLE.search(board, a.ref_nodes)            # engine's free choice at full budget
    for must in (top["uci"], item.get("solution")):    # keep these among the candidates
        if must and must not in ucis:
            ucis[-1 if ucis[-1] != top["uci"] else -2] = must
    ref = {u: ORACLE.search(board, a.ref_nodes, chess.Move.from_uci(u)) for u in ucis}
    low = {u: ORACLE.search(board, a.check_nodes, chess.Move.from_uci(u)) for u in ucis}
    ref_best, low_best = max(r["win"] for r in ref.values()), max(r["win"] for r in low.values())
    order = [r["uci"] for r in sorted(ref.values(), key=sort_key)]
    if item.get("solution") and ref_best - ref[item["solution"]]["win"] >= 2:
        return {**item, "reject": "engine_disagrees_with_puzzle"}
    if item["stratum"] == "mate" and not (ref[item["solution"]]["mate"] or 0) > 0:
        return {**item, "reject": "mate_not_found"}
    if middlegame:
        if middlegame_type(board, order[0], near, item["last_capture"]) != item["stratum"]:
            return {**item, "reject": "type_changed_at_full_nodes"}
        if not 25 <= ref_best <= 75 or len({band(ref_best - r["win"]) for r in ref.values()}) < 3:
            return {**item, "reject": "too_few_bands_or_outside_25_75"}
    if ref_best - min(r["win"] for r in ref.values()) < 5:
        return {**item, "reject": "no_bad_candidate"}
    rng.shuffle(ucis)
    cands = []
    for k, u in enumerate(ucis):
        r, m = ref[u], chess.Move.from_uci(u)
        loss, loss_low = ref_best - r["win"], low_best - low[u]["win"]
        cands.append({"key": "ABCDE"[k], "uci": u, "san": board.san(m), "cp": r["cp"], "mate": r["mate"],
                      "win": r["win"], "loss": round(loss, 3), "band": band(loss), "rank": order.index(u) + 1,
                      "loss_check": round(loss_low, 3), "band_stable": band(loss) == band(loss_low),
                      "depth": r["depth"], "pv_san": r["pv_san"], "pv_uci": r["pv_uci"]})
    return {**item, "turn": "white" if board.turn else "black", "n_legal": len(scan), "best": order[0],
            "free_choice": top["uci"], "stable": all(c["band_stable"] for c in cands), "candidates": cands}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--puzzles", required=True)
    p.add_argument("--games", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--engine", default="stockfish")
    p.add_argument("--per-stratum", type=int, default=50)
    p.add_argument("--oversample", type=float, default=1.4, help="puzzle pool size / target")
    p.add_argument("--game-oversample", type=float, default=4.0, help="endgame pool size / target")
    p.add_argument("--mid-oversample", type=float, default=16.0, help="middlegame pool size / target")
    p.add_argument("--scan-nodes", type=int, default=100_000)
    p.add_argument("--check-nodes", type=int, default=1_000_000)
    p.add_argument("--ref-nodes", type=int, default=4_000_000)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--seed", type=int, default=2027)
    p.add_argument("--topup", help="existing positions file: keep it and only fill game strata that are short")
    a = p.parse_args()
    half, t0 = a.per_stratum // 2, time.time()
    kept, rejects, full = [], Counter(), Counter()
    sizes = {"middlegame": int(half * a.mid_oversample), "endgame": int(half * a.game_oversample)}
    a.full_strata = set()
    if a.topup:
        kept = [json.loads(l) for l in open(a.topup)]
        full.update((r["stratum"], r["fen"].split()[1]) for r in kept)
        a.full_strata = {s for s in ("tactic", "positional") if all(full[(s, c)] >= half for c in "wb")}
        if all(full[("endgame", c)] >= half for c in "wb"):
            sizes["endgame"] = 0
        pools = sample_games(a.games, sizes, random.Random(a.seed + 1), {r["url"].split("#")[0] for r in kept})
    else:
        pools = sample_puzzles(a.puzzles, int(half * a.oversample), random.Random(a.seed))
        pools.update(sample_games(a.games, sizes, random.Random(a.seed + 1)))
    print(f"sampled in {time.time()-t0:.0f}s", {f"{s}/{'w' if c else 'b'}": len(v) for (s, c), v in pools.items()}, flush=True)
    items = [x for v in pools.values() for x in v]
    if a.topup:
        random.Random(a.seed).shuffle(items)             # mix colours so that filling can stop early
    targets = [(s, c) for s in ("mate", "sacrifice", "quiet_move", "tactic", "positional", "endgame") for c in "wb"]
    with Pool(a.workers, init, (a,)) as pool:
        # imap keeps pool order, so the selection does not depend on timing
        for n, r in enumerate(pool.imap(label, items), 1):
            cell = (r["stratum"], r["fen"].split()[1])
            if "reject" in r:
                rejects[(r["stratum"], r["reject"])] += 1
            elif full[cell] < half:
                full[cell] += 1
                kept.append(r)
            if n % 50 == 0:
                short = {f"{s}/{c}": half - full[(s, c)] for s, c in targets if full[(s, c)] < half}
                print(f"{n}/{len(items)} labelled, kept {len(kept)}, {time.time()-t0:.0f}s, still short: {short}", flush=True)
            if all(full[c] >= half for c in targets):
                pool.terminate()
                break
    with open(a.out, "w") as f:
        for r in kept:
            f.write(json.dumps(r) + "\n")
    o = Oracle(a.engine)
    meta = {"engine": o.name, "threads": 1, "hash_mb": 128, **{k: v for k, v in vars(a).items() if k not in ("out", "engine", "puzzles", "games", "full_strata")},
            "kept": {f"{s}/{c}": n for (s, c), n in sorted(full.items())},
            "rejected": {f"{s}/{w}": n for (s, w), n in sorted(rejects.items())}}
    o.close()
    with open(a.out.replace(".jsonl", ".meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print(json.dumps(meta["kept"]), json.dumps(meta["rejected"]), f"{time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
