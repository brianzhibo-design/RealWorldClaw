#!/bin/sh
# Recomputes every number and figure of the paper in a few minutes.
# Needs data/uci270.zip and data/uci362.zip, see README.md.
# Usage: sh reproduce.sh [output directory]      (default: overwrite results/ and figures/)
set -eu
cd "$(dirname "$0")"
OUT="${1:-.}"
PY="${PYTHON:-python3}"
for f in data/uci270.zip data/uci362.zip; do
    [ -f "$f" ] || { echo "missing $f, see README.md" >&2; exit 1; }
done
mkdir -p "$OUT/results" "$OUT/figures"
"$PY" code/mox_drift.py data/uci270.zip "$OUT/results/mox_drift.json"
"$PY" code/home_monitoring.py data/uci362.zip "$OUT/results/home_monitoring.json"
"$PY" code/trap_release.py data/uci270.zip "$OUT/results/trap_release.json"
"$PY" code/taste_strip.py "$OUT/results/taste_strip.json"
"$PY" code/fusion.py "$OUT/results/fusion.json"
"$PY" code/module_budget.py "$OUT/results/module_budget.json"
"$PY" code/alternatives.py "$OUT/results/alternatives.json"
"$PY" code/review_checks.py data/uci270.zip "$OUT/results/review_checks.json"
"$PY" code/make_figures.py "$OUT/results" "$OUT/figures"
