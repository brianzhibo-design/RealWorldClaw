# 面部屏固件（ESP-IDF ≥ 5.2，目标 esp32s3；板子：微雪 ESP32-S3-Touch-LCD-2.8）。
#   idf.py set-target esp32s3 && idf.py build && idf.py -p <串口> flash
# 电脑上只测协议：sh build.sh
cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(rwc_face)
