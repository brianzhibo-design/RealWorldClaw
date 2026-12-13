idf_component_register(
  SRCS "../board/main_face.cpp" "../board/view_lvgl.cpp" "../src/face_proto.cpp"
  INCLUDE_DIRS "../src" "../board"
  REQUIRES driver esp_lcd nvs_flash esp_hw_support)
target_compile_options(${COMPONENT_LIB} PRIVATE -Wall -Wextra)
