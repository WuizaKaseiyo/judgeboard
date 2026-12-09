#!/bin/bash
#SBATCH -p cpu
#SBATCH -c 16
#SBATCH --mem=20G
#SBATCH -t 03:00:00
#SBATCH -J judge-oracle-data
#SBATCH -o logs/build_%j.log
# Run from the project root: sbatch scripts/build_dataset.sbatch
python -u scripts/build_dataset.py \
  --puzzles "$HOME/chess/chess-rl-C224/data/lichess_raw/lichess_db_puzzle.csv.zst" \
  --games "$HOME/chess/gigpo/data/lichess_sample.pgn" \
  --engine "$HOME/.local/bin/stockfish" \
  --workers 16 --out data/positions_v1.jsonl
