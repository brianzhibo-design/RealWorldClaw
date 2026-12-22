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
  // 电源板 INA219（0x45，2 mΩ）：主总线可选器件，未接时 NACK 忽略并在后续轮询重试
  const uint8_t ina_cfg[2] = {static_cast<uint8_t>(rwc::INA219_CFG_DEFAULT >> 8),
                              static_cast<uint8_t>(rwc::INA219_CFG_DEFAULT & 0xFF)};
  ina219_cfg_ok_ = raw_write(board::INA219_ADDR, rwc::INA219_REG_CFG, ina_cfg, 2);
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

bool HalEsp32::read_in1() {
  uint32_t now = millis();
  if (!in1_valid_ || now - in1_ms_ >= 5) {            // 四个口共用一次读，5 ms 内复用
    in1_ms_ = now;
    in1_valid_ = true;
    uint8_t v;
    in1_ok_ = raw_read(board::EXP_ADDR, board::EXP_IN1, &v, 1);
    in1_ = in1_ok_ ? v : 0x00;                        // 读不到扩展口：按全部故障处理（宁可断电）
  }
  return in1_ok_;
}

bool HalEsp32::efuse_fault(int port) {
  read_in1();
  return !(in1_ & (1u << port));
}

int HalEsp32::rail12() { return read_in1() ? (in1_ >> 7) & 1 : -1; }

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
  bool es = gpio_get_level(G(board::ESTOP_SENSE)) == 0;      // 低 = 按下或断线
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

bool HalEsp32::read_power_ina219(uint16_t& bus_mv, int32_t& current_ma) {
  if (!ina219_cfg_ok_) {
    const uint8_t cfg[2] = {static_cast<uint8_t>(rwc::INA219_CFG_DEFAULT >> 8),
                            static_cast<uint8_t>(rwc::INA219_CFG_DEFAULT & 0xFF)};
    if (!raw_write(board::INA219_ADDR, rwc::INA219_REG_CFG, cfg, 2)) return false;
    ina219_cfg_ok_ = true;
  }
  uint8_t sb[2] = {0, 0}, bb[2] = {0, 0};
  if (!raw_read(board::INA219_ADDR, rwc::INA219_REG_SHUNT, sb, 2) ||
      !raw_read(board::INA219_ADDR, rwc::INA219_REG_BUS, bb, 2)) {
    ina219_cfg_ok_ = false;                           // 掉线后下次重连重新写配置
    return false;
  }
  const int16_t sraw = static_cast<int16_t>((static_cast<uint16_t>(sb[0]) << 8) | sb[1]);
  const uint16_t braw = static_cast<uint16_t>((static_cast<uint16_t>(bb[0]) << 8) | bb[1]);
  bus_mv = rwc::ina219_decode_bus_mv(braw);
  current_ma = rwc::ina219_decode_current_ma(sraw);
  return true;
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

// 单线非阻塞分片原语（Maxim 应用笔记 187 搜索算法 + DS28E07 读存储器；由 Core::ow_step 每拍推进 1 步）。
// 1-Wire 标准速度（1 bit 70 µs、reset 960 µs，未实测）位时隙之间总线靠上拉保持高电平空闲，无间隔上限：
//   - 搜索首拍（reset + 0xF0 + 32 位 × 3 时隙）：960 + 560 + 6720 = 8.24 ms
//   - 搜索次拍（32 位 × 3 时隙 + CRC-8）：6.72 ms
//   - 读建立（reset + 0x55 + 8 B ROM + 0xF0 + 2 B 地址）：960 + 12 × 560 = 7.68 ms
//   - 读数据分片（16 B × 8 × 70 µs）：8.96 ms（最坏单拍占线 < 15 ms）
bool HalEsp32::ow_search_begin(int bus_port) {
  if (bus_port < 0 || bus_port > 3) { ow_abort(); return false; }
  ow_pin_ = board::ID_PIN[bus_port];
  std::memset(ow_rom_, 0, sizeof(ow_rom_));
  ow_last_disc_ = ow_last_zero_ = ow_bit_ = 0;
  ow_done_ = false;
  return true;
}

rwc::OwSearch HalEsp32::ow_search_step(uint8_t rom[8], uint8_t max_bits) {
  if (ow_pin_ < 0 || ow_done_) return rwc::OwSearch::Done;
  if (ow_bit_ == 0) {
    if (!ow_reset(ow_pin_)) { ow_done_ = true; return rwc::OwSearch::Done; }
    ow_write(ow_pin_, 0xF0);
    ow_last_zero_ = 0;
    ow_bit_ = 1;
  }
  uint8_t steps = (max_bits == 0 || max_bits > rwc::OW_SEARCH_BITS) ? rwc::OW_SEARCH_BITS : max_bits;
  while (steps-- > 0 && ow_bit_ <= 64) {
    bool a = ow_read_bit(ow_pin_), b = ow_read_bit(ow_pin_);
    if (a && b) { ow_done_ = true; return rwc::OwSearch::Done; }   // 没有器件应答（搜索中途被拔出）
    int byte = (ow_bit_ - 1) / 8;
    uint8_t mask = static_cast<uint8_t>(1u << ((ow_bit_ - 1) % 8));
    bool dir;
    if (a != b) {
      dir = a;
    } else {
      dir = ow_bit_ < ow_last_disc_ ? (ow_rom_[byte] & mask) != 0 : ow_bit_ == ow_last_disc_;
      if (!dir) ow_last_zero_ = ow_bit_;
    }
    ow_rom_[byte] = dir ? static_cast<uint8_t>(ow_rom_[byte] | mask) : static_cast<uint8_t>(ow_rom_[byte] & ~mask);
    ow_write_bit(ow_pin_, dir);
    ++ow_bit_;
  }
  if (ow_bit_ <= 64) return rwc::OwSearch::Busy;
  if (crc8_maxim(ow_rom_, 7) != ow_rom_[7]) { ow_done_ = true; return rwc::OwSearch::Err; }
  std::memcpy(rom, ow_rom_, 8);
  ow_last_disc_ = ow_last_zero_;
  ow_bit_ = 0;
  if (ow_last_disc_ == 0) { ow_done_ = true; return rwc::OwSearch::FoundLast; }
  return rwc::OwSearch::Found;
}

bool HalEsp32::ow_read_begin(int bus_port, const uint8_t rom[8], uint16_t addr) {
  if (bus_port < 0 || bus_port > 3) return false;
  int pin = board::ID_PIN[bus_port];
  if (!ow_reset(pin)) return false;
  ow_write(pin, 0x55);                                // 匹配 ROM
  for (int k = 0; k < 8; ++k) ow_write(pin, rom[k]);
  ow_write(pin, 0xF0);                                // 读存储器
  ow_write(pin, static_cast<uint8_t>(addr & 0xFF));
  ow_write(pin, static_cast<uint8_t>(addr >> 8));
  return true;
}

bool HalEsp32::ow_read_chunk(int bus_port, uint8_t* out, size_t n) {
  if (bus_port < 0 || bus_port > 3 || n > rwc::OW_READ_CHUNK) return false;
  int pin = board::ID_PIN[bus_port];
  for (size_t k = 0; k < n; ++k) out[k] = ow_read(pin);
  return true;
}

void HalEsp32::ow_abort() {
  ow_pin_ = -1;
  ow_last_disc_ = ow_last_zero_ = ow_bit_ = 0;
  ow_done_ = true;
}
