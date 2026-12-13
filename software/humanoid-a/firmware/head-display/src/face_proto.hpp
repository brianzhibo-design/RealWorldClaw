// 面部屏协议（RWC-H1A-PR-001 第 8 节）：一行一个 JSON 对象，UTF-8，\n 结尾。和画面无关的部分都在这里，电脑上可测。
#pragma once
#include <cstddef>
#include <cstdint>

namespace face {

constexpr size_t MAX_LINE = 1024;
constexpr size_t MAX_TEXT_CP = 64;      // 文字最多 64 个字
constexpr size_t MAX_QR = 256;
extern const char* const EXPRESSIONS[9];

// 画面层（屏上是 LVGL；测试里是记录器）
struct View {
  virtual ~View() = default;
  virtual void expression(int idx) = 0;                       // EXPRESSIONS 的下标
  virtual void text(const char* utf8, uint32_t seconds) = 0;
  virtual void code(const char* digits, uint32_t seconds) = 0;
  virtual void qr(const char* data, uint32_t seconds) = 0;
  virtual void clear() = 0;
  virtual void bright(float v) = 0;                            // 0..1
  virtual bool save_face(const char* f) = 0;                  // 记住面型号（NVS），F0–F3
  virtual const char* saved_face() = 0;                       // 没设过返回空串
};

class Proto {
 public:
  explicit Proto(View& v) : v_(v) {}
  // 喂收到的字节；每处理完一行，把回复（含 \n）交给 reply。
  template <class F>
  void feed(const uint8_t* d, size_t n, F&& reply) {
    for (size_t i = 0; i < n; ++i) {
      uint8_t c = d[i];
      if (c == '\n') {
        if (overflow_) handle_overflow(reply);
        else if (len_) { buf_[len_] = 0; char out[256]; size_t m = line(buf_, len_, out, sizeof(out)); if (m) reply(out, m); }
        len_ = 0;
        overflow_ = false;
      } else if (c == '\r') {
        continue;
      } else if (len_ < MAX_LINE) {
        buf_[len_++] = static_cast<char>(c);
      } else {
        overflow_ = true;
      }
    }
  }
  // 处理一行，回复写进 out（含 \n），返回长度
  size_t line(const char* s, size_t n, char* out, size_t cap);
  uint32_t errors() const { return errors_; }

 private:
  template <class F>
  void handle_overflow(F&& reply) {
    ++errors_;
    static const char e[] = "{\"err\":\"line too long\"}\n";
    reply(e, sizeof(e) - 1);
  }
  View& v_;
  char buf_[MAX_LINE + 1];
  size_t len_ = 0;
  bool overflow_ = false;
  uint32_t errors_ = 0;
};

// ---- 面型号（RWC-H1A-FH-001 第 2 节）：决定屏上能看见的矩形，以及显示不显示二维码
// F0 标准面罩、F2 隐私面：只露中间一条（屏面在面罩 PC 后约 22.5 mm，正对着看露出中心 ±14 mm，斜看会被挡，内容放在 ±56 像素内；
//   {8,64,304,112} 上下斜 6° 以内整块看得见，左右斜到 45° 也看得见）
// F1 全屏面：横带加中间大窗，{8,18,304,176} 上下斜 6°、左右斜 8° 以内整块看得见（中间横带那几行左右能到 45°）；
// F3 开放面：没有面罩，整屏（留 6 像素边）。几何依据：RWC-H1A-FH-001 第 3 节
struct Rect { int x, y, w, h; };
Rect safe_area(const char* face);        // 没设过面型号按 F0
bool shows_qr(const char* face);         // 只有 F1、F3 显示二维码（一条窄窗里二维码太小、隔着面罩扫不可靠）

// ---- 排版：纯计算（屏上 LVGL 照着摆），电脑上测：显示的块都在安全区里、互不重叠
constexpr int CODE_DIGIT_W = 31;         // Montserrat 48 号数字的宽（含字距前），偏大取
constexpr int CODE_GAP = 4;              // 字距
constexpr int CODE_LINE_H = 52;
constexpr int CAP_W = 52, CAP_H = 20;    // “配对码”三个字
constexpr int TEXT_H = 22;               // 16 号中文一行
struct Box { int x = 0, y = 0, w = 0, h = 0; bool on = false; };
struct Layout {
  bool strip = true;                     // 只露一条的面
  Box eyes;                              // 眼睛连同表情动效（往上看、嘴、呼吸环、z z）占的地方
  int ecx = 160, ecy = 120, ew = 56, eh = 68, edx = 60;   // 两眼中心 ecx±edx，每只 ew×eh
  Box text;
  int text_lines = 1;
  bool text_scroll = true;               // 一行放不下就滚动；否则换行（最多两行）
  Box cap, code;                         // “配对码”字样、数字
  int code_lines = 1, code_per_line = 6; // 放不下一行就拆两行（482 / 913）
  Box qr;
};
// text：有没有字；code_digits：配对码位数（0 = 不显示）；qr：要不要显示二维码（面不支持就不显示）
// 配对码或二维码在屏上时眼睛让位，字（配对时是证书指纹）始终留一行在最下面。
Layout layout(const char* face, bool text, int code_digits, bool qr);
inline int code_width(int digits) { return digits > 0 ? digits * CODE_DIGIT_W + (digits - 1) * CODE_GAP : 0; }

// 小工具（测试也用）
size_t utf8_cut(const char* s, size_t max_cp);   // 前 max_cp 个字的字节数（不切半个字）
bool utf8_valid(const char* s, size_t n);
}  // namespace face
