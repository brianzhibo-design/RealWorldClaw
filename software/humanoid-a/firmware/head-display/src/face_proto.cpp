#include "face_proto.hpp"

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

namespace face {
const char* const EXPRESSIONS[9] = {"neutral", "happy", "thinking", "surprised", "sad",
                                    "listening", "speaking", "sleep", "error"};
namespace {
constexpr const char* FW = "0.2.0";       // 0.2：caps、安全区随面型号；不支持二维码的面拒收 qr

// ---- 只认平铺对象 {"k": 字符串/数/布尔/null, ...}；嵌套的值跳过不用
struct Field { char key[16]; char str[MAX_LINE + 1]; double num; bool is_str, is_num, is_bool, b; };

struct Parser {
  const char* p;
  const char* e;
  void ws() { while (p < e && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) ++p; }
  bool lit(const char* w) {
    size_t n = std::strlen(w);
    if (static_cast<size_t>(e - p) < n || std::strncmp(p, w, n)) return false;
    p += n;
    return true;
  }
  static void put_utf8(char*& o, const char* oe, uint32_t cp, bool& ok) {
    char t[4];
    int k;
    if (cp < 0x80) { t[0] = static_cast<char>(cp); k = 1; }
    else if (cp < 0x800) { t[0] = static_cast<char>(0xC0 | (cp >> 6)); t[1] = static_cast<char>(0x80 | (cp & 0x3F)); k = 2; }
    else if (cp < 0x10000) {
      t[0] = static_cast<char>(0xE0 | (cp >> 12)); t[1] = static_cast<char>(0x80 | ((cp >> 6) & 0x3F));
      t[2] = static_cast<char>(0x80 | (cp & 0x3F)); k = 3;
    } else {
      t[0] = static_cast<char>(0xF0 | (cp >> 18)); t[1] = static_cast<char>(0x80 | ((cp >> 12) & 0x3F));
      t[2] = static_cast<char>(0x80 | ((cp >> 6) & 0x3F)); t[3] = static_cast<char>(0x80 | (cp & 0x3F)); k = 4;
    }
    if (oe - o < k) { ok = false; return; }
    std::memcpy(o, t, static_cast<size_t>(k));
    o += k;
  }
  bool hex4(uint32_t& v) {
    if (e - p < 4) return false;
    v = 0;
    for (int k = 0; k < 4; ++k) {
      char c = *p++;
      v <<= 4;
      if (c >= '0' && c <= '9') v |= static_cast<uint32_t>(c - '0');
      else if (c >= 'a' && c <= 'f') v |= static_cast<uint32_t>(c - 'a' + 10);
      else if (c >= 'A' && c <= 'F') v |= static_cast<uint32_t>(c - 'A' + 10);
      else return false;
    }
    return true;
  }
  bool string(char* out, size_t cap) {          // 解码到 out（以 0 结尾）；out 为空时只跳过
    if (p >= e || *p != '"') return false;
    ++p;
    char* o = out;
    const char* oe = out ? out + cap - 1 : nullptr;
    bool ok = true;
    while (p < e && *p != '"') {
      char c = *p++;
      if (static_cast<unsigned char>(c) < 0x20) return false;
      if (c != '\\') {
        if (out) { if (o < oe) *o++ = c; else ok = false; }
        continue;
      }
      if (p >= e) return false;
      char x = *p++;
      uint32_t cp = 0;
      switch (x) {
        case '"': cp = '"'; break;
        case '\\': cp = '\\'; break;
        case '/': cp = '/'; break;
        case 'b': cp = 8; break;
        case 'f': cp = 12; break;
        case 'n': cp = 10; break;
        case 'r': cp = 13; break;
        case 't': cp = 9; break;
        case 'u': {
          if (!hex4(cp)) return false;
          if (cp >= 0xD800 && cp <= 0xDBFF) {                 // 代理对
            uint32_t lo;
            if (!lit("\\u") || !hex4(lo) || lo < 0xDC00 || lo > 0xDFFF) return false;
            cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
          } else if (cp >= 0xDC00 && cp <= 0xDFFF) {
            return false;
          }
          break;
        }
        default: return false;
      }
      if (out) put_utf8(o, oe, cp, ok);
    }
    if (p >= e) return false;
    ++p;
    if (out) *o = 0;
    return ok;
  }
  bool number(double& v) {
    const char* s = p;
    if (p < e && *p == '-') ++p;
    if (p >= e || !(*p >= '0' && *p <= '9')) return false;
    while (p < e && ((*p >= '0' && *p <= '9') || *p == '.' || *p == 'e' || *p == 'E' || *p == '+' || *p == '-')) ++p;
    char t[40];
    size_t n = static_cast<size_t>(p - s);
    if (n >= sizeof(t)) return false;
    std::memcpy(t, s, n);
    t[n] = 0;
    char* end;
    v = std::strtod(t, &end);
    return end == t + n && std::isfinite(v);
  }
  bool skip_value(int depth) {                   // 跳过嵌套的数组、对象
    ws();
    if (p >= e || depth > 8) return false;
    if (*p == '"') return string(nullptr, 0);
    if (*p == '{' || *p == '[') {
      char close = *p == '{' ? '}' : ']';
      bool obj = *p == '{';
      ++p;
      ws();
      if (p < e && *p == close) { ++p; return true; }
      for (;;) {
        if (obj) { ws(); if (!string(nullptr, 0)) return false; ws(); if (p >= e || *p++ != ':') return false; }
        if (!skip_value(depth + 1)) return false;
        ws();
        if (p < e && *p == ',') { ++p; continue; }
        if (p < e && *p == close) { ++p; return true; }
        return false;
      }
    }
    double d;
    return lit("true") || lit("false") || lit("null") || number(d);
  }
};

const Field* find(const Field* f, int n, const char* k) {
  for (int i = 0; i < n; ++i)
    if (!std::strcmp(f[i].key, k)) return &f[i];
  return nullptr;
}

uint32_t secs(const Field* f, int n, uint32_t def) {
  const Field* s = find(f, n, "s");
  if (!s || !s->is_num) return def;
  double v = s->num < 1 ? 1 : (s->num > 600 ? 600 : s->num);
  return static_cast<uint32_t>(v + 0.5);
}

size_t say(char* out, size_t cap, const char* body) {
  int k = std::snprintf(out, cap, "%s\n", body);
  return k > 0 && static_cast<size_t>(k) < cap ? static_cast<size_t>(k) : 0;
}
}  // namespace

Rect safe_area(const char* f) {
  if (f && !std::strcmp(f, "F1")) return {8, 18, 304, 176};   // 上下 ±6°、左右 ±8° 斜看整块都在窗口里（见 FH-001 第 3 节）
  if (f && !std::strcmp(f, "F3")) return {6, 6, 308, 228};
  return {8, 64, 304, 112};                       // F0、F2、没设过：只用中间一条
}

bool shows_qr(const char* f) { return f && (!std::strcmp(f, "F1") || !std::strcmp(f, "F3")); }

Layout layout(const char* face, bool text, int code_digits, bool qr) {
  Layout L;
  Rect s = safe_area(face);
  L.strip = s.h < 160;
  bool cd = code_digits > 0;
  bool q = qr && shows_qr(face);
  bool pairing = cd || q;
  L.ecx = s.x + s.w / 2;
  // 字：配对或只露一条时一行（长了滚动）贴底；整屏面平时两行
  if (text) {
    L.text.on = true;
    L.text_lines = (pairing || L.strip) ? 1 : 2;
    L.text_scroll = L.text_lines == 1;
    L.text.w = s.w - 16;
    L.text.h = TEXT_H * L.text_lines;
    L.text.x = s.x + 8;
    L.text.y = s.y + s.h - L.text.h - 2;
  }
  int rh = text ? L.text.y - 4 - s.y : s.h;      // 字上面剩下的高度
  if (pairing) {
    int cx0 = s.x + 8, cw = s.w - 16;              // 配对码所在的一栏
    int per = code_digits, lines = 1;
    if (cd && q) {                                  // 二维码在左，配对码在右：先看右栏一行放不放得下
      int col1 = code_width(code_digits) + 8;
      if (col1 < CAP_W + 8) col1 = CAP_W + 8;
      if (s.w - 24 - col1 < 100) { per = (code_digits + 1) / 2; lines = 2; }
    }
    int need_w = cd ? code_width(per) + 8 : 0;
    if (need_w && need_w < CAP_W + 8) need_w = CAP_W + 8;
    if (q) {
      int qs = rh - 8;
      if (qs > 150) qs = 150;
      if (cd && s.w - 24 - need_w < qs) qs = s.w - 24 - need_w;
      L.qr = {s.x + 8, s.y + (rh - qs) / 2, qs, qs, true};
      cx0 = L.qr.x + qs + 12;
      cw = s.x + s.w - 4 - cx0;
    }
    if (cd) {
      if (!q && code_width(per) > cw) { per = (code_digits + 1) / 2; lines = 2; }
      L.code_lines = lines;
      L.code_per_line = per;
      int w = code_width(per), h = lines * CODE_LINE_H;
      int top = s.y + (rh - (CAP_H + 2 + h)) / 2;
      L.cap = {cx0 + (cw - CAP_W) / 2, top, CAP_W, CAP_H, true};
      L.code = {cx0 + (cw - w) / 2, top + CAP_H + 2, w, h, true};
    }
    return L;                                       // 配对时眼睛让位
  }
  // 眼睛：下面留表情动效的地方（整屏面、下面没字时画嘴，要多留）
  int deco = (!L.strip && !text) ? 50 : 24;
  int pref = L.strip ? (text ? 44 : 60) : (text ? 56 : 68);
  int eh = rh - 12 - deco;
  if (eh > pref) eh = pref;
  L.eh = eh;
  L.ew = eh * 56 / 68;
  L.edx = L.ew + 4;
  int block = 12 + eh + deco;
  int top = s.y + (rh - block) / 2;
  L.ecy = top + 12 + eh / 2;
  L.eyes = {s.x + 8, top, s.w - 16, block, true};
  return L;
}

size_t utf8_cut(const char* s, size_t max_cp) {
  size_t i = 0, cp = 0;
  while (s[i] && cp < max_cp) {
    unsigned char c = static_cast<unsigned char>(s[i]);
    size_t k = c < 0x80 ? 1 : (c >> 5) == 6 ? 2 : (c >> 4) == 14 ? 3 : 4;
    for (size_t j = 1; j < k; ++j)
      if (!s[i + j]) return i;
    i += k;
    ++cp;
  }
  return i;
}

bool utf8_valid(const char* s, size_t n) {
  size_t i = 0;
  while (i < n) {
    unsigned char c = static_cast<unsigned char>(s[i]);
    size_t k;
    uint32_t cp;
    if (c < 0x80) { ++i; continue; }
    if (c >= 0xC2 && c <= 0xDF) { k = 1; cp = c & 0x1Fu; }
    else if (c >= 0xE0 && c <= 0xEF) { k = 2; cp = c & 0x0Fu; }
    else if (c >= 0xF0 && c <= 0xF4) { k = 3; cp = c & 0x07u; }
    else return false;
    if (n - i <= k) return false;
    for (size_t j = 1; j <= k; ++j) {
      unsigned char d = static_cast<unsigned char>(s[i + j]);
      if ((d & 0xC0) != 0x80) return false;
      cp = (cp << 6) | (d & 0x3Fu);
    }
    if ((k == 2 && (cp < 0x800 || (cp >= 0xD800 && cp <= 0xDFFF))) || (k == 3 && (cp < 0x10000 || cp > 0x10FFFF))) return false;
    i += k + 1;
  }
  return true;
}

size_t Proto::line(const char* s, size_t n, char* out, size_t cap) {
  static Field f[6];
  int nf = 0;
  if (!utf8_valid(s, n)) { ++errors_; return say(out, cap, "{\"err\":\"not utf-8\"}"); }
  Parser ps{s, s + n};
  ps.ws();
  if (ps.p >= ps.e || *ps.p != '{') { ++errors_; return say(out, cap, "{\"err\":\"not a json object\"}"); }
  ++ps.p;
  ps.ws();
  bool ok = true;
  if (ps.p < ps.e && *ps.p == '}') ++ps.p;
  else for (;;) {
    Field tmp{};
    ps.ws();
    if (!ps.string(tmp.key, sizeof(tmp.key))) { ok = false; break; }
    ps.ws();
    if (ps.p >= ps.e || *ps.p++ != ':') { ok = false; break; }
    ps.ws();
    if (ps.p < ps.e && *ps.p == '"') {
      Field& d = nf < 6 ? f[nf] : tmp;
      std::memcpy(d.key, tmp.key, sizeof(d.key));
      if (!ps.string(d.str, sizeof(d.str))) { ok = false; break; }
      d.is_str = true; d.is_num = false; d.is_bool = false;
      if (nf < 6) ++nf;
    } else if (ps.lit("true") || ps.lit("false")) {
      Field& d = nf < 6 ? f[nf] : tmp;
      std::memcpy(d.key, tmp.key, sizeof(d.key));
      d.is_bool = true; d.is_str = false; d.is_num = false; d.b = ps.p[-1] == 'e' && ps.p[-2] == 'u';
      if (nf < 6) ++nf;
    } else if (ps.lit("null")) {
    } else if (ps.p < ps.e && (*ps.p == '-' || (*ps.p >= '0' && *ps.p <= '9'))) {
      Field& d = nf < 6 ? f[nf] : tmp;
      std::memcpy(d.key, tmp.key, sizeof(d.key));
      if (!ps.number(d.num)) { ok = false; break; }
      d.is_num = true; d.is_str = false; d.is_bool = false;
      if (nf < 6) ++nf;
    } else if (!ps.skip_value(0)) {
      ok = false;
      break;
    }
    ps.ws();
    if (ps.p < ps.e && *ps.p == ',') { ++ps.p; continue; }
    if (ps.p < ps.e && *ps.p == '}') { ++ps.p; break; }
    ok = false;
    break;
  }
  ps.ws();
  if (!ok || ps.p != ps.e) { ++errors_; return say(out, cap, "{\"err\":\"bad json\"}"); }
  const Field* c = find(f, nf, "cmd");
  if (!c || !c->is_str) { ++errors_; return say(out, cap, "{\"err\":\"no cmd\"}"); }
  const char* cmd = c->str;
  if (!std::strcmp(cmd, "hello")) {
    const char* fc = v_.saved_face();
    char extra[32] = "";
    if (fc && fc[0]) std::snprintf(extra, sizeof(extra), ",\"face\":\"%s\"", fc);
    Rect sa = safe_area(fc);
    int k = std::snprintf(out, cap,
                          "{\"hello\":\"rwc-face\"%s,\"w\":320,\"h\":240,\"caps\":%s,\"safe\":[%d,%d,%d,%d],\"fw\":\"%s\"}\n",
                          extra, shows_qr(fc) ? "[\"qr\",\"text\"]" : "[\"text\"]", sa.x, sa.y, sa.w, sa.h, FW);
    return k > 0 && static_cast<size_t>(k) < cap ? static_cast<size_t>(k) : 0;
  }
  if (!std::strcmp(cmd, "expr")) {
    const Field* nm = find(f, nf, "name");
    for (int i = 0; nm && nm->is_str && i < 9; ++i)
      if (!std::strcmp(nm->str, EXPRESSIONS[i])) { v_.expression(i); return say(out, cap, "{\"ok\":true}"); }
    ++errors_;
    return say(out, cap, "{\"err\":\"unknown expression\"}");
  }
  if (!std::strcmp(cmd, "text")) {
    const Field* t = find(f, nf, "text");
    if (!t || !t->is_str) { ++errors_; return say(out, cap, "{\"err\":\"text missing\"}"); }
    static char tx[MAX_TEXT_CP * 4 + 1];
    size_t m = utf8_cut(t->str, MAX_TEXT_CP);
    std::memcpy(tx, t->str, m);
    tx[m] = 0;
    v_.text(tx, secs(f, nf, 5));
    return say(out, cap, "{\"ok\":true}");
  }
  if (!std::strcmp(cmd, "code")) {
    const Field* t = find(f, nf, "code");
    size_t m = t && t->is_str ? std::strlen(t->str) : 0;
    bool digits = m >= 4 && m <= 8;
    for (size_t i = 0; digits && i < m; ++i) digits = t->str[i] >= '0' && t->str[i] <= '9';
    if (!digits) { ++errors_; return say(out, cap, "{\"err\":\"code must be 4-8 digits\"}"); }
    v_.code(t->str, secs(f, nf, 120));
    return say(out, cap, "{\"ok\":true}");
  }
  if (!std::strcmp(cmd, "qr")) {
    const Field* t = find(f, nf, "data");
    if (!t || !t->is_str || !t->str[0] || std::strlen(t->str) > MAX_QR) { ++errors_; return say(out, cap, "{\"err\":\"qr data 1-256 bytes\"}"); }
    if (!shows_qr(v_.saved_face())) { ++errors_; return say(out, cap, "{\"err\":\"no qr on this face (F0/F2 strip)\"}"); }
    v_.qr(t->str, secs(f, nf, 120));
    return say(out, cap, "{\"ok\":true}");
  }
  if (!std::strcmp(cmd, "clear")) { v_.clear(); return say(out, cap, "{\"ok\":true}"); }
  if (!std::strcmp(cmd, "bright")) {
    const Field* t = find(f, nf, "v");
    if (!t || !t->is_num) { ++errors_; return say(out, cap, "{\"err\":\"v missing\"}"); }
    v_.bright(static_cast<float>(t->num < 0.05 ? 0.05 : (t->num > 1 ? 1 : t->num)));   // 不让全黑：黑屏像死机
    return say(out, cap, "{\"ok\":true}");
  }
  if (!std::strcmp(cmd, "set_face")) {
    const Field* t = find(f, nf, "face");
    if (!t || !t->is_str || std::strlen(t->str) != 2 || t->str[0] != 'F' || t->str[1] < '0' || t->str[1] > '3') {
      ++errors_;
      return say(out, cap, "{\"err\":\"face must be F0-F3\"}");
    }
    return say(out, cap, v_.save_face(t->str) ? "{\"ok\":true}" : "{\"err\":\"nvs write failed\"}");
  }
  ++errors_;
  return say(out, cap, "{\"err\":\"unknown cmd\"}");
}
}  // namespace face
