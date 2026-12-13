#include "mpack.hpp"

#include <cstring>

namespace mp {
namespace {
// 严格 UTF-8（和 Python bytes.decode("utf-8") 一样：拒绝过长编码、代理区、超过 U+10FFFF）
bool utf8_ok(const uint8_t* p, uint32_t n) {
  uint32_t i = 0;
  while (i < n) {
    uint8_t c = p[i];
    if (c < 0x80) { ++i; continue; }
    uint32_t need, cp;
    if (c >= 0xC2 && c <= 0xDF) { need = 1; cp = c & 0x1Fu; }
    else if (c >= 0xE0 && c <= 0xEF) { need = 2; cp = c & 0x0Fu; }
    else if (c >= 0xF0 && c <= 0xF4) { need = 3; cp = c & 0x07u; }
    else return false;
    if (n - i <= need) return false;
    for (uint32_t k = 1; k <= need; ++k) {
      if ((p[i + k] & 0xC0) != 0x80) return false;
      cp = (cp << 6) | (p[i + k] & 0x3Fu);
    }
    if ((need == 2 && (cp < 0x800 || (cp >= 0xD800 && cp <= 0xDFFF))) || (need == 3 && (cp < 0x10000 || cp > 0x10FFFF)))
      return false;
    i += need + 1;
  }
  return true;
}
}  // namespace


int Doc::alloc(uint32_t k) {
  if (used_ + static_cast<int>(k) > CAP) return -1;
  int s = used_;
  used_ += static_cast<int>(k);
  return s;
}

uint64_t Doc::be(int bytes) {
  uint64_t v = 0;
  for (int k = 0; k < bytes; ++k) v = (v << 8) | b_[pos_++];
  return v;
}

bool Doc::parse(const uint8_t* buf, size_t len) {
  b_ = buf;
  n_ = len;
  pos_ = 0;
  used_ = 0;
  int s = alloc(1);
  if (s < 0) return false;
  if (!parse_into(s, 0)) return false;
  return pos_ == n_;
}

bool Doc::parse_into(int slot, int depth) {
  if (depth > 32 || !need(1)) return false;
  Val x;
  uint8_t c = b_[pos_++];
  uint32_t cnt = 0;
  bool is_map = false, is_arr = false;
  if (c <= 0x7F) { x.t = T::Int; x.i = c; }
  else if (c >= 0xE0) { x.t = T::Int; x.i = static_cast<int8_t>(c); }
  else if ((c & 0xE0) == 0xA0 || c == 0xD9 || c == 0xDA || c == 0xDB) {
    uint32_t n = (c & 0xE0) == 0xA0 ? (c & 0x1F) : 0;
    if (c == 0xD9) { if (!need(1)) return false; n = static_cast<uint32_t>(be(1)); }
    if (c == 0xDA) { if (!need(2)) return false; n = static_cast<uint32_t>(be(2)); }
    if (c == 0xDB) { if (!need(4)) return false; n = static_cast<uint32_t>(be(4)); }
    if (!need(n) || !utf8_ok(b_ + pos_, n)) return false;
    x.t = T::Str; x.n = n; x.p = b_ + pos_; pos_ += n;
  } else if ((c & 0xF0) == 0x90 || c == 0xDC || c == 0xDD) {
    is_arr = true;
    cnt = (c & 0xF0) == 0x90 ? (c & 0x0F) : 0;
    if (c == 0xDC) { if (!need(2)) return false; cnt = static_cast<uint32_t>(be(2)); }
    if (c == 0xDD) { if (!need(4)) return false; cnt = static_cast<uint32_t>(be(4)); }
  } else if ((c & 0xF0) == 0x80 || c == 0xDE || c == 0xDF) {
    is_map = true;
    cnt = (c & 0xF0) == 0x80 ? (c & 0x0F) : 0;
    if (c == 0xDE) { if (!need(2)) return false; cnt = static_cast<uint32_t>(be(2)); }
    if (c == 0xDF) { if (!need(4)) return false; cnt = static_cast<uint32_t>(be(4)); }
  } else {
    switch (c) {
      case 0xC0: x.t = T::Nil; break;
      case 0xC2: x.t = T::Bool; x.i = 0; break;
      case 0xC3: x.t = T::Bool; x.i = 1; break;
      case 0xCC: if (!need(1)) return false; x.t = T::Int; x.i = static_cast<int64_t>(be(1)); break;
      case 0xCD: if (!need(2)) return false; x.t = T::Int; x.i = static_cast<int64_t>(be(2)); break;
      case 0xCE: if (!need(4)) return false; x.t = T::Int; x.i = static_cast<int64_t>(be(4)); break;
      case 0xCF: if (!need(8)) return false; x.t = T::Int; x.i = static_cast<int64_t>(be(8)); break;
      case 0xD0: if (!need(1)) return false; x.t = T::Int; x.i = static_cast<int8_t>(be(1)); break;
      case 0xD1: if (!need(2)) return false; x.t = T::Int; x.i = static_cast<int16_t>(be(2)); break;
      case 0xD2: if (!need(4)) return false; x.t = T::Int; x.i = static_cast<int32_t>(be(4)); break;
      case 0xD3: if (!need(8)) return false; x.t = T::Int; x.i = static_cast<int64_t>(be(8)); break;
      case 0xCA: { if (!need(4)) return false; uint32_t u = static_cast<uint32_t>(be(4)); float f; std::memcpy(&f, &u, 4);
                   x.t = T::Float; x.f = f; break; }
      case 0xCB: { if (!need(8)) return false; uint64_t u = be(8); double d; std::memcpy(&d, &u, 8);
                   x.t = T::Float; x.f = d; break; }
      case 0xC4: case 0xC5: case 0xC6: {
        int w = c == 0xC4 ? 1 : (c == 0xC5 ? 2 : 4);
        if (!need(static_cast<size_t>(w))) return false;
        uint32_t n = static_cast<uint32_t>(be(w));
        if (!need(n)) return false;
        x.t = T::Bin; x.n = n; x.p = b_ + pos_; pos_ += n; break;
      }
      default: return false;
    }
  }
  if (is_arr || is_map) {
    uint32_t slots = is_map ? cnt * 2 : cnt;
    int first = alloc(slots);
    if (first < 0) return false;
    x.t = is_map ? T::Map : T::Arr;
    x.n = cnt;
    x.first = static_cast<uint32_t>(first);
    v_[slot] = x;
    for (uint32_t k = 0; k < slots; ++k)
      if (!parse_into(first + static_cast<int>(k), depth + 1)) return false;
    return true;
  }
  v_[slot] = x;
  return true;
}

const Val* Doc::get(const Val* map, const char* key) const {
  if (!map || map->t != T::Map) return nullptr;
  for (uint32_t k = 0; k < map->n; ++k) {
    const Val* kk = &v_[map->first + 2 * k];
    if (is_str(kk, key)) return &v_[map->first + 2 * k + 1];
  }
  return nullptr;
}

bool Doc::num(const Val* x, double& out) {
  if (!x) return false;
  if (x->t == T::Int) { out = static_cast<double>(x->i); return true; }
  if (x->t == T::Float) { out = x->f; return true; }
  return false;
}

bool Doc::is_str(const Val* x, const char* s) {
  if (!x || x->t != T::Str) return false;
  size_t n = std::strlen(s);
  return n == x->n && std::memcmp(x->p, s, n) == 0;
}

size_t Doc::copy_str(const Val* x, char* out, size_t cap) {
  if (!x || x->t != T::Str || cap == 0) return 0;
  size_t n = x->n < cap - 1 ? x->n : cap - 1;
  if (n < x->n)                                  // 要截断时不切在多字节字符中间：后一个字节是续字节就往前退
    while (n > 0 && (x->p[n] & 0xC0) == 0x80) --n;
  std::memcpy(out, x->p, n);
  out[n] = 0;
  return n;
}

// ---------------------------------------------------------------- 写
void Writer::put(uint8_t x) {
  if (n_ < cap_) b_[n_++] = x; else ok_ = false;
}
void Writer::put_be(uint64_t v, int bytes) {
  for (int k = bytes - 1; k >= 0; --k) put(static_cast<uint8_t>(v >> (8 * k)));
}
void Writer::raw(const void* d, size_t k) {
  if (n_ + k > cap_) { ok_ = false; return; }
  std::memcpy(b_ + n_, d, k);
  n_ += k;
}
void Writer::nil() { put(0xC0); }
void Writer::boolean(bool v) { put(v ? 0xC3 : 0xC2); }
void Writer::i64(int64_t v) {
  if (v >= 0 && v <= 0x7F) put(static_cast<uint8_t>(v));
  else if (v >= -32 && v < 0) put(static_cast<uint8_t>(v & 0xFF));
  else if (v >= 0 && v <= 0xFF) { put(0xCC); put_be(static_cast<uint64_t>(v), 1); }
  else if (v >= 0 && v <= 0xFFFF) { put(0xCD); put_be(static_cast<uint64_t>(v), 2); }
  else if (v >= 0 && v <= 0xFFFFFFFFLL) { put(0xCE); put_be(static_cast<uint64_t>(v), 4); }
  else if (v >= 0) { put(0xCF); put_be(static_cast<uint64_t>(v), 8); }
  else if (v >= -0x80) { put(0xD0); put_be(static_cast<uint64_t>(v) & 0xFF, 1); }
  else if (v >= -0x8000) { put(0xD1); put_be(static_cast<uint64_t>(v) & 0xFFFF, 2); }
  else if (v >= -0x80000000LL) { put(0xD2); put_be(static_cast<uint64_t>(v) & 0xFFFFFFFFu, 4); }
  else { put(0xD3); put_be(static_cast<uint64_t>(v), 8); }
}
void Writer::f64(double v) {
  uint64_t u;
  std::memcpy(&u, &v, 8);
  put(0xCB);
  put_be(u, 8);
}
void Writer::str(const char* s) { str(s, std::strlen(s)); }
void Writer::str(const char* s, size_t n) {
  if (n <= 31) put(static_cast<uint8_t>(0xA0 | n));
  else if (n <= 0xFF) { put(0xD9); put_be(n, 1); }
  else if (n <= 0xFFFF) { put(0xDA); put_be(n, 2); }
  else { put(0xDB); put_be(n, 4); }
  raw(s, n);
}
void Writer::bin(const uint8_t* d, size_t n) {
  if (n <= 0xFF) { put(0xC4); put_be(n, 1); }
  else if (n <= 0xFFFF) { put(0xC5); put_be(n, 2); }
  else { put(0xC6); put_be(n, 4); }
  raw(d, n);
}
void Writer::arr(uint32_t n) {
  if (n <= 15) put(static_cast<uint8_t>(0x90 | n));
  else if (n <= 0xFFFF) { put(0xDC); put_be(n, 2); }
  else { put(0xDD); put_be(n, 4); }
}
void Writer::map(uint32_t n) {
  if (n <= 15) put(static_cast<uint8_t>(0x80 | n));
  else if (n <= 0xFFFF) { put(0xDE); put_be(n, 2); }
  else { put(0xDF); put_be(n, 4); }
}
}  // namespace mp
