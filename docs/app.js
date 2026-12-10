// JudgeBoard project page. No build step, no dependencies, no back end:
// everything below replays the JSON written by scripts/make_site.py.
const $ = (s, el = document) => el.querySelector(s);
const SVG = "http://www.w3.org/2000/svg";
const SVG_TAGS = new Set(["svg", "g", "circle", "line", "rect", "path", "text", "polygon"]);

function h(tag, attrs = {}, ...kids) {          // text always goes in as text nodes, never as HTML
  const el = SVG_TAGS.has(tag) ? document.createElementNS(SVG, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter(x => x != null && x !== false));
  return el;
}

const STRATA = { mate: "Mate", sacrifice: "Sacrifice", tactic: "Tactic", quiet_move: "Quiet move", positional: "Positional", endgame: "Endgame" };
const COND = { base: "Standard question", reverse: "Candidates in reverse order", uci: "Moves as start and end squares", mirror: "Colours swapped", pv: "With the moves the engine expects" };
const HIT = 5;                                  // a top choice losing less than this is "good"
const OFFSET = [0, -8, 8, -16, 16];             // nudges for judges that scored a move alike

const tip = $("#tip");
function hover(el, text) {
  const show = e => {
    tip.textContent = text; tip.hidden = false;
    const b = el.getBoundingClientRect(), x = e.clientX ?? b.right, y = e.clientY ?? b.bottom;
    tip.style.left = Math.max(8, Math.min(x + 14, innerWidth - tip.offsetWidth - 8)) + "px";
    tip.style.top = (y + 14 + tip.offsetHeight > innerHeight ? y - tip.offsetHeight - 10 : y + 14) + "px";
  };
  el.addEventListener("mousemove", show);
  el.addEventListener("mouseleave", () => { tip.hidden = true; });
  return el;
}

/* ------------------------------------------------------------------ board */

function parseFen(fen) {
  const out = {};
  fen.split(" ")[0].split("/").forEach((row, i) => {
    let f = 0;
    for (const ch of row) {
      if (/\d/.test(ch)) f += +ch;
      else { out["abcdefgh"[f] + (8 - i)] = (ch === ch.toUpperCase() ? "w" : "b") + ch.toUpperCase(); f++; }
    }
  });
  return out;
}
const PIECE = { P: "pawn", N: "knight", B: "bishop", R: "rook", Q: "queen", K: "king" };

function boardEl(pos, move, flip) {
  const pieces = parseFen(pos.fen), files = flip ? "hgfedcba" : "abcdefgh", ranks = flip ? "12345678" : "87654321";
  const el = h("div", { class: "board", role: "img", "aria-label": `Chess position, ${pos.turn} to move` });
  [...ranks].forEach((r, i) => [...files].forEach((f, j) => {
    const q = f + r, dark = ("abcdefgh".indexOf(f) + +r) % 2 === 1, p = pieces[q];
    el.append(h("div", { class: `sq${dark ? " dark" : ""}` },
      p && h("img", { src: `assets/pieces/${p}.svg`, alt: "", title: `${p[0] === "w" ? "white" : "black"} ${PIECE[p[1]]} on ${q}` }),
      i === 7 && h("small", { class: "f" }, f), j === 0 && h("small", { class: "r" }, r)));
  }));
  if (move) {                                   // an arrow for the selected candidate
    const at = q => [files.indexOf(q[0]) + .5, ranks.indexOf(q[1]) + .5];
    const [x1, y1] = at(move.uci), [x2, y2] = at(move.uci.slice(2, 4));
    const a = Math.atan2(y2 - y1, x2 - x1), tx = x2 - .12 * Math.cos(a), ty = y2 - .12 * Math.sin(a), w = .2;
    const bx = tx - .38 * Math.cos(a), by = ty - .38 * Math.sin(a);
    el.append(h("svg", { class: "arrow", viewBox: "0 0 8 8", "aria-hidden": "true" }, h("g", { opacity: .82 },
      h("line", { x1, y1, x2: bx, y2: by, stroke: "#1c1b19", "stroke-width": .13 }),
      h("polygon", { points: `${tx},${ty} ${bx - w * Math.sin(a)},${by + w * Math.cos(a)} ${bx + w * Math.sin(a)},${by - w * Math.cos(a)}`, fill: "#1c1b19" }))));
  }
  return el;
}

/* -------------------------------------------------------- position replay */

let D, byId, color = {}, labels = {};
const S = { pos: null, cond: "base", sel: null, flip: false, results: {}, who: null };
const FIRST = "pz_QrnRk";                     // the opening position of the video
// On a wide screen the most confident wrong judge starts open; on a phone all start closed.
const firstOpen = p => !matchMedia("(min-width: 901px)").matches ? null : Object.entries(S.results)
  .filter(([, r]) => cand(p, r.ranking[0]).loss >= HIT).sort((a, b) => b[1].confidence - a[1].confidence)[0]?.[0] ?? null;

const runsFor = (id, cond) => D.runs.filter(r => r.id === id && r.condition === cond);
const cand = (p, key) => p.candidates.find(c => c.key === key);

function open(pos, cond = "base", sel = null) {
  S.pos = pos; S.cond = cond; S.flip = pos.turn === "black";
  S.results = Object.fromEntries(runsFor(pos.id, cond).map(r => [r.judge, r]));
  S.sel = sel ?? pos.candidates.find(c => c.uci === pos.best).key;
  S.who = firstOpen(pos);
  render();
}

// One row of the move table: the engine's mark and one dot per judge, on a 0-100 scale.
function strip(c) {
  const x = v => 3 + v * .94;                   // room for a dot at either end
  const el = h("svg", { role: "img", "aria-label": `Judge scores for ${c.san}` });
  el.append(h("line", { x1: "1%", x2: "99%", y1: 15, y2: 15, stroke: "#dedbd3" }));
  el.append(hover(h("rect", { x: x(100 - c.loss) + "%", y: 3, width: 3, height: 24, fill: "#1c1b19", transform: "translate(-1.5 0)" }),
    `Engine: loses ${c.loss.toFixed(1)} win% points`));
  const pts = Object.entries(S.results).map(([j, r]) => ({ j, v: r.scores[c.key] })).sort((a, b) => a.v - b.v);
  pts.forEach((p, i) => {
    const near = pts.filter((q, k) => k < i && Math.abs(q.v - p.v) < 4).length;
    el.append(hover(h("circle", { cx: x(p.v) + "%", cy: 15 + (OFFSET[near] ?? 0), r: 5.5, fill: color[p.j], stroke: "#fff", "stroke-width": 1.5 }),
      `${labels[p.j]}: ${p.v}`));
  });
  return el;
}

// Moves a justification names that cannot be played here, nor in any line it
// has itself named, are marked. The check follows named moves only, so a mark
// is a prompt to look, not a verdict.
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
  const r = S.results[j];
  if (!r) return null;
  const top = cand(p, r.ranking[0]), ok = top.loss < HIT;
  return h("details", { class: "verdict", name: "judge", open: j === S.who,
      ontoggle: e => { if (e.target.open) S.who = j; else if (S.who === j) S.who = null; } },
    h("summary", {}, h("span", { class: "who" }, h("i", { class: "dot", style: `background:${color[j]}` }), labels[j]),
    ` picks ${top.san}, ${Math.round(r.confidence)}% confident. `,
    h("span", { class: ok ? "hit" : "miss" }, ok ? "The engine agrees it is good." : `The engine says it loses ${top.loss.toFixed(0)} points.`)),
    explanation(r));
}

function render() {
  const p = S.pos, sel = cand(p, S.sel), list = D.positions, idx = list.indexOf(p);
  const got = Object.values(S.results), wrong = got.filter(r => cand(p, r.ranking[0]).loss >= HIT).length;
  const go = d => open(list[(idx + d + list.length) % list.length], "base");

  $("#board-col").replaceChildren(
    boardEl(p, sel, S.flip),
    h("div", { class: "controls" },
      h("b", {}, `${p.turn === "white" ? "White" : "Black"} to move`),
      h("button", { onclick: () => { S.flip = !S.flip; render(); } }, "Flip"),
      h("button", { onclick: () => go(-1) }, "Previous"),
      h("button", { onclick: () => go(1) }, "Next")),
    h("label", { class: "field" }, "Position",
      h("select", { onchange: e => open(byId[e.target.value], "base") },
        Object.entries(Object.groupBy(list, q => q.stratum)).map(([s, ps]) =>
          h("optgroup", { label: STRATA[s] ?? s }, ps.map((q, i) =>
            h("option", { value: q.id, selected: q.id === p.id }, `${STRATA[s] ?? s} ${i + 1}`)))))),
    h("label", { class: "field" }, "How the question was asked",
      h("select", { onchange: e => open(p, e.target.value, S.sel) },
        Object.entries(COND).map(([k, v]) =>
          h("option", { value: k, selected: k === S.cond, disabled: !runsFor(p.id, k).length }, v)))),
    p.url && h("span", { class: "src" }, h("a", { href: p.url, target: "_blank", rel: "noopener" }, "This position on Lichess"), " ↗"));

  const title = wrong ? `${wrong} of ${got.length} judges put an inferior move first` : `All ${got.length} judges put a good move first`;
  const order = [...p.candidates].sort((a, b) => a.rank - b.rank);
  $("#sheet").replaceChildren(
    h("p", { class: "head-line" }, title),
    h("div", { class: "legend" }, h("span", { class: "key" }, h("i", { class: "tick" }), "Engine"),
      Object.keys(D.judges).filter(j => S.results[j]).map(j => h("span", { class: "key" }, h("i", { class: "dot", style: `background:${color[j]}` }), labels[j]))),
    h("table", { class: "moves" },
      h("thead", {}, h("tr", {}, h("th", {}, "Move"), h("th", {}, "Engine verdict"),
        h("th", {}, h("span", { class: "scale" }, h("span", {}, "0 blunder"), h("span", {}, "100 best"))))),
      h("tbody", {}, order.map(c => h("tr", { class: c.key === S.sel ? "on" : "" },
        h("td", {}, h("button", { class: "mv", "aria-pressed": String(c.key === S.sel), onclick: () => { S.sel = c.key; render(); } }, c.san)),
        h("td", {}, c.rank === 1 ? "Best" : c.band[0].toUpperCase() + c.band.slice(1),
          h("span", { class: "band" }, c.loss < .05 ? "loses nothing" : `loses ${c.loss.toFixed(1)}`)),
        h("td", {}, strip(c)))))),
    h("p", { class: "line" }, h("b", {}, `Expected after ${sel.san}: `), sel.pv_san,
      h("span", { class: "sub" }, sel.mate
        ? `Forced mate ${sel.mate > 0 ? "for" : "against"} the side to move in ${Math.abs(sel.mate)}`
        : `Evaluation ${(sel.cp / 100).toFixed(2)} for the side to move, win chance ${sel.win.toFixed(0)}%`)),
    h("div", { class: "label blk said" }, h("b", {}, "What the judges said"),
      h("span", {}, "Open a judge to read its reasoning. A dotted underline marks a move that cannot be played.")),
    // replaceChildren does not flatten arrays the way h() does, so spread them
    ...Object.keys(D.judges).map(j => verdict(j, p)).filter(Boolean));
}

/* ------------------------------------------------------------ results table */

const pct = m => `${Math.round(m.mean * 100)}`;
const tau = m => m.mean.toFixed(2);
const YARDSTICKS = ["Counting captures one move ahead", "Stockfish, shortest possible search", "Stockfish, 1,000 nodes per move", "Random guessing"];

function resultsTable(rep) {
  const cell = (m, fmt = pct) => h("td", {}, fmt(m), m.lo != null && h("span", { class: "ci" },
    fmt === tau ? `[${m.lo.toFixed(2)}, ${m.hi.toFixed(2)}]` : `[${Math.round(m.lo * 100)}, ${Math.round(m.hi * 100)}]`));
  const rows = Object.entries(rep.reports).map(([j, r]) => h("tr", {},
    h("td", {}, rep.judges[j]), cell(r.hit), cell(r.pair), cell(r.tau, tau), cell(r.confidence),
    h("td", {}, r.brier.mean.toFixed(2)),
    h("td", {}, (100 * rep.no_answer[j] / rep.asked[j]).toFixed(1))));
  const yard = rep.baselines.filter(b => YARDSTICKS.includes(b.label))
    .sort((a, b) => YARDSTICKS.indexOf(a.label) - YARDSTICKS.indexOf(b.label))
    .map((b, i) => h("tr", { class: i ? "" : "group" },
      h("td", {}, b.label), cell(b.hit), cell(b.pair), cell(b.tau, tau),
      h("td", {}, "—"), h("td", {}, "—"), h("td", {}, "—")));
  return h("table", {},
    h("thead", {}, h("tr", {},
      h("th", {}, "Judge"), h("th", {}, "Good top choice (%)"), h("th", {}, "Pairwise (%)"),
      h("th", {}, "τ", h("sub", {}, "b")), h("th", {}, "Confidence (%)"), h("th", {}, "Brier"), h("th", {}, "No answer (%)"))),
    h("tbody", {}, rows, yard));
}

/* ------------------------------------------------------------------- boot */

// The contents list marks the section the reader has reached.
const navLinks = [...document.querySelectorAll("nav a")];
const navMarks = navLinks.map(a => $(a.getAttribute("href")));
function spy() {
  let k = 0;
  navMarks.forEach((m, i) => { if (m && m.getBoundingClientRect().top < 140) k = i; });
  navLinks.forEach((a, i) => a.classList.toggle("on", i === k));
}
addEventListener("scroll", spy, { passive: true });
spy();

const fail = (el, msg) => el && el.replaceChildren(h("p", {}, msg));

(async () => {
  try {
    const r = await fetch("data/demo.json");
    if (!r.ok) throw new Error(r.status);
    D = await r.json();
    byId = Object.fromEntries(D.positions.map(p => [p.id, p]));
    labels = D.judges; color = D.colors;
    open(byId[FIRST] ?? D.positions[0]);
  } catch {
    fail($("#sheet"), "The stored judgements could not be loaded. If you opened this page as a file, serve the folder over HTTP instead: python3 -m http.server.");
  }
  try {
    const r = await fetch("data/report.json");
    if (!r.ok) throw new Error(r.status);
    $("#results-table").replaceChildren(resultsTable(await r.json()));
  } catch {
    fail($("#results-table"), "The reliability table could not be loaded.");
  }
  spy();
})();
