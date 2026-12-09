"""Stockfish reference scores for chess moves (shared by dataset builder and demo)."""
import math
import chess, chess.engine

CP_CAP = 1000          # Lichess caps evaluations at +-1000 cp; mates map to the cap
BANDS = [(5.0, "good"), (10.0, "inaccuracy"), (15.0, "mistake"), (float("inf"), "blunder")]
VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}


def win_percent(cp: float) -> float:
    """Lichess win% for the side the score belongs to."""
    cp = max(-CP_CAP, min(CP_CAP, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def band(loss: float) -> str:
    return next(name for hi, name in BANDS if loss < hi)


def material(board: chess.Board, color: bool) -> int:
    return sum(VALUES[p.piece_type] * (1 if p.color == color else -1) for p in board.piece_map().values())


def is_quiet(board: chess.Board, move: chess.Move) -> bool:
    return not (board.is_capture(move) or board.gives_check(move) or move.promotion or board.is_check())


class Oracle:
    """Single-threaded, fixed-node searches; hash is cleared before every search."""

    def __init__(self, path="stockfish", hash_mb=128):
        self.engine = chess.engine.SimpleEngine.popen_uci(path, timeout=60)   # starting over ssh can be slow
        self.engine.configure({"Threads": 1, "Hash": hash_mb})
        self.name = self.engine.id["name"]

    def close(self):
        self.engine.quit()

    def search(self, board: chess.Board, nodes: int, move: chess.Move | None = None) -> dict:
        """Score `move` (or the engine's own choice) from the mover's point of view."""
        info = self.engine.analyse(board, chess.engine.Limit(nodes=nodes), game=object(),
                                   root_moves=[move] if move else None)
        score = info["score"].pov(board.turn)
        mate = score.mate()
        cp = score.score() if mate is None else (CP_CAP if mate > 0 else -CP_CAP)
        pv = info.get("pv", [])
        return {"uci": pv[0].uci() if pv else move.uci(), "cp": cp, "mate": mate,
                "win": round(win_percent(cp), 3), "depth": info.get("depth"),
                "pv_uci": [m.uci() for m in pv[:8]],
                "pv_san": board.variation_san(pv[:8]) if pv else ""}

    def scan(self, board: chess.Board, nodes: int) -> list[dict]:
        """Every legal move, best first (faster mates first among mates)."""
        rows = [self.search(board, nodes, m) for m in board.legal_moves]
        return sorted(rows, key=sort_key)


def sort_key(r: dict):
    m = r["mate"]
    return (-r["cp"], 0 if m is None else m if m > 0 else 1000 + m, r["uci"])
