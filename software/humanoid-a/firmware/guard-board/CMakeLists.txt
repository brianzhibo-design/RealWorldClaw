# RWC-H1A 感知板（RP2040）参考固件（主机测试构型，C++17）。
# 注意：仅用于电脑端单元测试、RP2040 桩编译检查以及与 h-core guard.cpp 的真解码对接；未针对 RP2040 交叉编译或上板实测。
cmake_minimum_required(VERSION 3.16)
project(rwc_guard_board LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(RWC_GUARD_SANITIZERS "Enable ASan/UBSan on host builds" ON)

add_library(guard_fw_core STATIC
  src/guard_fw_core.cpp
  src/hal_rp2040_stub.cpp
)
target_include_directories(guard_fw_core PUBLIC src)
target_compile_options(guard_fw_core PRIVATE -Wall -Wextra -Werror -Wshadow)

add_executable(test_guard_fw
  tests/test_guard_fw.cpp
  ../h-core/src/guard.cpp
  ../h-core/src/proto.cpp
)
target_include_directories(test_guard_fw PRIVATE ../h-core/src)
target_link_libraries(test_guard_fw PRIVATE guard_fw_core)
target_compile_options(test_guard_fw PRIVATE -Wall -Wextra -Werror -Wshadow)

if(RWC_GUARD_SANITIZERS)
  target_compile_options(guard_fw_core PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer)
  target_compile_options(test_guard_fw PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer)
  target_link_options(test_guard_fw PRIVATE -fsanitize=address,undefined)
endif()

enable_testing()
add_test(NAME guard_board_unit_tests COMMAND test_guard_fw)
