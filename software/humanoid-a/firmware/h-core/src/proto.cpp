#include "proto.hpp"

#include <cstring>

namespace rwc {

const char* err_name(uint8_t c) {
  static const char* const N[] = {"OK", "E_FRAME", "E_VERSION", "E_UNSUPPORTED", "E_PAYLOAD", "E_NO_PORT", "E_NO_MODULE",
                                  "E_NOT_READY", "E_UNKNOWN_ITEM", "E_PERMISSION", "W_CLAMPED", "E_LIMIT", "E_BUSY",
                                  "E_TIMEOUT", "E_BUS", "E_BUDGET", "E_OVERCURRENT", "E_ID_INVALID", "E_MANIFEST_MISSING",
                                  "E_MANIFEST_MISMATCH", "E_SAFE_STOP", "E_CONFIRM", "E_RESOURCE", "E_INTERNAL",
                                  "E_BLOCKED"};
  return c < sizeof(N) / sizeof(N[0]) ? N[c] : "?";
}

size_t cobs_encode(const uint8_t* in, size_t n, uint8_t* out) {
  size_t o = 1, code_idx = 0;
  uint8_t code = 1;
  out[0] = 0;
  for (size_t k = 0; k < n; ++k) {
    if (in[k] == 0) {
      out[code_idx] = code;
      code_idx = o;
      out[o++] = 0;
      code = 1;
    } else {
      out[o++] = in[k];
      if (++code == 0xFF) {
        out[code_idx] = code;
        code_idx = o;
        out[o++] = 0;
        code = 1;
      }
    }
  }
  out[code_idx] = code;
  return o;
}

bool cobs_decode(const uint8_t* in, size_t n, uint8_t* out, size_t cap, size_t* outn) {
  size_t i = 0, o = 0;
  while (i < n) {
    uint8_t code = in[i++];
    if (code == 0) return false;
    for (uint8_t k = 1; k < code; ++k) {
      if (i >= n || o >= cap) return false;
      if (in[i] == 0) return false;
      out[o++] = in[i++];
    }
    if (code < 0xFF && i < n) {
      if (o >= cap) return false;
      out[o++] = 0;
    }
  }
  *outn = o;
  return true;
}

uint32_t crc32(const uint8_t* d, size_t n) {
  uint32_t c = 0xFFFFFFFFu;
  for (size_t k = 0; k < n; ++k) {
    c ^= d[k];
    for (int b = 0; b < 8; ++b) c = (c & 1) ? (c >> 1) ^ 0xEDB88320u : (c >> 1);
  }
  return c ^ 0xFFFFFFFFu;
}

uint16_t crc16_ccitt_false(const uint8_t* d, size_t n) {
  uint16_t c = 0xFFFF;
  for (size_t k = 0; k < n; ++k) {
    c ^= static_cast<uint16_t>(d[k] << 8);
    for (int b = 0; b < 8; ++b) c = (c & 0x8000) ? static_cast<uint16_t>((c << 1) ^ 0x1021) : static_cast<uint16_t>(c << 1);
  }
  return c;
}

static void put16(uint8_t* p, uint16_t v) { p[0] = static_cast<uint8_t>(v); p[1] = static_cast<uint8_t>(v >> 8); }
static uint16_t get16(const uint8_t* p) { return static_cast<uint16_t>(p[0] | (p[1] << 8)); }

size_t frame_build(uint8_t type, uint8_t flags, uint16_t seq, uint16_t ref, const uint8_t* payload, size_t plen,
                   uint8_t* wire, size_t cap) {
  uint8_t raw[MAX_FRAME];
  size_t n = HDR_LEN + plen + 4;
  if (n > MAX_FRAME) return 0;
  raw[0] = PROTO_VER;
  raw[1] = type;
  raw[2] = flags;
  put16(raw + 3, seq);
  put16(raw + 5, ref);
  put16(raw + 7, static_cast<uint16_t>(plen));
  if (plen) std::memcpy(raw + HDR_LEN, payload, plen);
  uint32_t c = crc32(raw, HDR_LEN + plen);
  for (int k = 0; k < 4; ++k) raw[HDR_LEN + plen + static_cast<size_t>(k)] = static_cast<uint8_t>(c >> (8 * k));
  if (cap < n + n / 254 + 3) return 0;
  size_t m = cobs_encode(raw, n, wire);
  wire[m++] = 0;
  return m;
}

bool frame_parse(const uint8_t* raw, size_t n, FrameHdr& h, const uint8_t*& payload) {
  if (n < HDR_LEN + 4) return false;
  h.ver = raw[0];
  h.type = raw[1];
  h.flags = raw[2];
  h.seq = get16(raw + 3);
  h.ref = get16(raw + 5);
  h.len = get16(raw + 7);
  if (HDR_LEN + h.len + 4u != n) return false;
  uint32_t c = static_cast<uint32_t>(raw[n - 4]) | (static_cast<uint32_t>(raw[n - 3]) << 8) |
               (static_cast<uint32_t>(raw[n - 2]) << 16) | (static_cast<uint32_t>(raw[n - 1]) << 24);
  if (crc32(raw, n - 4) != c) return false;
  payload = raw + HDR_LEN;
  return true;
}
}  // namespace rwc
