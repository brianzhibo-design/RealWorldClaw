// 面部屏画面（LVGL 9 + esp_lvgl_port 2）。屏：微雪 ESP32-S3-Touch-LCD-2.8，在头里横装，逻辑分辨率 320×240。
// 能看见的区域随面型号变（face::safe_area）：F0 标准面罩、F2 隐私面只露中间一条（112 像素高）；F1 全屏面露 304×176；
// F3 开放面整屏。每块放哪儿由 face::layout 算（纯计算，电脑上测过不出界、不重叠），这里只照着摆。
#pragma once
#include "face_proto.hpp"
#include "lvgl.h"

class LvglView : public face::View {
 public:
  void begin();                         // 建画面（在 lvgl_port_add_disp 之后调用）
  void expression(int idx) override;
  void text(const char* utf8, uint32_t seconds) override;
  void code(const char* digits, uint32_t seconds) override;
  void qr(const char* data, uint32_t seconds) override;
  void clear() override;
  void bright(float v) override;
  bool save_face(const char* f) override;
  const char* saved_face() override;

 private:
  void apply(int idx);                  // 以下都要在拿着 LVGL 锁时调用
  void relayout();
  bool showing(lv_obj_t* o) const;
  static void blink_cb(lv_timer_t* t);
  static void expire_cb(lv_timer_t* t);
  void arm_expire(lv_timer_t*& t, uint32_t seconds);
  lv_obj_t* eye_[2] = {nullptr, nullptr};
  lv_obj_t* mouth_ = nullptr;           // 弧：笑、难过（只在整屏可见的面上画）
  lv_obj_t* bar_ = nullptr;             // 说话时的嘴（上下动）/ 惊讶时的圆嘴
  lv_obj_t* ring_ = nullptr;            // 在听：呼吸环
  lv_obj_t* zz_ = nullptr;              // 睡觉
  lv_obj_t* text_ = nullptr;
  lv_obj_t* code_ = nullptr;
  lv_obj_t* code_cap_ = nullptr;
  lv_obj_t* qr_ = nullptr;
  lv_timer_t* blink_ = nullptr;
  lv_timer_t* t_text_ = nullptr;
  lv_timer_t* t_code_ = nullptr;
  lv_timer_t* t_qr_ = nullptr;
  int expr_ = 0;
  // 当前排版（relayout 算）
  int ecx_ = 160, ecy_ = 120, edx_ = 56, ew_ = 56, eh_ = 68;
  bool strip_ = true;
  char face_[4] = "";
  char digits_[9] = "";                 // 配对码（拆两行显示时要重排）
  char shown_[12] = "";
};
