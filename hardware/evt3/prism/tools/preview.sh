#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build output/review
cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined -O1 -g -I firmware/main -I ../nova/firmware/main tools/preview.c ../nova/firmware/main/orbit.c -lm -o build/preview
UBSAN_OPTIONS=halt_on_error=1 build/preview 2>output/review/renderer.txt | ffmpeg -v error -y -f rawvideo -pixel_format rgb24 -video_size 128x128 -framerate 10 -i - -filter_complex '[0:v]split=3[a][b][c];[c]scale=512:512:flags=neighbor:out_color_matrix=bt709,format=yuv420p[movie];[a]palettegen[p];[b][p]paletteuse=dither=bayer[b1]' -map '[b1]' -loop 0 output/Prism-avatar.gif \
    -map '[movie]' -c:v libx264 -crf 12 -preset fast -colorspace bt709 -color_primaries bt709 -color_trc bt709 -movflags +faststart output/Prism-states.mp4
