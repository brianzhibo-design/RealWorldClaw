#!/bin/bash
set -e
python3.12 tools/tasks.py
if [[ tools/route.cpp -nt build/route || ! -x build/route ]]; then clang++ -O3 -std=c++17 tools/route.cpp -o build/route; fi
build/route "${1:-6}"
head -25 build/failed
