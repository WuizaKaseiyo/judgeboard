# Demo video

The finished video is `JudgeBoard-demo.mp4` (1:59, 1920x1080, narrated), with subtitles in
`JudgeBoard-demo.srt`; the project page serves the same file as `docs/assets/video.mp4`, with
`video.vtt` beside it. It was edited separately from the recipe below, which reproduces the
earlier 1:47 cut and remains the way to re-shoot the interface. Rebuilt with:

    python3 app/server.py --positions data/positions_v1_300.jsonl --runs data/runs/v1_*.jsonl \
        --engine-check data/engine_check_v1.jsonl data/engine_check_v1_low.jsonl --port 8765
    python3 video/record.py          # drives the real interface, writes raw/*.webm

`lines.json` holds the narration, its captions and the measured length of each line; the
recording holds each shot for exactly as long as its line lasts, so the two stay in step.
Narration is macOS `say` (voice Samantha); replace the files in `audio/` to use another voice.
For that cut, the subtitles are generated from the same timings.

Every figure in the video is live data from the stored judgements, not a mock-up.
