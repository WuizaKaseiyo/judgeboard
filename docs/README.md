# The JudgeBoard project page

A static project page in the shape of a demo-track landing page: what the tool is, one working
interaction, the headline numbers, and how to run it. No back end, no build step, no API key.

```
docs/
  index.html          the page; all prose lives here
  style.css
  app.js              replays data/demo.json, renders data/report.json as the results table,
                      and marks the section the reader has reached in the contents list
  data/demo.json      24 positions with every judge and every condition  (373 KB)
  data/report.json    the reliability report over all 300 positions      ( 30 KB)
  assets/pieces/*.svg drawn by python-chess, so the page needs no font
  assets/fig_*.png    the paper's figures for the two views that are not interactive
```

## Preview it locally

`fetch` will not read `file://`, so open it over HTTP rather than double-clicking `index.html`:

```bash
python3 -m http.server 8123 --directory docs
```

Then go to <http://localhost:8123>.

## Rebuild the data

`index.html` holds the prose and the figures; everything numeric comes from the two JSON files, which are
written from the app's own export, so the page can never drift from the raw replies:

```bash
python app/server.py --positions data/positions_v1_300.jsonl \
    --runs data/runs/v1_*.jsonl \
    --engine-check data/engine_check_v1.jsonl data/engine_check_v1_low.jsonl \
    --export /tmp/export.json
python scripts/make_site.py /tmp/export.json docs
```

`scripts/make_site.py` keeps four positions per type, chosen so that the first one the visitor sees is one
the judges disagree about, and only those positions that were asked under every condition (the 100-position
subset) — otherwise the "how the question was asked" selector would have nothing to switch to. The
aggregate numbers are copied whole, so the results table still describes all 300 positions and all 6,000
judgements.

## How it is published

GitHub Pages serves this folder: repository Settings → Pages → "Deploy from a branch",
branch `main`, folder `/docs`. Pushing to `main` republishes it a minute later. `.nojekyll`
is there so that Jekyll does not touch the folder.

## Before publishing

- [ ] The author block and affiliation in the hero, and the same block in the root `README.md`.
- [ ] The three links still written as plain text in the hero: paper, data, live demo. Make each an
      `<a>` once it has a URL.
- [ ] A citation block in the footer, once the paper is out.
- [ ] A social preview image, if you want one (`og:image`).

Search `index.html` for `TODO` to find them all. The page contains no API keys and calls no paid service;
please keep it that way — `data/*.json` is generated, so never hand-edit it.
