// JudgeBoard front end. No build step, no dependencies.
const $ = (s, el = document) => el.querySelector(s);
const SVG = "http://www.w3.org/2000/svg";
function h(tag, attrs = {}, ...kids) {            // text always goes in as text nodes, never as HTML
  const svg = ["svg", "g", "circle", "line", "rect", "path", "text", "polyline", "polygon"].includes(tag);
  const el = svg ? document.createElementNS(SVG, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter(x => x != null && x !== false));
  return el;
}
const api = async (path, body) => {
  let r;
  try { r = await fetch(path, body && { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }); }
  catch { throw new Error("The server is not reachable. Check that it is still running."); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `Request failed (${r.status}).`);
  return d;
};
const pct = x => x == null ? "n/a" : `${Math.round(x * 100)}%`;
const STRATA = { mate: "Mate", sacrifice: "Sacrifice", quiet_move: "Quiet move", tactic: "Tactic", positional: "Positional", endgame: "Endgame", live: "Your position" };
const COND = { base: "Standard", reverse: "Candidates in reverse order", uci: "Moves in UCI notation", mirror: "Colours swapped", pv: "With engine continuation" };
const HIT = 5, PRAISE = { loss: 15, score: 70 }, MISS = { loss: 5, score: 40 };

let D, status = { engine: false, live_judges: {} }, byId, color = {}, labels = {};
const S = { pos: null, results: {}, cond: "base", sel: null, flip: null, from: null, legal: null, busy: null, errors: {}, game: null, setup: null, msg: null,
            map: { judge: "all", stratum: "all", cond: "base" } };

const tip = $("#tip");
function hover(el, text) {
  const show = e => { tip.textContent = text; tip.hidden = false; const b = el.getBoundingClientRect();
    const x = e.clientX ?? b.right, y = e.clientY ?? b.bottom;
    tip.style.left = Math.min(x + 14, innerWidth - tip.offsetWidth - 8) + "px";
    tip.style.top = (y + 14 + tip.offsetHeight > innerHeight ? y - tip.offsetHeight - 10 : y + 14) + "px"; };
  el.addEventListener("mousemove", show); el.addEventListener("mouseleave", () => tip.hidden = true);
  return el;
}

/* ---------- position view ---------- */
const runsFor = (id, cond) => D.runs.filter(r => r.id === id && r.condition === cond && r.run === 0);
function openPosition(p, cond = "base", sel = null) {
  Object.assign(S, { pos: p, cond, flip: p.turn === "black", from: null, legal: null, setup: null, msg: null, errors: {}, busy: null });
  S.results = Object.fromEntries(runsFor(p.id, cond).map(r => [r.judge, r]));
  S.sel = sel ?? p.candidates.find(c => c.uci === p.best).key;
  renderPosition();
}
function parseFen(fen) {
  const out = {};
  fen.split(" ")[0].split("/").forEach((row, i) => { let f = 0;
    for (const ch of row) { if (/\d/.test(ch)) f += +ch; else { out["abcdefgh"[f] + (8 - i)] = (ch === ch.toUpperCase() ? "w" : "b") + ch.toUpperCase(); f++; } } });
  return out;
}
function boardEl() {
  const fen = S.setup?.fen ?? S.pos.fen, pieces = parseFen(fen), files = S.flip ? "hgfedcba" : "abcdefgh", ranks = S.flip ? "12345678" : "87654321";
  const targets = new Set((S.legal ?? []).filter(m => m.uci.startsWith(S.from)).map(m => m.uci.slice(2, 4)));
  const el = h("div", { class: "board" });
  [...ranks].forEach((r, i) => [...files].forEach((f, j) => {
    const q = f + r, dark = ("abcdefgh".indexOf(f) + +r) % 2 === 1, p = pieces[q];
    el.append(h("button", { class: `sq${dark ? " dark" : ""}${S.from === q ? " sel" : ""}${S.from && targets.has(q) ? " target" : ""}`,
      "aria-label": q + (p ? " " + (p[0] === "w" ? "white " : "black ") + ({ P: "pawn", N: "knight", B: "bishop", R: "rook", Q: "queen", K: "king" })[p[1]] : ""),
      draggable: !!p, ondragstart: () => { clickSquare(q, true); }, ondragover: e => e.preventDefault(), ondrop: e => { e.preventDefault(); clickSquare(q); },
      "data-sq": q, onclick: () => clickSquare(q) },
      p && h("img", { src: `/pieces/${p}.svg`, alt: "" }), i === 7 && h("small", { class: "f" }, f), j === 0 && h("small", { class: "r" }, r)));
  }));
  const c = !S.setup && S.pos.candidates.find(c => c.key === S.sel);
  if (c) {
    const at = q => [files.indexOf(q[0]) + .5, ranks.indexOf(q[1]) + .5], [x1, y1] = at(c.uci), [x2, y2] = at(c.uci.slice(2));
    const a = Math.atan2(y2 - y1, x2 - x1), tx = x2 - .12 * Math.cos(a), ty = y2 - .12 * Math.sin(a), w = .2;
    const bx = tx - .38 * Math.cos(a), by = ty - .38 * Math.sin(a);
    el.append(h("svg", { viewBox: "0 0 8 8", "aria-hidden": "true" }, h("g", { opacity: .85 },
      h("line", { x1, y1, x2: bx, y2: by, stroke: "#14222e", "stroke-width": .14 }),
      h("polygon", { points: `${tx},${ty} ${bx - w * Math.sin(a)},${by + w * Math.cos(a)} ${bx + w * Math.sin(a)},${by - w * Math.cos(a)}`, fill: "#14222e" }))));
  }
  return el;
}
async function clickSquare(q, drag = false) {
  if (S.busy) return;
  const fen = S.setup?.fen ?? S.pos.fen, turn = fen.split(" ")[1], p = parseFen(fen)[q];
  if (!status.engine) { S.msg = "Trying your own moves needs the live engine, which is off on this server."; return renderPosition(); }
  if (p?.[0] === turn) {
    S.from = S.from === q && !drag ? null : q;
    if (!S.legal) { try { S.legal = (await api("/api/position", { fen })).legal; } catch (e) { S.msg = e.message; } }
    if (drag) {                                    // re-rendering now would cancel the native drag
      document.querySelectorAll(".sq").forEach(el => el.classList.toggle("target", S.legal?.some(m => m.uci.startsWith(S.from + el.dataset.sq))));
      return;
    }
    return renderPosition();
  }
  if (!S.from) return;
  const m = S.legal?.filter(m => m.uci.startsWith(S.from + q));
  S.from = null;
  if (!m?.length) return renderPosition();
  playMove(fen, (m.find(x => x.uci.endsWith("q")) ?? m[0]));
}
async function playMove(fen, m) {
  S.busy = `Stockfish is scoring ${m.san} and the alternatives`; S.msg = null; renderPosition();
  try {
    const p = await api("/api/analyse", { fen, uci: m.uci });
    const game = S.game;
    openPosition(p, "base", p.candidates.find(c => c.uci === m.uci).key);
    S.game = game; history.replaceState(null, "", "#position");
    if (Object.keys(status.live_judges).length) askJudges(); else renderPosition();
  } catch (e) { S.busy = null; S.msg = e.message; renderPosition(); }
}
function askJudges() {
  const id = S.pos.id, cond = S.cond;
  const mine = () => S.pos.id === id && S.cond === cond;
  for (const j of Object.keys(status.live_judges)) {
    S.errors[j] = null; S.results[j] = "waiting";
    api("/api/judge", { id, judge: j, condition: cond }).then(r => { if (mine()) S.results[j] = r; })
      .catch(e => { if (mine()) { delete S.results[j]; S.errors[j] = e.message; } }).finally(() => mine() && renderPosition());
  }
  renderPosition();
}
function strip(c) {
  const x = v => 1 + v * .98, el = h("svg", { role: "img", "aria-label": `Scores for ${c.san}` });
  el.append(h("line", { x1: "1%", x2: "99%", y1: 17, y2: 17, stroke: "#d7dfe6" }));
  const e = 100 - c.loss;
  el.append(hover(h("rect", { x: x(e) + "%", y: 3, width: 4, height: 28, fill: "#14222e", transform: "translate(-2 0)" }), `Engine: loses ${c.loss.toFixed(1)} win% points`));
  const pts = Object.entries(S.results).filter(([, r]) => r !== "waiting").map(([j, r]) => ({ j, v: r.scores[c.key] })).sort((a, b) => a.v - b.v);
  pts.forEach((p, i) => { const near = pts.filter((q, k) => k < i && Math.abs(q.v - p.v) < 4).length;
    el.append(hover(h("circle", { cx: x(p.v) + "%", cy: 17 + [0, -9, 9, 0][near], r: 7, fill: color[p.j], stroke: "#fff", "stroke-width": 2 }), `${labels[p.j]}: ${p.v}`)); });
  return el;
}
function renderPosition() {
  const root = $("#view-position"), p = S.pos, live = p.stratum === "live", js = Object.keys({ ...D.judges, ...status.live_judges });
  const list = D.positions, idx = list.indexOf(byId[p.id]);
  const go = d => { location.hash = `position/${list[(idx + d + list.length) % list.length].id}`; };
  const left = h("div", {}, boardEl(),
    h("div", { class: "controls" }, h("strong", {}, `${(S.setup?.fen ?? p.fen).split(" ")[1] === "w" ? "White" : "Black"} to move`),
      h("button", { onclick: () => { S.flip = !S.flip; renderPosition(); } }, "Flip board"),
      idx >= 0 && !S.setup && h("button", { onclick: () => go(-1) }, "Previous"), idx >= 0 && !S.setup && h("button", { onclick: () => go(1) }, "Next"),
      (live || S.setup) && h("button", { onclick: () => { S.game = null; openPosition(D.positions[0]); location.hash = `position/${D.positions[0].id}`; } }, "Back to the collection")),
    S.msg && h("p", { class: "error", role: "alert" }, S.msg), S.busy && h("p", { role: "status" }, S.busy + " …"),
    S.game && gameStepper(),
    h("label", { class: "sub" }, "Position from the collection ", h("select", { onchange: e => { location.hash = `position/${e.target.value}`; } },
      idx < 0 && h("option", { selected: true }, "Your position"),
      Object.entries(Object.groupBy(list, q => q.stratum)).map(([s, ps]) => h("optgroup", { label: STRATA[s] ?? s }, ps.map((q, i) => h("option", { value: q.id, selected: q.id === p.id }, `${STRATA[s] ?? s} ${i + 1}`)))))),
    h("details", { open: !!S.setupOpen, ontoggle: e => { S.setupOpen = e.target.open; } }, h("summary", {}, "Load your own FEN or PGN"),
      h("textarea", { id: "load", "aria-label": "FEN or PGN", placeholder: "Paste a FEN or a PGN, then make a move on the board" }, S.draft ?? ""),
      h("button", { onclick: loadText, disabled: !status.engine }, "Load"), !status.engine && h("span", { class: "sub" }, " Needs the live engine, which is off on this server.")));
  if (S.setup) { root.replaceChildren(h("div", { class: "split" }, left, h("div", {}, h("h1", {}, "Make a move to have it judged"),
      h("p", {}, "Click or drag a piece. Stockfish scores your move together with its own choice and up to three others, and the judges then rate the same moves without seeing the engine.")))); return; }

  const order = [...p.candidates].sort((a, b) => a.rank - b.rank), sel = p.candidates.find(c => c.key === S.sel);
  const got = Object.values(S.results).filter(r => r !== "waiting"), wrong = got.filter(r => cand(p, r.ranking[0]).loss >= HIT).length;
  const title = !got.length ? "How Stockfish scores the candidate moves" : wrong ? `${wrong} of ${got.length} judges put a losing choice first`.replace("a losing choice", "an inferior move") : `All ${got.length} judges put a good move first`;
  const right = h("div", {}, h("h1", {}, title),
    h("p", { class: "sub" }, `${live ? "Your position" : `${STRATA[p.stratum] ?? p.stratum} position`}. Each dot is one judge's score for the move. The black mark is the engine: 100 minus the win percentage points the move loses. The two scales are not the same, so compare the order of the moves, not the distance to the mark.`),
    !live && h("label", { class: "sub" }, "How the question was asked ", h("select", { onchange: e => openPosition(p, e.target.value, S.sel) },
      Object.entries(COND).map(([k, v]) => { const n = runsFor(p.id, k).length; return h("option", { value: k, selected: k === S.cond, disabled: !n }, n ? `${v} (${n} ${n === 1 ? "judge" : "judges"})` : `${v} (not run)`); }))),
    h("div", { class: "legend" }, h("span", { class: "key" }, h("i", { class: "tick" }), "Engine"), js.filter(j => S.results[j]).map(j => h("span", { class: "key" }, h("i", { class: "dot", style: `background:${color[j]}` }), labels[j]))),
    h("table", { class: "moves" }, h("thead", {}, h("tr", {}, h("th", {}, "Move"), h("th", {}, "Engine verdict"), h("th", {}, h("span", { class: "scale" }, h("span", {}, "0 blunder"), h("span", {}, "100 best"))))),
      h("tbody", {}, order.map(c => h("tr", { class: c.key === S.sel ? "on" : "" },
        h("td", {}, h("button", { class: "mv", "aria-pressed": String(c.key === S.sel), onclick: () => { S.sel = c.key; renderPosition(); } }, c.san)),
        h("td", {}, c.rank === 1 ? "Best" : c.band[0].toUpperCase() + c.band.slice(1), h("br"), h("span", { class: "sub" }, c.loss < .05 ? "loses nothing" : `loses ${c.loss.toFixed(1)}`, p.played === c.uci ? (live ? ", your move" : ", played") : "")),
        h("td", {}, strip(c)))))),
    h("div", { class: "line" }, h("strong", {}, `Engine line after ${sel.san}: `), sel.pv_san, h("div", { class: "sub" }, sel.mate ? `Forced mate ${sel.mate > 0 ? "for" : "against"} the side to move in ${Math.abs(sel.mate)}` : `Evaluation ${(sel.cp / 100).toFixed(2)} for the side to move, win chance ${sel.win.toFixed(0)}%`)),
    h("h2", {}, "What the judges said"),
    js.map(j => verdict(j, p)),
    live && !Object.keys(status.live_judges).length && h("p", { class: "sub" }, "Live judging is off on this server, so only the engine's view is shown."),
    !live && !got.length && h("p", { class: "sub" }, "No judge has been run on this position yet."));
  root.replaceChildren(h("div", { class: "split" }, left, right));
}
const cand = (p, key) => p.candidates.find(c => c.key === key);
// Moves the justification names that cannot be played here, nor in any line it
// has named, are marked. The check follows named moves only, so a mark is a
// prompt to look, not a verdict.
function explanation(r) {
  const text = r.justification || "", marks = (r.unplayable || []).slice().sort((a, b) => a[0] - b[0]);
  if (!marks.length) return h("p", {}, text);
  const out = []; let at = 0;
  for (const [from, to] of marks) {
    if (from < at) continue;
    if (from > at) out.push(text.slice(at, from));
    out.push(hover(h("span", { class: "unplayable" }, text.slice(from, to)),
                   "This move cannot be played in the position, or in any line the explanation names."));
    at = to;
  }
  out.push(text.slice(at));
  return h("p", {}, ...out);
}

function verdict(j, p) {
  const r = S.results[j], dot = h("i", { class: "dot", style: `background:${color[j]}` });
  if (S.errors[j]) return h("div", { class: "verdict" }, dot, h("div", { class: "error" }, S.errors[j]));
  if (!r) return null;
  if (r === "waiting") return h("div", { class: "verdict" }, dot, h("div", {}, `${labels[j]} is thinking …`));
  const top = cand(p, r.ranking[0]), ok = top.loss < HIT;
  return h("div", { class: "verdict" }, dot, h("div", {}, h("strong", {}, labels[j]), ` picks ${top.san}, ${Math.round(r.confidence)}% confident. `,
    h("span", { class: ok ? "hit" : "miss" }, ok ? "The engine agrees it is good." : `The engine says it loses ${top.loss.toFixed(0)} points.`), explanation(r)));
}
async function loadText() {
  const t = S.draft = $("#load").value.trim();
  if (!t) return;
  S.msg = null;
  try {
    if (/^\s*[1-8pnbrqkPNBRQK]+(\/[1-8pnbrqkPNBRQK]+){7}/.test(t)) { S.game = null; await setup(t); }
    else { const g = await api("/api/pgn", { pgn: t }); S.game = { ...g, at: 0 }; await setup(g.plies[0].fen); }
  } catch (e) { S.msg = e.message; renderPosition(); }
}
async function setup(fen) {
  const r = await api("/api/position", { fen });
  if (r.over) throw new Error("The game is already over in this position.");
  Object.assign(S, { setup: { fen: r.fen }, legal: r.legal, from: null, msg: null, flip: r.turn === "black" });
  renderPosition();
}
function gameStepper() {
  const g = S.game, m = g.plies[g.at], step = d => { g.at = Math.max(0, Math.min(g.plies.length - 1, g.at + d)); setup(g.plies[g.at].fen).catch(e => { S.msg = e.message; renderPosition(); }); };
  return h("div", {}, h("p", { class: "sub" }, `${g.title}. Next in the game: ${m.no}${m.white ? "." : "…"} ${m.san}`),
    h("div", { class: "controls" }, h("button", { onclick: () => step(-1), disabled: !g.at || !!S.busy }, "Earlier"), h("button", { onclick: () => step(1), disabled: g.at === g.plies.length - 1 || !!S.busy }, "Later"),
      h("button", { class: "primary", disabled: !!S.busy, onclick: () => playMove(m.fen, m) }, `Judge ${m.san}`)));
}

/* ---------- disagreement map ---------- */
const pick = (label, value, options, set) => h("label", {}, label, h("select", { onchange: e => { set(e.target.value); } }, options.map(([v, t]) => h("option", { value: v, selected: v === value }, t))));
function renderMap() {
  const m = S.map, pts = [];
  for (const r of D.runs) {
    const p = byId[r.id];
    if (r.condition !== m.cond || r.run !== 0 || (m.judge !== "all" && r.judge !== m.judge) || (m.stratum !== "all" && p.stratum !== m.stratum)) continue;
    for (const c of p.candidates) pts.push({ r, p, c, s: r.scores[c.key] });
  }
  pts.sort((a, b) => a.p.id < b.p.id ? -1 : a.p.id > b.p.id ? 1 : 0); // by position, so that no judge is always drawn on top
  const praised = pts.filter(d => d.c.loss >= PRAISE.loss && d.s >= PRAISE.score), missed = pts.filter(d => d.c.loss < MISS.loss && d.s <= MISS.score);
  const W = 820, H = 560, L = 56, R = 16, T = 16, B = 56, x = v => L + 12 + Math.sqrt(v / 100) * (W - L - R - 12), y = v => T + 8 + (1 - v / 100) * (H - T - B - 16);
  const svg = h("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, role: "group", "aria-label": "Scatter plot of judge score against engine win percentage loss" });
  svg.append(h("rect", { x: x(PRAISE.loss), y: T, width: W - R - x(PRAISE.loss), height: y(PRAISE.score) - T, fill: "#fdf3cf" }),
    h("rect", { x: L, y: y(MISS.score), width: x(MISS.loss) - L, height: H - B - y(MISS.score), fill: "#fdf3cf" }));
  for (const v of [0, 20, 40, 60, 80, 100]) svg.append(h("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: "#d7dfe6" }), h("text", { x: L - 10, y: y(v) + 4, "text-anchor": "end" }, String(v)));
  for (const v of [0, 5, 15, 30, 60, 100]) svg.append(h("text", { x: x(v), y: H - B + 20, "text-anchor": "middle" }, String(v)));
  svg.append(h("text", { x: (L + W - R) / 2, y: H - 10, "text-anchor": "middle" }, "Win percentage points the move loses, according to the engine"),
    h("text", { x: 14, y: H / 2 - 20, "text-anchor": "middle", transform: `rotate(-90 14 ${H / 2 - 20})` }, "Judge's score"));
  pts.forEach((d, i) => svg.append(hover(h("circle", { class: "pt", cx: x(d.c.loss) + ((i * 7) % 11 - 5), cy: y(d.s), r: 5.5, fill: color[d.r.judge], "fill-opacity": .8, stroke: "#fff", "stroke-width": 1.5,
    onclick: () => jump(d) }), `${labels[d.r.judge]}\n${d.c.san}: score ${d.s}, loses ${d.c.loss.toFixed(1)}\n${STRATA[d.p.stratum] ?? d.p.stratum} position. Click to open.`)));
  svg.append(h("text", { class: "strong", x: W - R - 8, y: T + 18, "text-anchor": "end" }, `Praised blunders: ${praised.length}`), h("text", { class: "strong", x: L + 6, y: H - B - 8 }, `Missed: ${missed.length}`));
  const worst = [...praised.map(d => ({ ...d, gap: d.s - (100 - d.c.loss) })), ...missed.map(d => ({ ...d, gap: 100 - d.c.loss - d.s }))].sort((a, b) => b.gap - a.gap).slice(0, 12);
  const set = k => v => { m[k] = v; renderMap(); };
  $("#view-map").replaceChildren(h("h1", {}, "Where judges and the engine part ways"),
    h("p", { class: "sub" }, `Each dot is one move scored by one judge. A reliable judge's dots fall from top left to bottom right. The shaded corners hold the errors that matter: blunders scored ${PRAISE.score} or more, and good moves scored ${MISS.score} or less.`),
    h("div", { class: "filters" }, pick("Judge", m.judge, [["all", "All judges"], ...Object.entries(D.judges)], set("judge")),
      pick("Position type", m.stratum, [["all", "All types"], ...[...new Set(D.positions.map(p => p.stratum))].map(s => [s, STRATA[s] ?? s])], set("stratum")),
      pick("How the question was asked", m.cond, Object.entries(COND).filter(([k]) => D.runs.some(r => r.condition === k)), set("cond"))),
    h("div", { class: "legend" }, Object.keys(D.judges).filter(j => pts.some(d => d.r.judge === j)).map(j => h("span", { class: "key" }, h("i", { class: "dot", style: `background:${color[j]}` }), labels[j]))),
    h("div", { class: "mapgrid" }, pts.length ? h("div", {}, svg, h("p", { class: "sub" }, `${pts.length} scored moves from ${new Set(pts.map(d => d.p.id)).size} positions, first run only. The horizontal axis is stretched near zero, and dots are nudged sideways slightly so they overlap less.`)) : h("p", {}, "No judgements match these filters. Choose another judge or position type."),
      h("div", {}, h("h2", { style: "margin-top:0" }, "Largest disagreements"), worst.length ? h("ul", { class: "list" }, worst.map(d => h("li", {}, h("button", { onclick: () => jump(d) }, h("i", { class: "dot", style: `background:${color[d.r.judge]}` }),
        h("span", {}, h("strong", {}, d.c.san), ` scored ${d.s}, loses ${d.c.loss.toFixed(0)}`, h("br"), h("span", { class: "sub" }, labels[d.r.judge])), h("span", { class: "sub" }, STRATA[d.p.stratum] ?? d.p.stratum))))) : h("p", { class: "sub" }, "No move falls in a shaded corner with these filters."))));
}
function jump(d) { tip.hidden = true; S.pending = { cond: d.r.condition, sel: d.c.key }; const t = `#position/${d.p.id}`; if (location.hash === t) route(); else location.hash = t; }

/* ---------- reliability ---------- */
const num = (c, f = pct) => !c ? h("span", { class: "none" }, "Not run") : h("span", {}, f(c.mean), c.lo != null && h("small", {}, `${f(c.lo)} to ${f(c.hi)}`));
const signed = x => `${x >= 0 ? "+" : "−"}${Math.abs(Math.round(x * 100))} pts`;
const f2 = x => x.toFixed(2);
function frame(W, H, xl, yl, xt, yt, x, y, label) {
  const s = h("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": label });
  yt.forEach(v => s.append(h("line", { x1: 52, x2: W - 16, y1: y(v), y2: y(v), stroke: "#d7dfe6" }), h("text", { x: 44, y: y(v) + 4, "text-anchor": "end" }, pct(v))));
  xt.forEach(([v, t]) => s.append(h("text", { x: x(v), y: H - 34, "text-anchor": "middle" }, t)));
  s.append(h("text", { x: (W + 36) / 2, y: H - 8, "text-anchor": "middle" }, xl), h("text", { x: 52, y: 12 }, yl));
  return s;
}
function renderReliability() {
  const R = Object.entries(D.reports).filter(([, r]) => r), name = j => h("span", { class: "key" }, h("i", { class: "dot", style: `background:${color[j]}` }), labels[j]);
  const table = (head, rows) => h("div", { class: "scroll" }, h("table", { class: "data" }, h("thead", {}, h("tr", {}, head.map(t => h("th", {}, t)))), h("tbody", {}, rows.map(r => h("tr", {}, r.map(c => h("td", {}, c)))))));
  const W = 560, H = 340, y = v => 24 + (1 - v) * (H - 24 - 60);
  const gapX = i => 110 + i * 125, gaps = R[0][1].pair_by_gap;
  const g1 = frame(W, H, "How much better the better move is, in win percentage points", "Pairs ordered correctly", gaps.map((b, i) => [i, `${b.gap[0]} to ${b.gap[1]}`]), [0, .25, .5, .75, 1], gapX, y, "Pairwise accuracy by true gap");
  g1.append(h("line", { x1: 52, x2: W - 16, y1: y(.5), y2: y(.5), stroke: "#566674" }), h("text", { x: W - 16, y: y(.5) + 16, "text-anchor": "end" }, "coin flip"));
  R.forEach(([j, r], k) => { const ps = r.pair_by_gap.map((b, i) => ({ ...b, X: gapX(i) + (k - (R.length - 1) / 2) * 12 })).filter(b => b.mean != null);
    g1.append(h("polyline", { points: ps.map(b => `${b.X},${y(b.mean)}`).join(" "), fill: "none", stroke: color[j], "stroke-width": 2, "stroke-linejoin": "round" }),
      ...ps.flatMap(b => [hover(h("circle", { cx: b.X, cy: y(b.mean), r: 6, fill: color[j], stroke: "#fff", "stroke-width": 2 }), `${labels[j]}\n${pct(b.mean)} correct, ${b.pairs} pairs in ${b.n} positions`)]).filter(Boolean)); });
  const cx = v => 52 + v * (W - 52 - 24), g2 = frame(W, H, "Stated confidence that the top choice is good", "Top choice really was good", [0, .25, .5, .75, 1].map(v => [v, pct(v)]), [0, .25, .5, .75, 1], cx, y, "Calibration");
  g2.append(h("line", { x1: cx(0), y1: y(0), x2: cx(1), y2: y(1), stroke: "#566674" }), h("text", { x: cx(.3), y: y(.36), "text-anchor": "end" }, "perfectly calibrated"));
  R.forEach(([j, r]) => r.calibration.forEach(b => g2.append(hover(h("circle", { cx: cx(b.conf), cy: y(b.hit), r: Math.min(16, 4 + Math.sqrt(b.n)), fill: color[j], "fill-opacity": .85, stroke: "#fff", "stroke-width": 2 }), `${labels[j]}\nSays ${pct(b.conf)}, right ${pct(b.hit)}\n${b.n} judgements`))));
  const strata = [...new Set(D.positions.map(p => p.stratum))], legend = () => h("div", { class: "legend" }, R.map(([j]) => name(j)));
  $("#view-reliability").replaceChildren(h("h1", {}, "How far can each judge be trusted?"),
    h("p", { class: "sub" }, `Measured against ${D.engine.name ?? "Stockfish"}${D.engine.nodes ? ` at ${D.engine.nodes / 1e6} million nodes per move` : ""}, a near-objective reference rather than absolute truth. Ranges are 95% intervals over positions (bootstrap, or Wilson when every answer is the same).`),
    table(["Judge", "Positions", "Top choice is good", "Same, no answer counts as wrong", "Pairs ordered correctly", "Rank agreement (Kendall tau-b)", "Average confidence", "Brier score (lower is better)", "No usable answer"],
      [...R.map(([j, r]) => [name(j), h("span", {}, String(r.n_positions), h("small", {}, `${r.n_judgements} judgements`)), num(r.hit), num(r.hit_strict), num(r.pair), num(r.tau, f2), num(r.confidence), num(r.brier, f2), h("span", {}, String(D.no_answer[j]), h("small", {}, `of ${D.asked[j]} questions`))]),
       ...D.baselines.filter(b => !b.nodes || [1, 1000, 100000].includes(b.nodes)).map(b => [h("span", { class: "key" }, h("i", { class: "tick" }), b.label), String(b.n), num(b.hit), num(b.hit), num(b.pair), num(b.tau, f2), ...["", "", ""].map(() => h("span", { class: "none" }, "n/a"))])]),
    h("p", { class: "sub", style: "margin-top:.6rem" }, "A top choice is good if it loses less than 5 win percentage points. Pairs closer than 5 points are left out, and tied scores count as half."),
    D.baselines.length ? h("p", { class: "sub" }, "Rows with a black mark are yardsticks: the same engine with far less time to think, a simple rule that only counts captures, and random guessing. The engine rows use the same program as the reference, so part of their agreement is built in.") : "",
    h("div", { class: "two" }, h("div", {}, h("h2", {}, "Accuracy by size of the mistake"), legend(), g1), h("div", {}, h("h2", {}, "Calibration"), legend(), g2, h("p", { class: "sub" }, "Larger dots hold more judgements."))),
    h("h2", {}, "Does the answer change when the chess does not?"),
    h("p", { class: "sub" }, "How often the top choice differs from the standard question. Asking the same question again already changes some answers, so a change only points to a bias if it exceeds that first column. The last column is a finer test for order: how many points out of 100 the same move gains when it is listed among the first two candidates instead of the last two."),
    table(["Judge", "Asked again", "Reverse order", "UCI notation", "Colours swapped", "Points gained by being listed early"], R.map(([j, r]) => [name(j), num(r.rerun?.top_changed), ...["reverse", "uci", "mirror"].map(c => num(r.conditions[c]?.top_changed)), num(r.early_gain, v => `${v > 0 ? "+" : ""}${v.toFixed(1)}`)])),
    h("h2", {}, "Does seeing the engine's continuation help?"),
    h("p", { class: "sub" }, "Both columns use the same positions."),
    table(["Judge", "Good top choice, standard", "Good top choice, with continuation", "Change"], R.map(([j, r]) => [name(j), num(r.conditions.pv?.base_hit), num(r.conditions.pv?.hit), num(r.conditions.pv?.hit_change, signed)])),
    h("h2", {}, "Did the judge see the board?"),
    h("p", { class: "sub" }, "Separate questions with checkable answers about the same positions. If a judge reads the board correctly and still picks a bad move, the error lies in its judgement."),
    table(["Judge", "Names pieces", "Spots captures", "Spots checks", "Sees the moved piece can be taken", "Everything right", "Good top choice if everything right", "Good top choice otherwise"],
      R.map(([j, r]) => [name(j), ...["pieces", "captures", "checks", "capturable", "perfect"].map(k => num(r.probe?.[k])), ...["hit_if_perfect", "hit_if_not"].map(k => r.probe && !r.probe[k] ? h("span", { class: "none" }, "No such positions") : h("span", {}, num(r.probe?.[k]), r.probe && h("small", {}, `${r.probe[k].n} positions`)))])),
    ...(D.reference ? [h("h2", {}, "How solid is the reference?"),
      h("p", { class: "sub" }, `The reference scores of ${D.reference.n} positions, compared with a search ${Math.round(D.reference.nodes / D.engine.nodes)} times as large and with the same search on the colour-swapped board.`),
      table(["Compared with", "Average shift, win percentage points", "Moves that keep their verdict", "Pairs that keep their order", "Best move still good"],
        [["deeper", `${D.reference.nodes / 1e6} million nodes`], ["mirror", "Colours swapped"]].map(([k, t]) => [t, num(D.reference[k].shift, x => x.toFixed(1)), num(D.reference[k].band), num(D.reference[k].pairs), num(D.reference[k].best)])),
      h("p", { class: "sub", style: "margin-top:.6rem" }, `In ${D.reference.stable} of ${D.reference.n} positions every verdict stays the same with the larger search. Results on those positions only:`),
      table(["Judge", "Stable positions", "Top choice is good", "Pairs ordered correctly"], R.map(([j, r]) => [name(j), String(r.stable?.n ?? 0), num(r.stable?.hit), num(r.stable?.pair)]))] : []),
    h("h2", {}, "By position type"), h("p", { class: "sub" }, "Share of good top choices. Mate, sacrifice and quiet move positions come from puzzles with one good move."),
    table(["Judge", ...strata.map(s => STRATA[s] ?? s)], R.map(([j, r]) => [name(j), ...strata.map(s => r.strata[s] ? h("span", {}, pct(r.strata[s].hit.mean), h("small", {}, `${r.strata[s].n} ${r.strata[s].n === 1 ? "position" : "positions"}`)) : num(null))])),
    h("p", { class: "sub", style: "margin-top:.6rem" }, "Questions a judge did not answer usably are left out of the other numbers on this page, except where the column says they count as wrong. Each question gets a second try."));
}

/* ---------- start ---------- */
function route() {
  const [v, id] = location.hash.slice(1).split("/"), view = ["map", "reliability"].includes(v) ? v : "position";
  for (const s of ["position", "map", "reliability"]) $(`#view-${s}`).hidden = s !== view;
  document.querySelectorAll("nav a").forEach(a => a.dataset.view === view ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  if (view === "map") renderMap();
  else if (view === "reliability") Object.values(D.reports).some(Boolean) ? renderReliability() : $("#view-reliability").replaceChildren(h("p", {}, "No judgements yet. Run scripts/run_judges.py, then reload."));
  else { const q = S.pending; S.pending = null;
    if (id && byId[id] && (S.pos?.id !== id || q || S.setup)) { S.game = null; openPosition(byId[id], q?.cond, q?.sel); } else renderPosition(); }
  window.scrollTo(0, 0);
}
function startPosition() {                          // open on the clearest judge error in the collection
  let best = null;
  for (const r of D.runs) if (r.condition === "base" && r.run === 0) { const l = cand(byId[r.id], r.ranking[0]).loss * r.confidence; if (!best || l > best.l) best = { l, p: byId[r.id] }; }
  return best?.p ?? D.positions[0];
}
try {
  D = await api("/api/data").catch(() => api("data.json"));
  status = await api("/api/status").catch(() => status);
  byId = Object.fromEntries(D.positions.map(p => [p.id, p]));
  labels = { ...status.live_judges, ...D.judges };
  color = D.colors;
  if (D.note) { $("#note").textContent = D.note; $("#note").hidden = false; }
  openPosition(startPosition());
  addEventListener("hashchange", route); route();
} catch (e) { $("main").replaceChildren(h("p", { class: "error" }, `Could not load the data. ${e.message}`)); }
