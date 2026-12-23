# RWC-H1A V1 吸盘手参考固件（主机测试构型，C++17）。
# 注意：仅用于电脑端单元测试与 STM32G030 桩编译检查，未针对 ARM Cortex-M0+ 交叉编译或上板实测。
cmake_minimum_required(VERSION 3.16)
project(rwc_hand_v1 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(RWC_HAND_V1_SANITIZERS "Enable ASan/UBSan on host builds" ON)

add_library(hand_v1_core STATIC
  src/hand_v1_core.cpp
  src/hal_stm32g030_stub.cpp
)
target_include_directories(hand_v1_core PUBLIC src)
target_compile_options(hand_v1_core PRIVATE -Wall -Wextra -Werror -Wshadow)

add_executable(test_hand_v1 tests/test_hand_v1.cpp)
target_link_libraries(test_hand_v1 PRIVATE hand_v1_core)
target_compile_options(test_hand_v1 PRIVATE -Wall -Wextra -Werror -Wshadow)

if(RWC_HAND_V1_SANITIZERS)
  target_compile_options(hand_v1_core PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer)
  target_compile_options(test_hand_v1 PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer)
  target_link_options(test_hand_v1 PRIVATE -fsanitize=address,undefined)
endif()

enable_testing()
add_test(NAME hand_v1_unit_tests COMMAND test_hand_v1)
