// 单元对照：编码、分帧、校验、舵机包、清单表、参数检查——标准答案都来自上位机 Python（tools/gen_vectors.py）。
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

#include "../src/core.hpp"
#include "../src/manifest_tables.hpp"
#include "../src/sts.hpp"
#include "sim_hal.hpp"
#include "vectors.hpp"

namespace rwc {
struct CoreTest {
  static int check(Core& c, Port& p, const ActionSpec& a, const mp::Doc& d, const mp::Val* args, int caller, double* applied,
                   bool& clamped, char* det, size_t n) {
    return c.check_invoke(p, a, d, args, caller, applied, clamped, det, n);
  }
  static void set_hello(Core& c, bool on) { c.hello_ = on; }
  static void set_safe(Core& c, uint8_t bits) { c.safe_ = bits; }
  static void list_ports(Core& c, uint16_t ref) { c.h_list_ports(ref); }
  static void monitor(Core& c, Port& p) { c.monitor(p); }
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
  bool ow_search_begin(int) override { return true; }
  rwc::OwSearch ow_search_step(uint8_t*, uint8_t) override { return rwc::OwSearch::Done; }
  bool ow_read_begin(int, const uint8_t*, uint16_t) override { return false; }
  bool ow_read_chunk(int, uint8_t*, size_t) override { return false; }
  void ow_abort() override {}
  void power_5v(int, bool) override {}
  void power_12v(int, bool) override {}
  bool efuse_fault(int) override { return false; }
  void usb(int, bool) override {}
  void set_sys_arm(bool) override {}
  void pulse_latch_rst() override {}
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

// 停机会放掉所有力矩，所以电压低要持续一段时间才算：瞬间跌压不停机，持续低、跌得很低或采样断线才停
void test_battery_trip_needs_time() {
  struct BattHal : NullHal {
    uint32_t now_ms = 0;
    uint32_t millis() override { return now_ms; }
  };
  auto run = [](rwc::Core& c, BattHal& h, float v, uint32_t ms) {
    h.vb = v;
    for (uint32_t t = 0; t < ms; t += 10) { h.now_ms += 10; c.tick(); }
    return (c.safe_bits() & 4u) != 0;
  };
  {
    BattHal hal;
    rwc::Core core(hal);
    CHECK(!run(core, hal, 0.0f, 3000), "开机 0 V 无电池不应误报低电");
    CHECK(!run(core, hal, 12.0f, 500), "12 V 正常供电不应触发保护停止");
    CHECK(!run(core, hal, 0.0f, 100), "采样断 100 ms 不停机");
    CHECK(run(core, hal, 0.0f, 200), "曾见有效电压后跌至 0 V 超过 200 ms 应触发 S_BATT");
  }
  {
    BattHal hal;
    rwc::Core core(hal);
    run(core, hal, 11.4f, 500);
    for (int k = 0; k < 20; ++k) {                           // 反复瞬间跌压：每次 0.5 s，中间恢复
      CHECK(!run(core, hal, 9.88f, 500), "9.88 V 持续 0.5 s 不停机 #%d", k);
      run(core, hal, 11.4f, 20);
    }
    CHECK(!run(core, hal, 8.5f, 100), "8.5 V 持续 0.1 s 不停机");
    run(core, hal, 11.4f, 20);
    CHECK(run(core, hal, 9.88f, 1050), "9.88 V 持续 1 s 停机");
  }
  {
    BattHal hal;
    rwc::Core core(hal);
    run(core, hal, 11.4f, 500);
    CHECK(run(core, hal, 8.5f, 250), "8.5 V 持续 0.2 s 停机");
  }
}

void test_identify_stagger_and_round_robin() {
  struct IdHal : NullHal {
    uint32_t now_ms = 0;
    bool present[4] = {false, false, false, false};
    int active_port = -1;
    int cur = 0, mx = 0, total = 0;
    uint32_t ts[8] = {0};
    int ports[8] = {0};
    uint32_t millis() override { return now_ms; }
    bool det(int port) override { return port >= 0 && port < 4 && present[port]; }
    bool ow_search_begin(int bus_port) override { active_port = bus_port; return true; }
    rwc::OwSearch ow_search_step(uint8_t*, uint8_t) override {
      ++cur;
      if (cur > mx) mx = cur;
      if (total < 8) { ts[total] = now_ms; ports[total] = active_port; }
      ++total;
      return rwc::OwSearch::Done;   // 无芯片同样走完单拍扫描并进入 Fault，足够验证错拍与轮询游标
    }
    void ow_abort() override { active_port = -1; }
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

void test_list_ports_max_detail_and_utf8() {
  struct CapHal : NullHal {
    std::vector<std::vector<uint8_t>> frames;
    std::vector<uint8_t> cur;
    void host_write(const uint8_t* b, size_t n) override {
      for (size_t i = 0; i < n; ++i) {
        if (b[i] == 0) { frames.push_back(cur); cur.clear(); }
        else cur.push_back(b[i]);
      }
    }
  } hal;
  rwc::Core core(hal);
  rwc::CoreTest::set_hello(core, true);
  rwc::CoreTest::set_safe(core, 0x07);
  auto repeat = [](const char* pre, const char* pat, size_t cap) {
    std::string s(pre);
    size_t pl = std::strlen(pat);
    while (s.size() + pl <= cap) s += pat;
    return s;
  };
  const std::string details[6] = {
      repeat("", "\xE4\xB8\xAD", 95),
      repeat("a", "\xE4\xB8\xAD", 95),
      repeat("ab", "\xE4\xB8\xAD", 95),
      repeat("", "\xF0\x9F\xA4\x96", 95),
      repeat("x", "\xF0\x9F\xA4\x96", 95),
      repeat("", "Z", 95),
  };
  for (int i = 0; i < rwc::NPORT; ++i) {
    rwc::Port& p = core.port(i);
    p.st = rwc::PState::Mismatch;
    p.rec_ok = true;
    std::memset(p.rec, 0xFF, 16);
    std::memcpy(p.rec + 0x20, "RWC-H1A-MAXMODEL", 16);
    std::memset(p.rec + 0x30, 0xAA, 8);
    std::memcpy(p.detail, details[i].data(), details[i].size());
    p.detail[details[i].size()] = 0;
  }
  rwc::CoreTest::list_ports(core, 7);
  CHECK(hal.frames.size() == 1, "6 口满 detail LIST_PORTS 必须成功发出 1 帧，实际 %zu", hal.frames.size());
  if (!hal.frames.empty()) {
    uint8_t dec[rwc::MAX_FRAME + 8];
    size_t dn = 0;
    CHECK(rwc::cobs_decode(hal.frames[0].data(), hal.frames[0].size(), dec, sizeof(dec), &dn), "COBS 解码成功");
    CHECK(dn <= rwc::MAX_FRAME, "LIST_PORTS 帧长 %zu <= %zu", dn, rwc::MAX_FRAME);
    rwc::FrameHdr h{};
    const uint8_t* pl = nullptr;
    CHECK(rwc::frame_parse(dec, dn, h, pl) && h.type == rwc::PORTS && h.ref == 7, "frame_parse 通过");
    static mp::Doc doc;
    CHECK(doc.parse(pl, h.len), "严格 UTF-8 MessagePack 解析通过（无半个码点）");
    const mp::Val* arr = doc.get(doc.root(), "ports");
    CHECK(arr && arr->t == mp::T::Arr && arr->n == 6, "ports 含 6 项");
    if (arr && arr->n == 6) {
      for (uint32_t i = 0; i < 6; ++i) {
        const mp::Val* dv = doc.get(doc.child(arr, i), "detail");
        CHECK(dv && dv->t == mp::T::Str && dv->n > 0 && dv->n < details[i].size(), "口 %u detail 合理截断（%u B）", i, dv ? dv->n : 0u);
      }
    }
  }
  // 单口长 detail 时不应截断
  hal.frames.clear();
  for (int i = 0; i < rwc::NPORT; ++i) core.port(i).detail[0] = 0;
  const char* one = "称重芯片没起来（NAU7802 初始化失败），只能按宽度夹";
  std::memcpy(core.port(4).detail, one, std::strlen(one) + 1);
  rwc::CoreTest::list_ports(core, 8);
  CHECK(hal.frames.size() == 1, "单口长 detail 发出 1 帧");
  if (!hal.frames.empty()) {
    uint8_t dec[rwc::MAX_FRAME + 8];
    size_t dn = 0;
    rwc::cobs_decode(hal.frames[0].data(), hal.frames[0].size(), dec, sizeof(dec), &dn);
    rwc::FrameHdr h{};
    const uint8_t* pl = nullptr;
    static mp::Doc doc;
    CHECK(rwc::frame_parse(dec, dn, h, pl) && doc.parse(pl, h.len), "单口帧解析通过");
    const mp::Val* dv = doc.get(doc.child(doc.get(doc.root(), "ports"), 4), "detail");
    CHECK(dv && dv->t == mp::T::Str && dv->n == std::strlen(one), "单口长 detail 完整保留");
  }
}

void test_monitor_lower_bound_and_repeated_backoff() {
  struct EvHal : NullHal {
    uint32_t now_ms = 1000;
    std::vector<std::vector<uint8_t>> frames;
    std::vector<uint8_t> cur;
    uint32_t millis() override { return now_ms; }
    void host_write(const uint8_t* b, size_t n) override {
      for (size_t i = 0; i < n; ++i) {
        if (b[i] == 0) { frames.push_back(cur); cur.clear(); }
        else cur.push_back(b[i]);
      }
    }
  } hal;
  auto find_spec = [](const char* key) -> const rwc::ModuleSpec* {
    for (int k = 0; k < rwc::N_MODULES; ++k) if (!std::strcmp(rwc::MODULES[k].key, key)) return &rwc::MODULES[k];
    return nullptr;
  };
  rwc::Core core(hal);
  rwc::CoreTest::set_hello(core, true);
  // 下限与上限越界：limit 字段分别报 lo / hi
  rwc::Port& arm = core.port(1);
  arm.st = rwc::PState::Ready;
  arm.spec = find_spec("arm-h1a");
  arm.nj = 5;
  arm.torque = arm.output = true;
  arm.qm[0] = -30.0f;                                        // s1_range [-20, 120], margin 3；监测的是实测角
  rwc::CoreTest::monitor(core, arm);
  CHECK(hal.frames.size() == 1, "下限越界发 1 条事件");
  auto last_limit = [&](double& out) {
    if (hal.frames.empty()) return false;
    uint8_t dec[rwc::MAX_FRAME + 8];
    size_t dn = 0;
    rwc::FrameHdr h{};
    const uint8_t* pl = nullptr;
    static mp::Doc doc;
    if (!rwc::cobs_decode(hal.frames.back().data(), hal.frames.back().size(), dec, sizeof(dec), &dn)) return false;
    if (!rwc::frame_parse(dec, dn, h, pl) || h.type != rwc::EVENT || !doc.parse(pl, h.len)) return false;
    return mp::Doc::num(doc.get(doc.get(doc.root(), "data"), "limit"), out);
  };
  double lim = 0;
  CHECK(last_limit(lim) && lim == -20.0, "下限越界应报 -20.0，实际 %.2f", lim);
  hal.frames.clear();
  arm.qm[0] = 0.0f;
  rwc::CoreTest::monitor(core, arm);
  arm.qm[0] = 130.0f;
  rwc::CoreTest::monitor(core, arm);
  CHECK(last_limit(lim) && lim == 120.0, "上限越界应报 120.0，实际 %.2f", lim);
  // 持续过力：每 200 ms 再退 2 mm，钳到 56 mm，力回落即停止，不重复刷 over_force
  hal.frames.clear();
  rwc::Port& gp = core.port(4);
  gp.st = rwc::PState::Ready;
  gp.spec = find_spec("hand-p1");
  gp.nj = 1;
  gp.torque = gp.output = true;
  gp.width = gp.wtarget = 52.0f;
  gp.force = 25.0f;
  rwc::CoreTest::monitor(core, gp);
  CHECK(gp.width == 54.0f && hal.frames.size() == 1, "首次过力退到 54 mm 并发 1 条事件");
  hal.now_ms = 1100;
  rwc::CoreTest::monitor(core, gp);
  CHECK(gp.width == 54.0f && hal.frames.size() == 1, "冷却期内不再退也不刷事件");
  hal.now_ms = 1200;
  rwc::CoreTest::monitor(core, gp);
  CHECK(gp.width == 56.0f && hal.frames.size() == 1, "200 ms 后再退到 56 mm 且不刷事件");
  hal.now_ms = 1500;
  rwc::CoreTest::monitor(core, gp);
  CHECK(gp.width == 56.0f && hal.frames.size() == 1, "全开 56 mm 处钳制");
  gp.force = 10.0f;
  hal.now_ms = 1600;
  rwc::CoreTest::monitor(core, gp);
  gp.width = gp.wtarget = 40.0f;
  gp.force = 25.0f;
  hal.now_ms = 2000;
  rwc::CoreTest::monitor(core, gp);
  CHECK(gp.width == 42.0f && hal.frames.size() == 2, "重新过力退到 42 mm");
  gp.force = 10.0f;
  hal.now_ms = 2050;
  rwc::CoreTest::monitor(core, gp);
  hal.now_ms = 2300;
  rwc::CoreTest::monitor(core, gp);
  CHECK(gp.width == 42.0f && hal.frames.size() == 2, "力回落后停止继续回退");
}

void test_det_latch_and_arm() {
  auto find_img = [](const char* key) -> const uint8_t* {
    for (const auto& v : vec::ID_VECS) if (!std::strcmp(v.key, key)) return v.img;
    return nullptr;
  };
  const uint8_t* head_img = find_img("head-h1a");
  const uint8_t* arm_img = find_img("arm-h1a");
  const uint8_t* base_img = find_img("base-h1a");
  const uint8_t* p1_img = find_img("hand-p1");
  CHECK(head_img && arm_img && base_img && p1_img, "身份向量齐全");

  struct LatchHal : SimHal {
    std::vector<uint8_t> rx;
    std::vector<std::vector<uint8_t>> frames;
    std::vector<uint8_t> cur;
    bool arm_seen_high_during_clear = false;
    std::vector<bool> arm_seq;
    size_t host_read(uint8_t* buf, size_t max) override {
      size_t n = rx.size() < max ? rx.size() : max;
      if (n) { std::memcpy(buf, rx.data(), n); rx.erase(rx.begin(), rx.begin() + static_cast<ptrdiff_t>(n)); }
      return n;
    }
    void host_write(const uint8_t* b, size_t n) override {
      for (size_t i = 0; i < n; ++i) {
        if (b[i] == 0) { frames.push_back(cur); cur.clear(); }
        else cur.push_back(b[i]);
      }
    }
    void set_sys_arm(bool on) override {
      arm_seq.push_back(on);
      SimHal::set_sys_arm(on);
    }
    void power_5v(int port, bool on) override {
      if (!on && sys_arm) arm_seen_high_during_clear = true;
      SimHal::power_5v(port, on);
    }
    void power_12v(int port, bool on) override {
      if (!on && sys_arm) arm_seen_high_during_clear = true;
      SimHal::power_12v(port, on);
    }
    void push_port_ctrl(uint16_t seq, const char* op, int port = -1) {
      uint8_t pl[128], wire[160];
      mp::Writer w(pl, sizeof(pl));
      w.map(port >= 0 ? 3u : 2u);
      w.kv("caller", "human");
      w.kv("op", op);
      if (port >= 0) w.kvi("port", port);
      size_t m = rwc::frame_build(rwc::PORT_CTRL, 0, seq, 0, pl, w.size(), wire, sizeof(wire));
      rx.insert(rx.end(), wire, wire + m);
    }
    bool has_event(const char* name) const {
      for (const auto& f : frames) {
        uint8_t dec[1200];
        size_t dn = 0;
        rwc::FrameHdr h{};
        const uint8_t* pl = nullptr;
        static mp::Doc doc;
        if (!rwc::cobs_decode(f.data(), f.size(), dec, sizeof(dec), &dn)) continue;
        if (!rwc::frame_parse(dec, dn, h, pl) || h.type != rwc::EVENT || !doc.parse(pl, h.len)) continue;
        if (mp::Doc::is_str(doc.get(doc.root(), "event"), name)) return true;
      }
      return false;
    }
  };

  // 1) POR 撤防与到位未布防
  {
    SimHal sh;
    sh.use_fake_clock = true;
    CHECK(!sh.sys_arm && !sh.latch_rst && sh.mux_reset, "上电默认 SYS_ARM=0、LATCH_RST=0、TCA9546A 复位");
    CHECK(!sh.armed[0] && !sh.armed[1] && !sh.armed[2] && !sh.armed[3], "上电 4 口均未布防");
    sh.attach(0, "head-h1a", head_img);
    sh.set_por(true);
    sh.set_sys_arm(true);
    sh.pulse_latch_rst();
    sh.power_5v(0, true);
    sh.power_12v(0, true);
    CHECK(!sh.armed[0] && !sh.eff_5v(0) && !sh.eff_12v(0) && !sh.eff_usb(0), "POR 期间脉冲布防不得置位或上电");
    CHECK(!sh.latch_rst && sh.mux_reset, "脉冲后 LATCH_RST 回低且 TCA9546A 保持复位");
    sh.power_5v(0, false);
    sh.power_12v(0, false);
    sh.set_por(false);
    // 到位未脉冲：即使直接置位 TCA9535 p5/p12 也无输出，且 LATCH_TRIP 拉低 ~FLT
    sh.power_5v(0, true);
    sh.power_12v(0, true);
    uint8_t dummy = 0;
    uint8_t ping[6] = {0xFF, 0xFF, 7, 2, 1, 0xF5}, rx[16];
    CHECK(!sh.armed[0] && !sh.eff_5v(0) && !sh.eff_12v(0) && sh.latch_trip(0) && sh.efuse_fault(0), "到位未布防不得上电且报 LATCH_TRIP");
    CHECK(sh.bus_txrx(0, ping, sizeof(ping), rx, sizeof(rx), 1000) == 0, "未布防时舵机总线缓冲器高阻");
    sh.attach(3, "base-h1a", base_img);
    sh.set_sys_arm(false);
    CHECK(!sh.i2c_read(3, 0x6A, 0x0F, &dummy, 1) && sh.mux_reset, "SYS_ARM=0 时 TCA9546A 断开 I2C");
  }

  // 2) Core 初始化顺序 + 正常布防（5 V -> 20 ms -> 12 V -> Ready）
  LatchHal hal;
  hal.use_fake_clock = true;
  hal.fake_ms = 0;
  rwc::Core core(hal);
  core.host_timeout_ms = 60000;
  rwc::CoreTest::set_hello(core, true);
  CHECK(!hal.arm_seen_high_during_clear && hal.arm_seq.size() == 2 && !hal.arm_seq[0] && hal.arm_seq[1] && hal.sys_arm,
        "Core 构造须先拉低 SYS_ARM、清零 4 口使能后再拉高 SYS_ARM");
  CHECK(hal.latch_pulses == 0 && !hal.armed[0], "无模块时初始化不发 LATCH_RST 脉冲");

  auto step_ms = [&](uint32_t ms) {
    for (uint32_t k = 0; k < ms; k += 10) {
      hal.fake_ms += 10;
      hal.step(0.01f);
      core.poll();
      core.tick();
    }
  };

  hal.attach(0, "head-h1a", head_img);
  step_ms(40);
  CHECK(hal.latch_pulses == 0 && !hal.armed[0] && !hal.eff_5v(0), "消抖 50 ms 前不布防不上电");
  step_ms(60);
  CHECK(core.port(0).st == rwc::PState::Detect && hal.latch_pulses == 0 && !hal.armed[0], "单线分片扫描中途保持 Detect 且未提前布防");
  step_ms(60);
  CHECK(hal.latch_pulses == 1 && hal.armed[0] && !hal.latch_rst && hal.eff_5v(0) && !hal.eff_12v(0),
        "识别后脉冲布防、LATCH_RST 回低并先开 5 V（12 V 仍关）");
  step_ms(20);
  CHECK(hal.eff_5v(0) && hal.eff_12v(0) && hal.eff_usb(0), "5 V 稳定 20 ms 后开 12 V");
  step_ms(60);
  CHECK(core.port(0).st == rwc::PState::Ready, "口 0 进入 Ready");

  hal.attach(1, "arm-h1a", arm_img);
  hal.attach(3, "base-h1a", base_img);
  hal.attach(4, "hand-p1", p1_img);
  step_ms(900);
  CHECK(core.port(1).st == rwc::PState::Ready && core.port(3).st == rwc::PState::Ready && core.port(4).st == rwc::PState::Ready,
        "口 1/3/4 均进入 Ready");

  // 3) 运行中拔出：硬件立即掉电（无需等下一拍 tick）
  hal.detach(3);
  CHECK(!hal.armed[3] && !hal.eff_5v(3) && !hal.eff_12v(3) && !hal.eff_usb(3), "拔出口 3 硬件立即掉电");
  step_ms(20);
  CHECK(core.port(3).st == rwc::PState::Empty && !hal.p5[3] && !hal.p12[3], "固件将口 3 置 Empty 并清使能");

  // 4) 预断开关断开：硬件立即掉电且拒绝布防，固件置 Fault 不自动重脉冲
  hal.attach(3, "base-h1a", base_img);
  step_ms(300);
  CHECK(core.port(3).st == rwc::PState::Ready, "口 3 重新 Ready");
  hal.set_prebreak(3, true);
  CHECK(hal.det(3) && !hal.armed[3] && !hal.eff_5v(3) && !hal.eff_12v(3) && hal.latch_trip(3) && hal.efuse_fault(3),
        "预断开关断开立即撤防并触发 LATCH_TRIP");
  uint32_t pulses_pb = hal.latch_pulses;
  step_ms(20);
  CHECK(core.port(3).st == rwc::PState::Fault && !hal.p5[3] && hal.latch_pulses == pulses_pb,
        "预断断开后口 3 置 Fault、清 p5 且不自动脉冲");
  hal.pulse_latch_rst();                                     // 即使 p5=0 且收到脉冲，预断仍断开不得布防
  CHECK(!hal.armed[3], "预断未闭合时脉冲不得布防");
  hal.set_prebreak(3, false);
  hal.push_port_ctrl(10, "reset", 3);
  step_ms(300);
  CHECK(core.port(3).st == rwc::PState::Ready && hal.eff_12v(3), "闭合预断并 reset 后口 3 恢复 Ready");

  // 5) 瞬断弹回（< 10 ms）与 U52 跨口隔离（EN_5V_MCU=1 时封锁 LATCH_RST）
  SimServo* s_head = hal.servo(0, 7);
  CHECK(s_head && s_head->reg[0x28] == 1, "弹回前头舵机已上力");
  hal.bounce(0);
  CHECK(hal.det(0) && !hal.armed[0] && !hal.eff_5v(0) && !hal.eff_12v(0) && hal.latch_trip(0) && hal.efuse_fault(0),
        "瞬断弹回后 DET 恢复但锁存保持断开并拉低 ~FLT");
  CHECK(s_head && s_head->reg[0x28] == 0, "瞬断弹回后舵机力矩使能立即清零");
  hal.pulse_latch_rst();                                     // 模拟他口脉冲：此时口 0 的 EN_5V_MCU 仍为 1
  CHECK(!hal.armed[0] && !hal.eff_5v(0), "U52 跨口隔离：EN_5V_MCU=1 的弹回口不被他口脉冲误复归");
  CHECK(hal.armed[1] && hal.eff_12v(1) && hal.armed[3] && hal.eff_12v(3), "他口脉冲不影响运行中口 1/3");
  uint32_t pulses_b = hal.latch_pulses;
  step_ms(200);
  CHECK(core.port(0).st == rwc::PState::Fault && !hal.p5[0] && !hal.p12[0] && hal.latch_pulses == pulses_b,
        "弹回口置 Fault、清 p5/p12 后绝不盲目自动重脉冲");
  // 口 2 插入触发脉冲时，口 0 的 EN_5V_MCU=0 且状态为 Fault：即使锁存跟随置位也绝不上电
  hal.attach(2, "arm-h1a", arm_img);
  step_ms(300);
  CHECK(core.port(2).st == rwc::PState::Ready && core.port(0).st == rwc::PState::Fault && !hal.eff_5v(0) && !hal.eff_12v(0),
        "口 2 正常布防时口 0 仍保持 Fault 且零供电");
  hal.push_port_ctrl(11, "reset", 0);
  step_ms(300);
  CHECK(core.port(0).st == rwc::PState::Ready && hal.eff_12v(0), "reset 后口 0 恢复 Ready");

  // 6) 急停撤防、释放保持断开、无误报 overcurrent、resume + 确认键恢复（含腕口）
  hal.frames.clear();
  hal.set_estop(true);
  SimServo* s_arm = hal.servo(1, 1);
  CHECK(!hal.armed[0] && !hal.armed[1] && !hal.armed[2] && !hal.armed[3] && !hal.eff_5v(1) && !hal.eff_12v(1) && hal.mux_reset,
        "急停立即撤防全部 4 口并复位 TCA9546A");
  CHECK(s_arm && s_arm->reg[0x28] == 0, "急停后臂舵机力矩立即清零");
  step_ms(100);
  CHECK(core.safe_bits() == 2 && !hal.sys_arm && !hal.p5[0] && !hal.p5[1] && !hal.p12[1],
        "急停后固件置 S_ESTOP、拉低 SYS_ARM 并清零 EN_5V/12V");
  CHECK(hal.has_event("estop_pressed") && !hal.has_event("overcurrent") && !hal.has_event("port_detached"),
        "急停期间不误报 overcurrent 也不误判腕口拔出");
  CHECK(core.port(4).st == rwc::PState::Ready, "急停期间腕口保持 Ready");
  hal.set_estop(false);
  step_ms(50);
  CHECK(hal.has_event("estop_released") && !hal.sys_arm && !hal.armed[1] && !hal.eff_12v(1) && !hal.has_event("overcurrent"),
        "松开急停后 SYS_ARM 与锁存保持撤防，不自动上电");
  hal.push_port_ctrl(12, "resume");
  step_ms(20);
  hal.confirm_hold = true;
  step_ms(20);
  hal.confirm_hold = false;
  step_ms(220);                                              // 3 主口 + 1 腕口错峰复电（4 × 40 ms = 160 ms）
  CHECK(core.safe_bits() == 0 && hal.has_event("resumed") && hal.sys_arm && hal.armed[0] && hal.armed[1] && hal.eff_12v(1),
        "resume + 确认键后重新拉高 SYS_ARM、脉冲布防并恢复供电");
  CHECK(s_arm && s_arm->reg[0x28] == 1 && (hal.tca_out[1] & 0x11) == 0x11 && core.port(4).cap_ok && !hal.has_event("overcurrent"),
        "resume 后恢复舵机力矩、臂板 TCA9534 与腕口夹爪上限核对，且无误报 overcurrent");

  // 7) MCU 软复位（SYS_ARM=0 但 TCA9535 残留 p5/p12）与重启清零
  hal.soft_reset();
  CHECK(!hal.sys_arm && hal.p5[0] && !hal.armed[0] && !hal.eff_5v(0) && !hal.eff_12v(0) && hal.mux_reset,
        "软复位后即使 TCA9535 残留 p5/p12，硬件仍立即撤防并复位 TCA9546A");
  hal.arm_seen_high_during_clear = false;
  hal.arm_seq.clear();
  uint32_t pulses_sr = hal.latch_pulses;
  rwc::Core core2(hal);
  CHECK(!hal.arm_seen_high_during_clear && !hal.p5[0] && !hal.p12[0] && hal.sys_arm && !hal.armed[0] && hal.latch_pulses == pulses_sr,
        "重启构造在 SYS_ARM=0 下清零 TCA9535 残留后再拉高，且不提前布防");

  // 8) 带急停冷启动：SYS_ARM 保持低直到释放并 resume
  LatchHal hal3;
  hal3.use_fake_clock = true;
  hal3.attach(0, "head-h1a", head_img);
  hal3.set_estop(true);
  rwc::Core core3(hal3);
  CHECK(!hal3.sys_arm && hal3.latch_pulses == 0 && !hal3.armed[0], "急停状态下启动保持 SYS_ARM=0");
  for (int k = 0; k < 10; ++k) { hal3.fake_ms += 10; core3.tick(); }
  CHECK(core3.safe_bits() == 2 && !hal3.sys_arm && hal3.latch_pulses == 0 && !hal3.eff_5v(0),
        "急停启动后不识别不布防不上电");
  hal3.set_estop(false);
  for (int k = 0; k < 5; ++k) { hal3.fake_ms += 10; core3.tick(); }
  CHECK(!hal3.sys_arm && hal3.latch_pulses == 0 && !hal3.eff_5v(0), "急停启动后松开急停仍保持撤防");
}

void test_ow_async_chunking_and_boot_estop() {
  auto find_img = [](const char* key) -> const uint8_t* {
    for (const auto& v : vec::ID_VECS) if (!std::strcmp(v.key, key)) return v.img;
    return nullptr;
  };
  const uint8_t* head_img = find_img("head-h1a");
  const uint8_t* arm_img = find_img("arm-h1a");
  const uint8_t* base_img = find_img("base-h1a");
  const uint8_t* p1_img = find_img("hand-p1");
  SimHal::OwChip cable{};
  cable.img[0] = 'R'; cable.img[1] = 'W'; cable.img[2] = 0x21; cable.img[3] = 96;
  cable.img[4] = 0x04;   // 延长线芯片（class 0x04），扫描应跳过
  uint16_t ccrc = rwc::crc16_ccitt_false(cable.img, 0x5E);
  cable.img[0x5E] = static_cast<uint8_t>(ccrc & 0xFF);
  cable.img[0x5F] = static_cast<uint8_t>(ccrc >> 8);

  struct OwHal : SimHal {
    std::vector<uint8_t> rx;
    std::vector<std::vector<uint8_t>> frames;
    std::vector<uint8_t> cur;
    size_t host_read(uint8_t* buf, size_t max) override {
      size_t n = rx.size() < max ? rx.size() : max;
      if (n) { std::memcpy(buf, rx.data(), n); rx.erase(rx.begin(), rx.begin() + static_cast<ptrdiff_t>(n)); }
      return n;
    }
    void host_write(const uint8_t* b, size_t n) override {
      for (size_t i = 0; i < n; ++i) {
        if (b[i] == 0) { frames.push_back(cur); cur.clear(); }
        else cur.push_back(b[i]);
      }
    }
    void push_frame(uint8_t type, uint16_t seq, const mp::Writer& w) {
      uint8_t wire[256];
      size_t m = rwc::frame_build(type, 0, seq, 0, w.data(), w.size(), wire, sizeof(wire));
      rx.insert(rx.end(), wire, wire + m);
    }
    void push_list_ports(uint16_t seq) {
      uint8_t pl[16];
      mp::Writer w(pl, sizeof(pl));
      w.map(0);
      push_frame(rwc::LIST_PORTS, seq, w);
    }
    void push_resume(uint16_t seq) {
      uint8_t pl[64];
      mp::Writer w(pl, sizeof(pl));
      w.map(2); w.kv("caller", "human"); w.kv("op", "resume");
      push_frame(rwc::PORT_CTRL, seq, w);
    }
    void reset_ow_stats() {
      id_reads_tick = id_reads_max = id_reads_total = 0;
      ow_bytes_tick = ow_bytes_max = ow_bits_tick = ow_bits_max = 0;
      ow_us_tick = ow_us_max = ow_reads_started = ow_aborts = 0;
    }
  };

  auto tick_once = [](OwHal& h, rwc::Core& c) {
    h.fake_ms += 10;
    h.step(0.01f);
    c.poll();
    c.tick();
  };

  // (a) 1 芯、2 芯（臂+手）、4 芯（臂+手+2 延长线）单拍边界：≤ 16 B、≤ 32 bit、≤ 8960 µs（< 15 ms）、≤ 1 步/拍
  {
    OwHal hal;
    hal.use_fake_clock = true;
    rwc::Core core(hal);
    core.host_timeout_ms = 60000;
    rwc::CoreTest::set_hello(core, true);

    // 1 芯（head）
    hal.attach(0, "head-h1a", head_img);
    for (int k = 0; k < 25; ++k) tick_once(hal, core);
    CHECK(core.port(0).st == rwc::PState::Ready, "1 芯口 0 分片识别就绪");
    CHECK(hal.id_reads_max == 1 && hal.id_reads_total == 11, "1 芯应正好 11 拍且每拍 ≤ 1 步，实际 total=%u max=%u",
          hal.id_reads_total, hal.id_reads_max);
    CHECK(hal.ow_bytes_max == 16 && hal.ow_bits_max == 32 && hal.ow_us_max == 8960,
          "1 芯单拍上限 bytes=%u bits=%u us=%u", hal.ow_bytes_max, hal.ow_bits_max, hal.ow_us_max);

    // 2 芯（arm + hand）：同时验证扫描期间串口帧与看门狗/他口运动立即响应
    hal.reset_ow_stats();
    uint8_t pl[128];
    mp::Writer lw(pl, sizeof(pl));
    lw.map(5);
    lw.kv("call_id", "c1"); lw.kvi("port", 0); lw.kv("action", "look"); lw.kv("caller", "agent");
    lw.str("args"); lw.map(3);
    lw.str("yaw"); lw.f64(40.0); lw.str("pitch"); lw.f64(0.0); lw.str("speed"); lw.f64(60.0);
    hal.push_frame(rwc::INVOKE, 1, lw);
    tick_once(hal, core);
    float yaw_before = core.port(0).q[0];
    hal.attach(1, "arm-h1a", arm_img);
    hal.attach(4, "hand-p1", p1_img);
    bool saw_mid_detect = false;
    bool saw_mid_serial = false;
    bool saw_mid_motion = false;
    for (int k = 0; k < 35; ++k) {
      uint64_t kicks_before = hal.kicks;
      if (core.port(1).st == rwc::PState::Detect && hal.id_reads_total == 5 && !saw_mid_serial) {
        saw_mid_detect = true;
        size_t fb = hal.frames.size();
        hal.push_list_ports(2);
        tick_once(hal, core);
        saw_mid_serial = hal.frames.size() > fb;
      } else {
        tick_once(hal, core);
      }
      CHECK(hal.kicks == kicks_before + 1, "扫描期间每拍都喂看门狗");
      if (core.port(1).st == rwc::PState::Detect && hal.id_reads_total > 0 && core.port(0).q[0] > yaw_before)
        saw_mid_motion = true;
    }
    CHECK(core.port(1).st == rwc::PState::Ready, "2 芯口 1 分片识别就绪");
    CHECK(saw_mid_detect && saw_mid_serial && saw_mid_motion,
          "2 芯扫描中途串口帧与他口运动均即时推进（mid=%d ser=%d mot=%d）", saw_mid_detect, saw_mid_serial, saw_mid_motion);
    CHECK(hal.id_reads_max == 1 && hal.ow_bytes_max <= 16 && hal.ow_us_max == 8960,
          "2 芯单拍上限 max=%u bytes=%u us=%u", hal.id_reads_max, hal.ow_bytes_max, hal.ow_us_max);
    for (int k = 0; k < 40; ++k) tick_once(hal, core);
    CHECK(core.port(4).st == rwc::PState::Ready && hal.id_reads_total == 44,
          "2 芯臂+腕两口共 44 步且腕口就绪，实际 %u", hal.id_reads_total);

    // 4 芯（arm + hand + 2 颗 class 0x04 延长线芯片）
    hal.reset_ow_stats();
    hal.extra_ow[2].push_back(cable);
    hal.extra_ow[2].push_back(cable);
    hal.attach(2, "arm-h1a", arm_img);
    hal.attach(5, "hand-p1", p1_img);
    for (int k = 0; k < 130; ++k) tick_once(hal, core);
    CHECK(core.port(2).st == rwc::PState::Ready && core.port(5).st == rwc::PState::Ready,
          "4 芯（含 2 颗延长线芯片）臂与腕均正确跳过线缆并就绪");
    CHECK(hal.id_reads_max == 1 && hal.ow_bytes_max == 16 && hal.ow_bits_max == 32 && hal.ow_us_max == 8960,
          "4 芯单拍上限 max=%u bytes=%u bits=%u us=%u", hal.id_reads_max, hal.ow_bytes_max, hal.ow_bits_max, hal.ow_us_max);
    CHECK(hal.id_reads_total == 88, "4 芯臂+腕各 44 步合计 88 步，实际 %u", hal.id_reads_total);
  }

  // (b) CRC-16 错误自动重读 1 次恢复，单拍仍不阻塞
  {
    OwHal hal;
    hal.use_fake_clock = true;
    rwc::Core core(hal);
    hal.ow_corrupt_crc_once = true;
    hal.attach(3, "base-h1a", base_img);
    for (int k = 0; k < 40; ++k) tick_once(hal, core);
    CHECK(core.port(3).st == rwc::PState::Ready, "CRC-16 重试 1 次后口 3 恢复 Ready");
    CHECK(hal.ow_reads_started == 2 && hal.id_reads_total == 20 && hal.id_reads_max == 1 && hal.ow_us_max == 8960,
          "CRC 重试应启动 2 次读、共 20 步且单拍 ≤ 8960 µs（reads=%u total=%u max=%u us=%u）",
          hal.ow_reads_started, hal.id_reads_total, hal.id_reads_max, hal.ow_us_max);
  }

  // (c) Detect 中途拔出主口与父口：干净中止回 Empty 且不阻塞等待口
  {
    OwHal hal;
    hal.use_fake_clock = true;
    rwc::Core core(hal);
    hal.attach(0, "head-h1a", head_img);
    hal.attach(3, "base-h1a", base_img);
    for (int k = 0; k < 9; ++k) tick_once(hal, core);        // 消抖后口 0 扫描约 3 步
    CHECK(core.port(0).st == rwc::PState::Detect && hal.id_reads_total > 0 && hal.latch_pulses == 0,
          "口 0 处于分片扫描中途");
    uint32_t aborts_before = hal.ow_aborts;
    hal.detach(0);
    tick_once(hal, core);
    CHECK(core.port(0).st == rwc::PState::Empty && hal.ow_aborts > aborts_before && !hal.eff_5v(0) && hal.latch_pulses == 0,
          "中途拔出口 0 立即中止回 Empty 且不误布防");
    for (int k = 0; k < 25; ++k) tick_once(hal, core);
    CHECK(core.port(3).st == rwc::PState::Ready && core.port(0).st == rwc::PState::Empty,
          "口 0 中止后等待中的口 3 顺利就绪");

    // 腕口 4 分片扫描中途拔出父臂口 1
    hal.attach(1, "arm-h1a", arm_img);
    for (int k = 0; k < 25; ++k) tick_once(hal, core);
    CHECK(core.port(1).st == rwc::PState::Ready, "父臂口 1 先就绪");
    hal.attach(4, "hand-p1", p1_img);
    for (int k = 0; k < 9; ++k) tick_once(hal, core);
    CHECK(core.port(4).st == rwc::PState::Detect, "腕口 4 处于分片扫描中途");
    hal.detach(1);
    tick_once(hal, core);
    CHECK(core.port(1).st == rwc::PState::Empty && core.port(4).st == rwc::PState::Empty,
          "父臂中途拔出后腕口 4 立即中止并回 Empty");
  }

  // (d) Detect 中途按下急停：当拍中止扫描、保持撤防、不发脉冲
  {
    OwHal hal;
    hal.use_fake_clock = true;
    rwc::Core core(hal);
    hal.attach(0, "head-h1a", head_img);
    for (int k = 0; k < 9; ++k) tick_once(hal, core);
    uint32_t steps_at_estop = hal.id_reads_total;
    hal.set_estop(true);
    for (int k = 0; k < 5; ++k) tick_once(hal, core);
    CHECK(core.safe_bits() == 2 && !hal.sys_arm && hal.latch_pulses == 0 && hal.id_reads_total == steps_at_estop,
          "急停立即中止扫描并停止后续 1-Wire 访问（before=%u after=%u）", steps_at_estop, hal.id_reads_total);
  }

  // (e) 单口扫描超时（Busy 卡死）：1500 ms 后置 Fault 并释放游标给下一口
  {
    struct StallHal : NullHal {
      uint32_t now_ms = 0;
      bool present[4] = {true, true, false, false};
      int active = -1;
      bool saw_p1 = false;
      uint32_t millis() override { return now_ms; }
      bool det(int port) override { return port >= 0 && port < 4 && present[port]; }
      bool ow_search_begin(int bus_port) override { active = bus_port; if (bus_port == 1) saw_p1 = true; return true; }
      rwc::OwSearch ow_search_step(uint8_t*, uint8_t) override {
        return active == 0 ? rwc::OwSearch::Busy : rwc::OwSearch::Done;
      }
      void ow_abort() override { active = -1; }
    } hal;
    rwc::Core core(hal);
    for (uint32_t t = 0; t <= 1650; t += 10) { hal.now_ms = t; core.tick(); }
    CHECK(core.port(0).st == rwc::PState::Fault && std::strstr(core.port(0).detail, "超时") != nullptr,
          "卡死口 0 应在 1500 ms 后置 Fault 并写明超时，实际 st=%d detail=%s",
          static_cast<int>(core.port(0).st), core.port(0).detail);
    CHECK(hal.saw_p1 && core.port(1).st == rwc::PState::Fault, "口 0 超时后游标释放给口 1");
  }

  // (f) 构造期间急停且在首次 tick 前松开：safe_ 须保持 S_ESTOP，避免 disarmed_=true 且 safe_=0
  {
    OwHal hal;
    hal.use_fake_clock = true;
    hal.attach(0, "head-h1a", head_img);
    hal.set_estop(true);
    rwc::Core core(hal);
    core.host_timeout_ms = 60000;
    rwc::CoreTest::set_hello(core, true);
    CHECK(core.safe_bits() == 2 && !hal.sys_arm, "急停冷启动构造结束即置 S_ESTOP 且 SYS_ARM=0");
    hal.set_estop(false);
    for (int k = 0; k < 10; ++k) tick_once(hal, core);
    CHECK(core.safe_bits() == 2 && !hal.sys_arm && hal.latch_pulses == 0 && !hal.eff_5v(0),
          "首次 tick 前松开急停仍保持 S_ESTOP 且不自动布防");
    hal.push_resume(9);
    tick_once(hal, core);
    tick_once(hal, core);
    hal.confirm_hold = true;
    tick_once(hal, core);
    hal.confirm_hold = false;
    for (int k = 0; k < 30; ++k) tick_once(hal, core);
    CHECK(core.safe_bits() == 0 && hal.sys_arm && core.port(0).st == rwc::PState::Ready,
          "resume + 确认键后解除 S_ESTOP、布防并就绪");
  }
}

void test_wrist_passive_tool_12v_off() {
  auto find_img = [](const char* key) -> const uint8_t* {
    for (const auto& v : vec::ID_VECS) if (!std::strcmp(v.key, key)) return v.img;
    return nullptr;
  };
  const uint8_t* arm_img = find_img("arm-h1a");
  const uint8_t* t1_img = find_img("tool-t1");
  const uint8_t* g1_img = find_img("tool-g1");
  const uint8_t* p1_img = find_img("hand-p1");
  const uint8_t* v1_img = find_img("hand-v1");
  CHECK(arm_img && t1_img && g1_img && p1_img && v1_img, "腕口 12 V 测试所需识别向量齐全");
  if (!arm_img || !t1_img || !g1_img || !p1_img || !v1_img) return;

  struct WristHal : SimHal {
    std::vector<uint8_t> rx;
    size_t host_read(uint8_t* buf, size_t max) override {
      size_t n = rx.size() < max ? rx.size() : max;
      if (n) { std::memcpy(buf, rx.data(), n); rx.erase(rx.begin(), rx.begin() + static_cast<ptrdiff_t>(n)); }
      return n;
    }
    void push_resume(uint16_t seq) {
      uint8_t pl[64], wire[128];
      mp::Writer w(pl, sizeof(pl));
      w.map(2); w.kv("caller", "human"); w.kv("op", "resume");
      size_t m = rwc::frame_build(rwc::PORT_CTRL, 0, seq, 0, w.data(), w.size(), wire, sizeof(wire));
      rx.insert(rx.end(), wire, wire + m);
    }
  };
  auto run_ticks = [](WristHal& h, rwc::Core& c, int n) {
    for (int k = 0; k < n; ++k) { h.fake_ms += 10; h.step(0.01f); c.poll(); c.tick(); }
  };

  WristHal hal;
  hal.use_fake_clock = true;
  rwc::Core core(hal);
  core.host_timeout_ms = 60000;
  rwc::CoreTest::set_hello(core, true);

  // (a) 首次上电：双臂 + 右腕 T1 + 左腕 G1，均应仅开 5 V（P0=1, P4=0 -> 0x01）
  hal.attach(1, "arm-h1a", arm_img);
  hal.attach(2, "arm-h1a", arm_img);
  run_ticks(hal, core, 60);
  CHECK(core.port(1).st == rwc::PState::Ready && core.port(2).st == rwc::PState::Ready, "双臂就绪");
  hal.attach(4, "tool-t1", t1_img);
  hal.attach(5, "tool-g1", g1_img);
  run_ticks(hal, core, 90);
  CHECK(core.port(4).st == rwc::PState::Ready && hal.tca_out[1] == 0x01,
        "右腕 tool-t1 首次上电仅开 5 V（tca=0x%02x）", hal.tca_out[1]);
  CHECK(core.port(5).st == rwc::PState::Ready && hal.tca_out[2] == 0x01,
        "左腕 tool-g1 首次上电仅开 5 V（tca=0x%02x）", hal.tca_out[2]);

  // (b) 急停后 resume 复电：rearm_ports 不得把 T1/G1 的腕口 12 V 打开
  hal.set_estop(true);
  run_ticks(hal, core, 5);
  CHECK(hal.tca_out[1] == 0x00 && hal.tca_out[2] == 0x00, "急停后双腕 TCA9534 清零");
  hal.set_estop(false);
  run_ticks(hal, core, 5);
  hal.push_resume(1);
  run_ticks(hal, core, 2);
  hal.confirm_hold = true;
  run_ticks(hal, core, 2);
  hal.confirm_hold = false;
  run_ticks(hal, core, 30);
  CHECK(core.safe_bits() == 0 && core.port(4).st == rwc::PState::Ready && core.port(5).st == rwc::PState::Ready,
        "resume 后双腕无源工具保持就绪");
  CHECK(hal.tca_out[1] == 0x01 && hal.tca_out[2] == 0x01,
        "resume 后 T1/G1 腕口仍仅开 5 V（r=0x%02x l=0x%02x）", hal.tca_out[1], hal.tca_out[2]);

  // (c) 热插拔切换：hand-p1 / hand-v1 正常开 12 V（0x11），切回 tool-g1 再关 12 V（0x01），再切回 hand-p1 恢复 0x11
  hal.detach(4);
  run_ticks(hal, core, 10);
  CHECK(core.port(4).st == rwc::PState::Empty && hal.tca_out[1] == 0x00, "拔出 T1 后右腕断电");
  hal.attach(4, "hand-p1", p1_img);
  run_ticks(hal, core, 50);
  CHECK(core.port(4).st == rwc::PState::Ready && hal.tca_out[1] == 0x11,
        "热插拔 hand-p1 后右腕开 5 V + 12 V（tca=0x%02x）", hal.tca_out[1]);
  hal.detach(4);
  run_ticks(hal, core, 10);
  hal.attach(4, "tool-g1", g1_img);
  run_ticks(hal, core, 50);
  CHECK(core.port(4).st == rwc::PState::Ready && hal.tca_out[1] == 0x01,
        "切回 tool-g1 后右腕 12 V 保持断开（tca=0x%02x）", hal.tca_out[1]);
  hal.detach(4);
  run_ticks(hal, core, 10);
  hal.attach(4, "hand-v1", v1_img);
  run_ticks(hal, core, 50);
  CHECK(core.port(4).st == rwc::PState::Ready && hal.tca_out[1] == 0x11,
        "热插拔 hand-v1 后右腕开 5 V + 12 V（tca=0x%02x）", hal.tca_out[1]);

  // (d) 混合配置（右腕 hand-v1 + 左腕 tool-g1）急停复电：右腕 0x11、左腕 0x01
  hal.set_estop(true);
  run_ticks(hal, core, 5);
  hal.set_estop(false);
  run_ticks(hal, core, 5);
  hal.push_resume(2);
  run_ticks(hal, core, 2);
  hal.confirm_hold = true;
  run_ticks(hal, core, 2);
  hal.confirm_hold = false;
  run_ticks(hal, core, 30);
  CHECK(hal.tca_out[1] == 0x11 && hal.tca_out[2] == 0x01,
        "混合配置 resume 后 hand-v1=0x11、tool-g1=0x01（r=0x%02x l=0x%02x）", hal.tca_out[1], hal.tca_out[2]);

  // (e) 非无源类（class=0x02 function，hand-v1）但 H 扩展 v12_max_ma == 0：同样保持 12 V 断开且正常就绪
  uint8_t zero12[128];
  std::memcpy(zero12, v1_img, sizeof(zero12));
  zero12[0x44] = 0;
  zero12[0x45] = 0;
  uint16_t zcrc = rwc::crc16_ccitt_false(zero12, 0x5E);
  zero12[0x5E] = static_cast<uint8_t>(zcrc & 0xFF);
  zero12[0x5F] = static_cast<uint8_t>(zcrc >> 8);
  hal.detach(4);
  run_ticks(hal, core, 10);
  hal.attach(4, "hand-v1", zero12);
  run_ticks(hal, core, 50);
  CHECK(zero12[4] == 0x02 && core.port(4).st == rwc::PState::Ready && hal.tca_out[1] == 0x01,
        "class=function 且 v12_max_ma=0 仅开 5 V 且就绪（st=%d tca=0x%02x）",
        static_cast<int>(core.port(4).st), hal.tca_out[1]);
}

void test_rearm_stagger_and_estop_abort() {
  auto find_img = [](const char* key) -> const uint8_t* {
    for (const auto& v : vec::ID_VECS) if (!std::strcmp(v.key, key)) return v.img;
    return nullptr;
  };
  const uint8_t* head_img = find_img("head-h1a");
  const uint8_t* arm_img = find_img("arm-h1a");
  const uint8_t* base_img = find_img("base-h1a");
  const uint8_t* p1_img = find_img("hand-p1");
  const uint8_t* g1_img = find_img("tool-g1");
  CHECK(head_img && arm_img && base_img && p1_img && g1_img, "错峰复电测试所需识别向量齐全");
  if (!head_img || !arm_img || !base_img || !p1_img || !g1_img) return;

  struct RearmHal : SimHal {
    std::vector<uint8_t> rx;
    std::vector<std::vector<uint8_t>> frames;
    std::vector<uint8_t> cur;
    bool recording = false;
    struct RailEv { uint32_t ms; int port; };
    std::vector<RailEv> p5_on, p12_on;
    uint32_t tca_init_ms[3] = {0, 0, 0};
    uint32_t imu_init_ms = 0;
    uint32_t nau_init_ms = 0;
    uint32_t gripper_bus_ms = 0;
    bool saw_g1_12v = false;
    bool prev_tca5[3] = {false, false, false};
    bool prev_tca12[3] = {false, false, false};

    void clear_trace() {
      p5_on.clear();
      p12_on.clear();
      tca_init_ms[1] = tca_init_ms[2] = imu_init_ms = nau_init_ms = gripper_bus_ms = 0;
      saw_g1_12v = false;
      prev_tca5[1] = prev_tca5[2] = prev_tca12[1] = prev_tca12[2] = false;
      frames.clear();
    }
    size_t host_read(uint8_t* buf, size_t max) override {
      size_t n = rx.size() < max ? rx.size() : max;
      if (n) { std::memcpy(buf, rx.data(), n); rx.erase(rx.begin(), rx.begin() + static_cast<ptrdiff_t>(n)); }
      return n;
    }
    void host_write(const uint8_t* b, size_t n) override {
      for (size_t i = 0; i < n; ++i) {
        if (b[i] == 0) { frames.push_back(cur); cur.clear(); }
        else cur.push_back(b[i]);
      }
    }
    void power_5v(int port, bool on) override {
      bool was = (port >= 0 && port < 4) ? p5[port] : false;
      SimHal::power_5v(port, on);
      if (recording && !was && on) p5_on.push_back({millis(), port});
    }
    void power_12v(int port, bool on) override {
      bool was = (port >= 0 && port < 4) ? p12[port] : false;
      SimHal::power_12v(port, on);
      if (recording && !was && on) p12_on.push_back({millis(), port});
    }
    bool i2c_write(int port, uint8_t addr, uint8_t reg, const uint8_t* buf, size_t n) override {
      bool ok = SimHal::i2c_write(port, addr, reg, buf, n);
      if (recording && ok) {
        if (addr == 0x20 && reg == 0x03 && (port == 1 || port == 2) && tca_init_ms[port] == 0)
          tca_init_ms[port] = millis();
        if (addr == 0x20 && reg == 0x01 && (port == 1 || port == 2) && n >= 1) {
          int wport = port == 1 ? 4 : 5;
          bool on5 = (buf[0] & 0x01) != 0;
          bool on12 = (buf[0] & 0x10) != 0;
          if (!prev_tca5[port] && on5) p5_on.push_back({millis(), wport});
          if (!prev_tca12[port] && on12) p12_on.push_back({millis(), wport});
          if (wport == 5 && on12) saw_g1_12v = true;
          prev_tca5[port] = on5;
          prev_tca12[port] = on12;
        }
        if (addr == 0x6A && reg == 0x10 && port == 3 && imu_init_ms == 0) imu_init_ms = millis();
        if (addr == 0x2A && reg == 0x00 && port == 4 && nau_init_ms == 0) nau_init_ms = millis();
      }
      return ok;
    }
    size_t bus_txrx(int bus, const uint8_t* tx, size_t n, uint8_t* rbuf, size_t rxmax, uint32_t timeout_us) override {
      if (recording && bus == 1 && n >= 4 && tx[2] == 6 && gripper_bus_ms == 0) gripper_bus_ms = millis();
      return SimHal::bus_txrx(bus, tx, n, rbuf, rxmax, timeout_us);
    }
    void push_resume(uint16_t seq) {
      uint8_t pl[64], wire[128];
      mp::Writer w(pl, sizeof(pl));
      w.map(2); w.kv("caller", "human"); w.kv("op", "resume");
      size_t m = rwc::frame_build(rwc::PORT_CTRL, 0, seq, 0, w.data(), w.size(), wire, sizeof(wire));
      rx.insert(rx.end(), wire, wire + m);
    }
    bool has_event(const char* name) const {
      for (const auto& f : frames) {
        uint8_t dec[rwc::MAX_FRAME + 8];
        size_t dn = 0;
        rwc::FrameHdr h{};
        const uint8_t* pl = nullptr;
        static mp::Doc d;
        if (!rwc::cobs_decode(f.data(), f.size(), dec, sizeof(dec), &dn)) continue;
        if (!rwc::frame_parse(dec, dn, h, pl) || h.type != rwc::EVENT || !d.parse(pl, h.len)) continue;
        if (mp::Doc::is_str(d.get(d.root(), "event"), name)) return true;
      }
      return false;
    }
    bool has_reply(uint8_t type, uint16_t ref, int64_t code) const {
      for (const auto& f : frames) {
        uint8_t dec[rwc::MAX_FRAME + 8];
        size_t dn = 0;
        rwc::FrameHdr h{};
        const uint8_t* pl = nullptr;
        static mp::Doc d;
        if (!rwc::cobs_decode(f.data(), f.size(), dec, sizeof(dec), &dn)) continue;
        if (!rwc::frame_parse(dec, dn, h, pl) || h.type != type || h.ref != ref || !d.parse(pl, h.len)) continue;
        const mp::Val* cv = d.get(d.root(), "code");
        if (cv && cv->t == mp::T::Int && cv->i == code) return true;
      }
      return false;
    }
  };
  auto run_ticks = [](RearmHal& h, rwc::Core& c, int n) {
    for (int k = 0; k < n; ++k) { h.fake_ms += 10; h.step(0.01f); c.poll(); c.tick(); }
  };

  RearmHal hal;
  hal.use_fake_clock = true;
  rwc::Core core(hal);
  core.host_timeout_ms = 60000;
  rwc::CoreTest::set_hello(core, true);

  // 满载 6 口：头 0、右臂 1、左臂 2、底盘 3、右腕 hand-p1 4、左腕 tool-g1 5
  hal.attach(0, "head-h1a", head_img);
  hal.attach(1, "arm-h1a", arm_img);
  hal.attach(2, "arm-h1a", arm_img);
  hal.attach(3, "base-h1a", base_img);
  run_ticks(hal, core, 120);
  hal.attach(4, "hand-p1", p1_img);
  hal.attach(5, "tool-g1", g1_img);
  run_ticks(hal, core, 100);
  bool all_ready = true;
  for (int i = 0; i < rwc::NPORT; ++i) all_ready = all_ready && (core.port(i).st == rwc::PState::Ready);
  CHECK(all_ready, "满载 6 口初始全部就绪");

  // (a) 急停后 resume：6 口错峰复电，每口 5 V -> 20 ms -> 12 V -> 20 ms，无同时浪涌，外设均在稳压后初始化，tool-g1 12 V 保持断开
  hal.set_estop(true);
  run_ticks(hal, core, 5);
  hal.set_estop(false);
  run_ticks(hal, core, 5);
  hal.clear_trace();
  hal.recording = true;
  hal.push_resume(21);
  run_ticks(hal, core, 2);
  hal.confirm_hold = true;
  run_ticks(hal, core, 2);
  hal.confirm_hold = false;
  run_ticks(hal, core, 1);                                   // 刚松开确认键第 1 拍：仅口 0 开 5 V，尚未完成
  CHECK(core.rearming() && hal.eff_5v(0) && !hal.eff_12v(0) && !hal.eff_5v(1) && !hal.has_event("resumed"),
        "错峰复电首拍仅口 0 开 5 V 且未提前发 resumed");
  run_ticks(hal, core, 30);                                  // 300 ms 足够 4 主口 + 2 腕口完成（约 220 ms）
  hal.recording = false;

  CHECK(!core.rearming() && hal.has_event("resumed") && hal.has_reply(rwc::PORT_CTRL, 21, rwc::OK),
        "错峰复电完成后发 resumed 与 PORT_CTRL OK");
  CHECK(hal.p12_on.size() == 5, "5 个有源口（0..3 与右腕 4）各开启一次 12 V，实际 %zu", hal.p12_on.size());
  bool stagger_ok = hal.p12_on.size() == 5;
  for (size_t k = 1; k < hal.p12_on.size(); ++k) {
    if (hal.p12_on[k].ms - hal.p12_on[k - 1].ms < 20) stagger_ok = false;
  }
  CHECK(stagger_ok, "任意两口 12 V 开启间隔 >= 20 ms（无同时浪涌）");
  auto find_ms = [](const std::vector<RearmHal::RailEv>& v, int port) -> uint32_t {
    for (const auto& e : v) if (e.port == port) return e.ms;
    return 0;
  };
  bool settle5_ok = true;
  for (int p : {0, 1, 2, 3, 4}) {
    uint32_t t5 = find_ms(hal.p5_on, p), t12 = find_ms(hal.p12_on, p);
    if (!t5 || !t12 || t12 - t5 < 20) settle5_ok = false;
  }
  CHECK(settle5_ok, "每口 12 V 均在同口 5 V 稳压 >= 20 ms 后开启");
  CHECK(hal.tca_init_ms[1] >= find_ms(hal.p5_on, 1) + 20 && hal.tca_init_ms[2] >= find_ms(hal.p5_on, 2) + 20 &&
            hal.imu_init_ms >= find_ms(hal.p5_on, 3) + 20,
        "臂板 TCA9534 与底盘 IMU 均在各自 5 V 稳压 >= 20 ms 后初始化");
  CHECK(hal.nau_init_ms >= find_ms(hal.p12_on, 4) + 20 && hal.gripper_bus_ms >= find_ms(hal.p12_on, 4) + 20 &&
            core.port(4).cap_ok,
        "右腕 hand-p1 的 NAU7802 与 cap_gripper 在腕口 12 V 稳压 >= 20 ms 后执行且核对通过");
  CHECK(!hal.saw_g1_12v && hal.tca_out[2] == 0x01 && hal.tca_out[1] == 0x11 && !hal.has_event("overcurrent"),
        "错峰复电后左腕 tool-g1 12 V 保持断开（0x01）、右腕 hand-p1 为 0x11、无误报过流");

  // (b) 错峰中途拍急停：立即撤防清零并回 E_SAFE_STOP，后续未轮到的口不得上电，再次 resume 可完整恢复
  hal.set_estop(true);
  run_ticks(hal, core, 5);
  hal.set_estop(false);
  run_ticks(hal, core, 5);
  hal.clear_trace();
  hal.recording = true;
  hal.push_resume(22);
  run_ticks(hal, core, 2);
  hal.confirm_hold = true;
  run_ticks(hal, core, 2);
  hal.confirm_hold = false;
  run_ticks(hal, core, 5);                                   // 50 ms：口 0 已完成，口 1 正处 5 V 稳压，口 2/3 未上电
  CHECK(core.rearming() && hal.eff_12v(0) && !hal.eff_12v(2) && !hal.eff_12v(3),
        "错峰中途 50 ms 时口 0 已通电、口 2/3 尚未开启");
  hal.set_estop(true);
  run_ticks(hal, core, 3);
  hal.recording = false;
  CHECK(!core.rearming() && !hal.sys_arm && !hal.p5[0] && !hal.p5[1] && !hal.p12[0] && !hal.p12[1] &&
            hal.tca_out[1] == 0 && hal.tca_out[2] == 0 && core.safe_bits() == 2,
        "错峰中途触发急停立即撤防清零全部 p5/p12 与 TCA9534");
  CHECK(find_ms(hal.p12_on, 2) == 0 && find_ms(hal.p12_on, 3) == 0 &&
            hal.has_reply(rwc::ERROR, 22, rwc::E_SAFE_STOP),
        "中途急停后口 2/3 从未开 12 V，且待决 resume 立即回 E_SAFE_STOP");

  // 释放急停后再次 resume，全部 6 口完整恢复
  hal.set_estop(false);
  run_ticks(hal, core, 5);
  hal.clear_trace();
  hal.push_resume(23);
  run_ticks(hal, core, 2);
  hal.confirm_hold = true;
  run_ticks(hal, core, 2);
  hal.confirm_hold = false;
  run_ticks(hal, core, 30);
  CHECK(!core.rearming() && core.safe_bits() == 0 && hal.has_reply(rwc::PORT_CTRL, 23, rwc::OK) &&
            hal.eff_12v(0) && hal.eff_12v(1) && hal.eff_12v(2) && hal.eff_12v(3) &&
            hal.tca_out[1] == 0x11 && hal.tca_out[2] == 0x01,
        "中途急停后再次 resume 完整恢复全部 6 口");
}

void test_ina219_telemetry_and_fallback() {
  // (a) INA219 寄存器解码（TI SBOS448，R1 = 2 mΩ -> 10 µV/LSB / 2 mΩ = 5 mA/LSB，bus = 4 mV/LSB）
  CHECK(rwc::ina219_decode_bus_mv(static_cast<uint16_t>((12000u / 4u) << 3)) == 12000u, "INA219 12.000 V 总线解码");
  CHECK(rwc::ina219_decode_bus_mv(static_cast<uint16_t>(((11100u / 4u) << 3) | 0x02u)) == 11100u,
        "INA219 总线解码忽略 CNVR/OVF 低 3 位");
  CHECK(rwc::ina219_decode_current_ma(6000) == 30000, "INA219 +60 mV @ 2 mΩ = +30000 mA");
  CHECK(rwc::ina219_decode_current_ma(-400) == -2000, "INA219 -4 mV @ 2 mΩ = -2000 mA（充电反向电流）");
  CHECK(rwc::ina219_decode_current_ma(32000) == 160000, "INA219 +320 mV 满量程 @ 2 mΩ = +160000 mA");

  // (b) 10 Hz 轮询、LIST_PORTS core.vbat + 可选 core.ibat_ma、以及 NACK 优雅回退至 ADC vbat()
  struct InaHal : SimHal {
    std::vector<std::vector<uint8_t>> frames;
    std::vector<uint8_t> cur;
    void host_write(const uint8_t* b, size_t n) override {
      for (size_t i = 0; i < n; ++i) {
        if (b[i] == 0) { frames.push_back(cur); cur.clear(); }
        else cur.push_back(b[i]);
      }
    }
  } hal;
  hal.use_fake_clock = true;
  hal.vb = 11.4f;                                            // ADC 读数 11.4 V（与 INA219 区分）
  hal.ina219_present = true;
  hal.ina219_bus_mv = 12340;
  hal.ina219_current_ma = 4565;                              // 5 mA/LSB 精确整除
  rwc::Core core(hal);
  core.host_timeout_ms = 60000;
  rwc::CoreTest::set_hello(core, true);

  for (int k = 0; k < 100; ++k) { hal.fake_ms += 10; core.tick(); }
  CHECK(hal.ina219_reads == 10, "1000 ms 内 INA219 按 10 Hz 轮询 10 次，实际 %u", hal.ina219_reads);
  CHECK(core.ina219_ok() && core.ina219_bus_mv() == 12340 && core.ina219_current_ma() == 4565,
        "Core 追踪 INA219 总线电压与电流");

  auto parse_core_map = [&](double& out_vbat, bool& has_ibat, int64_t& out_ibat) {
    hal.frames.clear();
    rwc::CoreTest::list_ports(core, 31);
    if (hal.frames.empty()) return false;
    uint8_t dec[rwc::MAX_FRAME + 8];
    size_t dn = 0;
    rwc::FrameHdr h{};
    const uint8_t* pl = nullptr;
    static mp::Doc d;
    if (!rwc::cobs_decode(hal.frames.back().data(), hal.frames.back().size(), dec, sizeof(dec), &dn)) return false;
    if (!rwc::frame_parse(dec, dn, h, pl) || h.type != rwc::PORTS || !d.parse(pl, h.len)) return false;
    const mp::Val* cm = d.get(d.root(), "core");
    if (!cm || cm->t != mp::T::Map) return false;
    if (!mp::Doc::num(d.get(cm, "vbat"), out_vbat)) return false;
    const mp::Val* ib = d.get(cm, "ibat_ma");
    has_ibat = ib && ib->t == mp::T::Int;
    out_ibat = has_ibat ? ib->i : 0;
    return true;
  };
  double vb = 0;
  bool has_ib = false;
  int64_t ib = 0;
  CHECK(parse_core_map(vb, has_ib, ib) && std::fabs(vb - 12.34) < 1e-3 && has_ib && ib == 4565,
        "INA219 在线时 LIST_PORTS 上报 INA219 vbat=12.34 与 ibat_ma=4565（实际 %.3f / %d / %lld）",
        vb, has_ib ? 1 : 0, static_cast<long long>(ib));

  // NACK 回退：关闭 ina219_present，下个 100 ms 周期自动切回 ADC vbat() 且省略 ibat_ma、不触发低电
  hal.ina219_present = false;
  for (int k = 0; k < 12; ++k) { hal.fake_ms += 10; core.tick(); }
  CHECK(!core.ina219_ok() && core.safe_bits() == 0, "INA219 NACK 后清 ina219_ok 且不误触发安全停止");
  CHECK(parse_core_map(vb, has_ib, ib) && std::fabs(vb - 11.4) < 0.05 && !has_ib,
        "INA219 NACK 后回退至 ADC vbat=11.4 且不输出 ibat_ma（实际 %.3f / %d）", vb, has_ib ? 1 : 0);

  // INA219 在线欠压（9.6 V < 9.9 V）：只跌一次读数不停机，持续 1 s 才触发 S_BATT
  hal.ina219_present = true;
  hal.ina219_bus_mv = 9600;
  for (int k = 0; k < 12; ++k) { hal.fake_ms += 10; core.tick(); }
  CHECK(core.ina219_ok() && core.ina219_bus_mv() == 9600 && core.safe_bits() == 0, "INA219 一次读到 9.6 V 不停机");
  for (int k = 0; k < 110; ++k) { hal.fake_ms += 10; core.tick(); }
  CHECK(core.ina219_ok() && (core.safe_bits() & 4u) != 0, "INA219 持续 1 s 读到 9.6 V 触发 S_BATT 保护停止");
}

void test_power_current_guard() {
  const uint8_t* arm_img = nullptr;
  const uint8_t* base_img = nullptr;
  for (const auto& v : vec::ID_VECS) {
    if (!std::strcmp(v.key, "arm-h1a")) arm_img = v.img;
    if (!std::strcmp(v.key, "base-h1a")) base_img = v.img;
  }
  CHECK(arm_img != nullptr && base_img != nullptr, "POWER-001 测试找到 arm-h1a 与 base-h1a 识别向量");
  if (!arm_img || !base_img) return;

  struct PowerHal : SimHal {
    std::vector<uint8_t> rx_in;
    std::vector<std::vector<uint8_t>> frames;
    std::vector<uint8_t> cur;
    size_t host_read(uint8_t* buf, size_t max) override {
      size_t n = rx_in.size() < max ? rx_in.size() : max;
      if (n) { std::memcpy(buf, rx_in.data(), n); rx_in.erase(rx_in.begin(), rx_in.begin() + static_cast<ptrdiff_t>(n)); }
      return n;
    }
    void host_write(const uint8_t* b, size_t n) override {
      for (size_t i = 0; i < n; ++i) {
        if (b[i] == 0) { frames.push_back(cur); cur.clear(); }
        else cur.push_back(b[i]);
      }
    }
    void push_frame(uint8_t type, uint16_t seq, const mp::Writer& w) {
      uint8_t wire[rwc::MAX_FRAME + 32];
      size_t m = rwc::frame_build(type, rwc::F_ACK_REQ, seq, 0, w.data(), w.size(), wire, sizeof(wire));
      rx_in.insert(rx_in.end(), wire, wire + m);
    }
    void push_resume(uint16_t seq) {
      uint8_t pl[64];
      mp::Writer w(pl, sizeof(pl));
      w.map(2); w.kv("caller", "human"); w.kv("op", "resume");
      push_frame(rwc::PORT_CTRL, seq, w);
    }
    void push_move_arm(uint16_t seq, const char* call_id, double s1_deg, double speed_deg_s) {
      uint8_t pl[256];
      mp::Writer w(pl, sizeof(pl));
      w.map(5);
      w.kvi("port", 1);
      w.kv("action", "move_joints");
      w.kv("caller", "human");
      w.kv("call_id", call_id);
      w.str("args");
      w.map(7);
      w.kv("s1", s1_deg); w.kv("s2", -6.0); w.kv("s3", 40.0); w.kv("s4", -40.0); w.kv("s5", 0.0);
      w.kv("speed", speed_deg_s); w.kvi("duration_ms", 0);
      push_frame(rwc::INVOKE, seq, w);
    }
    void push_base_vel(uint16_t seq, const char* call_id, double vx_mm_s) {
      uint8_t pl[256];
      mp::Writer w(pl, sizeof(pl));
      w.map(5);
      w.kvi("port", 3);
      w.kv("action", "set_velocity");
      w.kv("caller", "human");
      w.kv("call_id", call_id);
      w.str("args");
      w.map(5);
      w.kv("vx", vx_mm_s); w.kv("vy", 0.0); w.kv("wz", 0.0); w.kv("accel", 400.0); w.kv("ttl_ms", 500.0);
      push_frame(rwc::INVOKE, seq, w);
    }
    int count_event(const char* name, const char* sev = nullptr, const char* cause = nullptr) const {
      int cnt = 0;
      for (const auto& f : frames) {
        uint8_t dec[rwc::MAX_FRAME + 8];
        size_t dn = 0;
        rwc::FrameHdr h{};
        const uint8_t* pl = nullptr;
        static mp::Doc d;
        if (!rwc::cobs_decode(f.data(), f.size(), dec, sizeof(dec), &dn)) continue;
        if (!rwc::frame_parse(dec, dn, h, pl) || h.type != rwc::EVENT || !d.parse(pl, h.len)) continue;
        if (!mp::Doc::is_str(d.get(d.root(), "event"), name)) continue;
        if (sev && !mp::Doc::is_str(d.get(d.root(), "severity"), sev)) continue;
        if (cause) {
          const mp::Val* dm = d.get(d.root(), "data");
          if (!dm || !mp::Doc::is_str(d.get(dm, "cause"), cause)) continue;
        }
        ++cnt;
      }
      return cnt;
    }
    bool has_reply(uint8_t type, uint16_t ref, int64_t code) const {
      for (const auto& f : frames) {
        uint8_t dec[rwc::MAX_FRAME + 8];
        size_t dn = 0;
        rwc::FrameHdr h{};
        const uint8_t* pl = nullptr;
        static mp::Doc d;
        if (!rwc::cobs_decode(f.data(), f.size(), dec, sizeof(dec), &dn)) continue;
        if (!rwc::frame_parse(dec, dn, h, pl) || h.type != type || h.ref != ref || !d.parse(pl, h.len)) continue;
        const mp::Val* c = d.get(d.root(), "code");
        if (c && c->t == mp::T::Int && c->i == code) return true;
      }
      return false;
    }
    bool has_action_done(const char* call_id, const char* status, int64_t code) const {
      for (const auto& f : frames) {
        uint8_t dec[rwc::MAX_FRAME + 8];
        size_t dn = 0;
        rwc::FrameHdr h{};
        const uint8_t* pl = nullptr;
        static mp::Doc d;
        if (!rwc::cobs_decode(f.data(), f.size(), dec, sizeof(dec), &dn)) continue;
        if (!rwc::frame_parse(dec, dn, h, pl) || h.type != rwc::ACTION_DONE || !d.parse(pl, h.len)) continue;
        const mp::Val* c = d.get(d.root(), "code");
        if (mp::Doc::is_str(d.get(d.root(), "call_id"), call_id) &&
            mp::Doc::is_str(d.get(d.root(), "status"), status) && c && c->t == mp::T::Int && c->i == code)
          return true;
      }
      return false;
    }
  } hal;

  hal.use_fake_clock = true;
  hal.vb = 11.8f;
  hal.ina219_present = true;
  hal.ina219_bus_mv = 11800;
  hal.ina219_current_ma = 4000;
  rwc::Core core(hal);
  core.host_timeout_ms = 60000;
  rwc::CoreTest::set_hello(core, true);
  hal.attach(1, "arm-h1a", arm_img);
  hal.attach(3, "base-h1a", base_img);

  auto step_ms = [&](uint32_t ms) {
    for (uint32_t t = 0; t < ms; t += 10) {
      hal.fake_ms += 10;
      hal.step(0.01f);
      core.poll();
      core.tick();
    }
  };
  auto query_core = [&](bool& has_derated, std::vector<std::string>& safe_out) {
    hal.frames.clear();
    rwc::CoreTest::list_ports(core, 99);
    if (hal.frames.empty()) return false;
    uint8_t dec[rwc::MAX_FRAME + 8];
    size_t dn = 0;
    rwc::FrameHdr h{};
    const uint8_t* pl = nullptr;
    static mp::Doc d;
    if (!rwc::cobs_decode(hal.frames.back().data(), hal.frames.back().size(), dec, sizeof(dec), &dn)) return false;
    if (!rwc::frame_parse(dec, dn, h, pl) || h.type != rwc::PORTS || !d.parse(pl, h.len)) return false;
    const mp::Val* cm = d.get(d.root(), "core");
    if (!cm || cm->t != mp::T::Map) return false;
    const mp::Val* pd = d.get(cm, "power_derated");
    has_derated = pd && pd->t == mp::T::Bool && pd->i != 0;
    safe_out.clear();
    const mp::Val* ss = d.get(cm, "safe_stop");
    if (ss && ss->t == mp::T::Arr) {
      for (uint32_t k = 0; k < ss->n; ++k) {
        const mp::Val* el = d.child(ss, k);
        if (el && el->t == mp::T::Str) safe_out.emplace_back(reinterpret_cast<const char*>(el->p), el->n);
      }
    }
    return true;
  };

  step_ms(1200);
  CHECK(core.port(1).st == rwc::PState::Ready && core.port(3).st == rwc::PState::Ready, "臂与底盘就绪");

  // 1. 正常 < 15 A（含 14.995 A 边界与 -3 A 充电电流）长期运行不误触发
  hal.frames.clear();
  hal.ina219_current_ma = 14995;
  step_ms(6000);
  CHECK(!core.power_derated() && core.safe_bits() == 0 && hal.count_event("power_thermal_warn") == 0,
        "14.995 A 持续 6 s 不触发热降速或过流停机");
  hal.ina219_current_ma = -3000;
  step_ms(6000);
  CHECK(!core.power_derated() && core.safe_bits() == 0, "-3.0 A 充电反向电流不误触发保护");

  // 2. 短时瞬态（>= 15 A 但 < 25 A 且持续 < 5 s）反复冲击不得误触发热降速
  for (int k = 0; k < 5; ++k) {
    hal.ina219_current_ma = 22000;
    step_ms(900);                                            // < 1 s 瞬态
    hal.ina219_current_ma = 5000;
    step_ms(200);
  }
  hal.ina219_current_ma = 18000;
  step_ms(4800);                                             // 4.8 s < 5.0 s
  hal.ina219_current_ma = 8000;
  step_ms(200);
  CHECK(!core.power_derated() && core.safe_bits() == 0 && hal.count_event("power_thermal_warn") == 0,
        "短时瞬态（< 1 s 与 4.8 s）不得误触发 15 A 热稳态降速");

  // 3. 持续 >= 15,000 mA 达 5.0 s -> 触发热降速（50% 速度）+ 告警事件 + LIST_PORTS power_derated=true
  hal.frames.clear();
  hal.ina219_current_ma = 15000;
  step_ms(4900);
  CHECK(!core.power_derated() && hal.count_event("power_thermal_warn") == 0, "15.0 A 持续 4.9 s 尚未触发热降速");
  step_ms(300);
  CHECK(core.power_derated() && core.safe_bits() == 0, "15.0 A 持续 >= 5.0 s 触发热降速且不进 safe_stop");
  CHECK(hal.count_event("power_thermal_warn", "warning") == 1, "power_thermal_warn 告警仅发一次");
  bool has_derated = false;
  std::vector<std::string> safe_names;
  CHECK(query_core(has_derated, safe_names) && has_derated && safe_names.empty(),
        "LIST_PORTS 在热降速期间上报 core.power_derated=true 且 safe_stop 为空");

  // 验证热降速实际生效：底盘指令 120 mm/s（ttl_max 钳至 500 ms，400 ms 内处于匀速段）应被限制在 60 mm/s，且臂轨迹按 0.5x 推进
  hal.frames.clear();
  hal.push_base_vel(101, "bv_derate", 120.0);
  step_ms(400);
  CHECK(std::fabs(core.port(3).v[0] - 60.0f) < 2.0f,
        "热降速期间底盘 120 mm/s 指令被限至 60 mm/s（实际 %.2f）", static_cast<double>(core.port(3).v[0]));

  hal.push_move_arm(102, "arm_derate", 60.0, 45.0);
  step_ms(20);
  const float tt_before = core.port(1).tt;
  step_ms(400);                                              // 400 ms 真实时间 -> 应推进 200 ms 轨迹时间
  const float dt_prog = core.port(1).tt - tt_before;
  CHECK(core.port(1).moving && std::fabs(dt_prog - 0.20f) < 0.03f,
        "热降速期间臂轨迹 400 ms 实际推进 ~200 ms（实际 %.3f s）", static_cast<double>(dt_prog));

  // 滞回测试：14.0 A（> 13.0 A 解除线）保持热降速；降至 13.0 A 解除并恢复 100% 速度
  hal.frames.clear();
  hal.ina219_current_ma = 14000;
  step_ms(1500);
  CHECK(core.power_derated() && hal.count_event("power_thermal_clear") == 0, "14.0 A 处于滞回带内保持热降速");
  hal.ina219_current_ma = 13000;
  step_ms(200);
  CHECK(!core.power_derated() && hal.count_event("power_thermal_clear", "info") == 1,
        "13.0 A 解除热降速并发 power_thermal_clear");
  CHECK(query_core(has_derated, safe_names) && !has_derated, "解除热降速后 LIST_PORTS 省略 power_derated");
  step_ms(2500);                                             // 等臂和底盘先完成/超时停稳

  // INA219 离线回退：热降速状态下 NACK 优雅清除热降速且不误进 safe_stop
  hal.ina219_current_ma = 16000;
  step_ms(5200);
  CHECK(core.power_derated(), "再次进入热降速以验证 NACK 清理");
  hal.ina219_present = false;
  step_ms(150);
  CHECK(!core.ina219_ok() && !core.power_derated() && core.safe_bits() == 0, "INA219 NACK 清除热降速且不误停机");
  hal.ina219_present = true;
  hal.ina219_current_ma = 4000;
  step_ms(150);

  // 4. 峰值 >= 25,000 mA（25 A Pi 5 UVLO 防掉电上限）：立即停机、保持手臂力矩、中止在飞动作并报 E_OVERCURRENT
  hal.frames.clear();
  hal.push_move_arm(103, "arm_peak", 90.0, 20.0);
  step_ms(100);
  CHECK(core.port(1).run.active && core.port(1).moving, "在飞手臂动作启动");
  hal.ina219_current_ma = 25000;
  step_ms(120);                                              // 1 个 10 Hz INA219 周期内立即响应
  CHECK((core.safe_bits() & 8u) != 0 && !core.port(1).output && !core.port(3).output,
        "25.0 A 峰值立即置位 S_OVERCURRENT 并关闭各口输出");
  CHECK(core.port(1).torque, "25.0 A 母线过流保护保持手臂力矩不坠臂");
  CHECK(hal.has_action_done("arm_peak", "aborted", rwc::E_OVERCURRENT), "在飞动作被 E_OVERCURRENT 中止");
  CHECK(hal.count_event("overcurrent", "critical") == 1 &&
            hal.count_event("safe_stop", "critical", "overcurrent") == 1,
        "25.0 A 触发 overcurrent + safe_stop(cause=overcurrent) 两个 critical 事件");
  CHECK(query_core(has_derated, safe_names) && safe_names.size() == 1 && safe_names[0] == "overcurrent",
        "LIST_PORTS.core.safe_stop 上报 [\"overcurrent\"]");

  // 保护停期间拒绝新的带输出动作
  hal.frames.clear();
  hal.push_move_arm(104, "arm_blocked", 10.0, 20.0);
  step_ms(30);
  CHECK(hal.has_reply(rwc::INVOKE_ACK, 104, rwc::E_SAFE_STOP), "S_OVERCURRENT 期间新动作被 E_SAFE_STOP 拒绝");

  // 5. 恢复门禁：电流仍 >= 20 A 拒绝 resume；确认窗口期间电流复升也拒绝；< 20 A 且确认后成功恢复
  hal.frames.clear();
  hal.ina219_current_ma = 21000;
  hal.push_resume(105);
  step_ms(30);
  CHECK(hal.has_reply(rwc::ERROR, 105, rwc::E_SAFE_STOP), "母线电流 21 A (>= 20 A) 拒绝 resume");

  hal.frames.clear();
  hal.ina219_current_ma = 5000;
  hal.push_resume(106);
  step_ms(30);
  CHECK(hal.count_event("confirm_requested") == 1, "电流降至 5 A 后 resume 发出 confirm_requested");
  hal.ina219_current_ma = 20500;                             // 按确认键前电流复升
  hal.confirm_hold = true;
  step_ms(30);
  hal.confirm_hold = false;
  step_ms(30);
  CHECK(hal.has_reply(rwc::ERROR, 106, rwc::E_SAFE_STOP) && (core.safe_bits() & 8u) != 0,
        "确认键松开瞬间复检电流 >= 20 A 拒绝恢复并保持 S_OVERCURRENT");

  // 并发 S_HOST 保护：resume 只清 S_OVERCURRENT，不得误清 S_HOST
  hal.frames.clear();
  hal.ina219_current_ma = 4000;
  rwc::CoreTest::set_safe(core, static_cast<uint8_t>(core.safe_bits() | 1u));
  hal.push_resume(107);
  step_ms(30);
  hal.confirm_hold = true;
  step_ms(30);
  hal.confirm_hold = false;
  step_ms(30);
  CHECK(core.safe_bits() == 1u && hal.has_reply(rwc::ERROR, 107, rwc::E_SAFE_STOP),
        "resume 清除 S_OVERCURRENT 但保留并发 S_HOST");

  // 正常恢复
  rwc::CoreTest::set_safe(core, 8u);
  hal.frames.clear();
  hal.push_resume(108);
  step_ms(30);
  hal.confirm_hold = true;
  step_ms(30);
  hal.confirm_hold = false;
  step_ms(50);
  CHECK(core.safe_bits() == 0 && core.port(1).output && core.port(3).output &&
            hal.has_reply(rwc::PORT_CTRL, 108, rwc::OK) && hal.count_event("resumed") == 1,
        "电流恢复正常并按确认键后完整清除 S_OVERCURRENT 并恢复输出");

  // 6. E-STOP 保持 O(1) 最高优先级（即使已处 S_OVERCURRENT 仍立即撤防断力）
  hal.ina219_current_ma = 26000;
  step_ms(120);
  CHECK((core.safe_bits() & 8u) != 0 && core.port(1).torque, "再次进入 S_OVERCURRENT（保持力矩）");
  hal.set_estop(true);
  step_ms(20);
  CHECK((core.safe_bits() & 10u) == 10u && !hal.sys_arm && !core.port(1).torque,
        "S_OVERCURRENT 期间拍急停仍按 O(1) 优先级立即撤防并断力");
  CHECK(query_core(has_derated, safe_names) && safe_names.size() == 2 &&
            safe_names[0] == "estop" && safe_names[1] == "overcurrent",
        "safe_stop 列表按字母序输出 [\"estop\", \"overcurrent\"]");

  // 7. 错峰复电中途突发 >= 25 A 峰值立即中止复电并撤防
  hal.ina219_current_ma = 4000;
  hal.set_estop(false);
  step_ms(50);
  hal.frames.clear();
  hal.push_resume(109);
  step_ms(20);
  hal.confirm_hold = true;
  step_ms(20);
  hal.confirm_hold = false;
  step_ms(20);
  CHECK(core.rearming(), "急停后 resume 进入错峰复电");
  hal.ina219_current_ma = 25500;
  step_ms(120);
  CHECK(!core.rearming() && !hal.sys_arm && (core.safe_bits() & 8u) != 0 &&
            hal.has_reply(rwc::ERROR, 109, rwc::E_SAFE_STOP),
        "错峰复电中途母线电流 >= 25 A 立即中止复电、撤防并回 E_SAFE_STOP");
}
}  // namespace

void test_guard_rules() {
  for (const auto& v : vec::GUARD_VECS) {
    rwc::GuardBlock b;
    if (v.has) {
      CHECK(rwc::guard_parse(v.raw, b), "guard block rejected");
      uint8_t back[rwc::GUARD_LEN];
      rwc::guard_pack(b, back);
      CHECK(std::memcmp(back, v.raw, sizeof(back)) == 0, "guard block round trip");
      back[9] ^= 1;
      CHECK(!rwc::guard_parse(back, b) || back[9] == v.raw[9], "bad CRC accepted");
      CHECK(rwc::guard_parse(v.raw, b), "guard block rejected");
    }
    const rwc::GuardLimit g = rwc::guard_limit(v.has ? &b : nullptr, v.vx, v.vy, v.wz, v.human);
    CHECK(std::fabs(g.scale - v.scale) < 1e-9 && static_cast<int>(g.why) == v.why && g.side == v.side && std::fabs(g.room - v.room) < 1e-9,
          "guard_limit(%f, %f, %f, %d): %f/%d/%d/%f != %f/%d/%d/%f", v.vx, v.vy, v.wz, v.human, g.scale, static_cast<int>(g.why), g.side,
          g.room, v.scale, v.why, v.side, v.room);
    if (v.text[0]) {
      char t[128];
      rwc::guard_text(g, t, sizeof(t));
      CHECK(std::strcmp(t, v.text) == 0, "%s != %s", t, v.text);
    }
  }
  for (const auto& v : vec::APPROACH_VECS)
    CHECK(std::fabs(rwc::guard_approach(v.left, v.vmax, v.acc) - v.v) < 1e-9, "guard_approach(%f)", v.left);
}

// 倾角：刹车不算歪；慢慢歪、突然歪都要跟得上；零偏 3 °/s 不会积成假倾角
void test_tilt_filter() {
  rwc::TiltFilter f;
  const float bias[3] = {3.0f, -2.0f, 1.0f};
  auto run = [&](float deg, float dir, float rate, float ay, bool still, int n) {
    float worst = 0;
    for (int k = 0; k < n; ++k) {
      deg += rate * 0.02f;
      const float t = deg * 0.0174533f, d = dir * 0.0174533f;
      const float a[3] = {std::sin(t) * std::sin(d), -std::sin(t) * std::cos(d) + ay, std::cos(t)};
      const float w[3] = {bias[0] - rate * std::cos(d), bias[1] - rate * std::sin(d), bias[2]};
      f.step(a, w, still, 0.02f);
      worst = std::fmax(worst, f.tilt);
    }
    return worst;
  };
  CHECK(run(0, 0, 0, 0, true, 100) < 0.2f, "at rest");
  CHECK(run(0, 0, 0, -0.081f, false, 11) < 1.0f, "braking 0.8 m/s2 must not look like a tilt");
  CHECK(run(0, 0, 0, 0, true, 250) < 1.0f && f.tilt < 0.3f, "bias must not build up");
  run(0, 90, 50, 0, false, 10);                                      // 0.2 s 里往左歪 10°
  CHECK(std::fabs(f.tilt - 10) < 0.5f && std::fabs(f.dir - 90) < 5, "fast tilt %f %f", static_cast<double>(f.tilt), static_cast<double>(f.dir));
  f.reset();
  run(6, 0, 0, 0, true, 5);
  CHECK(std::fabs(f.tilt - 6) < 0.3f && std::fabs(f.dir) < 2, "front low %f %f", static_cast<double>(f.tilt), static_cast<double>(f.dir));
}

// 回归：SimHal 10 ms 物理推进与 Core 50 Hz (20+ ms) IMU 轮询在调度抖动（10–35 ms）下不得产生角速度混叠超调
void test_simhal_imu_jitter_no_overshoot() {
  const uint8_t* base_img = nullptr;
  for (const auto& v : vec::ID_VECS) if (!std::strcmp(v.key, "base-h1a")) base_img = v.img;
  CHECK(base_img != nullptr, "IMU 抖动回归测试找到 base-h1a 识别向量");
  if (!base_img) return;

  struct JitterHal : SimHal {
    std::vector<std::vector<uint8_t>> frames;
    std::vector<uint8_t> cur;
    void host_write(const uint8_t* b, size_t n) override {
      for (size_t i = 0; i < n; ++i) {
        if (b[i] == 0) { frames.push_back(cur); cur.clear(); }
        else cur.push_back(b[i]);
      }
    }
    bool has_event(const char* name) const {
      for (const auto& f : frames) {
        uint8_t dec[rwc::MAX_FRAME + 8];
        size_t dn = 0;
        rwc::FrameHdr h{};
        const uint8_t* pl = nullptr;
        static mp::Doc d;
        if (!rwc::cobs_decode(f.data(), f.size(), dec, sizeof(dec), &dn)) continue;
        if (!rwc::frame_parse(dec, dn, h, pl) || h.type != rwc::EVENT || !d.parse(pl, h.len)) continue;
        if (mp::Doc::is_str(d.get(d.root(), "event"), name)) return true;
      }
      return false;
    }
  };

  // 包含最坏的 19 ms + 10 ms 相位切分及 10–35 ms 调度抖动，分别测试两种起始相位
  const uint32_t jitter_seq[] = {19, 10, 10, 22, 14, 10, 35, 11, 19, 25, 10, 16, 30, 10, 12, 24, 18, 10, 28, 15};
  for (int phase = 0; phase < 2; ++phase) {
    JitterHal hal;
    hal.use_fake_clock = true;
    rwc::Core core(hal);
    core.host_timeout_ms = 60000;
    rwc::CoreTest::set_hello(core, true);
    hal.attach(3, "base-h1a", base_img);
    for (int k = 0; k < 120 + phase; ++k) { hal.fake_ms += 10; hal.step(0.01f); core.tick(); }
    CHECK(core.port(3).st == rwc::PState::Ready && core.port(3).imu, "相位 %d 底盘就绪且 IMU 在线", phase);

    hal.frames.clear();
    hal.tilt = 5.5f;
    float peak_55 = 0.0f;
    for (int round = 0; round < 2; ++round) {
      for (uint32_t dt_ms : jitter_seq) {
        hal.fake_ms += dt_ms;
        hal.step(static_cast<float>(dt_ms) / 1000.0f);
        core.tick();
        if (core.port(3).up.tilt > peak_55) peak_55 = core.port(3).up.tilt;
      }
    }
    CHECK(peak_55 < 5.65f && !hal.has_event("tilt_stop") && hal.has_event("tilt_warning"),
          "相位 %d 抖动调度下 tilt=5.5° 峰值 %.3f° < 5.65°、报 tilt_warning 且不误报 tilt_stop",
          phase, static_cast<double>(peak_55));

    hal.tilt = 6.6f;
    for (uint32_t dt_ms : jitter_seq) {
      hal.fake_ms += dt_ms;
      hal.step(static_cast<float>(dt_ms) / 1000.0f);
      core.tick();
    }
    CHECK(core.port(3).up.tilt > 6.0f && hal.has_event("tilt_stop"),
          "相位 %d 抖动调度下 tilt=6.6° 正常触发 tilt_stop（tilt=%.3f°）",
          phase, static_cast<double>(core.port(3).up.tilt));
  }
}

int main() {
  test_guard_rules();
  test_tilt_filter();
  test_simhal_imu_jitter_no_overshoot();
  test_mpack();
  test_cobs_crc_frames();
  test_sts();
  test_tables_and_ids();
  test_check_invoke();
  test_battery_trip_needs_time();
  test_identify_stagger_and_round_robin();
  test_list_ports_max_detail_and_utf8();
  test_monitor_lower_bound_and_repeated_backoff();
  test_det_latch_and_arm();
  test_ow_async_chunking_and_boot_estop();
  test_wrist_passive_tool_12v_off();
  test_rearm_stagger_and_estop_abort();
  test_ina219_telemetry_and_fallback();
  test_power_current_guard();
  std::printf("%d 项检查，%d 项失败\n", checks, fails);
  return fails ? 1 : 0;
}
