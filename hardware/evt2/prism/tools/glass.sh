#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build output
cc -std=c11 -O3 -Wall -Wextra -Werror -I firmware/main -I ../nova/firmware/main tools/preview.c ../nova/firmware/main/orbit.c -lm -o build/glass-source
build/glass-source >build/panel.rgb
blender -b --factory-startup -t 8 --python-exit-code 1 -P tools/glass.py
if [[ -n "${LUMA_TEST:-}" ]]; then
    ffmpeg -loglevel error -y -f rawvideo -video_size 480x480 -pixel_format rgb24 -i build/test.rgb -frames:v 1 build/test.png
fi
