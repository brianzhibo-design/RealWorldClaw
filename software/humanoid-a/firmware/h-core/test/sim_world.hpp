// 模拟世界：障碍物、没有地面的地方，以及感知主板会因此报出什么。和上位机 rwc_h1a/sim/world.py 是同一套几何。
#pragma once
#include <cmath>
#include <cstdint>
#include <vector>

#include "../src/guard.hpp"

struct SimWorld {
  static constexpr double PI = 3.14159265358979323846, AXIS = 225.0, DIAG = 245.0;   // 底盘连防撞圈的外形：八边形
  static constexpr double EDGE_U = 276.0, EDGE_V = 63.0;                              // 边沿传感器（外倾 40°）看地面的落点
  enum : int { SEEN = 1, TOUCH = 2, OVERHEAD = 4 };
  struct Thing { double x, y, r; int kind; };
  struct Void { double nx, ny, c; };                       // nx·x + ny·y > c 的地方没有地面
  std::vector<Thing> things;
  std::vector<Void> voids;
  double pose[3] = {0, 0, 0};                              // 底盘真实位置：mm、mm、度

  static void corner(int k, double& x, double& y) {        // 八个角，从右下起逆时针
    const double h = DIAG * std::sqrt(2.0) - AXIS;
    const double P[8][2] = {{AXIS, -h}, {AXIS, h}, {h, AXIS}, {-h, AXIS}, {-AXIS, h}, {-AXIS, -h}, {-h, -AXIS}, {h, -AXIS}};
    x = P[k & 7][0]; y = P[k & 7][1];
  }
  static double gap(double x, double y) {                  // 点到外形的距离，在里面为负
    double best = -1e18;
    for (int k = 0; k < 8; ++k) best = std::fmax(best, std::cos(k * PI / 4) * x + std::sin(k * PI / 4) * y - (k % 2 ? DIAG : AXIS));
    if (best <= 0) return best;
    double d2 = 1e18;
    for (int k = 0; k < 8; ++k) {
      double ax, ay, bx, by;
      corner(k, ax, ay); corner(k + 1, bx, by);
      const double ex = bx - ax, ey = by - ay;
      const double t = std::fmin(1.0, std::fmax(0.0, ((x - ax) * ex + (y - ay) * ey) / (ex * ex + ey * ey)));
      d2 = std::fmin(d2, std::pow(x - ax - t * ex, 2) + std::pow(y - ay - t * ey, 2));
    }
    return std::sqrt(d2);
  }
  static double travel(double cx, double cy, double r, double ux, double uy) {   // 平移多远会碰到圆；碰不到返回 -1
    if (gap(cx, cy) <= r) return 0;
    double best = -1;
    auto take = [&best](double t) { if (t >= 0 && (best < 0 || t < best)) best = t; };
    for (int k = 0; k < 8; ++k) {
      const double nx = std::cos(k * PI / 4), ny = std::sin(k * PI / 4), c = nx * ux + ny * uy;
      double ax, ay, bx, by;
      corner(k, ax, ay); corner(k + 1, bx, by);
      if (c > 1e-9) {
        const double t = (nx * cx + ny * cy - (k % 2 ? DIAG : AXIS) - r) / c;
        const double s = -ny * (cx - t * ux) + nx * (cy - t * uy);
        if (-ny * ax + nx * ay <= s && s <= -ny * bx + nx * by) take(t);
      }
      const double dx = cx - ax, dy = cy - ay, b = dx * ux + dy * uy, q = b * b - (dx * dx + dy * dy - r * r);
      if (q >= 0) take(b - std::sqrt(q));
    }
    return best;
  }
  void edge_bump(rwc::GuardBlock& b) const {
    const double c = std::cos(pose[2] * PI / 180), s = std::sin(pose[2] * PI / 180);
    b.edge = b.bump = 0;
    for (int k = 0; k < 8; ++k) {
      const double a = (45 + 90 * (k / 2)) * PI / 180, v = k % 2 ? EDGE_V : -EDGE_V;
      const double px = EDGE_U * std::cos(a) - v * std::sin(a), py = EDGE_U * std::sin(a) + v * std::cos(a);
      const double x = pose[0] + c * px - s * py, y = pose[1] + s * px + c * py;
      for (const Void& o : voids) if (o.nx * x + o.ny * y > o.c) b.edge = static_cast<uint8_t>(b.edge | (1u << k));
    }
    for (const Thing& o : things) {
      double x, y;
      local(o, x, y);
      if ((o.kind & TOUCH) && gap(x, y) <= o.r)
        b.bump = static_cast<uint8_t>(b.bump | (1u << ((static_cast<int>(std::floor(std::atan2(y, x) / (PI / 2))) + 4) % 4)));
    }
  }
  void ranges(rwc::GuardBlock& b) const {
    for (uint8_t& f : b.free) f = 255;
    b.ccw = b.cw = b.near = 255;
    b.hard = 0;
    for (const Thing& o : things) {
      if (!(o.kind & SEEN)) continue;
      double x, y;
      local(o, x, y);
      const double n = std::floor((gap(x, y) - o.r) / 4);
      if (n < b.near) b.near = static_cast<uint8_t>(n < 0 ? 0 : n);
      for (int k = 0; k < 16; ++k) {
        const double t = travel(x, y, o.r, std::cos(k * PI / 8), std::sin(k * PI / 8));
        if (t < 0 || t >= 1020 || static_cast<int>(t / 4) >= b.free[k]) continue;
        b.free[k] = static_cast<uint8_t>(t / 4);
        b.hard = static_cast<uint16_t>((o.kind & OVERHEAD) ? b.hard | (1u << k) : b.hard & ~(1u << k));
      }
      if (std::hypot(x, y) - o.r >= 256) continue;         // 够得着才可能转着碰到
      for (int j = 0; j < 2; ++j) {                        // 车逆时针转 = 东西顺时针转
        uint8_t& turn = j ? b.cw : b.ccw;
        for (int a = 0; a <= 60; ++a) {
          const double c = std::cos(a * PI / 180), s = (j ? 1 : -1) * std::sin(a * PI / 180);
          if (gap(c * x - s * y, s * x + c * y) <= o.r) { if (a < turn) turn = static_cast<uint8_t>(a); break; }
        }
      }
    }
  }

 private:
  void local(const Thing& o, double& x, double& y) const {
    const double c = std::cos(pose[2] * PI / 180), s = std::sin(pose[2] * PI / 180), dx = o.x - pose[0], dy = o.y - pose[1];
    x = c * dx + s * dy;
    y = -s * dx + c * dy;
  }
};
