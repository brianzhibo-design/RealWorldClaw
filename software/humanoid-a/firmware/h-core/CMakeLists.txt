# 核心板固件（ESP-IDF ≥ 5.2，目标 esp32s3）。
#   idf.py set-target esp32s3 && idf.py build
#   烧录：按住 BOOT 上电（或经 J3 管理口自动下载），idf.py -p <J3 串口> flash monitor
# 电脑上测试不走这里：sh build.sh（产物在 build-host/）
cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(rwc_h_core)
