#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for b in node1 nova prism; do (cd "$b" && python3 -B tools/verify.py); done
python3 sim/host.py
cc -std=c11 -Wall -Wextra -Werror delivery/tools/test_ip.c -o "$tmp/ip"
"$tmp/ip"
bash delivery/tools/check_studio.sh
python3 delivery/tools/test_console.py
if [[ "${1:-}" = "--codex" ]]; then python3 delivery/tools/test_codex.py; fi
