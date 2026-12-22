// 核心↔上位机的帧（RWC 模块标准 v2 第 8.2 节 + H 档补充）：COBS + 0x00 分帧；ver type flags seq ref len payload crc32。
#pragma once
#include <cstddef>
#include <cstdint>

namespace rwc {
constexpr uint8_t PROTO_VER = 0x02;
constexpr size_t MAX_FRAME = 1024;      // 解码后的一帧上限
constexpr size_t HDR_LEN = 9;

enum Msg : uint8_t {
  HELLO = 0x01, HELLO_ACK = 0x02, PING = 0x03, PONG = 0x04, LIST_PORTS = 0x10, PORTS = 0x11, GET_IDENTITY = 0x12,
  IDENTITY = 0x13, READ = 0x20, READ_RESULT = 0x21, INVOKE = 0x22, INVOKE_ACK = 0x23, ACTION_DONE = 0x24,
  SUBSCRIBE = 0x25, SUB_ACK = 0x26, UNSUBSCRIBE = 0x27, STOP_ALL = 0x28, TELEMETRY = 0x30, EVENT = 0x31,
  PORT_CTRL = 0x40, LIMITS_GET = 0x50, LIMITS = 0x51, LIMITS_LOWER = 0x52, ERROR = 0x7E
};
enum Flag : uint8_t { F_ACK_REQ = 0x01, F_MORE = 0x02, F_FINAL = 0x04 };
enum Err : uint8_t {
  OK = 0, E_FRAME = 1, E_VERSION = 2, E_UNSUPPORTED = 3, E_PAYLOAD = 4, E_NO_PORT = 5, E_NO_MODULE = 6, E_NOT_READY = 7,
  E_UNKNOWN_ITEM = 8, E_PERMISSION = 9, W_CLAMPED = 10, E_LIMIT = 11, E_BUSY = 12, E_TIMEOUT = 13, E_BUS = 14,
  E_BUDGET = 15, E_OVERCURRENT = 16, E_ID_INVALID = 17, E_MANIFEST_MISSING = 18, E_MANIFEST_MISMATCH = 19,
  E_SAFE_STOP = 20, E_CONFIRM = 21, E_RESOURCE = 22, E_INTERNAL = 23,
  E_BLOCKED = 24                       // 底盘或手臂过不去：有东西、没有地面、碰到了
};
const char* err_name(uint8_t code);

size_t cobs_encode(const uint8_t* in, size_t n, uint8_t* out);            // out 至少 n + n/254 + 2；不写结尾 0
bool cobs_decode(const uint8_t* in, size_t n, uint8_t* out, size_t cap, size_t* outn);
uint32_t crc32(const uint8_t* d, size_t n);                                // 同 zlib
uint16_t crc16_ccitt_false(const uint8_t* d, size_t n);                    // 身份记录用

struct FrameHdr { uint8_t ver, type, flags; uint16_t seq, ref, len; };
// 组一帧：返回线上字节数（含结尾 0x00），放不下或超过 MAX_FRAME 返回 0。
size_t frame_build(uint8_t type, uint8_t flags, uint16_t seq, uint16_t ref, const uint8_t* payload, size_t plen,
                   uint8_t* wire, size_t cap);
// 解一帧（COBS 已解）：长度、CRC 不对返回 false。
bool frame_parse(const uint8_t* raw, size_t n, FrameHdr& h, const uint8_t*& payload);

class Deframer {
 public:
  // 收到一个完整帧（已 COBS 解码）就调用 cb(raw, n)；坏帧计数后丢弃。
  template <class F>
  void feed(const uint8_t* d, size_t len, F&& cb) {
    for (size_t k = 0; k < len; ++k) {
      if (d[k] == 0) {
        if (n_ && !overflow_) {
          size_t m = 0;
          if (cobs_decode(buf_, n_, out_, sizeof(out_), &m)) cb(out_, m); else ++errors;
        } else if (overflow_) {
          ++errors;
        }
        n_ = 0;
        overflow_ = false;
      } else if (n_ < sizeof(buf_)) {
        buf_[n_++] = d[k];
      } else {
        overflow_ = true;
      }
    }
  }
  uint32_t errors = 0;

 private:
  uint8_t buf_[MAX_FRAME + MAX_FRAME / 254 + 4];
  uint8_t out_[MAX_FRAME + 8];
  size_t n_ = 0;
  bool overflow_ = false;
};
}  // namespace rwc
