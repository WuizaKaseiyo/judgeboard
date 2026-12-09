"""JudgeBoard server: replays stored judgements and, if enabled, analyses new positions live.

  python app/server.py --positions data/positions_v1.jsonl --runs data/runs/v1.jsonl
  add --engine "stockfish" for live engine analysis, --live-judges to let visitors call the judges in judges.json
"""
import argparse, io, json, logging, pathlib, shlex, sys, threading, uuid
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import chess, chess.engine, chess.pgn, chess.svg
import uvicorn
from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from judge_prompt import CONDITIONS
from judges import JUDGES, ask
from justify import spans
from metrics import baselines, judge_report, load_check, load_runs, reference_check
from oracle import CP_CAP, Oracle, band, sort_key, win_percent

LIVE_NODES = 1_000_000
ap = argparse.ArgumentParser()
ap.add_argument("--positions", required=True)
ap.add_argument("--runs", required=True, nargs="+")
ap.add_argument("--engine-check", nargs="+", help="output of scripts/engine_check.py: adds baselines and the reference check")
ap.add_argument("--note", default="")
ap.add_argument("--engine", default="")
ap.add_argument("--live-judges", action="store_true")
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--port", type=int, default=8765)
ap.add_argument("--marks", default="data/justify_marks.json", help="moves in a justification that cannot be played, from scripts/justify.py")
ap.add_argument("--export", help="write the replay data to this JSON file and exit")
A = ap.parse_args()

POSITIONS = [json.loads(l) for l in open(A.positions)]
BY_ID = {p["id"]: p for p in POSITIONS}
MARKS = json.loads((ROOT / A.marks).read_text()) if (ROOT / A.marks).exists() else {}
LIVE = {}


def payload():
    runs, failed = load_runs(A.runs)
    runs = {k: r for k, r in runs.items() if k[1] in BY_ID}
    used = [j for j in JUDGES if any(k[0] == j for k in runs)]
    meta = pathlib.Path(A.positions.replace(".jsonl", ".meta.json"))
    meta = json.loads(meta.read_text()) if meta.exists() else {}
    check = {i: r for i, r in load_check(A.engine_check).items() if i in BY_ID} if A.engine_check else {}
    reference, stable = reference_check(POSITIONS, check) if check else (None, None)
    return {"baselines": baselines(POSITIONS, check) if check else [], "reference": reference, "note": A.note, "engine": {"name": meta.get("engine"), "nodes": meta.get("ref_nodes")},
            "conditions": CONDITIONS, "colors": {j: v.get("color", "#566674") for j, v in JUDGES.items()}, "judges": {j: JUDGES[j]["label"] for j in used}, "positions": POSITIONS,
            "runs": [{**{k: r[k] for k in ("judge", "id", "condition", "run", "scores", "ranking", "justification", "confidence")},
                      "unplayable": MARKS.get(f"{r['judge']}|{r['id']}|{r['condition']}|{r.get('run', 0)}", [])}
                     for r in runs.values() if r["condition"] != "probe"],
            "no_answer": {j: sum(k[0] == j and k[1] in BY_ID for k in failed) for j in used},
            "asked": {j: sum(k[0] == j for k in runs) + sum(k[0] == j and k[1] in BY_ID for k in failed) for j in used}, "reports": {j: judge_report(j, POSITIONS, runs, stable, failed) for j in used}}


app = FastAPI()
logging.getLogger("chess.engine").setLevel(logging.ERROR)   # hide login-shell noise from remote engines
_lock, _oracle = threading.Lock(), None


def with_engine(fn):
    """Run fn(oracle) with the single shared engine, restarting it once if it died."""
    global _oracle
    if not A.engine:
        raise HTTPException(503, "Live engine analysis is off. Start the server with --engine.")
    with _lock:
        for attempt in (0, 1):
            try:
                if _oracle is None:
                    _oracle = Oracle(shlex.split(A.engine))
                return fn(_oracle)
            except (chess.engine.EngineError, TimeoutError, OSError) as e:
                _oracle = None
                if attempt:
                    raise HTTPException(503, f"The engine is not reachable ({type(e).__name__}). {e}")


def board_from(fen):
    try:
        b = chess.Board(fen.strip())
    except ValueError as e:
        raise HTTPException(400, f"Not a valid FEN: {e}")
    if not b.is_valid():
        raise HTTPException(400, "This FEN describes an impossible position (check kings, pawns and side to move).")
    return b


@app.middleware("http")
async def revalidate(request, call_next):
    """Browsers must check for a newer page, script or style sheet on every load."""
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


@app.get("/api/data")
def data():
    return payload()


@app.get("/api/status")
def status():
    return {"engine": bool(A.engine), "live_nodes": LIVE_NODES, "live_judges": {j: v["label"] for j, v in JUDGES.items()} if A.live_judges else {}}


@app.post("/api/position")
def position(fen: str = Body(embed=True)):
    b = board_from(fen)
    return {"fen": b.fen(), "turn": "white" if b.turn else "black", "over": b.is_game_over(),
            "legal": [{"uci": m.uci(), "san": b.san(m)} for m in b.legal_moves]}


@app.post("/api/pgn")
def pgn(pgn: str = Body(embed=True)):
    g = chess.pgn.read_game(io.StringIO(pgn))
    if g is None or not list(g.mainline_moves()):
        raise HTTPException(400, "No moves found in this PGN.")
    if g.errors:
        raise HTTPException(400, f"The PGN has an illegal or unreadable move: {g.errors[0]}")
    b, plies = g.board(), []
    for m in g.mainline_moves():
        plies.append({"fen": b.fen(), "uci": m.uci(), "san": b.san(m), "no": b.fullmove_number, "white": b.turn})
        b.push(m)
    return {"title": f"{g.headers.get('White', '?')} vs {g.headers.get('Black', '?')}", "plies": plies}


@app.post("/api/analyse")
def analyse(fen: str = Body(), uci: str = Body()):
    """Candidates for a played move: that move, the engine's best, and others spread over the loss bands."""
    b = board_from(fen)
    try:
        played = chess.Move.from_uci(uci)
    except ValueError:
        raise HTTPException(400, "Not a valid move.")
    if played not in b.legal_moves:
        raise HTTPException(400, "That move is not legal here.")
    n = b.legal_moves.count()
    if n < 2:
        raise HTTPException(400, "Only one legal move here, so there is nothing to judge.")

    def run(o):
        scan = []
        for i in o.engine.analyse(b, chess.engine.Limit(nodes=LIVE_NODES), multipv=n, game=object()):
            s = i["score"].pov(b.turn)
            cp = s.score() if s.mate() is None else (CP_CAP if s.mate() > 0 else -CP_CAP)
            scan.append({"uci": i["pv"][0].uci(), "cp": cp, "mate": s.mate(), "win": win_percent(cp)})
        scan.sort(key=sort_key)
        free = o.search(b, LIVE_NODES)["uci"]
        chosen = list(dict.fromkeys([free, uci]))
        for name in ("good", "inaccuracy", "mistake", "blunder"):
            chosen += [r["uci"] for r in scan if r["uci"] not in chosen and band(scan[0]["win"] - r["win"]) == name][:1]
        chosen += [r["uci"] for r in scan if r["uci"] not in chosen]
        return [o.search(b, LIVE_NODES, chess.Move.from_uci(u)) for u in chosen[:5]], o.name

    rows, name = with_engine(run)
    best, order = max(r["win"] for r in rows), [r["uci"] for r in sorted(rows, key=sort_key)]
    pid = "live_" + uuid.uuid4().hex[:8]
    rows.sort(key=lambda r: hash((pid, r["uci"])))          # do not leak the ranking through the letters
    cands = [{"key": "ABCDE"[k], "san": b.san(chess.Move.from_uci(r["uci"])), **r, "loss": round(best - r["win"], 3),
              "band": band(best - r["win"]), "rank": order.index(r["uci"]) + 1} for k, r in enumerate(rows)]
    LIVE[pid] = {"id": pid, "stratum": "live", "fen": b.fen(), "turn": "white" if b.turn else "black", "played": uci,
                 "best": order[0], "candidates": cands, "engine": name, "nodes": LIVE_NODES}
    return LIVE[pid]


@app.post("/api/judge")
def judge(id: str = Body(), judge: str = Body(), condition: str = Body("base")):
    if not A.live_judges:
        raise HTTPException(503, "Live judging is off. Start the server with --live-judges.")
    pos = LIVE.get(id) or BY_ID.get(id)
    if not pos or judge not in JUDGES or condition not in CONDITIONS or condition == "probe":
        raise HTTPException(404, "Unknown position, judge or condition.")
    r = ask(judge, pos, condition, timeout=600)
    if "error" in r:
        raise HTTPException(502, f"{JUDGES[judge]['label']} gave no usable answer: {r['error'][:200]}")
    marks = spans(pos["fen"], r.get("justification") or "")
    return {**{k: v for k, v in r.items() if k not in ("raw", "usage")}, "run": 0, "unplayable": marks}


@app.get("/pieces/{name}.svg")
def piece(name: str):
    try:
        p = chess.Piece.from_symbol(name[1].upper() if name[0] == "w" else name[1].lower())
    except (IndexError, ValueError):
        raise HTTPException(404)
    return Response(chess.svg.piece(p), media_type="image/svg+xml", headers={"cache-control": "max-age=86400"})


app.mount("/", StaticFiles(directory=ROOT / "app" / "static", html=True))

if __name__ == "__main__":
    if A.export:
        pathlib.Path(A.export).write_text(json.dumps(payload()))
        print("wrote", A.export)
    else:
        if A.engine:                                  # start the engine now so the first visitor does not wait
            threading.Thread(target=lambda: with_engine(lambda o: None), daemon=True).start()
        uvicorn.run(app, host=A.host, port=A.port, log_level="warning")
