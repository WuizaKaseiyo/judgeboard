#!/bin/bash
# The full plan for one judge: 1 standard judgement per position, plus reruns, biases, PV and probe on the fixed 100-position subset.
# Usage: scripts/run_plan.sh <judge id> <parallel calls> [positions file]
# Safe to restart. Everything runs twice so that unusable replies get their second try.
cd "$(dirname "$0")/.." || exit 1
judge=$1; par=$2; pos=${3:-data/positions_v1.jsonl}; out=data/runs/v1_$judge.jsonl
for pass in 1 2; do
  python3 scripts/run_judges.py "$pos" "$out" --judges "$judge" --conditions base --parallel "$par"
  python3 scripts/run_judges.py data/positions_v1_sub100.jsonl "$out" --judges "$judge" \
    --conditions base reverse uci mirror pv probe --reruns 5 --parallel "$par"
done
