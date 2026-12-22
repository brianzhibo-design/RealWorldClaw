idf_component_register(
  SRCS "../board/main_esp32.cpp" "../board/hal_esp32.cpp"
       "../src/core.cpp" "../src/mpack.cpp" "../src/proto.cpp" "../src/sts.cpp" "../src/guard.cpp"
  INCLUDE_DIRS "../src" "../board"
  REQUIRES driver esp_timer esp_adc)
target_compile_options(${COMPONENT_LIB} PRIVATE -Wall -Wextra)
