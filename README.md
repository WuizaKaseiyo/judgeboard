<h1 align="center">JudgeBoard</h1>

<p align="center">
  <b>Auditing LLM judges on chess moves against a graded engine reference</b>
</p>

<p align="center">
  <!-- TODO: personal links for each author, if wanted -->
  <b>Yuxuan Huang &nbsp;·&nbsp; Ke Xu &nbsp;·&nbsp; Meng Fang</b><br>
  University of Liverpool
</p>

<p align="center">
  LLM judges are usually checked against human labels: costly, noisy and mostly binary.
  JudgeBoard audits them where the quality of every answer can be computed, so a judge's mistake
  can be measured rather than only counted.
</p>

<p align="center">
  <a href="https://wuizakaseiyo.github.io/judgeboard/"><b>Project page</b></a> &nbsp;·&nbsp;
  <a href="https://wuizakaseiyo.github.io/judgeboard/#video"><b>2-minute video</b></a> &nbsp;·&nbsp;
  Paper&nbsp;(under&nbsp;review) &nbsp;·&nbsp;
  Dataset&nbsp;(coming&nbsp;soon)
</p>

<p align="center">
  <a href="https://wuizakaseiyo.github.io/judgeboard/#demo"><img src="assets/screenshot.png" width="100%" alt="The Position view: a chess board beside a table of candidate moves, each with one coloured dot per judge and a black mark for the engine's verdict, and the judges' written explanations below"></a>
</p>

## What it does

Five candidate moves, five judges, and an engine that knows the answer. Each judge scores and ranks
the moves, explains its choice and states its confidence. **Stockfish 18**, four million nodes per
candidate, supplies a graded, reproducible, near-objective reference: every move carries the number
of win percentage points it throws away.

Three linked views, and every aggregate number is three clicks from the raw reply behind it:

1. **Position.** Each judge's score next to the engine's verdict, the engine's main line, and the
   judge's own words. A selector switches between the ways the question was asked, so one can watch
   a verdict change when only the order of the candidates does. Moves named in an explanation that
   cannot be played — in the position, or in any line the text itself names — are underlined.
2. **Disagreement map.** One dot per move per judge, plotted by the points it loses against the
   score it was given. Two shaded corners hold the errors that matter most: blunders scored 70 or
   more, good moves scored 40 or less. Click a dot to open the board.
3. **Reliability.** Top-choice accuracy, pairwise accuracy by size of the mistake, Kendall's
   τ<sub>b</sub>, calibration, rerun noise, order / notation / colour sensitivity, the effect of
   showing the engine's continuation, and results by position type — each with a 95% interval, and
   with yardsticks beside them.

No chess knowledge is needed: every move carries a verbal verdict.

## Run it yourself

```bash
git clone https://github.com/WuizaKaseiyo/judgeboard.git
cd judgeboard
pip install -r requirements.txt

# replay the stored judgements: no engine, no API key
python app/server.py --positions data/positions_v1_300.jsonl \
    --runs data/runs/v1_*.jsonl \
    --engine-check data/engine_check_v1.jsonl data/engine_check_v1_low.jsonl
```

Open <http://localhost:8765>.

- **Your own positions.** Add `--engine "stockfish"` and paste a FEN or PGN, then play a move to
  have it judged. Any command that speaks UCI works, `ssh host stockfish` included.
- **Your own judge.** One entry in `judges.json`: endpoint, model name, the environment variable
  holding the key, and the reasoning effort. Any OpenAI-compatible endpoint works, local servers
  included. Keys go in `.env`, which is git-ignored.
- **Live judging.** `--live-judges` lets visitors call the judges themselves. This spends your
  quota; do not put it on a public server.

```bash
# the full plan for one judge: 1,200 questions, restartable
python scripts/run_judges.py data/positions_v1_300.jsonl data/runs/v1_<judge>.jsonl \
    --conditions base reverse uci mirror pv probe --reruns 5
python scripts/summary.py data/positions_v1_300.jsonl \
    data/engine_check_v1.jsonl,data/engine_check_v1_low.jsonl data/runs/v1_*.jsonl
```

One judge's full plan takes 7–93 hours of model time and up to $59 at list prices. Replay mode
exists so that a reader needs neither.

## Results

300 positions, five judges at high reasoning effort, 6,000 judgements. All values in percent except
τ<sub>b</sub> and the Brier score; brackets are 95% bootstrap intervals over positions.

| Judge | Good top choice | Pairwise | τ<sub>b</sub> | Confidence | Brier | No answer |
|:---|---:|---:|---:|---:|---:|---:|
| Claude Opus 5.5 | **93** [90, 96] | **94** [93, 95] | **0.73** | 88 | **0.06** | 0.0 |
| Claude Sonnet 5.5 | 78 [74, 82] | 85 [83, 87] | 0.55 | 85 | 0.15 | 0.0 |
| Claude Haiku 5.5 | 56 [51, 61] | 74 [71, 77] | 0.39 | 62 | 0.22 | 0.0 |
| DeepSeek V4.1 Flash | 66 [61, 71] | 80 [77, 82] | 0.48 | 85 | 0.24 | 1.8 |
| Gemini 3.6 Flash | 86 [82, 89] | 85 [83, 86] | 0.59 | 98 | 0.13 | 0.0 |
| *Counting captures one move ahead* | *55* | *71* | *0.45* | — | — | — |
| *Stockfish, shortest possible search* | *90* | *93* | *0.70* | — | — | — |
| *Stockfish, 1,000 nodes per move* | *98* | *98* | *0.81* | — | — | — |
| *Random guessing* | *30* | *50* | *0.00* | — | — | — |

A top choice is *good* if it loses less than 5 win percentage points.

- **Equal confidence, unequal judges.** Sonnet and DeepSeek both state 85% confidence and reach 78%
  and 66%. Gemini states 98% and reaches 86%.
- **Rerun noise can pass for bias.** Reversing the candidate order changes DeepSeek's top choice in
  40% of cases; asking the identical question again changes it in 41%. Measured as excess over that
  noise, most perturbations vanish. Two of Gemini's do not: colour swap +8.0 points, order +5.8.
- **Judges read the board and still misjudge.** A probe whose answers the rules supply is answered
  correctly 91–100% of the time. Haiku, which misreads most often, still has only 59% good top
  choices where it reads everything correctly.
- **Evidence helps all but the strongest judge.** Shown the engine's continuation without any score,
  DeepSeek goes from 65% to 91%, Sonnet from 75% to 88%, Haiku from 59% to 73%; for Opus the
  interval around the change includes zero. Such a judge is no longer independent.
- **Failures concentrate.** Haiku picks a good move in 84% of endgames and 18% of sacrifices.

The reference was measured too. With four times the nodes, scores move by 0.95 points on average,
95.8% of moves keep their verdict and 100% of pairs at least 5 points apart keep their order; on the
colour-swapped board, 0.56 points, 95.9% and 100%.

## Repository layout

- `app/` is the system: the replay and analysis server, and the plain-JavaScript front end.
- `scripts/` builds the position set, runs the judges, and computes every number reported here.
- `data/` holds the positions with their engine scores and one JSON line per judge reply, raw text
  and token counts included. No number in the interface is stored, so deleting a judge's file
  removes it from every view and a reviewer can recompute everything from the replies.
- `docs/` is the project page, served by GitHub Pages.
- `video/` is the script that records the demo video off the running interface.

## Responsible use

JudgeBoard is an instrument. We do not claim that error rates on chess carry over to essays or
dialogue, but that chess lets one observe, judgement by judgement, failure modes that are hard to
pin down where the truth is disputed. An engine is a near-objective reference, not an oracle.

## License

Code under the [GNU GPL-3.0](LICENSE), the license of python-chess and Stockfish, on which the
reference depends. Everything in `data/` (positions, engine scores and the judges' raw replies) under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Positions come from the Lichess puzzle and
game databases, released under CC0.
