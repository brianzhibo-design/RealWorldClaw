// 面部屏协议对照：喂上位机真正发出的字节，检查屏执行的动作和回复。
#include <cstdio>
#include <cstring>
#include <string>

#include "../src/face_proto.hpp"
#include "face_vectors.hpp"

namespace {
struct Rec : face::View {
  std::string log, saved;
  void expression(int i) override { log = "expr|" + std::to_string(i); }
  void text(const char* s, uint32_t sec) override { log = std::string("text|") + s + "|" + std::to_string(sec); }
  void code(const char* s, uint32_t sec) override { log = std::string("code|") + s + "|" + std::to_string(sec); }
  void qr(const char* s, uint32_t sec) override { log = std::string("qr|") + s + "|" + std::to_string(sec); }
  void clear() override { log = "clear"; }
  void bright(float v) override { char t[32]; std::snprintf(t, sizeof(t), "bright|%.2f", static_cast<double>(v)); log = t; }
  bool save_face(const char* f) override { saved = f; log = std::string("save_face|") + f; return true; }
  const char* saved_face() override { return saved.c_str(); }
};
}  // namespace

// 排版：每种面 × 有没有字 × 配对码几位 × 要不要二维码，显示的块都在安全区里、互不重叠，该显示的都显示了
int check_layouts() {
  const char* faces[] = {"", "F0", "F1", "F2", "F3"};
  int fails = 0, n = 0;
  for (const char* f : faces)
    for (int t = 0; t < 2; ++t)
      for (int d : {0, 4, 6, 8})
        for (int q = 0; q < 2; ++q) {
          ++n;
          face::Layout L = face::layout(f, t != 0, d, q != 0);
          face::Rect s = face::safe_area(f);
          const face::Box* bs[] = {&L.eyes, &L.text, &L.cap, &L.code, &L.qr};
          const char* nm[] = {"eyes", "text", "cap", "code", "qr"};
          std::string why;
          for (int i = 0; i < 5; ++i) {
            const face::Box& b = *bs[i];
            if (b.on && (b.x < s.x || b.y < s.y || b.x + b.w > s.x + s.w || b.y + b.h > s.y + s.h || b.w <= 0 || b.h <= 0))
              why += std::string(" ") + nm[i] + "出界";
            for (int j = i + 1; j < 5; ++j) {
              const face::Box& c = *bs[j];
              if (b.on && c.on && b.x < c.x + c.w && c.x < b.x + b.w && b.y < c.y + c.h && c.y < b.y + b.h)
                why += std::string(" ") + nm[i] + "压" + nm[j];
            }
          }
          bool qr_ok = q && face::shows_qr(f);
          if (t && !L.text.on) why += " 字没显示（配对时就看不到指纹）";
          if (d && !(L.code.on && L.cap.on)) why += " 配对码没显示";
          if (d && (L.code_lines * L.code_per_line < d || L.code.w < face::code_width(L.code_per_line))) why += " 配对码放不下";
          if (qr_ok != L.qr.on) why += " 二维码该显示不显示";
          if (L.qr.on && L.qr.w < 100) why += " 二维码太小";
          if (!d && !qr_ok && !L.eyes.on) why += " 眼睛没了";
          if (L.eyes.on && (L.ecx - L.edx - L.ew / 2 < L.eyes.x || L.ecx + L.edx + L.ew / 2 > L.eyes.x + L.eyes.w ||
                            L.ecy - L.eh / 2 - 12 < L.eyes.y)) why += " 眼睛出了自己的框";
          if (!why.empty()) {
            ++fails;
            std::printf("FAIL 排版 面=%s 字=%d 码=%d 二维码=%d：%s\n", f[0] ? f : "未设", t, d, q, why.c_str());
          }
        }
  std::printf("排版检查 %d 种，失败 %d 种\n", n, fails);
  return fails;
}

int main() {
  int lay = check_layouts();
  Rec v;
  face::Proto p(v);
  int fails = 0;
  size_t n = sizeof(FACE_VECS) / sizeof(FACE_VECS[0]);
  for (size_t i = 0; i < n; ++i) {
    const FaceVec& c = FACE_VECS[i];
    v.log.clear();
    std::string reply;
    // 分两半喂，检查跨包拼行
    size_t half = c.n / 2;
    p.feed(reinterpret_cast<const uint8_t*>(c.line), half, [&](const char* s, size_t m) { reply.append(s, m); });
    p.feed(reinterpret_cast<const uint8_t*>(c.line) + half, c.n - half, [&](const char* s, size_t m) { reply.append(s, m); });
    bool ok = v.log == c.expect && reply.compare(0, std::strlen(c.reply), c.reply) == 0 && !reply.empty() && reply.back() == '\n';
    if (!ok) {
      ++fails;
      std::printf("FAIL #%zu\n  期望动作 [%s] 实际 [%s]\n  期望回复开头 [%s] 实际 [%s]\n", i, c.expect, v.log.c_str(), c.reply, reply.c_str());
    }
  }
  std::printf("面部屏协议对照 %zu 条，失败 %d 条（协议错误计数 %u）\n", n, fails, p.errors());
  return (fails || lay) ? 1 : 0;
}
