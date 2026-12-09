"""Check that Stockfish gives identical output for identical fixed-node searches.

Each (position, move) is searched twice in fresh engine processes, the second
time in reverse order, so any state leaking between searches would show up.
"""
import argparse, json, time
import chess, chess.engine

FENS = [
    "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3",
    "r2q1rk1/pp2bppp/2n1bn2/3p4/3N4/2N1B3/PPP1BPPP/R2Q1RK1 w - - 0 11",
    "2r3k1/5ppp/p3p3/1p1b4/3P4/P3P3/1B3PPP/2R3K1 w - - 0 25",
    "8/5pk1/6p1/7p/5P1P/6P1/5K2/8 w - - 0 40",
    "r1b2rk1/2q1bppp/p2ppn2/1p6/3NP3/1BN1B3/PPP2PPP/R2Q1RK1 w - - 0 12",
]

def run(path, jobs, nodes, hash_mb):
    out = {}
    with chess.engine.SimpleEngine.popen_uci(path) as e:
        e.configure({"Threads": 1, "Hash": hash_mb})
        name = e.id["name"]
        for fen, uci in jobs:
            b = chess.Board(fen)
            # A new `game` object makes python-chess send ucinewgame (clears hash).
            i = e.analyse(b, chess.engine.Limit(nodes=nodes), game=object(),
                          root_moves=[chess.Move.from_uci(uci)])
            out[f"{fen}|{uci}"] = (str(i["score"].white()), i["depth"], i["nodes"],
                                   " ".join(m.uci() for m in i["pv"]))
    return name, out

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--engine", default="stockfish")
    p.add_argument("--nodes", type=int, default=1_000_000)
    p.add_argument("--hash", type=int, default=128)
    a = p.parse_args()
    jobs = [(f, m.uci()) for f in FENS for m in list(chess.Board(f).legal_moves)[:4]]
    t = time.time()
    name, r1 = run(a.engine, jobs, a.nodes, a.hash)
    dt = time.time() - t
    _, r2 = run(a.engine, jobs[::-1], a.nodes, a.hash)
    diff = [k for k in r1 if r1[k] != r2[k]]
    print(json.dumps({"engine": name, "nodes": a.nodes, "searches": len(jobs),
                      "mismatches": len(diff), "sec_per_search": round(dt / len(jobs), 3)}))
    for k in diff:
        print(k, r1[k], r2[k], sep="\n  ")
