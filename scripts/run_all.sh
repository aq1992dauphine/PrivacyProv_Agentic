#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-results/offline}"
python -m unittest discover -s tests -v
python -m privacyprov_agentic all --output "$OUT" --repeats 5 --sizes 4,50,200
python scripts/build_tables.py --results "$OUT" --output "${OUT}_tables"
