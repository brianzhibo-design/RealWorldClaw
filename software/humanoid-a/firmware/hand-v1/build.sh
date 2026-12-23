#!/bin/sh
# V1 吸盘手参考固件（STM32G030F6P6）：电脑端编译单元检查与板级桩语法检查。用法：sh build.sh
# 使用临时目录编译并在退出时自动清理，不在仓库内遗留构建产物。
set -e
cd "$(dirname "$0")"
CXX=${CXX:-c++}
BUILD_TMP=$(mktemp -d "${TMPDIR:-/tmp}/rwc-hand-v1.XXXXXX")
trap 'rm -rf "$BUILD_TMP"' EXIT
FLAGS="-std=c++17 -O1 -g -Wall -Wextra -Werror -Wshadow -fsanitize=address,undefined -fno-omit-frame-pointer"
$CXX $FLAGS -Isrc -c -o "$BUILD_TMP/hal_stm32g030_stub.o" src/hal_stm32g030_stub.cpp
$CXX $FLAGS -Isrc -o "$BUILD_TMP/test_hand_v1" tests/test_hand_v1.cpp src/hand_v1_core.cpp "$BUILD_TMP/hal_stm32g030_stub.o"
"$BUILD_TMP/test_hand_v1"
