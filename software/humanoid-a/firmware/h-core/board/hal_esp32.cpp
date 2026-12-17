// 核心板硬件层实现（ESP-IDF ≥ 5.2，esp_tinyusb ≥ 1.4）。
// 只在电脑上做过语法检查（假头文件），没用 ESP-IDF 编译过，也没上板；首台按 PR-001 附录 C 逐项点亮。
#include "hal_esp32.hpp"

#include <cstring>

#include "board_h1a.hpp"
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_log.h"
#include "esp_rom_sys.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/task.h"
#include "proto.hpp"
#include "tinyusb.h"
#include "tusb.h"
#include "tusb_cdc_acm.h"

namespace {
const char* TAG = "rwc-hal";
constexpr int PARENT_CH[6] = {0, 1, 2, 3, 1, 2};   // 腕口 4、5 的器件挂在父口（右肩 1、左肩 2）的 I²C 通道上
constexpr bool BUS_ECHO = false;                    // 缓冲器把发送期间的接收关掉，没有回声；首台若读到回声改成 true

uint8_t crc8_maxim(const uint8_t* p, size_t n) {    // 单线 ROM 号校验（x^8 + x^5 + x^4 + 1）
  uint8_t c = 0;
  for (size_t i = 0; i < n; ++i) {
    uint8_t b = p[i];
    for (int k = 0; k < 8; ++k) {
      bool mix = (c ^ b) & 1;
      c = static_cast<uint8_t>(c >> 1);
      if (mix) c ^= 0x8C;
      b = static_cast<uint8_t>(b >> 1);
    }
  }
  return c;
}

bool record_crc_ok(const uint8_t* m) {
  return rwc::crc16_ccitt_false(m, 0x5E) == static_cast<uint16_t>(m[0x5E] | (m[0x5F] << 8));
}

void uart_setup(int num, int tx, int rx, int rts) {
  uart_config_t c = {};
  c.baud_rate = static_cast<int>(board::BUS_BAUD);
  c.data_bits = UART_DATA_8_BITS;
  c.parity = UART_PARITY_DISABLE;
  c.stop_bits = UART_STOP_BITS_1;
  c.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
  c.source_clk = UART_SCLK_DEFAULT;
  uart_port_t u = static_cast<uart_port_t>(num);
  ESP_ERROR_CHECK(uart_driver_install(u, 512, 0, 0, nullptr, 0));
  ESP_ERROR_CHECK(uart_param_config(u, &c));
  ESP_ERROR_CHECK(uart_set_pin(u, tx, rx, rts, UART_PIN_NO_CHANGE));
  ESP_ERROR_CHECK(uart_set_mode(u, UART_MODE_RS485_HALF_DUPLEX));
}

gpio_num_t G(int pin) { return static_cast<gpio_num_t>(pin); }

void out_pin(int pin, int level) {
  gpio_reset_pin(G(pin));
  gpio_set_level(G(pin), static_cast<uint32_t>(level));
  gpio_set_direction(G(pin), GPIO_MODE_OUTPUT);
}

void in_pin(int pin, bool pullup) {
  gpio_reset_pin(G(pin));
  gpio_set_direction(G(pin), GPIO_MODE_INPUT);
  gpio_set_pull_mode(G(pin), pullup ? GPIO_PULLUP_ONLY : GPIO_FLOATING);
}
}  // namespace

void HalEsp32::begin() {
  // 0) 硬件 DET 锁存先保持撤防（配合板上 10 kΩ 下拉），待 Core 初始化完成且非急停后再拉高 SYS_ARM
  out_pin(board::PIN_SYS_ARM, 0);
  gpio_set_pull_mode(G(board::PIN_SYS_ARM), GPIO_FLOATING);
  out_pin(board::PIN_LATCH_RST, 0);
  gpio_set_pull_mode(G(board::PIN_LATCH_RST), GPIO_FLOATING);
  mux_ch_ = -1;
  in1_valid_ = false;
  // 1) I²C 和扩展口先起来：四个口全部断电、灯灭（TCA9535 在主总线侧，不受 TCA9546A 复位影响）
  i2c_master_bus_config_t bc = {};
  bc.i2c_port = I2C_NUM_0;
  bc.sda_io_num = G(board::I2C_SDA);
  bc.scl_io_num = G(board::I2C_SCL);
  bc.clk_source = I2C_CLK_SRC_DEFAULT;
  bc.glitch_ignore_cnt = 7;
  bc.flags.enable_internal_pullup = false;
  ESP_ERROR_CHECK(i2c_new_master_bus(&bc, &bus_));
  out0_ = 0;
  out1_ = 0;
  exp_write(board::EXP_OUT0, out0_);
  exp_write(board::EXP_OUT1, out1_);
  exp_write(board::EXP_CFG0, board::EXP_CFG0_VAL);
  exp_write(board::EXP_CFG1, board::EXP_CFG1_VAL);
  // 2) 引脚
  for (int p = 0; p < 4; ++p) {
    out_pin(board::SEL[p], 0);
    in_pin(board::DET_PIN[p], false);                 // 板上有上拉
    gpio_reset_pin(G(board::ID_PIN[p]));
    gpio_set_level(G(board::ID_PIN[p]), 1);
    gpio_set_direction(G(board::ID_PIN[p]), GPIO_MODE_INPUT_OUTPUT_OD);
  }
  in_pin(board::ESTOP_SENSE, false);
  in_pin(board::CONFIRM_BTN, true);
  // 3) 舵机总线
  uart_setup(board::BUS_A_UART, board::BUS_A_TX, board::BUS_A_RX, board::BUS_A_DIR);
  uart_setup(board::BUS_B_UART, board::BUS_B_TX, board::BUS_B_RX, board::BUS_B_DIR);
  // 4) 电池电压（ADC1 通道 0）
  adc_oneshot_unit_init_cfg_t uc = {};
  uc.unit_id = ADC_UNIT_1;
  ESP_ERROR_CHECK(adc_oneshot_new_unit(&uc, &adc_));
  adc_oneshot_chan_cfg_t cc = {};
  cc.atten = ADC_ATTEN_DB_12;
  cc.bitwidth = ADC_BITWIDTH_DEFAULT;
  ESP_ERROR_CHECK(adc_oneshot_config_channel(adc_, ADC_CHANNEL_0, &cc));
  adc_cali_curve_fitting_config_t kc = {};
  kc.unit_id = ADC_UNIT_1;
  kc.chan = ADC_CHANNEL_0;
  kc.atten = ADC_ATTEN_DB_12;
  kc.bitwidth = ADC_BITWIDTH_DEFAULT;
  if (adc_cali_create_scheme_curve_fitting(&kc, &cali_) != ESP_OK) cali_ = nullptr;
  // 5) 上位机链路：USB 虚拟串口。描述符字符串见 sdkconfig.defaults（产品名 "RWC H Core"，udev 按它认）
  tinyusb_config_t tc = {};
  ESP_ERROR_CHECK(tinyusb_driver_install(&tc));
  tinyusb_config_cdcacm_t ac = {};
  ac.usb_dev = TINYUSB_USBDEV_0;
  ac.cdc_port = TINYUSB_CDC_ACM_0;
  ac.rx_unread_buf_sz = 2048;
  ESP_ERROR_CHECK(tusb_cdc_acm_init(&ac));
  ESP_LOGI(TAG, "H Core hardware ready");
}

uint64_t HalEsp32::micros() { return static_cast<uint64_t>(esp_timer_get_time()); }
uint32_t HalEsp32::millis() { return static_cast<uint32_t>(esp_timer_get_time() / 1000); }

// ------------------------------------------------------------------ 上位机链路
size_t HalEsp32::host_read(uint8_t* buf, size_t max) {
  if (!tud_cdc_n_available(0)) return 0;
  return tud_cdc_n_read(0, buf, static_cast<uint32_t>(max));
}

void HalEsp32::host_write(const uint8_t* buf, size_t n) {
  if (!tud_cdc_n_connected(0)) return;                // 上位机没打开串口：丢弃（核心按心跳超时处理）
  int64_t deadline = esp_timer_get_time() + 20000;
  while (n) {
    uint32_t k = tud_cdc_n_write(0, buf, static_cast<uint32_t>(n));
    tud_cdc_n_write_flush(0);
    buf += k;
    n -= k;
    if (n) {
      if (esp_timer_get_time() > deadline) return;    // 堵了 20 ms：丢掉剩下的半帧（帧有 CRC，上位机会丢弃）
      vTaskDelay(1);
    }
  }
}

// ------------------------------------------------------------------ 口
bool HalEsp32::det(int port) { return port >= 0 && port < 4 && gpio_get_level(G(board::DET_PIN[port])) == 0; }

void HalEsp32::power_5v(int port, bool on) {
  uint8_t bit = static_cast<uint8_t>(1u << port);
  uint8_t v = on ? static_cast<uint8_t>(out0_ | bit) : static_cast<uint8_t>(out0_ & ~bit);
  if (v != out0_ && exp_write(board::EXP_OUT0, v)) {
    out0_ = v;
    in1_valid_ = false;                               // EN_5V_MCU 变化会改变 LATCH_TRIP，下次立即重读 ~FLT
  }
}

void HalEsp32::power_12v(int port, bool on) {
  uint8_t bit = static_cast<uint8_t>(1u << (4 + port));
  uint8_t v = on ? static_cast<uint8_t>(out0_ | bit) : static_cast<uint8_t>(out0_ & ~bit);
  if (v != out0_ && exp_write(board::EXP_OUT0, v)) out0_ = v;
}

void HalEsp32::usb(int, bool) {}                      // 这块板上 USB 开关跟 5 V 使能走（见 board_h1a.hpp）

void HalEsp32::set_sys_arm(bool on) {
  gpio_set_level(G(board::PIN_SYS_ARM), on ? 1 : 0);
  in1_valid_ = false;
  if (!on) mux_ch_ = -1;                              // ~RST_SYS 同步复位 TCA9546A，下次访问须重新选通
}

void HalEsp32::pulse_latch_rst() {
  gpio_set_level(G(board::PIN_LATCH_RST), 1);
  esp_rom_delay_us(2);                                // 74LVC1G74 最小脉宽约 3 ns；常态必须回低，防关 EN_5V_MCU 时误出上升沿
  gpio_set_level(G(board::PIN_LATCH_RST), 0);
  in1_valid_ = false;
}

bool HalEsp32::efuse_fault(int port) {
  uint32_t now = millis();
  if (!in1_valid_ || now - in1_ms_ >= 5) {            // 四个口共用一次读，5 ms 内复用
    in1_ms_ = now;
    in1_valid_ = true;
    uint8_t v;
    if (raw_read(board::EXP_ADDR, board::EXP_IN1, &v, 1)) in1_ = v;
    else in1_ = 0x00;                                 // 读不到扩展口：按全部故障处理（宁可断电）
  }
  return !(in1_ & (1u << port));
}

// ------------------------------------------------------------------ 舵机总线
size_t HalEsp32::bus_txrx(int bus, const uint8_t* tx, size_t n, uint8_t* rx, size_t rxmax, uint32_t timeout_us) {
  if (bus < 0 || bus > 3) return 0;
  int u = board::BUS_UART[bus];
  int g = u == board::BUS_A_UART ? 0 : 1;
  if (sel_bus_[g] != bus) {                           // 同一路 UART 上两个口：只接通要说话的那个
    for (int p = 0; p < 4; ++p)
      if (board::BUS_UART[p] == u) gpio_set_level(G(board::SEL[p]), p == bus ? 1 : 0);
    sel_bus_[g] = bus;
    esp_rom_delay_us(2);
  }
  uart_port_t up = static_cast<uart_port_t>(u);
  uart_flush_input(up);
  uart_write_bytes(up, tx, n);
  uart_wait_tx_done(up, pdMS_TO_TICKS(5));
  if (!rx || rxmax < 6) return 0;
  TickType_t to = pdMS_TO_TICKS((timeout_us + 999) / 1000) + 1;
  if (BUS_ECHO) {
    uint8_t junk[64];
    size_t left = n;
    while (left) {
      size_t k = left < sizeof(junk) ? left : sizeof(junk);
      if (uart_read_bytes(up, junk, static_cast<uint32_t>(k), to) != static_cast<int>(k)) return 0;
      left -= k;
    }
  }
  if (uart_read_bytes(up, rx, 4, to) != 4 || rx[0] != 0xFF || rx[1] != 0xFF) return 0;   // FF FF ID LEN
  size_t len = rx[3];
  if (len < 2 || 4 + len > rxmax) return 0;
  if (uart_read_bytes(up, rx + 4, static_cast<uint32_t>(len), to) != static_cast<int>(len)) return 0;
  return 4 + len;
}

// ------------------------------------------------------------------ I²C
i2c_master_dev_handle_t HalEsp32::dev(uint8_t addr) {
  for (int k = 0; k < ndev_; ++k)
    if (devs_[k].addr == addr) return devs_[k].h;
  if (ndev_ >= static_cast<int>(sizeof(devs_) / sizeof(devs_[0]))) return nullptr;
  i2c_device_config_t dc = {};
  dc.dev_addr_length = I2C_ADDR_BIT_LEN_7;
  dc.device_address = addr;
  dc.scl_speed_hz = board::I2C_HZ;
  i2c_master_dev_handle_t h = nullptr;
  if (i2c_master_bus_add_device(bus_, &dc, &h) != ESP_OK) return nullptr;
  devs_[ndev_++] = {addr, h};
  return h;
}

bool HalEsp32::raw_read(uint8_t addr, uint8_t reg, uint8_t* buf, size_t n) {
  i2c_master_dev_handle_t h = dev(addr);
  return h && i2c_master_transmit_receive(h, &reg, 1, buf, n, 20) == ESP_OK;
}

bool HalEsp32::raw_write(uint8_t addr, uint8_t reg, const uint8_t* buf, size_t n) {
  uint8_t t[40];
  i2c_master_dev_handle_t h = dev(addr);
  if (!h || n + 1 > sizeof(t)) return false;
  t[0] = reg;
  if (n) std::memcpy(t + 1, buf, n);
  return i2c_master_transmit(h, t, n + 1, 20) == ESP_OK;
}

bool HalEsp32::exp_write(uint8_t reg, uint8_t v) {
  for (int k = 0; k < 3; ++k)
    if (raw_write(board::EXP_ADDR, reg, &v, 1)) return true;
  ESP_LOGE(TAG, "TCA9535 write failed reg=0x%02x", reg);
  return false;
}

bool HalEsp32::mux(int ch) {
  if (ch == mux_ch_) return true;
  uint8_t v = static_cast<uint8_t>(1u << ch);
  i2c_master_dev_handle_t h = dev(board::MUX_ADDR);
  if (!h || i2c_master_transmit(h, &v, 1, 20) != ESP_OK) {
    mux_ch_ = -1;
    return false;
  }
  mux_ch_ = ch;
  return true;
}

bool HalEsp32::i2c_read(int port, uint8_t addr, uint8_t reg, uint8_t* buf, size_t n) {
  if (port < 0 || port > 5 || !mux(PARENT_CH[port])) return false;
  return raw_read(addr, reg, buf, n);
}

bool HalEsp32::i2c_write(int port, uint8_t addr, uint8_t reg, const uint8_t* buf, size_t n) {
  if (port < 0 || port > 5 || !mux(PARENT_CH[port])) return false;
  return raw_write(addr, reg, buf, n);
}

// ------------------------------------------------------------------ 机身
bool HalEsp32::estop() {
  bool es = gpio_get_level(G(board::ESTOP_SENSE)) == 1;
  if (es) { mux_ch_ = -1; in1_valid_ = false; }       // 急停经硬件门拉低 ~RST_SYS，同步复位 TCA9546A
  return es;
}
bool HalEsp32::confirm_button() { return gpio_get_level(G(board::CONFIRM_BTN)) == 0; }

float HalEsp32::vbat() {
  uint32_t now = millis();
  if (vbat_ > 0 && now - vbat_ms_ < 20) return vbat_;
  vbat_ms_ = now;
  int raw = 0, mv = 0;
  if (adc_oneshot_read(adc_, ADC_CHANNEL_0, &raw) != ESP_OK) return vbat_;
  if (!cali_ || adc_cali_raw_to_voltage(cali_, raw, &mv) != ESP_OK) mv = raw * 3100 / 4095;
  float v = static_cast<float>(mv) / 1000.0f * board::VBAT_RATIO;
  vbat_ = vbat_ > 0 ? vbat_ * 0.8f + v * 0.2f : v;    // 简单低通，避免舵机电流尖峰误报
  return vbat_;
}

void HalEsp32::led(uint8_t rgb) {
  uint8_t v = static_cast<uint8_t>((out1_ & 0x8F) | ((rgb & 0x07) << 4));
  if (v != out1_ && exp_write(board::EXP_OUT1, v)) out1_ = v;
}

void HalEsp32::watchdog_kick() { esp_task_wdt_reset(); }

// ------------------------------------------------------------------ 识别芯片（单线，标准速度）
bool HalEsp32::ow_reset(int pin) {
  gpio_set_level(G(pin), 0);
  esp_rom_delay_us(480);
  portENTER_CRITICAL(&ow_lock_);
  gpio_set_level(G(pin), 1);
  esp_rom_delay_us(70);
  bool present = gpio_get_level(G(pin)) == 0;
  portEXIT_CRITICAL(&ow_lock_);
  esp_rom_delay_us(410);
  return present && gpio_get_level(G(pin)) == 1;    // 结束时线要回到高（没有短路）
}

void HalEsp32::ow_write_bit(int pin, bool b) {
  portENTER_CRITICAL(&ow_lock_);
  gpio_set_level(G(pin), 0);
  esp_rom_delay_us(b ? 6 : 60);
  gpio_set_level(G(pin), 1);
  portEXIT_CRITICAL(&ow_lock_);
  esp_rom_delay_us(b ? 64 : 10);
}

bool HalEsp32::ow_read_bit(int pin) {
  portENTER_CRITICAL(&ow_lock_);
  gpio_set_level(G(pin), 0);
  esp_rom_delay_us(6);
  gpio_set_level(G(pin), 1);
  esp_rom_delay_us(9);
  bool v = gpio_get_level(G(pin)) != 0;
  portEXIT_CRITICAL(&ow_lock_);
  esp_rom_delay_us(55);
  return v;
}

void HalEsp32::ow_write(int pin, uint8_t v) {
  for (int k = 0; k < 8; ++k) ow_write_bit(pin, (v >> k) & 1);
}

uint8_t HalEsp32::ow_read(int pin) {
  uint8_t v = 0;
  for (int k = 0; k < 8; ++k)
    if (ow_read_bit(pin)) v = static_cast<uint8_t>(v | (1u << k));
  return v;
}

int HalEsp32::ow_search(int pin, uint8_t roms[][8], int max) {   // Maxim 应用笔记 187 的搜索算法
  int found = 0, last_disc = 0;
  uint8_t rom[8] = {0};
  for (;;) {
    if (found >= max || !ow_reset(pin)) return found;
    ow_write(pin, 0xF0);
    int last_zero = 0;
    for (int bit = 1; bit <= 64; ++bit) {
      bool a = ow_read_bit(pin), b = ow_read_bit(pin);
      if (a && b) return found;                       // 没有器件应答（搜索中途被拔出）
      int byte = (bit - 1) / 8;
      uint8_t mask = static_cast<uint8_t>(1u << ((bit - 1) % 8));
      bool dir;
      if (a != b) {
        dir = a;
      } else {
        dir = bit < last_disc ? (rom[byte] & mask) != 0 : bit == last_disc;
        if (!dir) last_zero = bit;
      }
      rom[byte] = dir ? static_cast<uint8_t>(rom[byte] | mask) : static_cast<uint8_t>(rom[byte] & ~mask);
      ow_write_bit(pin, dir);
    }
    if (crc8_maxim(rom, 7) != rom[7]) return found;   // 线上有干扰：这次只认已经读对的
    std::memcpy(roms[found++], rom, 8);
    last_disc = last_zero;
    if (!last_disc) return found;
  }
}

bool HalEsp32::ow_read_mem(int pin, const uint8_t rom[8], uint8_t out[128]) {
  if (!ow_reset(pin)) return false;
  ow_write(pin, 0x55);                                // 匹配 ROM
  for (int k = 0; k < 8; ++k) ow_write(pin, rom[k]);
  ow_write(pin, 0xF0);                                // 读存储器，从地址 0 开始
  ow_write(pin, 0x00);
  ow_write(pin, 0x00);
  for (int k = 0; k < 128; ++k) out[k] = ow_read(pin);
  return true;
}

// 一根 ID 线上可能有：口上模块的芯片；臂上再加腕部模块的芯片（口位字节 0x42 = 4）。延长线芯片（class 0x04）跳过。
// index 0 = 口上模块；index 1 = 腕部模块。按标准速度位时序（1 bit 70 µs、reset 960 µs，未实测）：
// 单芯约 94.3 ms（重试 173.7 ms），双芯（臂+手）约 188.6 ms（全重试 347.4 ms），4 芯上限约 377.3 ms（全重试 694.7 ms）。
// Core::tick 已限制每拍最多 1 口进入 identify 避免多口叠加；单口分片或移至 CPU0 异步读取留待首台上板验证。
bool HalEsp32::read_id(int port, int index, uint8_t out[128]) {
  if (port < 0 || port > 3) return false;
  int pin = board::ID_PIN[port];
  uint8_t roms[4][8];
  static uint8_t mem[4][128];
  int n = ow_search(pin, roms, 4);
  int main_i = -1, wrist_i = -1, count = 0;
  for (int k = 0; k < n; ++k) {
    bool ok = ow_read_mem(pin, roms[k], mem[k]);
    if (ok && !record_crc_ok(mem[k])) ok = ow_read_mem(pin, roms[k], mem[k]);   // 读错一次重读
    if (!ok || mem[k][4] == 0x04) continue;
    ++count;
    if (mem[k][0x42] == 4) {
      if (wrist_i < 0) wrist_i = k;
    } else if (main_i < 0) {
      main_i = k;
    }
  }
  int pick = -1;
  if (index == 0) pick = count == 1 ? (main_i >= 0 ? main_i : wrist_i) : main_i;   // 手插错到肩口时也要读出来报口位不符
  else if (count >= 2) pick = wrist_i;
  if (pick < 0) return false;
  std::memcpy(out, mem[pick], 128);
  return true;
}
