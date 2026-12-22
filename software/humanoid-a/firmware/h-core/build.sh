#!/bin/sh
# 在电脑上编译并测试核心固件（不需要板子）。用法：sh build.sh
# 1) 从 manifests/*.json 重新生成清单表和对照向量（要 python3）
# 2) 地址/未定义行为检查器打开，编译单元测试和“电脑上的核心板”
# 3) 跑单元测试；集成测试在上位机那边：python3 -I tests/test_firmware.py
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
$PY -I tools/gen_tables.py
$PY -I tools/gen_vectors.py
mkdir -p build-host
CXX=${CXX:-c++}
FLAGS="-std=c++17 -O1 -g -Wall -Wextra -Werror -Wshadow -fsanitize=address,undefined -fno-omit-frame-pointer"
SRC="src/core.cpp src/mpack.cpp src/proto.cpp src/sts.cpp src/guard.cpp"
$CXX $FLAGS -Wno-overlength-strings -o build-host/test_units test/test_units.cpp test/sim_hal.cpp $SRC
$CXX $FLAGS -o build-host/core_host test/host_main.cpp test/sim_hal.cpp $SRC
./build-host/test_units
echo "编译通过；电脑上的核心板：build-host/core_host"
