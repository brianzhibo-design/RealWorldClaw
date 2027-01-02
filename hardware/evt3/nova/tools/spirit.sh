#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build output
cc -std=c11 -O3 -Wall -Wextra -Werror -DORBIT_SCALE=4 -I firmware/main tools/spirit.c firmware/main/orbit.c -lm -o build/spirit
build/spirit | ffmpeg -v error -y -f rawvideo -pixel_format rgb24 -video_size 960x960 -framerate 30 -i - \
    -vf 'scale=720:720:flags=lanczos:out_color_matrix=bt709,format=yuv420p' \
    -c:v libx264 -crf 14 -preset fast -colorspace bt709 -color_primaries bt709 -color_trc bt709 \
    -movflags +faststart output/Luma.mp4
