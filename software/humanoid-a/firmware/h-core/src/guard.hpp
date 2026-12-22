// 底盘的停车规则和倾角滤波。规则与上位机 rwc_h1a/guard.py 逐条对应（数值、顺序都一样，tools/gen_vectors.py 生成对照），
// 数值的来历见 hardware/humanoid-a/docs/RWC-H1A-SENSE-001。
#pragma once
#include <cstddef>
#include <cstdint>

namespace rwc {
constexpr uint8_t GUARD_ADDR = 0x30, GUARD_LEN = 32;
constexpr double GUARD_UNIT_MM = 4.0, GUARD_FAR = 1020.0, GUARD_STOP_ACC = 790.0;
constexpr uint32_t GUARD_STALE_MS = 200, GUARD_BOOT_MS = 6000;
enum : uint8_t { G_READY = 0x01, G_EDGE_OK = 0x02, G_BUMP_OK = 0x04, G_RANGE_OK = 0x08, G_RANGE_FITTED = 0x10 };
enum class Way : uint8_t { Ok, Slow, Blocked, Edge, Bump, Lifted };

// 感知主板的寄存器块：free、ccw、cw、near 是原始格数，255 = 量程内没有东西
struct GuardBlock {
  uint8_t status = 0, fault = 0, seq = 0, edge = 0, bump = 0;
  uint8_t free[16] = {255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255};
  uint8_t ccw = 255, cw = 255, near = 255;
  uint16_t hard = 0;
  bool usable() const { return (status & (G_READY | G_EDGE_OK | G_BUMP_OK)) == (G_READY | G_EDGE_OK | G_BUMP_OK); }
  bool ranging() const { return (status & (G_RANGE_OK | G_RANGE_FITTED)) == (G_RANGE_OK | G_RANGE_FITTED); }
};
bool guard_parse(const uint8_t raw[GUARD_LEN], GuardBlock& b);     // 编号、版本或校验不对返回 false
void guard_pack(const GuardBlock& b, uint8_t raw[GUARD_LEN]);

struct GuardLimit {
  double scale = 1.0;          // 最多能给几成
  Way why = Way::Ok;
  int side = -1;               // 0..7：右边起逆时针每 45°；-1 = 没有方向
  double room = GUARD_FAR;     // 那个方向还有多少毫米
};
// b = nullptr：没装感知系统，或检修模式
GuardLimit guard_limit(const GuardBlock* b, double vx, double vy, double wz, bool human);
void guard_text(const GuardLimit& g, char* out, size_t cap);
void guard_fault_text(uint8_t fault, char* out, size_t cap);
double guard_approach(double left, double vmax, double acc);        // 离目标还有 left 时的速度

// 倾角：快的看陀螺仪，慢的看加速度计。只看加速度计的话，一次刹车（0.8 m/s²）就像歪了 4.6°。
// 安装方向：IMU 的 x 朝右、y 朝前、z 朝上。
struct TiltFilter {
  float tilt = 0, dir = 0;     // 度；dir = 哪边低：0 车头，左为正
  void step(const float acc_g[3], const float gyro_dps[3], bool still, float dt);
  void reset() { *this = TiltFilter(); }

 private:
  float u_[3] = {0, 0, 1};     // “上”在车体坐标里的方向
  float bias_[3] = {0, 0, 0};  // 陀螺仪零偏：站着不动时取平均
  int n_ = 0;
  bool on_ = false;
};
}  // namespace rwc
