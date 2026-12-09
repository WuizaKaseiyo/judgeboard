"""Re-score every candidate with other engine budgets.

Small budgets act as baseline judges, the large one checks the reference, and the mirrored board
(colours swapped, an equivalent position) shows how much the engine's own scores move for no chess reason.
Safe to restart: finished positions are skipped.
"""
import argparse, json, os, time
from multiprocessing import Pool
import chess
from judge_prompt import mirror_move
from oracle import Oracle

BUDGETS = [1, 100, 1_000, 10_000, 100_000, 1_000_000, 16_000_000]
MIRROR_NODES = 4_000_000      # same budget as the reference
ORACLE = None
MIRROR = True


def init(engine, budgets, mirror):
    global ORACLE, BUDGETS, MIRROR
    BUDGETS, MIRROR = budgets, mirror
    ORACLE = Oracle(engine)


def check(pos):
    board = chess.Board(pos["fen"])
    flipped = board.mirror()
    keep = lambda r: {k: r[k] for k in ("cp", "mate", "win")}
    out = {"id": pos["id"], "budgets": {}, "mirror": {}}
    for n in BUDGETS:
        out["budgets"][str(n)] = {c["key"]: keep(ORACLE.search(board, n, chess.Move.from_uci(c["uci"]))) for c in pos["candidates"]}
    for c in pos["candidates"] if MIRROR else []:
        out["mirror"][c["key"]] = keep(ORACLE.search(flipped, MIRROR_NODES, mirror_move(chess.Move.from_uci(c["uci"]))))
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("positions")
    p.add_argument("out")
    p.add_argument("--engine", default="stockfish")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--budgets", type=int, nargs="+", default=BUDGETS)
    p.add_argument("--no-mirror", action="store_true")
    a = p.parse_args()
    done = {json.loads(l)["id"] for l in open(a.out)} if os.path.exists(a.out) else set()
    todo = [r for r in map(json.loads, open(a.positions)) if r["id"] not in done]
    t0 = time.time()
    print(f"{len(todo)} positions to check, {len(done)} done", flush=True)
    with Pool(a.workers, init, (a.engine, a.budgets, not a.no_mirror)) as pool, open(a.out, "a") as f:
        for n, r in enumerate(pool.imap_unordered(check, todo), 1):
            f.write(json.dumps(r) + "\n")
            f.flush()
            if n % 20 == 0:
                print(f"{n}/{len(todo)}  {time.time()-t0:.0f}s", flush=True)
    print(f"finished in {time.time()-t0:.0f}s")
