#!/bin/sh
# 全部测试：四块固件在电脑上编译并跑单元检查，再跑上位机、模拟器、真固件接上位机的整套用例。
# 用法（仓库根目录）：sh tests/run_all.sh        要指定 Python：PYTHON=/path/to/python3 sh tests/run_all.sh
# 需要：Python 3.9+（只用标准库；3.9 和 3.12 都跑过）、clang++ 或 g++（C++17）。不需要机器人。
set -e
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}
echo "== 核心板固件"; PYTHON=$PY sh firmware/h-core/build.sh
echo "== 面部屏固件"; PYTHON=$PY sh firmware/head-display/build.sh
echo "== V1 吸盘手固件"; sh firmware/hand-v1/build.sh
echo "== 感知板固件"; sh firmware/guard-board/build.sh
fail=0
for t in test_proto test_link test_safety test_face_link test_guard test_sim test_firmware test_api test_api_firmware; do
  printf '== %s  ' "$t"
  if out=$($PY -I "tests/$t.py" 2>&1); then
    echo "$out" | grep -E '^Ran ' | tr '\n' ' '; echo "通过"
  else
    echo "失败"; echo "$out" | tail -40; fail=1
  fi
done
[ $fail -eq 0 ] && echo "全部通过" || { echo "有失败"; exit 1; }
