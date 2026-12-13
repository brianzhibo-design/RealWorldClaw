#include "sts.hpp"

#include <cmath>
#include <cstring>

namespace sts {
uint8_t checksum(const uint8_t* p, size_t n) {
  unsigned s = 0;
  for (size_t k = 0; k < n; ++k) s += p[k];
  return static_cast<uint8_t>(~s & 0xFF);
}

size_t build(uint8_t* out, uint8_t id, uint8_t instr, const uint8_t* params, uint8_t np) {
  out[0] = 0xFF;
  out[1] = 0xFF;
  out[2] = id;
  out[3] = static_cast<uint8_t>(np + 2);
  out[4] = instr;
  if (np) std::memcpy(out + 5, params, np);
  out[5 + np] = checksum(out + 2, static_cast<size_t>(np) + 3);
  return static_cast<size_t>(np) + 6;
}

size_t write_reg(uint8_t* out, uint8_t id, uint8_t reg, const uint8_t* data, uint8_t n) {
  uint8_t p[64];
  p[0] = reg;
  std::memcpy(p + 1, data, n);
  return build(out, id, WRITE, p, static_cast<uint8_t>(n + 1));
}

size_t read_reg(uint8_t* out, uint8_t id, uint8_t reg, uint8_t n) {
  uint8_t p[2] = {reg, n};
  return build(out, id, READ, p, 2);
}

size_t sync_write(uint8_t* out, uint8_t reg, uint8_t per, const uint8_t* ids, const uint8_t* data, uint8_t count) {
  uint8_t p[128];
  size_t k = 0;
  p[k++] = reg;
  p[k++] = per;
  for (uint8_t i = 0; i < count; ++i) {
    p[k++] = ids[i];
    std::memcpy(p + k, data + static_cast<size_t>(i) * per, per);
    k += per;
  }
  return build(out, 0xFE, SYNC_WRITE, p, static_cast<uint8_t>(k));
}

bool parse_status(const uint8_t* in, size_t n, uint8_t& id, uint8_t& err, const uint8_t*& params, uint8_t& np) {
  if (n < 6 || in[0] != 0xFF || in[1] != 0xFF) return false;
  uint8_t len = in[3];
  if (len < 2 || static_cast<size_t>(len) + 4 > n) return false;
  if (checksum(in + 2, static_cast<size_t>(len) + 1) != in[3 + len]) return false;
  id = in[2];
  err = in[4];
  params = in + 5;
  np = static_cast<uint8_t>(len - 2);
  return true;
}

int deg_to_steps(float deg, int sign, int zero) {
  return zero + static_cast<int>(std::lround(sign * deg * STEPS_PER_REV / 360.0f));
}
float steps_to_deg(int steps, int sign, int zero) { return sign * (steps - zero) * 360.0f / STEPS_PER_REV; }
}  // namespace sts
