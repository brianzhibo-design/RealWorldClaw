#!/bin/sh
# 面部屏固件：电脑上只测协议部分（画面要上屏看）。用法：sh build.sh
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
$PY -I tools/gen_face_vectors.py
mkdir -p build-host
${CXX:-c++} -std=c++17 -O1 -g -Wall -Wextra -Werror -Wshadow -fsanitize=address,undefined -fno-omit-frame-pointer \
  -o build-host/test_face test/test_face.cpp src/face_proto.cpp
./build-host/test_face
