#include "guard.hpp"

#include <cmath>
#include <cstdio>
#include <cstring>

#include "proto.hpp"

namespace rwc {
namespace {
constexpr double PI_D = 3.14159265358979323846, RAD = PI_D / 180.0;
constexpr double WHEEL_ARM = 194.0;                                  // 轮子着地点到中心
constexpr double CAP_FULL = 120.0, CAP_BUMP = 100.0, CAP_NONE = 60.0, ESCAPE = 60.0;
constexpr double MARGIN = 30.0, TTC_S = 1.0, V_STOP = 8.0, CREEP = 30.0;
constexpr double YAW_MARGIN = 3.0, YAW_STOP = 3.0, YAW_CREEP = 10.0, YAW_FREE = 5.0;
constexpr double KP = 5.0;
const char* const DIR_ZH[8] = {"右边", "右前方", "前面", "左前方", "左边", "左后方", "后面", "右后方"};

int sector(double x, double y, int n) {                              // 方向落在 n 等分的第几格
  const int k = static_cast<int>(std::floor(std::atan2(y, x) / (2.0 * PI_D / n) + 0.5));
  return ((k % n) + n) % n;
}
}  // namespace

bool guard_parse(const uint8_t raw[GUARD_LEN], GuardBlock& b) {
  if (raw[0] != 0x47 || raw[1] != 1 || crc16_ccitt_false(raw, 30) != (raw[30] | (raw[31] << 8))) return false;
  b.status = raw[2]; b.fault = raw[3]; b.seq = raw[4]; b.edge = raw[5]; b.bump = raw[6];
  std::memcpy(b.free, raw + 8, 16);
  b.ccw = raw[24]; b.cw = raw[25];
  b.hard = static_cast<uint16_t>(raw[26] | (raw[27] << 8));
  b.near = raw[28];
  return true;
}

void guard_pack(const GuardBlock& b, uint8_t raw[GUARD_LEN]) {
  std::memset(raw, 0, GUARD_LEN);
  raw[0] = 0x47; raw[1] = 1;
  raw[2] = b.status; raw[3] = b.fault; raw[4] = b.seq; raw[5] = b.edge; raw[6] = b.bump;
  std::memcpy(raw + 8, b.free, 16);
  raw[24] = b.ccw; raw[25] = b.cw;
  raw[26] = static_cast<uint8_t>(b.hard); raw[27] = static_cast<uint8_t>(b.hard >> 8);
  raw[28] = b.near;
  const uint16_t c = crc16_ccitt_false(raw, 30);
  raw[30] = static_cast<uint8_t>(c); raw[31] = static_cast<uint8_t>(c >> 8);
}

GuardLimit guard_limit(const GuardBlock* b, double vx, double vy, double wz, bool human) {
  GuardLimit r;
  const double v = std::hypot(vx, vy), rim = v + WHEEL_ARM * std::fabs(wz) * RAD;    // 走得最快的那只轮子不超过它
  if (rim < 1e-3) return r;
  auto stop = [&r](Way why, int side) { r.scale = 0.0; r.why = why; r.side = side; r.room = 0.0; return r; };
  double cap = !b ? CAP_NONE : b->ranging() ? CAP_FULL : CAP_BUMP;
  if (b) {                                                           // 一、踩空和碰到：只许往反方向退，不许转
    double nx = 0, ny = 0;
    int hoods = 0;
    for (int k = 0; k < 4; ++k) {
      if (!((b->bump >> k) & 1) && !((b->edge >> (2 * k)) & 3)) continue;
      ++hoods;
      nx += std::cos((45.0 + 90.0 * k) * RAD);
      ny += std::sin((45.0 + 90.0 * k) * RAD);
    }
    if (hoods) {
      if (b->edge == 0xFF) return stop(Way::Lifted, -1);
      const Way why = b->bump ? Way::Bump : Way::Edge;
      const double n = std::hypot(nx, ny);
      if (n < 0.5) return stop(why, -1);                             // 对角都有：往哪退都不对，要人来
      r.side = sector(nx, ny, 8);
      const double away = v >= 1e-3 ? -(vx * nx + vy * ny) / (v * n) : -1.0;
      if (std::fabs(wz) > YAW_FREE || away < (hoods == 1 ? 0.70 : 0.96)) return stop(why, r.side);
      if (ESCAPE < cap) cap = ESCAPE;
    }
  }
  r.scale = cap < rim ? cap / rim : 1.0;
  if (b && b->ranging()) {                                           // 二、测距：离停车点还剩多少毫米，速度就不超过每秒多少毫米
    if (v >= 1e-3) {
      r.side = sector(vx, vy, 8);
      const double x = std::atan2(vy, vx) / (PI_D / 8.0), lo = std::floor(x);
      const int k0 = static_cast<int>(x - lo < 0.85 ? lo : lo + 1.0), k1 = static_cast<int>(x - lo > 0.15 ? lo + 1.0 : lo);
      for (int k = k0; k <= k1; ++k) {                               // 夹在两格之间时，两格都算
        const int i = ((k % 16) + 16) % 16;
        const double f = b->free[i] * GUARD_UNIT_MM;
        if (b->free[i] == 255) continue;
        if (f < r.room) r.room = f;
        double ok = (f - MARGIN) / TTC_S;
        if (ok < 0.0) ok = 0.0;
        if (human && !((b->hard >> i) & 1) && ok < CREEP) ok = CREEP;
        const double s = ok >= V_STOP ? ok / v : 0.0;
        if (s < r.scale) r.scale = s;
      }
    }
    const uint8_t f = wz > 0 ? b->ccw : b->cw;
    if (std::fabs(wz) >= 1e-3 && f != 255) {
      double ok = (f - YAW_MARGIN) / TTC_S;
      const double least = human ? YAW_CREEP : 0.0;
      if (ok < least) ok = least;
      const double s = ok >= YAW_STOP ? ok / std::fabs(wz) : 0.0;
      if (s < r.scale) { r.scale = s; r.side = -1; }
    }
  }
  r.why = r.scale <= 0.0 ? Way::Blocked : r.scale < 1.0 ? Way::Slow : Way::Ok;
  return r;
}

void guard_text(const GuardLimit& g, char* out, size_t cap) {
  const char* at = g.side >= 0 ? DIR_ZH[g.side] : nullptr;
  const char* back = g.side >= 0 ? DIR_ZH[(g.side + 4) % 8] : "";
  if (g.why == Way::Lifted) std::snprintf(out, cap, "八只边沿传感器下面都没有地：底盘被抬起来了？");
  else if (g.why == Way::Edge && at) std::snprintf(out, cap, "%s没有地面（台阶或桌边），只能往%s退", at, back);
  else if (g.why == Way::Edge) std::snprintf(out, cap, "底盘对角都踩空了，要人把机器人挪开");
  else if (g.why == Way::Bump && at) std::snprintf(out, cap, "%s碰到东西了，只能往%s退", at, back);
  else if (g.why == Way::Bump) std::snprintf(out, cap, "底盘被夹住了，要人把东西挪开");
  else if (at) std::snprintf(out, cap, "%s %.0f cm 处有东西，过不去", at, g.room / 10.0);
  else std::snprintf(out, cap, "旁边有东西，转不过去");
}

void guard_fault_text(uint8_t f, char* out, size_t cap) {
  if (f >= 1 && f <= 8) std::snprintf(out, cap, "第 %u 只边沿传感器不对", f);
  else if (f >= 9 && f <= 12) std::snprintf(out, cap, "第 %u 段防撞圈不对", f - 8u);
  else if (f >= 17 && f <= 28) std::snprintf(out, cap, "第 %u 只测距传感器不对", f - 16u);
  else std::snprintf(out, cap, "自检没过");
}

double guard_approach(double left, double vmax, double acc) {
  const double lin = acc / (KP * KP);
  const double v = left <= lin ? KP * left : std::sqrt(2.0 * acc * (left - lin / 2.0));
  return v < vmax ? v : vmax;
}

void TiltFilter::step(const float a[3], const float w[3], bool still, float dt) {
  constexpr float R = 0.0174532925f, TAU_S = 1.5f;
  auto unit = [](float v[3]) {
    const float n = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
    if (n > 1e-6f) for (int k = 0; k < 3; ++k) v[k] /= n;
    return n;
  };
  float up[3] = {a[0], a[1], a[2]};
  const float g = unit(up);
  const bool good = g > 0.7f && g < 1.3f;                            // 不是在磕碰
  // 站着不动时的读数就是零偏（这类芯片能有几度/秒）：头几次直接取平均，之后慢慢跟
  if (still && std::fabs(g - 1.0f) < 0.05f && std::fabs(w[0]) + std::fabs(w[1]) + std::fabs(w[2]) < 15.0f) {
    if (n_ < 100) ++n_;
    for (int k = 0; k < 3; ++k) bias_[k] += (w[k] - bias_[k]) / static_cast<float>(n_);
  }
  if (!on_) {
    if (!good) return;
    on_ = true;
    std::memcpy(u_, up, sizeof(u_));
  } else {
    float r[3];
    for (int k = 0; k < 3; ++k) r[k] = (w[k] - bias_[k]) * R * dt;
    const float d[3] = {u_[1] * r[2] - u_[2] * r[1], u_[2] * r[0] - u_[0] * r[2], u_[0] * r[1] - u_[1] * r[0]};   // du = u × ω dt
    const float k = good ? dt / (TAU_S + dt) : 0.0f;
    for (int i = 0; i < 3; ++i) u_[i] += d[i];
    for (int i = 0; i < 3; ++i) u_[i] += (up[i] - u_[i]) * k;
    unit(u_);
  }
  tilt = std::acos(u_[2] > 1.0f ? 1.0f : u_[2] < -1.0f ? -1.0f : u_[2]) / R;
  dir = std::atan2(u_[0], -u_[1]) / R;
}
}  // namespace rwc
