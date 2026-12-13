// MessagePack 子集（和上位机 rwc_h1a/proto/mpack.py 逐字节一致）：nil、bool、整数、float64（读也认 float32）、str、bin、array、map。
// 读：解析到固定大小的数组里（不用堆）；写：写进调用方给的缓冲区，溢出就置 ok()=false。
#pragma once
#include <cstddef>
#include <cstdint>

namespace mp {
enum class T : uint8_t { Nil, Bool, Int, Float, Str, Bin, Arr, Map };

struct Val {
  T t = T::Nil;
  uint32_t n = 0;       // 字符串/二进制长度，或容器元素数（map 为键值对数）
  uint32_t first = 0;   // 容器第一个子元素在数组里的位置（map 为 2n 个：键、值交替）
  int64_t i = 0;
  double f = 0;
  const uint8_t* p = nullptr;
};

class Doc {
 public:
  static constexpr int CAP = 192;
  bool parse(const uint8_t* buf, size_t len);
  const Val* root() const { return used_ ? &v_[0] : nullptr; }
  const Val* get(const Val* map, const char* key) const;
  const Val* child(const Val* c, uint32_t k) const { return &v_[c->first + k]; }
  static bool num(const Val* x, double& out);
  static bool is_str(const Val* x, const char* s);
  static size_t copy_str(const Val* x, char* out, size_t cap);   // 截断时按 UTF-8 字符边界退，不出半个字

 private:
  Val v_[CAP];
  int used_ = 0;
  const uint8_t* b_ = nullptr;
  size_t n_ = 0, pos_ = 0;
  bool parse_into(int slot, int depth);
  bool need(size_t k) const { return pos_ + k <= n_; }
  uint64_t be(int bytes);
  int alloc(uint32_t k);
};

class Writer {
 public:
  Writer(uint8_t* b, size_t cap) : b_(b), cap_(cap) {}
  void nil();
  void boolean(bool v);
  void i64(int64_t v);
  void f64(double v);
  void str(const char* s);
  void str(const char* s, size_t n);
  void bin(const uint8_t* d, size_t n);
  void arr(uint32_t n);
  void map(uint32_t n);
  void kv(const char* k, double v) { str(k); f64(v); }
  void kv(const char* k, const char* v) { str(k); str(v); }
  void kvi(const char* k, int64_t v) { str(k); i64(v); }
  void kvb(const char* k, bool v) { str(k); boolean(v); }
  size_t size() const { return n_; }
  bool ok() const { return ok_; }
  const uint8_t* data() const { return b_; }

 private:
  void put(uint8_t x);
  void put_be(uint64_t v, int bytes);
  void raw(const void* d, size_t k);
  uint8_t* b_;
  size_t cap_;
  size_t n_ = 0;
  bool ok_ = true;
};
}  // namespace mp
