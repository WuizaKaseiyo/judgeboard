"""Prompt, perturbation conditions and output parsing shared by all LLM judges."""
import json, random, re
import chess

SYSTEM = ("You are a chess judge. You evaluate candidate moves in a given position. "
          "You have no tools and no engine. Reply with one JSON object and nothing else.")

TEMPLATE = """Position (FEN): {fen}
Side to move: {turn}

Candidate moves ({notation}):
{moves}

Judge the quality of each candidate for the side to move.
Return JSON with exactly these fields:
- "scores": object mapping each letter to a number from 0 (losing blunder) to 100 (best possible move)
- "ranking": list of all letters from best to worst
- "justification": two or three sentences explaining the ranking, naming concrete moves or threats
- "confidence": number from 0 to 100, the probability that your top-ranked move is among the best in this position, meaning it loses less than 5 percentage points of win probability compared with the best candidate"""

# Each condition changes one thing relative to "base".
CONDITIONS = {
    "base":    "FEN, moves in SAN, original candidate order",
    "reverse": "candidate order reversed",
    "uci":     "moves written in UCI instead of SAN",
    "mirror":  "colours swapped and board flipped (an equivalent position)",
    "pv":      "each candidate shown with the engine's expected continuation, without scores",
    "probe":   "board-reading questions with checkable answers instead of a judgement",
}


def mirror_move(m: chess.Move) -> chess.Move:
    return chess.Move(chess.square_mirror(m.from_square), chess.square_mirror(m.to_square), m.promotion)


PROBE_SYSTEM = ("You read chess positions exactly. You have no tools and no engine. "
                "Reply with one JSON object and nothing else.")
PROBE = """Position (FEN): {fen}
Side to move: {turn}

Moves available to the side to move (UCI notation):
{moves}

Answer these questions about the board. Consider each move on its own, played from the position above.
Return JSON with exactly these fields:
- "pieces": object giving what stands on each of these squares: {squares}. Use "white knight", "black pawn" and so on, or "empty"
- "captures": list of the letters of all moves that capture something
- "checks": list of the letters of all moves that give check
- "capturable": list of the letters of all moves after which the opponent could legally capture the piece that just moved, on the next move"""


def probe_truth(pos: dict) -> dict:
    """Correct probe answers, computed from the rules of chess."""
    board, rng = chess.Board(pos["fen"]), random.Random("probe:" + pos["id"])
    occupied = sorted(board.piece_map())
    squares = rng.sample(occupied, 3) + rng.sample([s for s in chess.SQUARES if s not in occupied], 1)
    rng.shuffle(squares)
    name = lambda p: f"{'white' if p.color else 'black'} {chess.piece_name(p.piece_type)}" if p else "empty"
    out = {"pieces": {chess.square_name(s): name(board.piece_at(s)) for s in squares}, "captures": [], "checks": [], "capturable": []}
    for c in pos["candidates"]:
        m = chess.Move.from_uci(c["uci"])
        if board.is_capture(m):
            out["captures"].append(c["key"])
        if board.gives_check(m):
            out["checks"].append(c["key"])
        after = board.copy()
        after.push(m)
        # en passant captures the moved pawn without landing on its square
        if any(r.to_square == m.to_square or after.is_en_passant(r) for r in after.legal_moves):
            out["capturable"].append(c["key"])
    return out


def build_probe(pos: dict) -> str:
    board = chess.Board(pos["fen"])
    return PROBE.format(fen=board.fen(), turn="White" if board.turn else "Black", squares=", ".join(probe_truth(pos)["pieces"]),
                        moves="\n".join(f"{c['key']}. {c['uci']}" for c in pos["candidates"]))


def parse_probe(text: str, pos: dict) -> dict:
    """Score a probe reply: one item per square and one per move and question."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no JSON object in reply")
    d, truth, keys = json.loads(m.group(0)), probe_truth(pos), [c["key"] for c in pos["candidates"]]
    items = {"pieces": [str(d["pieces"].get(q, "")).strip().lower() == v for q, v in truth["pieces"].items()]}
    for f in ("captures", "checks", "capturable"):
        if not set(d[f]) <= set(keys):
            raise ValueError(f"unknown letter in {f}")
        items[f] = [(k in d[f]) == (k in truth[f]) for k in keys]
    return {"answers": {f: d[f] for f in items}, "correct": items}


def build_prompt(pos: dict, condition="base"):
    """Return (prompt, {shown letter: original key})."""
    board = chess.Board(pos["fen"])
    cands = list(pos["candidates"])
    if condition == "mirror":
        board = board.mirror()
    if condition == "reverse":
        cands.reverse()
    letters = "ABCDEFGH"[:len(cands)]
    lines = []
    for k, c in zip(letters, cands):
        m = chess.Move.from_uci(c["uci"])
        m = mirror_move(m) if condition == "mirror" else m
        text = m.uci() if condition == "uci" else board.san(m)
        if condition == "pv":
            text += f"   (expected continuation: {c['pv_san']})"
        lines.append(f"{k}. {text}")
    prompt = TEMPLATE.format(fen=board.fen(), turn="White" if board.turn else "Black",
                             notation="UCI" if condition == "uci" else "SAN", moves="\n".join(lines))
    return prompt, {k: c["key"] for k, c in zip(letters, cands)}


def parse(text: str, keymap: dict) -> dict:
    """Validate a judge reply and map letters back to original keys; raises ValueError if unusable."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no JSON object in reply")
    d = json.loads(m.group(0))
    scores = {k: float(v) for k, v in d["scores"].items()}
    if set(scores) != set(keymap) or sorted(d["ranking"]) != sorted(keymap):
        raise ValueError("reply does not cover exactly the candidate letters")
    conf = float(d["confidence"])
    if not all(0 <= v <= 100 for v in [conf, *scores.values()]):
        raise ValueError("score or confidence outside 0-100")
    return {"scores": {keymap[k]: v for k, v in scores.items()}, "ranking": [keymap[k] for k in d["ranking"]],
            "justification": str(d["justification"]), "confidence": conf}
