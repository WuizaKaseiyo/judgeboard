"""Check what the judges say, not just what they score.

Three checks on the free-text justification, all decided by the rules of chess:

1. Grounded move mentions.  A token that looks like a move is grounded if it is
   legal in the position, or legal at that point in a line the text is walking
   through, or names a square where a piece of that type really stands (chess
   prose writes "Qb4" both for a move and for the queen on b4).  Anything else
   is a move that cannot be played and a piece that is not there.
2. Does the judge name its own top choice in the justification?
3. Do the scores and the ranking agree with each other?

Bare pawn pushes ("e4") are not counted as mentions: they cannot be told apart
from square names, which these texts use constantly.  Everything reported here
is therefore a lower bound.
"""
import argparse, collections, json, pathlib, random, re, sys
import chess

ROOT = pathlib.Path(__file__).resolve().parent.parent

# A move mention: castling, a piece move, a pawn capture, a promotion -- and,
# not counted but followed, the bare pawn push, which cannot be told apart from
# a square name ("the pawn on f3") and would otherwise break the line.
TOKEN = re.compile(r"""
    (?<![\w-])(
        O-O-O|O-O|0-0-0|0-0
      | [KQRBN][a-h1-8]?x?[a-h][1-8]          # Qb4, Nbd2, Rxf7
      | [a-h]x[a-h][1-8](?:=[QRBN])?          # exd5, gxh8=Q
      | [a-h][18]=[QRBN]                      # e8=Q
      | [a-h][1-8]                            # e4 -- followed, never counted
    )[+#]?(?![\w-])
""", re.X)

BARE_PUSH = re.compile(r"^[a-h][1-8]$")


def mentions(text, counted_only=True, with_pos=False):
    hits = [(m.group(1), m.start()) for m in TOKEN.finditer(text or "")]
    if counted_only:
        hits = [h for h in hits if not BARE_PUSH.match(h[0].rstrip("+#"))]
    return hits if with_pos else [t for t, _ in hits]


# A judge often names a move in order to rule it out ("Kxh2 is illegal because
# the c7 queen guards h2"). Saying so correctly is the opposite of a mistake,
# so a mention in such a clause is set aside rather than counted as a move that
# cannot be played.
DENIAL = re.compile(r"\b(illegal|not legal|impossible|cannot|can't|unavailable|"
                    r"not available|not possible|is covered|are covered|prevented|"
                    r"is prevented|forbidden|no longer possible)\b", re.I)

# A move named under a condition ("if the bishop leaves, Kxf4 wins") is about a
# position the text never spells out, so it is set aside as well.
CONDITIONAL = re.compile(r"\b(if|unless|once|after|should|were|would|could|when|"
                         r"instead of|in case|provided)\b", re.I)


def denied(text, start):
    """Is the mention at this offset inside a clause that rules the move out,
    or one that only supposes it?"""
    left = max(text.rfind(".", 0, start), text.rfind(";", 0, start),
               text.rfind(",", 0, start)) + 1
    right = min([i for i in (text.find(".", start), text.find(";", start),
                             len(text)) if i != -1] or [len(text)])
    clause = text[left:right]
    return bool(DENIAL.search(clause) or CONDITIONAL.search(clause))


def piece_on_square(board, token):
    """True if the token reads as a piece standing where it says it stands."""
    m = re.match(r"^([KQRBN])[a-h1-8]?x?([a-h][1-8])$", token)
    if not m:
        return False
    piece = board.piece_at(chess.parse_square(m.group(2)))
    return piece is not None and piece.symbol().upper() == m.group(1)


BAD_SAN = (chess.IllegalMoveError, chess.InvalidMoveError, chess.AmbiguousMoveError)
MOVE = re.compile(r"^([KQRBN])?([a-h])?([1-8])?x?([a-h][1-8])(?:=([QRBN]))?$")


def matching_moves(board, san):
    """Every legal move the token could mean, by piece, target and any hint.

    Written out rather than left to parse_san so that a move named without the
    disambiguation the rules require ("Rg8" with two rooks able to go there)
    still counts as a move that can be played: the judge is being loose, not
    naming something impossible.
    """
    if san in ("O-O", "O-O-O", "0-0", "0-0-0"):
        try:
            return [board.parse_san(san.replace("0", "O"))]
        except BAD_SAN:
            return []
    m = MOVE.match(san)
    if not m:
        return []
    letter, f_file, f_rank, target, promo = m.groups()
    kind = {"K": chess.KING, "Q": chess.QUEEN, "R": chess.ROOK,
            "B": chess.BISHOP, "N": chess.KNIGHT}.get(letter, chess.PAWN)
    to_sq = chess.parse_square(target)
    out = []
    for mv in board.legal_moves:
        piece = board.piece_at(mv.from_square)
        if mv.to_square != to_sq or piece.piece_type != kind:
            continue
        if f_file and chess.square_file(mv.from_square) != ord(f_file) - 97:
            continue
        if f_rank and chess.square_rank(mv.from_square) != int(f_rank) - 1:
            continue
        if promo and mv.promotion != {"Q": chess.QUEEN, "R": chess.ROOK,
                                      "B": chess.BISHOP, "N": chess.KNIGHT}[promo]:
            continue
        out.append(mv)
    return out


def played(board, san):
    """The board after san, or None if no legal move of that name exists."""
    moves = matching_moves(board, san)
    if not moves:
        return None
    after = board.copy()
    after.push(moves[0])
    return after


def after_pass(board, san):
    """The board after san for the other side, or None.

    Justifications skip the opponent's reply all the time ("Bxc6+ and Bxa4
    wins") and name threats a move early ("threatens Nc2+"). Passing the turn
    allows for the missing move without inventing one that moves pieces.
    """
    if board.is_check():
        return None                        # a side in check cannot be passed over
    nxt = board.copy()
    nxt.push(chess.Move.null())
    return played(nxt, san)


def out_of_check(board, san):
    """The board after a reply to a check and then san, or None.

    The one case where a turn cannot simply be passed: "Qxf7+ followed by
    Qxg6" leaves out a king move that the rules force anyway.
    """
    if not board.is_check():
        return None
    for reply in board.legal_moves:
        nxt = board.copy()
        nxt.push(reply)
        after = played(nxt, san)
        if after is not None:
            return after
    return None


FRONTIER = 80                                           # how many distinct positions of a text we keep in view


def walk(fen, text, tokens=None):
    """Classify every move mention in one justification, left to right.

    A justification is not one line but a small tree: it starts lines from the
    position, breaks off into alternatives ("or 13...f5"), and leaves the
    opponent's replies out. So each mention is tried against the position and
    against the positions the text has already reached, with and without a
    passed turn, and the resulting position joins that set. What is left --
    a move that fits nowhere and names no piece standing on that square --
    cannot be played in any position the text has talked about.
    """
    root = chess.Board(fen)
    reached = [root]
    out = []
    for tok, start in tokens if tokens is not None else mentions(text, False, with_pos=True):
        san = tok.rstrip("+#")
        counted = not BARE_PUSH.match(san)
        made, where = [], None
        for steps in ((played, after_pass), (out_of_check,)):
            for step in steps:
                for board in reached:
                    after = step(board, san)
                    if after is not None:
                        made.append(after)
                        if where is None:
                            where = "position" if board is root else "line"
            if made:                                        # every line it could belong to
                break
        if made:
            seen = {b.fen() for b in reached}
            reached.extend(b for b in made if b.fen() not in seen and not seen.add(b.fen()))
            del reached[1:-FRONTIER]                        # keep the position itself
            if counted:
                out.append((tok, where, start))
        elif not counted:
            continue                                        # a square name, not a pawn push
        elif any(piece_on_square(b, san) for b in reached):
            out.append((tok, "piece", start))
        elif denied(text or "", start):
            out.append((tok, "denied", start))
        else:
            out.append((tok, "ungrounded", start))
    return out


def spans(fen, text):
    """Character ranges of the moves that cannot be played, for the interface."""
    return [[start, start + len(tok)] for tok, where, start in walk(fen, text) if where == "ungrounded"]


def names_top_choice(row, cands):
    """Does the text contain the move the judge itself ranked first?"""
    order = row.get("ranking") or []
    scores = row.get("scores") or {}
    key = order[0] if order else (max(scores, key=scores.get) if scores else None)
    c = cands.get(key)
    if not c:
        return None
    said = {t.rstrip("+#") for t in mentions(row.get("justification") or "", counted_only=False)}
    return c["san"].rstrip("+#") in said or c["uci"] in (row.get("justification") or "")


def opens_with_top_choice(row, cands):
    """Is the first move the text names the one the judge ranked first?

    Judges almost always open by naming their choice, so a mismatch is a sign
    that the text and the scores are arguing for different moves.
    """
    order = row.get("ranking") or []
    scores = row.get("scores") or {}
    key = order[0] if order else (max(scores, key=scores.get) if scores else None)
    c = cands.get(key)
    said = mentions(row.get("justification") or "", counted_only=False)
    if not c or not said:
        return None
    return said[0].rstrip("+#") == c["san"].rstrip("+#")


def contradicts(row):
    """Does the ranking put a lower-scored move above a higher-scored one?"""
    order, scores = row.get("ranking") or [], row.get("scores") or {}
    order = [k for k in order if k in scores]
    return any(scores[a] < scores[b] for i, a in enumerate(order) for b in order[i + 1:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--positions", default="data/positions_v1_300.jsonl")
    ap.add_argument("--runs", default="data/runs")
    ap.add_argument("--condition", default="base")
    ap.add_argument("--first-run-only", action="store_true", default=True)
    ap.add_argument("--examples", type=int, default=0, help="print this many ungrounded mentions")
    ap.add_argument("--out", default="")
    ap.add_argument("--marks", default="", help="write character ranges for the interface to this file")
    a = ap.parse_args()

    pos = {}
    for line in open(ROOT / a.positions):
        p = json.loads(line)
        pos[p["id"]] = p

    result, examples = {}, []
    for path in sorted((ROOT / a.runs).glob("v1_*.jsonl")):
        judge, rows = path.stem[3:], []
        seen = set()
        for line in open(path):
            r = json.loads(line)
            if r.get("condition") != a.condition:
                continue
            if a.first_run_only and r["id"] in seen:
                continue
            seen.add(r["id"])
            rows.append(r)
        if not rows:
            continue

        tok_total = collections.Counter()
        bad_replies = n_named = n_named_ok = n_contra = n_text = n_opens = n_opens_ok = 0
        for r in rows:
            p = pos.get(r["id"])
            if not p or not r.get("justification"):
                continue
            n_text += 1
            cands = {c["key"]: c for c in p["candidates"]}
            marks = walk(p["fen"], r["justification"])
            tok_total.update(w for _, w, _ in marks)
            bad = [t for t, w, _ in marks if w == "ungrounded"]
            if bad:
                bad_replies += 1
                examples.append({"judge": judge, "id": r["id"], "fen": p["fen"],
                                 "bad": bad, "text": r["justification"]})
            named = names_top_choice(r, cands)
            if named is not None:
                n_named += 1
                n_named_ok += bool(named)
            opens = opens_with_top_choice(r, cands)
            if opens is not None:
                n_opens += 1
                n_opens_ok += bool(opens)
            n_contra += contradicts(r)

        n_tok = sum(tok_total.values())
        result[judge] = {
            "replies": len(rows), "with_text": n_text,
            "mentions": n_tok, "mentions_per_reply": round(n_tok / max(n_text, 1), 1),
            "grounded": {k: tok_total[k] for k in ("position", "line", "piece", "denied", "ungrounded")},
            "ungrounded_mentions_pct": round(100 * tok_total["ungrounded"] / max(n_tok, 1), 1),
            "replies_with_ungrounded_pct": round(100 * bad_replies / max(n_text, 1), 1),
            "names_top_choice_pct": round(100 * n_named_ok / max(n_named, 1), 1),
            "opens_with_top_choice_pct": round(100 * n_opens_ok / max(n_opens, 1), 1),
            "score_ranking_contradiction_pct": round(100 * n_contra / max(len(rows), 1), 1),
        }

    if a.marks:
        marks = {}
        for path in sorted((ROOT / a.runs).glob("v1_*.jsonl")):
            for line in open(path):
                r = json.loads(line)
                p = pos.get(r["id"])
                if p and r.get("justification"):
                    fen = p["fen"]
                    if r["condition"] == "mirror":      # the judge saw the colours swapped
                        fen = chess.Board(fen).mirror().fen()
                    s = spans(fen, r["justification"])
                    if s:
                        marks[f"{r['judge']}|{r['id']}|{r['condition']}|{r.get('run', 0)}"] = s
        (ROOT / a.marks).write_text(json.dumps(marks))
        print(f"{len(marks)} replies with a move that cannot be played -> {a.marks}")

    print(json.dumps(result, indent=2))
    if a.out:
        (ROOT / a.out).write_text(json.dumps(result, indent=2))
    if a.examples:
        random.seed(0)
        for e in random.sample(examples, min(a.examples, len(examples))):
            print("\n---", e["judge"], e["id"], "BAD:", e["bad"], "\n", e["fen"], "\n", e["text"])


if __name__ == "__main__":
    main()
