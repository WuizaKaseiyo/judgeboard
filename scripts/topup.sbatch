#!/bin/bash
#SBATCH -p cpu
#SBATCH -c 16
#SBATCH --mem=20G
#SBATCH -t 03:00:00
#SBATCH -J judge-oracle-topup
#SBATCH -o logs/topup_%j.log
# Fill strata that came out short in positions_v1.jsonl. Run from the project root.
python -u scripts/build_dataset.py --topup data/positions_v1.jsonl --seed 3027 --mid-oversample 32 \
  --puzzles none --games "$HOME/chess/gigpo/data/lichess_sample.pgn" --engine "$HOME/.local/bin/stockfish" \
  --workers 16 --out data/positions_v1_300.jsonl
