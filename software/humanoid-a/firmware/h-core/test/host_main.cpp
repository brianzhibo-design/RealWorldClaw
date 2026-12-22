// 在电脑上跑核心固件：帧口接上位机（和真板子的 USB 串口一样的字节流），控制口给测试用来“动手”（插拔、急停、按键、放物体）。
// 启动后在标准输出打印：RWC-FW-HOST <帧端口> <控制端口>
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "../src/core.hpp"
#include "sim_hal.hpp"

namespace {
int listen_on(uint16_t& port) {
  int s = ::socket(AF_INET, SOCK_STREAM, 0);
  int one = 1;
  ::setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
  sockaddr_in a{};
  a.sin_family = AF_INET;
  a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  a.sin_port = 0;
  if (::bind(s, reinterpret_cast<sockaddr*>(&a), sizeof(a)) || ::listen(s, 4)) { std::perror("listen"); std::exit(2); }
  socklen_t l = sizeof(a);
  ::getsockname(s, reinterpret_cast<sockaddr*>(&a), &l);
  port = ntohs(a.sin_port);
  return s;
}

bool unhex(const char* h, uint8_t* out, size_t n) {
  if (std::strlen(h) < 2 * n) return false;
  for (size_t k = 0; k < n; ++k) {
    unsigned v;
    if (std::sscanf(h + 2 * k, "%2x", &v) != 1) return false;
    out[k] = static_cast<uint8_t>(v);
  }
  return true;
}

const char* st_name(rwc::PState s) { return rwc::pstate_name(s); }
}  // namespace

int main() {
  uint16_t fport = 0, cport = 0;
  int lf = listen_on(fport), lc = listen_on(cport);
  std::printf("RWC-FW-HOST %u %u\n", fport, cport);
  std::fflush(stdout);
  SimHal hal;
  rwc::Core core(hal);
  int cfd = -1;
  std::string cbuf;
  uint32_t last = hal.millis();
  uint32_t long_start = 0, long_release = 0;
  for (;;) {
    fd_set rs;
    FD_ZERO(&rs);
    int mx = lf > lc ? lf : lc;
    FD_SET(lf, &rs);
    FD_SET(lc, &rs);
    if (hal.fd >= 0) { FD_SET(hal.fd, &rs); if (hal.fd > mx) mx = hal.fd; }
    if (cfd >= 0) { FD_SET(cfd, &rs); if (cfd > mx) mx = cfd; }
    timeval tv{0, 2000};
    ::select(mx + 1, &rs, nullptr, nullptr, &tv);
    if (FD_ISSET(lf, &rs)) {
      int f = ::accept(lf, nullptr, nullptr);
      if (f >= 0) {
        int one = 1;
        ::setsockopt(f, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
        if (hal.fd >= 0) ::close(hal.fd);
        hal.fd = f;
      }
    }
    if (FD_ISSET(lc, &rs)) {
      int f = ::accept(lc, nullptr, nullptr);
      if (f >= 0) { if (cfd >= 0) ::close(cfd); cfd = f; cbuf.clear(); }
    }
    if (hal.fd >= 0) core.poll();
    if (cfd >= 0 && FD_ISSET(cfd, &rs)) {
      char b[4096];
      ssize_t n = ::recv(cfd, b, sizeof(b), 0);
      if (n <= 0) { ::close(cfd); cfd = -1; }
      else cbuf.append(b, static_cast<size_t>(n));
      size_t nl;
      while (cfd >= 0 && (nl = cbuf.find('\n')) != std::string::npos) {
        std::string line = cbuf.substr(0, nl);
        cbuf.erase(0, nl + 1);
        char op[32] = {0}, a1[300] = {0}, a2[300] = {0};
        int port = -1;
        std::string reply = "ok";
        std::sscanf(line.c_str(), "%31s", op);
        std::string o = op;
        if (o == "attach") {
          char key[32], hex[300];
          uint8_t img[128];
          if (std::sscanf(line.c_str(), "%*s %d %31s %299s", &port, key, hex) == 3 && port >= 0 && port < 6 && unhex(hex, img, 128))
            hal.attach(port, key, img);
          else reply = "err";
        } else if (o == "detach" && std::sscanf(line.c_str(), "%*s %d", &port) == 1) {
          hal.detach(port);
        } else if (o == "estop" && std::sscanf(line.c_str(), "%*s %d %299s", &port, a1) >= 1) {
          hal.set_estop(port != 0, a1);            // 第二个参数：rail = 12 V 没切掉，line = 检测线没断
        } else if (o == "rail" && std::sscanf(line.c_str(), "%*s %d", &port) == 1) {
          hal.rail_on = port != 0;                 // 没按急停，12 V 自己断了、又来了
          hal.update_latch();
        } else if (o == "thing") {                 // 放一个障碍物：x y 半径 种类（1 测距看得见、2 防撞圈碰得到、4 在头顶）
          SimWorld::Thing t{};
          if (std::sscanf(line.c_str(), "%*s %lf %lf %lf %d", &t.x, &t.y, &t.r, &t.kind) == 4) hal.world.things.push_back(t);
          else reply = "err";
        } else if (o == "drop") {                  // nx·x + ny·y > c 的地方没有地面
          SimWorld::Void v{};
          if (std::sscanf(line.c_str(), "%*s %lf %lf %lf", &v.nx, &v.ny, &v.c) == 3) hal.world.voids.push_back(v);
          else reply = "err";
        } else if (o == "clear") {
          hal.world.things.clear();
          hal.world.voids.clear();
        } else if (o == "pose") {                  // 底盘真实位置
          char t[96];
          std::snprintf(t, sizeof(t), "%.3f %.3f %.3f", hal.world.pose[0], hal.world.pose[1], hal.world.pose[2]);
          reply = t;
        } else if (o == "ring") {                  // 感知系统：在不在、状态位、故障号、启动要几秒
          int alive, st, f;
          float boot;
          if (std::sscanf(line.c_str(), "%*s %d %d %d %f", &alive, &st, &f, &boot) == 4) {
            hal.ring_alive = alive != 0;
            hal.ring_status = static_cast<uint8_t>(st);
            hal.ring_fault = static_cast<uint8_t>(f);
            hal.ring_boot = boot;
          } else reply = "err";
        } else if (o == "confirm") {
          hal.confirm_until = hal.millis() + 120;
        } else if (o == "long_press") {            // 先松开 60 ms（上一次长按可能还没松），再按住 3.3 s
          hal.confirm_hold = false;
          long_start = hal.millis() + 60;
          long_release = long_start + 3300;
        } else if (o == "object") {
          float w = 0, k = 4;
          int got = std::sscanf(line.c_str(), "%*s %d %299s %299s", &port, a1, a2);
          if (got >= 2 && port >= 4 && port < 6) {
            if (std::strcmp(a1, "none") == 0) hal.mod[port].obj = false;
            else {
              w = std::strtof(a1, nullptr);
              if (got == 3) k = std::strtof(a2, nullptr);
              hal.mod[port].obj = true; hal.mod[port].obj_w = w; hal.mod[port].obj_k = k;
            }
          } else reply = "err";
        } else if (o == "heat") {
          int bus, id;
          float t;
          if (std::sscanf(line.c_str(), "%*s %d %d %f", &bus, &id, &t) == 3) {
            SimServo* s = hal.servo(bus, static_cast<uint8_t>(id));
            if (s) s->reg[0x3F] = static_cast<uint8_t>(t); else reply = "err";
          } else reply = "err";
        } else if (o == "nau") {                    // 称重芯片坏了（不应答）
          int dead;
          if (std::sscanf(line.c_str(), "%*s %d %d", &port, &dead) == 2 && port >= 4 && port < 6) hal.mod[port].nau_dead = dead != 0;
          else reply = "err";
        } else if (o == "naucal") {                 // 称重芯片收到几次校准命令
          if (std::sscanf(line.c_str(), "%*s %d", &port) == 1 && port >= 4 && port < 6) reply = std::to_string(hal.mod[port].nau_cals);
          else reply = "err";
        } else if (o == "tilt") {
          std::sscanf(line.c_str(), "%*s %f %f", &hal.tilt, &hal.tilt_dir);
        } else if (o == "vbat") {
          std::sscanf(line.c_str(), "%*s %f", &hal.vb);
        } else if (o == "ina219") {
          int pres = 0;
          unsigned bmv = hal.ina219_bus_mv;
          long cma = hal.ina219_current_ma;
          int got = std::sscanf(line.c_str(), "%*s %d %u %ld", &pres, &bmv, &cma);
          if (got >= 1) {
            hal.ina219_present = pres != 0;
            if (got >= 2) hal.ina219_bus_mv = static_cast<uint16_t>(bmv);
            if (got >= 3) hal.ina219_current_ma = static_cast<int32_t>(cma);
          } else {
            char t[64];
            std::snprintf(t, sizeof(t), "%d %u %ld", core.ina219_ok() ? 1 : 0,
                          static_cast<unsigned>(core.ina219_bus_mv()),
                          static_cast<long>(core.ina219_current_ma()));
            reply = t;
          }
        } else if (o == "efuse") {
          int on;
          if (std::sscanf(line.c_str(), "%*s %d %d", &port, &on) == 2 && port >= 0 && port < 4) hal.efuse[port] = on != 0;
        } else if (o == "teach") {
          int on;
          if (std::sscanf(line.c_str(), "%*s %d %d", &port, &on) == 2 && (port == 1 || port == 2)) hal.teach[port] = on != 0;
        } else if (o == "wheelmode") {
          int m;
          if (std::sscanf(line.c_str(), "%*s %d", &m) == 1) hal.init_wheel_mode = static_cast<uint8_t>(m & 0xFF);
          else reply = "err";
        } else if (o == "servodead" || o == "lockstuck") {
          int bus, id, on;
          if (std::sscanf(line.c_str(), "%*s %d %d %d", &bus, &id, &on) == 3) {
            auto& st = (o == "servodead") ? hal.dead_servos : hal.lock_stuck;
            if (on) st.insert(bus * 256 + (id & 0xFF)); else st.erase(bus * 256 + (id & 0xFF));
          } else reply = "err";
        } else if (o == "servostuck") {             // 舵机有应答但转不动（被挡住、齿轮打滑）
          int bus, id, on;
          if (std::sscanf(line.c_str(), "%*s %d %d %d", &bus, &id, &on) == 3) {
            if (on) hal.stuck_servos.insert(bus * 256 + (id & 0xFF)); else hal.stuck_servos.erase(bus * 256 + (id & 0xFF));
          } else reply = "err";
        } else if (o == "servopos") {               // 断力时垂下或被人掰动：直接改实际位置（步）
          int bus, id, v;
          SimServo* s = nullptr;
          if (std::sscanf(line.c_str(), "%*s %d %d %d", &bus, &id, &v) == 3 && v >= 0 && v < 4096) s = hal.servo(bus, static_cast<uint8_t>(id));
          if (s) { s->wp = static_cast<float>(v); s->reg[0x38] = static_cast<uint8_t>(v); s->reg[0x39] = static_cast<uint8_t>(v >> 8); } else reply = "err";
        } else if (o == "servoreset") {             // 舵机自己重启：内存寄存器回到上电值，力矩关闭
          int bus, id;
          SimServo* s = nullptr;
          if (std::sscanf(line.c_str(), "%*s %d %d", &bus, &id) == 2) s = hal.servo(bus, static_cast<uint8_t>(id));
          if (s) hal.reboot(*s); else reply = "err";
        } else if (o == "jumps") {
          reply = std::to_string(hal.jumps);
        } else if (o == "sregb") {
          int r, v;
          if (std::sscanf(line.c_str(), "%*s %d %d %d", &port, &r, &v) == 3 && port >= 4 && port < 6 && r >= 0 && r < 256)
            hal.mod[port].sreg[r] = static_cast<uint8_t>(v & 0xFF);
          else reply = "err";
        } else if (o == "sregf") {
          int r;
          float v;
          if (std::sscanf(line.c_str(), "%*s %d %d %f", &port, &r, &v) == 3 && port >= 4 && port < 6 && r >= 0 && r <= 252)
            std::memcpy(hal.mod[port].sreg + r, &v, 4);
          else reply = "err";
        } else if (o == "pwr") {
          if (std::sscanf(line.c_str(), "%*s %d", &port) == 1 && port >= 0 && port < 6) {
            hal.update_latch();
            unsigned bits = 0;
            if (port < 4) bits = (hal.eff_5v(port) ? 1u : 0u) | (hal.eff_12v(port) ? 2u : 0u);
            else {
              int par = port == 4 ? 1 : 2;
              bits = ((hal.eff_5v(par) && (hal.tca_out[par] & 0x01)) ? 1u : 0u) |
                     ((hal.eff_12v(par) && (hal.tca_out[par] & 0x10)) ? 2u : 0u);
            }
            reply = std::to_string(bits);
          } else reply = "err";
        } else if (o == "idstats") {
          if (std::sscanf(line.c_str(), "%*s %299s", a1) == 1 && std::strcmp(a1, "reset") == 0) {
            hal.id_reads_tick = hal.id_reads_max = hal.id_reads_total = 0;
          } else {
            char t[64];
            std::snprintf(t, sizeof(t), "%u %u", hal.id_reads_max, hal.id_reads_total);
            reply = t;
          }
        } else if (o == "reg" || o == "eeprom") {
          int bus, id, r;
          if (std::sscanf(line.c_str(), "%*s %d %d %d", &bus, &id, &r) == 3) {
            SimServo* s = hal.servo(bus, static_cast<uint8_t>(id));
            if (!s) reply = "err";
            else {
              const uint8_t* m = o == "reg" ? s->reg : s->eeprom;
              char t[32];
              std::snprintf(t, sizeof(t), "%u", static_cast<unsigned>(m[r] | ((r + 1 < (o == "reg" ? 256 : 0x28) ? m[r + 1] : 0) << 8)));
              reply = t;
            }
          } else reply = "err";
        } else if (o == "state") {
          char t[256];
          int k = std::snprintf(t, sizeof(t), "safe=%u estop=%d hello=%d ferr=%u led=%u ports=", core.safe_bits(),
                                hal.estop_on ? 1 : 0, core.hello() ? 1 : 0, core.frame_errors(), hal.led_rgb);
          for (int i = 0; i < rwc::NPORT; ++i)
            k += std::snprintf(t + k, sizeof(t) - static_cast<size_t>(k), "%s%s", i ? "," : "", st_name(core.port(i).st));
          k += std::snprintf(t + k, sizeof(t) - static_cast<size_t>(k), " out=");
          for (int i = 0; i < rwc::NPORT; ++i)
            k += std::snprintf(t + k, sizeof(t) - static_cast<size_t>(k), "%c", core.port(i).output ? '1' : '0');
          reply = t;
        } else if (o == "quit") {
          return 0;
        } else {
          reply = "err";
        }
        reply += "\n";
        ::send(cfd, reply.data(), reply.size(), 0);
      }
    }
    uint32_t now = hal.millis();
    if (long_start && now >= long_start) { hal.confirm_hold = true; long_start = 0; }
    if (long_release && !long_start && now >= long_release) { hal.confirm_hold = false; long_release = 0; }
    if (now - last >= 10) {
      float dt = (now - last) / 1000.0f;
      last = now;
      hal.step(dt);
      core.tick();
    }
  }
}
