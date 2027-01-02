#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cc -std=c11 -Wall -Wextra -Werror -O1 -fsanitize=address,undefined -fno-sanitize-recover=all \
 -I nova/firmware/main -I prism/firmware/main delivery/tools/test_portrait.c nova/firmware/main/orbit.c -lm -o "$tmp/portrait"
"$tmp/portrait"
python3 delivery/tools/test_studio.py "$tmp/portrait"
