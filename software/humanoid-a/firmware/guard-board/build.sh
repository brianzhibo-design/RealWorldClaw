#!/bin/sh
# RWC-H1A 感知板（RP2040）参考固件：电脑端编译单元检查、板级桩检查及与 h-core guard.cpp 对接测试。用法：sh build.sh
# 使用临时目录编译并在退出时自动清理，不在仓库内遗留构建产物。
set -e
cd "$(dirname "$0")"
CXX=${CXX:-c++}
BUILD_TMP=$(mktemp -d "${TMPDIR:-/tmp}/rwc-guard-fw.XXXXXX")
trap 'rm -rf "$BUILD_TMP"' EXIT
FLAGS="-std=c++17 -O1 -g -Wall -Wextra -Werror -Wshadow -fsanitize=address,undefined -fno-omit-frame-pointer"
$CXX $FLAGS -Isrc -c -o "$BUILD_TMP/hal_rp2040_stub.o" src/hal_rp2040_stub.cpp
$CXX $FLAGS -Isrc -I../h-core/src -o "$BUILD_TMP/test_guard_fw" \
  tests/test_guard_fw.cpp src/guard_fw_core.cpp "$BUILD_TMP/hal_rp2040_stub.o" \
  ../h-core/src/guard.cpp ../h-core/src/proto.cpp
"$BUILD_TMP/test_guard_fw"
