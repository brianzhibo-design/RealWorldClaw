// 单元对照：编码、分帧、校验、舵机包、清单表、参数检查——标准答案都来自上位机 Python（tools/gen_vectors.py）。
#include <cmath>
#include <cstdio>
#include <cstring>
#include <vector>

#include "../src/core.hpp"
#include "../src/manifest_tables.hpp"
#include "../src/sts.hpp"
#include "vectors.hpp"

namespace rwc {
struct CoreTest {
  static int check(Core& c, Port& p, const ActionSpec& a, const mp::Doc& d, const mp::Val* args, int caller, double* applied,
                   bool& clamped, char* det, size_t n) {
    return c.check_invoke(p, a, d, args, caller, applied, clamped, det, n);
  }
};
}  // namespace rwc

namespace {
int fails = 0, checks = 0;
#define CHECK(cond, ...)                                     \
  do {                                                       \
    ++checks;                                                \
    if (!(cond)) {                                           \
      ++fails;                                               \
      std::printf("FAIL %s:%d: ", __FILE__, __LINE__);       \
      std::printf(__VA_ARGS__);                              \
      std::printf("\n");                                     \
    }                                                        \
  } while (0)

struct NullHal : rwc::Hal {
  uint32_t millis() override { return 0; }
  uint64_t micros() override { return 0; }
  size_t host_read(uint8_t*, size_t) override { return 0; }
  void host_write(const uint8_t*, size_t) override {}
  bool det(int) override { return false; }
  bool read_id(int, int, uint8_t*) override { return false; }
  void power_5v(int, bool) override {}
  void power_12v(int, bool) override {}
  bool efuse_fault(int) override { return false; }
  void usb(int, bool) override {}
  size_t bus_txrx(int, const uint8_t*, size_t, uint8_t*, size_t, uint32_t) override { return 0; }
  bool i2c_read(int, uint8_t, uint8_t, uint8_t*, size_t) override { return false; }
  bool i2c_write(int, uint8_t, uint8_t, const uint8_t*, size_t) override { return false; }
  bool estop() override { return false; }
  bool confirm_button() override { return false; }
  float vb = 12.0f;
  float vbat() override { return vb; }
  void led(uint8_t) override {}
  void watchdog_kick() override {}
};

// 把解析结果原样写回去（检查解析器每种类型都读对了）
void rewrite(const mp::Doc& d, const mp::Val* v, mp::Writer& w) {
  switch (v->t) {
    case mp::T::Nil: w.nil(); break;
    case mp::T::Bool: w.boolean(v->i != 0); break;
    case mp::T::Int: w.i64(v->i); break;
    case mp::T::Float: w.f64(v->f); break;
    case mp::T::Str: w.str(reinterpret_cast<const char*>(v->p), v->n); break;
    case mp::T::Bin: w.bin(v->p, v->n); break;
    case mp::T::Arr:
      w.arr(v->n);
      for (uint32_t k = 0; k < v->n; ++k) rewrite(d, d.child(v, k), w);
      break;
    case mp::T::Map:
      w.map(v->n);
      for (uint32_t k = 0; k < 2 * v->n; ++k) rewrite(d, d.child(v, k), w);
      break;
  }
}

std::vector<uint8_t> big(200000);
std::vector<uint8_t> big2(200000);

void test_mpack() {
  for (size_t i = 0; i < sizeof(vec::MP_VECS) / sizeof(vec::MP_VECS[0]); ++i) {
    const auto& v = vec::MP_VECS[i];
    mp::Writer w(big.data(), big.size());
    v.write(w);
    CHECK(w.ok() && w.size() == v.n && std::memcmp(big.data(), v.bytes, v.n) == 0, "msgpack 写出不一致 #%zu (%zu vs %zu)", i, w.size(), v.n);
    static mp::Doc d;
    bool ok = d.parse(v.bytes, v.n);
    CHECK(ok, "msgpack 解析失败 #%zu", i);
    if (ok) {
      mp::Writer w2(big2.data(), big2.size());
      rewrite(d, d.root(), w2);
      CHECK(w2.size() == v.n && std::memcmp(big2.data(), v.bytes, v.n) == 0, "msgpack 解析再写回不一致 #%zu", i);
    }
    mp::Writer small(big.data(), v.n - 1);                 // 缓冲区差一个字节：必须报不够
    v.write(small);
    CHECK(!small.ok(), "缓冲区溢出没报 #%zu", i);
  }
  for (size_t i = 0; i < sizeof(vec::MP_BAD) / sizeof(vec::MP_BAD[0]); ++i) {
    static mp::Doc d;
    CHECK(!d.parse(vec::MP_BAD[i].p, vec::MP_BAD[i].n), "坏数据居然解析成功 #%zu", i);
  }
  {   // copy_str 截断：中文每字 3 字节，缓冲区不够时整字退掉，不留半个字（上位机按严格 UTF-8 解码，半个字会让整帧作废）
    static const char zh[] = "确认键确认键";              // 18 字节
    uint8_t buf[32];
    buf[0] = static_cast<uint8_t>(0xA0 | 18);
    std::memcpy(buf + 1, zh, 18);
    static mp::Doc d;
    CHECK(d.parse(buf, 19), "中文字符串解析失败");
    const size_t caps[] = {1, 2, 3, 4, 7, 8, 10, 18, 19, 40};
    const size_t want[] = {0, 0, 0, 3, 6, 6, 9, 15, 18, 18};
    for (size_t k = 0; k < sizeof(caps) / sizeof(caps[0]); ++k) {
      char out[40];
      size_t n = mp::Doc::copy_str(d.root(), out, caps[k]);
      CHECK(n == want[k] && std::strlen(out) == n && std::memcmp(out, zh, n) == 0, "copy_str 截断 cap=%zu 得 %zu 字节，应 %zu", caps[k], n, want[k]);
    }
    buf[0] = static_cast<uint8_t>(0xA0 | 5);
    std::memcpy(buf + 1, "ab\xE7\xA1\xAE", 5);                 // ASCII + 一个中文
    CHECK(d.parse(buf, 6), "混合字符串解析失败");
    char o3[4];
    CHECK(mp::Doc::copy_str(d.root(), o3, sizeof(o3)) == 2 && std::strcmp(o3, "ab") == 0, "混合字符串截断不对");
  }
}

void test_cobs_crc_frames() {
  for (size_t i = 0; i < sizeof(vec::COBS_VECS) / sizeof(vec::COBS_VECS[0]); ++i) {
    const auto& v = vec::COBS_VECS[i];
    std::vector<uint8_t> out(v.n + v.n / 254 + 4), back(v.n + 8);
    size_t m = rwc::cobs_encode(v.in, v.n, out.data());
    CHECK(m == v.m && std::memcmp(out.data(), v.out, m) == 0, "COBS 编码不一致 #%zu", i);
    size_t k = 0;
    bool ok = rwc::cobs_decode(v.out, v.m, back.data(), back.size(), &k);
    CHECK(ok && k == v.n && (v.n == 0 || std::memcmp(back.data(), v.in, v.n) == 0), "COBS 解码不一致 #%zu", i);
  }
  for (const auto& v : vec::CRC_VECS) {
    CHECK(rwc::crc32(v.p, v.n) == v.c32, "CRC32 不一致");
    CHECK(rwc::crc16_ccitt_false(v.p, v.n) == v.c16, "CRC16 不一致");
  }
  const uint8_t nine[] = {'1', '2', '3', '4', '5', '6', '7', '8', '9'};
  CHECK(rwc::crc32(nine, 9) == 0xCBF43926u && rwc::crc16_ccitt_false(nine, 9) == 0x29B1, "校验值");
  std::vector<uint8_t> stream;
  for (const auto& v : vec::FRAME_VECS) {
    uint8_t wire[1100];
    size_t m = rwc::frame_build(v.type, v.flags, v.seq, v.ref, v.payload, v.plen, wire, sizeof(wire));
    CHECK(m == v.wlen && std::memcmp(wire, v.wire, m) == 0, "帧字节不一致 type=0x%02x", v.type);
    stream.insert(stream.end(), {0x13, 0x37, 0x00});      // 帧前有垃圾：要能重新同步
    stream.insert(stream.end(), v.wire, v.wire + v.wlen);
  }
  rwc::Deframer df;
  size_t got = 0;
  df.feed(stream.data(), stream.size(), [&](const uint8_t* raw, size_t n) {
    rwc::FrameHdr h;
    const uint8_t* pl;
    if (!rwc::frame_parse(raw, n, h, pl)) return;
    const auto& v = vec::FRAME_VECS[got];
    CHECK(h.type == v.type && h.seq == v.seq && h.ref == v.ref && h.flags == v.flags && h.len == v.plen &&
              std::memcmp(pl, v.payload, v.plen) == 0, "收帧不一致 #%zu", got);
    ++got;
  });
  CHECK(got == sizeof(vec::FRAME_VECS) / sizeof(vec::FRAME_VECS[0]), "收到 %zu 帧", got);
  CHECK(df.errors >= 1, "垃圾没计入错误");
  // 改一个字节：CRC 必须拦住
  uint8_t raw[1100];
  size_t k = 0;
  rwc::cobs_decode(vec::FRAME_VECS[1].wire, vec::FRAME_VECS[1].wlen - 1, raw, sizeof(raw), &k);
  raw[12] ^= 0x40;
  rwc::FrameHdr h;
  const uint8_t* pl;
  CHECK(!rwc::frame_parse(raw, k, h, pl), "坏帧没被 CRC 拦住");
}

void test_sts() {
  uint8_t b[64];
  size_t n = sts::build(b, 1, sts::PING, nullptr, 0);
  CHECK(n == sizeof(vec::STS_PING1) && !std::memcmp(b, vec::STS_PING1, n), "PING 包");
  uint8_t g[2] = {0x00, 0x08};
  n = sts::write_reg(b, 3, sts::GOAL_POS, g, 2);
  CHECK(n == sizeof(vec::STS_WRITE_GOAL_3_2048) && !std::memcmp(b, vec::STS_WRITE_GOAL_3_2048, n), "写目标位置包");
  n = sts::read_reg(b, 7, sts::PRESENT_POS, 8);
  CHECK(n == sizeof(vec::STS_READ_POS_7) && !std::memcmp(b, vec::STS_READ_POS_7, n), "读位置包");
  uint8_t ids[2] = {1, 2}, data[4] = {0xE8, 0x03, 0xB8, 0x0B};
  n = sts::sync_write(b, sts::GOAL_POS, 2, ids, data, 2);
  CHECK(n == sizeof(vec::STS_SYNC_GOAL) && !std::memcmp(b, vec::STS_SYNC_GOAL, n), "同步写包");
  uint8_t id, err, np;
  const uint8_t* pr;
  CHECK(sts::parse_status(vec::STS_STATUS_6, sizeof(vec::STS_STATUS_6), id, err, pr, np) && id == 6 && np == 6, "状态包");
  CHECK(sts::dec_signed(static_cast<uint16_t>(pr[4] | (pr[5] << 8))) == -37, "符号位");
  CHECK(sts::enc_signed(-300) == (0x8000 | 300), "符号位编码");
  CHECK(sts::deg_to_steps(90.0f, 1, 2048) == 3072 && sts::deg_to_steps(90.0f, -1, 2048) == 1024, "角度换算");
}

void test_tables_and_ids() {
  CHECK(rwc::N_MODULES == static_cast<int>(sizeof(vec::ID_VECS) / sizeof(vec::ID_VECS[0])), "模块数");
  for (const auto& v : vec::ID_VECS) {
    const rwc::ModuleSpec* m = nullptr;
    for (int k = 0; k < rwc::N_MODULES; ++k) if (!std::strcmp(rwc::MODULES[k].key, v.key)) m = &rwc::MODULES[k];
    CHECK(m && m->vendor == v.vid && m->product == v.pid && !std::memcmp(m->digest, v.digest, 8) && !std::strcmp(m->model, v.model),
          "清单表和上位机不一致：%s", v.key);
    CHECK(rwc::crc16_ccitt_false(v.img, 0x5E) == static_cast<uint16_t>(v.img[0x5E] | (v.img[0x5F] << 8)), "身份记录 CRC：%s", v.key);
    bool calib = rwc::crc16_ccitt_false(v.img + 0x60, 0x1E) == static_cast<uint16_t>(v.img[0x7E] | (v.img[0x7F] << 8));
    CHECK(calib == (std::strcmp(v.key, "hand-p1") == 0), "标定区：%s", v.key);
  }
}

void test_check_invoke() {
  NullHal hal;
  rwc::Core core(hal);
  size_t n = sizeof(vec::INV_VECS) / sizeof(vec::INV_VECS[0]), bad = 0;
  for (size_t i = 0; i < n; ++i) {
    const auto& v = vec::INV_VECS[i];
    rwc::Port p;
    for (int k = 0; k < rwc::N_MODULES; ++k) if (!std::strcmp(rwc::MODULES[k].key, v.key)) p.spec = &rwc::MODULES[k];
    int ai = -1;
    for (int k = 0; p.spec->actions[k].id; ++k) if (!std::strcmp(p.spec->actions[k].id, v.action)) ai = k;
    if (v.low_id) {
      for (int k = 0; p.spec->limits[k].id; ++k) {
        if (std::strcmp(p.spec->limits[k].id, v.low_id)) continue;
        p.low[k] = true;
        p.low_max[k] = v.low_has_max ? v.low_max : p.spec->limits[k].hi;
        p.low_min[k] = v.low_has_min ? v.low_min : p.spec->limits[k].lo;
      }
    }
    static mp::Doc d;
    if (!d.parse(v.args, v.alen)) { CHECK(false, "参数解析失败 #%zu", i); continue; }
    double applied[8] = {0};
    bool clamped = false;
    char det[96];
    int code = rwc::CoreTest::check(core, p, p.spec->actions[ai], d, d.root(), v.caller, applied, clamped, det, sizeof(det));
    bool same = code == v.code;
    if (same && (code == rwc::OK || code == rwc::W_CLAMPED)) {
      for (int k = 0; k < v.napplied; ++k)
        if (!(applied[k] == v.applied[k])) same = false;
    }
    if (!same && bad++ < 10)
      std::printf("  参数检查不一致 #%zu %s.%s：固件 %d，上位机 %d（%s）\n", i, v.key, v.action, code, v.code, det);
    CHECK(same, "参数检查 #%zu", i);
  }
  std::printf("参数检查对照 %zu 条，不一致 %zu 条\n", n, bad);
}

void test_batt_zero_startup() {
  NullHal hal;
  hal.vb = 0.0f;
  rwc::Core core(hal);
  core.tick();
  core.tick();
  CHECK(core.safe_bits() == 0, "开机 0 V 无电池不应误报低电");
  hal.vb = 12.0f;
  core.tick();
  CHECK(core.safe_bits() == 0, "12 V 正常供电不应触发保护停止");
  hal.vb = 0.0f;
  core.tick();
  CHECK((core.safe_bits() & 4) != 0, "曾见有效电压后跌至 0 V 应触发 S_BATT");
}

void test_identify_stagger_and_round_robin() {
  struct IdHal : NullHal {
    uint32_t now_ms = 0;
    bool present[4] = {false, false, false, false};
    int cur = 0, mx = 0, total = 0;
    uint32_t ts[8] = {0};
    int ports[8] = {0};
    uint32_t millis() override { return now_ms; }
    bool det(int port) override { return port >= 0 && port < 4 && present[port]; }
    bool read_id(int port, int, uint8_t*) override {
      ++cur;
      if (cur > mx) mx = cur;
      if (total < 8) { ts[total] = now_ms; ports[total] = port; }
      ++total;
      return false;   // 返回失败同样走 identify 并进入 Fault，足够验证错拍与轮询游标
    }
  } hal;
  rwc::Core core(hal);
  for (int i = 0; i < 4; ++i) hal.present[i] = true;
  for (uint32_t t = 0; t <= 120; t += 10) {
    hal.now_ms = t;
    hal.cur = 0;
    core.tick();
  }
  CHECK(hal.mx == 1, "单拍最多 1 口 identify，实际 %d", hal.mx);
  CHECK(hal.total == 4, "4 口全部应完成 identify，实际 %d", hal.total);
  CHECK(hal.ts[0] == 50 && hal.ts[1] == 60 && hal.ts[2] == 70 && hal.ts[3] == 80, "4 口应错开在 50/60/70/80 ms");
  CHECK(hal.ports[0] == 0 && hal.ports[1] == 1 && hal.ports[2] == 2 && hal.ports[3] == 3, "首轮顺序 0..3");
  // 拔掉口 0 与口 2 再同时插入：游标在 4→5→0，不应饿死口 0 或口 2
  hal.present[0] = hal.present[2] = false;
  hal.now_ms = 130; hal.cur = 0; core.tick();
  hal.present[0] = hal.present[2] = true;
  for (uint32_t t = 140; t <= 220; t += 10) {
    hal.now_ms = t;
    hal.cur = 0;
    core.tick();
  }
  CHECK(hal.mx == 1, "第二轮单拍仍最多 1 口 identify，实际 %d", hal.mx);
  CHECK(hal.total == 6, "第二轮两口均应识别，实际 %d", hal.total);
}
}  // namespace

int main() {
  test_mpack();
  test_cobs_crc_frames();
  test_sts();
  test_tables_and_ids();
  test_check_invoke();
  test_batt_zero_startup();
  test_identify_stagger_and_round_robin();
  std::printf("%d 项检查，%d 项失败\n", checks, fails);
  return fails ? 1 : 0;
}
