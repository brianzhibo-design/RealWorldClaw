#!/bin/sh
# 首台核对：列出摄像头和串口的口位路径，对照 99-rwc.rules 里的口位规则行（含 DN4 腰口预留行）。
echo "== 摄像头（按口位） =="; ls -l /dev/v4l/by-path/ 2>/dev/null | grep index0
echo "== 串口（按口位） =="; ls -l /dev/serial/by-path/ 2>/dev/null
echo "== 已建的固定名 =="; ls -l /dev/rwc-* 2>/dev/null || echo "还没有：检查核心板/屏的固件和 udev 规则"
