#!/usr/bin/env bash
# Run model unit tests + full RTL regression (inside EDA container recommended).
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)"
python3 -m unittest discover -s tests -v
bash scripts/run_regression.sh
