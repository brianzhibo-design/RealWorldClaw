// 面部屏画面：一对“眼”（发光圆角块）+ 嘴 + 文字区。表情只用形状和动效表达，不画写实五官。
// 逻辑分辨率 320×240（屏横装）。屏面在面罩后面约 22.5 mm：正对着看时 F0 的窗口露出屏中间约 ±14 mm，
// 斜着看会被窗口上下沿挡住，所以重要内容放在 ±10 mm（±56 像素）以内（见 RWC-H1A-FH-001 第 2 节）。
// 未上屏验证：颜色顺序、方向、背光极性在首台核对（PR-001 附录 C）。
#include "view_lvgl.hpp"

#include <cstdio>
#include <cstring>
#include <initializer_list>

#include "driver/ledc.h"
#include "esp_lvgl_port.h"
#include "esp_random.h"
#include "nvs.h"

#if defined(LV_FONT_SOURCE_HAN_SANS_SC_16_CJK) && LV_FONT_SOURCE_HAN_SANS_SC_16_CJK
#define CJK_FONT lv_font_source_han_sans_sc_16_cjk
#else
#define CJK_FONT lv_font_simsun_16_cjk          // 约 1000 个常用汉字；生僻字显示成方框
#endif

namespace {
constexpr uint32_t GLOW = 0x9BE8FF;             // 眼睛的冷光色
constexpr uint32_t WARN = 0xFF6B4A;             // 出错
constexpr int BL_PIN = 5;

void anim_h(void* o, int32_t v) {               // 改高度，保持中心不动（眨眼、说话）
  auto* ob = static_cast<lv_obj_t*>(o);
  int32_t cy = lv_obj_get_y(ob) + lv_obj_get_height(ob) / 2;
  lv_obj_set_height(ob, v);
  lv_obj_set_y(ob, cy - v / 2);
}
void anim_opa(void* o, int32_t v) { lv_obj_set_style_opa(static_cast<lv_obj_t*>(o), static_cast<lv_opa_t>(v), 0); }

lv_obj_t* block(lv_obj_t* parent) {
  lv_obj_t* o = lv_obj_create(parent);
  lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_remove_flag(o, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_set_style_border_width(o, 0, 0);
  lv_obj_set_style_pad_all(o, 0, 0);
  lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
  lv_obj_set_style_bg_color(o, lv_color_hex(GLOW), 0);
  lv_obj_set_style_shadow_width(o, 18, 0);       // 一圈柔光
  lv_obj_set_style_shadow_color(o, lv_color_hex(GLOW), 0);
  lv_obj_set_style_shadow_opa(o, LV_OPA_40, 0);
  return o;
}

lv_obj_t* arc(lv_obj_t* parent, int width) {
  lv_obj_t* a = lv_arc_create(parent);
  lv_obj_remove_flag(a, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_remove_style(a, nullptr, LV_PART_KNOB);
  lv_obj_set_style_arc_opa(a, LV_OPA_TRANSP, LV_PART_MAIN);
  lv_obj_set_style_arc_width(a, width, LV_PART_INDICATOR);
  lv_obj_set_style_arc_color(a, lv_color_hex(GLOW), LV_PART_INDICATOR);
  lv_obj_set_style_arc_rounded(a, true, LV_PART_INDICATOR);
  return a;
}

void place(lv_obj_t* o, int cx, int cy, int w, int h) {   // 以中心定位
  lv_obj_set_size(o, w, h);
  lv_obj_set_pos(o, cx - w / 2, cy - h / 2);
}

void show(lv_obj_t* o, bool on) {
  if (on) lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN);
  else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
}
}  // namespace

bool LvglView::showing(lv_obj_t* o) const { return o && !lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN); }

void LvglView::begin() {
  // 背光：LEDC 5 kHz 10 位（极性按高 = 亮，首台核对）
  ledc_timer_config_t tc = {};
  tc.speed_mode = LEDC_LOW_SPEED_MODE;
  tc.duty_resolution = LEDC_TIMER_10_BIT;
  tc.timer_num = LEDC_TIMER_0;
  tc.freq_hz = 5000;
  tc.clk_cfg = LEDC_AUTO_CLK;
  ledc_timer_config(&tc);
  ledc_channel_config_t cc = {};
  cc.gpio_num = BL_PIN;
  cc.speed_mode = LEDC_LOW_SPEED_MODE;
  cc.channel = LEDC_CHANNEL_0;
  cc.timer_sel = LEDC_TIMER_0;
  cc.duty = 800;
  ledc_channel_config(&cc);
  nvs_handle_t h;                               // 记住的面型号
  if (nvs_open("rwc", NVS_READONLY, &h) == ESP_OK) {
    size_t n = sizeof(face_);
    if (nvs_get_str(h, "face", face_, &n) != ESP_OK) face_[0] = 0;
    nvs_close(h);
  }
  lvgl_port_lock(0);
  lv_obj_t* scr = lv_screen_active();
  lv_obj_set_style_bg_color(scr, lv_color_black(), 0);
  lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);
  for (auto& e : eye_) e = block(scr);
  mouth_ = arc(scr, 6);
  bar_ = block(scr);
  ring_ = arc(scr, 4);
  lv_arc_set_bg_angles(ring_, 0, 360);
  lv_arc_set_angles(ring_, 0, 360);
  zz_ = lv_label_create(scr);
  lv_label_set_text(zz_, "z z");
  lv_obj_set_style_text_color(zz_, lv_color_hex(GLOW), 0);
  lv_obj_set_style_text_font(zz_, &lv_font_montserrat_24, 0);
  text_ = lv_label_create(scr);
  lv_obj_set_style_text_font(text_, &CJK_FONT, 0);
  lv_obj_set_style_text_color(text_, lv_color_white(), 0);
  lv_obj_set_style_text_align(text_, LV_TEXT_ALIGN_CENTER, 0);
  lv_label_set_text(text_, "");
  code_cap_ = lv_label_create(scr);
  lv_obj_set_style_text_font(code_cap_, &CJK_FONT, 0);
  lv_obj_set_style_text_color(code_cap_, lv_color_hex(GLOW), 0);
  lv_label_set_text(code_cap_, "配对码");
  code_ = lv_label_create(scr);
  lv_obj_set_style_text_font(code_, &lv_font_montserrat_48, 0);
  lv_obj_set_style_text_color(code_, lv_color_white(), 0);
  lv_obj_set_style_text_letter_space(code_, 4, 0);
  qr_ = lv_qrcode_create(scr);
  lv_qrcode_set_dark_color(qr_, lv_color_black());
  lv_qrcode_set_light_color(qr_, lv_color_white());
  lv_obj_set_style_border_color(qr_, lv_color_white(), 0);   // 白边（静区），手机好扫
  for (lv_obj_t* o : {code_, code_cap_, qr_}) show(o, false);
  blink_ = lv_timer_create(blink_cb, 4000, this);
  relayout();
  lvgl_port_unlock();
}

// 按面型号和正在显示的内容排版（face::layout）：
//   配对（配对码、二维码在屏上）：眼睛让位；配对码上面写“配对码”；二维码只在 F1、F3 上、放左边；
//     最下面一行始终留给字（配对时是证书指纹，让人核对连上的是这台）。
//   平时：眼睛在上，字在下（只露一条的面一行滚动，整屏面最多两行）。
void LvglView::relayout() {
  bool txt = lv_label_get_text(text_)[0] != 0;
  bool cd = digits_[0] != 0 && showing(code_), q = showing(qr_);
  face::Layout L = face::layout(face_, txt, cd ? static_cast<int>(std::strlen(digits_)) : 0, q);
  strip_ = L.strip;
  ecx_ = L.ecx; ecy_ = L.ecy; ew_ = L.ew; eh_ = L.eh; edx_ = L.edx;
  for (auto* e : eye_) show(e, L.eyes.on);
  lv_label_set_long_mode(text_, L.text_scroll ? LV_LABEL_LONG_SCROLL_CIRCULAR : LV_LABEL_LONG_WRAP);
  lv_obj_set_width(text_, L.text.w);
  lv_obj_set_pos(text_, L.text.x, L.text.y);
  show(text_, L.text.on);
  if (q && !L.qr.on) show(qr_, false);                              // 换成了不显示二维码的面
  if (L.qr.on) {
    lv_qrcode_set_size(qr_, L.qr.w - 8);
    lv_obj_set_style_border_width(qr_, 4, 0);
    lv_obj_set_pos(qr_, L.qr.x, L.qr.y);
  }
  if (L.code.on) {
    char t[12];                                                      // 一行放不下就拆两行：482 / 913
    int n = static_cast<int>(std::strlen(digits_)), per = L.code_per_line;
    if (L.code_lines == 2 && per < n) std::snprintf(t, sizeof(t), "%.*s\n%s", per, digits_, digits_ + per);
    else std::snprintf(t, sizeof(t), "%s", digits_);
    if (std::strcmp(t, shown_)) { lv_label_set_text(code_, t); std::snprintf(shown_, sizeof(shown_), "%s", t); }
    lv_obj_set_style_text_align(code_, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_width(code_, L.code.w);
    lv_obj_set_pos(code_, L.code.x, L.code.y);
    lv_obj_set_pos(code_cap_, L.cap.x, L.cap.y);
  }
  apply(expr_);
}

void LvglView::apply(int idx) {
  expr_ = idx;
  for (auto* e : eye_) lv_anim_delete(e, anim_h);                  // 正在眨眼也停下，按新表情摆
  lv_anim_delete(bar_, anim_h);
  lv_anim_delete(ring_, anim_opa);
  bool err = idx == 8;
  int k100 = eh_ * 100 / 68;                                        // 缩放（百分比）
  auto K = [k100](int v) { return v * k100 / 100; };
  for (int i = 0; i < 2; ++i) {
    lv_obj_set_style_bg_color(eye_[i], lv_color_hex(err ? WARN : GLOW), 0);
    lv_obj_set_style_shadow_color(eye_[i], lv_color_hex(err ? WARN : GLOW), 0);
    int w = ew_, h = eh_, dx = 0, dy = 0;
    switch (idx) {
      case 1: h = K(18); break;                         // 开心：眯成两道
      case 2: w = K(48); h = K(56); dx = K(12); dy = -K(10); break;   // 想：往右上看
      case 3: w = K(64); h = K(64); break;              // 惊讶：睁圆
      case 4: h = K(40); dy = K(10); break;             // 难过：耷拉
      case 7: h = 6; dy = K(14); break;                 // 睡：闭成线
      case 8: w = K(60); h = K(12); break;              // 出错：红色横条
      default: break;
    }
    lv_obj_set_style_radius(eye_[i], (w < h ? w : h) / 2, 0);
    place(eye_[i], ecx_ + (i ? edx_ : -edx_) + dx, ecy_ + dy, w, h);
  }
  bool eyes = showing(eye_[0]);
  int below = ecy_ + eh_ / 2;                                        // 眼睛下沿
  bool room = !strip_ && !showing(text_) && !showing(code_);         // 整屏面、下面没东西时才画嘴
  show(mouth_, eyes && room && (idx == 1 || idx == 4));
  if (idx == 1) { lv_arc_set_bg_angles(mouth_, 20, 160); lv_arc_set_angles(mouth_, 20, 160); place(mouth_, ecx_, below - 10, 90, 90); }
  if (idx == 4) { lv_arc_set_bg_angles(mouth_, 210, 330); lv_arc_set_angles(mouth_, 210, 330); place(mouth_, ecx_, below + 64, 90, 90); }
  bool small = strip_ || !room;                                      // 只露一条时嘴画小、贴着眼睛下沿
  show(bar_, eyes && (idx == 6 || idx == 3));
  if (idx == 3) { int d = small ? 12 : 20; lv_obj_set_style_radius(bar_, d / 2, 0); place(bar_, ecx_, below + (small ? 10 : 24), d, d); }
  if (idx == 6) {                                                    // 说话：嘴上下动
    lv_obj_set_style_radius(bar_, 4, 0);
    place(bar_, ecx_, below + (small ? 10 : 24), small ? 30 : 44, 8);
    lv_anim_t a;
    lv_anim_init(&a);
    lv_anim_set_var(&a, bar_);
    lv_anim_set_exec_cb(&a, anim_h);
    lv_anim_set_values(&a, 4, small ? 12 : 26);
    lv_anim_set_duration(&a, 180);
    lv_anim_set_playback_duration(&a, 180);
    lv_anim_set_repeat_count(&a, LV_ANIM_REPEAT_INFINITE);
    lv_anim_start(&a);
  }
  show(ring_, eyes && idx == 5);
  if (idx == 5) {                                                    // 在听：呼吸环
    int d = small ? 22 : 40;
    place(ring_, ecx_, below + (small ? 12 : 30), d, d);
    lv_anim_t a;
    lv_anim_init(&a);
    lv_anim_set_var(&a, ring_);
    lv_anim_set_exec_cb(&a, anim_opa);
    lv_anim_set_values(&a, 60, 255);
    lv_anim_set_duration(&a, 900);
    lv_anim_set_playback_duration(&a, 900);
    lv_anim_set_repeat_count(&a, LV_ANIM_REPEAT_INFINITE);
    lv_anim_start(&a);
  }
  show(zz_, eyes && idx == 7);
  if (idx == 7) lv_obj_set_pos(zz_, ecx_ + edx_ + ew_ / 2 + 4, ecy_ - eh_ / 2 - 4);
}

void LvglView::blink_cb(lv_timer_t* t) {             // 每 3–6 s 眨一次眼（笑、睡、出错时不眨）
  auto* v = static_cast<LvglView*>(lv_timer_get_user_data(t));
  lv_timer_set_period(t, 3000 + esp_random() % 3000);
  if (v->expr_ == 1 || v->expr_ == 7 || v->expr_ == 8 || !v->showing(v->eye_[0])) return;
  for (auto* e : v->eye_) {
    lv_anim_t a;
    lv_anim_init(&a);
    lv_anim_set_var(&a, e);
    lv_anim_set_exec_cb(&a, anim_h);
    lv_anim_set_values(&a, lv_obj_get_height(e), 6);
    lv_anim_set_duration(&a, 70);
    lv_anim_set_playback_duration(&a, 90);
    lv_anim_start(&a);
  }
}

void LvglView::expire_cb(lv_timer_t* t) {
  auto* v = static_cast<LvglView*>(lv_timer_get_user_data(t));
  if (t == v->t_text_) { lv_label_set_text(v->text_, ""); v->t_text_ = nullptr; }
  if (t == v->t_code_) { show(v->code_, false); show(v->code_cap_, false); v->digits_[0] = 0; v->t_code_ = nullptr; }
  if (t == v->t_qr_) { show(v->qr_, false); v->t_qr_ = nullptr; }
  lv_timer_delete(t);
  v->relayout();
}

void LvglView::arm_expire(lv_timer_t*& t, uint32_t seconds) {
  if (t) lv_timer_delete(t);
  t = lv_timer_create(expire_cb, seconds * 1000u, this);
  lv_timer_set_repeat_count(t, 1);
  lv_timer_set_auto_delete(t, false);
}

void LvglView::expression(int idx) {
  lvgl_port_lock(0);
  apply(idx);
  lvgl_port_unlock();
}

void LvglView::text(const char* s, uint32_t seconds) {
  lvgl_port_lock(0);
  lv_label_set_text(text_, s);
  arm_expire(t_text_, seconds);
  relayout();
  lvgl_port_unlock();
}

void LvglView::code(const char* d, uint32_t seconds) {
  lvgl_port_lock(0);
  std::snprintf(digits_, sizeof(digits_), "%s", d);
  shown_[0] = 0;
  show(code_, true);
  show(code_cap_, true);
  arm_expire(t_code_, seconds);
  relayout();
  lvgl_port_unlock();
}

void LvglView::qr(const char* data, uint32_t seconds) {
  lvgl_port_lock(0);
  lv_qrcode_update(qr_, data, static_cast<uint32_t>(std::strlen(data)));
  show(qr_, true);
  arm_expire(t_qr_, seconds);
  relayout();
  lvgl_port_unlock();
}

void LvglView::clear() {
  lvgl_port_lock(0);
  lv_label_set_text(text_, "");
  for (lv_obj_t* o : {code_, code_cap_, qr_}) show(o, false);
  digits_[0] = 0;
  for (lv_timer_t** t : {&t_text_, &t_code_, &t_qr_})
    if (*t) { lv_timer_delete(*t); *t = nullptr; }
  relayout();
  lvgl_port_unlock();
}

void LvglView::bright(float v) {
  ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, static_cast<uint32_t>(v * 1023.0f));
  ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
}

bool LvglView::save_face(const char* f) {
  nvs_handle_t h;
  if (nvs_open("rwc", NVS_READWRITE, &h) != ESP_OK) return false;
  bool ok = nvs_set_str(h, "face", f) == ESP_OK && nvs_commit(h) == ESP_OK;
  nvs_close(h);
  if (ok) {
    std::strncpy(face_, f, sizeof(face_) - 1);
    face_[sizeof(face_) - 1] = 0;
    lvgl_port_lock(0);
    relayout();                                                      // 换了面，按新窗口重排
    lvgl_port_unlock();
  }
  return ok;
}

const char* LvglView::saved_face() { return face_; }
