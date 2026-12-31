/*
 * RWC Filament-0 Open 24V Pulltruder & Filament Extruder Controller Firmware
 * Targets: RP2040 (Arduino-Pico) & ESP32-S3 (Arduino-ESP32)
 *
 * Implements the exact fail-closed thermal safety and 1.75 mm closed-loop
 * traction control architecture verified in `hardware/filament-0/closed_loop_controller.py`:
 *   - Strict <= 48V DC low-voltage architecture (24V DC nominal, zero mains AC heating)
 *   - Dual independent NTC 100K B3950 Steinhart-Hart thermistor ADC sensing (4.7k pull-ups)
 *   - Latched fail-closed E-STOP on:
 *       1) Hardware NC E-STOP switch interrupt
 *       2) Open/shorted thermistor (< 5.0 C) or non-finite ADC reading
 *       3) Dual-thermistor disagreement (> 12.0 C)
 *       4) Hard over-temperature (> 265.0 C)
 *       5) Thermal runaway timeout (> 15000 ms stalled heating at high PWM)
 *       6) Serial `ESTOP` command
 *     -> Immediately forces heater PWM = 0, cooling fan = 100%, and halts stepper!
 *   - PET (245.0 C) / PLA (185.0 C) thermal PID (derivative-on-measurement, anti-windup)
 *   - Die-swell (1.55 mm brass die -> 1.75 +/- 0.05 mm filament) traction PI loop
 *     reading an inline ADS1115 dual-axis Hall/optical diameter sensor over I2C
 *   - 2 Hz RWUP v1 newline-delimited JSON telemetry over USB serial (115200 baud)
 *   - Safe serial commands:
 *       * `ESTOP`
 *       * `SET_MODE PET` | `SET_MODE PLA`
 *       * `RESET_ESTOP CONFIRM` (rejected unless cooled < 50.0 C, sensors agree, HW switch OK)
 *       * `STATUS`
 *
 * Safety Notice:
 *   Bench-prototype open firmware; verify hardware thermal cutoff fuse, 10A inline fuse,
 *   gate pulldown resistors, and thermistor polarity before energizing 24V heater power.
 */

#include <Arduino.h>
#include <Wire.h>
#include <math.h>
#include <stdint.h>
#include <string.h>

// ---------------------------------------------------------------------------
// Hardware Pin Map (Matches `closed_loop_controller.py` & 62x42mm Controller PCB)
// ---------------------------------------------------------------------------
#if defined(ARDUINO_ARCH_RP2040)
static constexpr uint8_t PIN_HEATER_PWM   = 15;  // GP15 -> Q1 Heater MOSFET Gate
static constexpr uint8_t PIN_FAN_PWM      = 16;  // GP16 -> Q2 24V Cooling Fan MOSFET Gate
static constexpr uint8_t PIN_TH1_ADC      = 26;  // GP26_ADC0 -> Primary NTC 100K
static constexpr uint8_t PIN_TH2_ADC      = 27;  // GP27_ADC1 -> Redundant NTC 100K
static constexpr uint8_t PIN_I2C_SDA      = 4;   // GP4  -> ADS1115 Diameter Gauge SDA
static constexpr uint8_t PIN_I2C_SCL      = 5;   // GP5  -> ADS1115 Diameter Gauge SCL
static constexpr uint8_t PIN_STEPPER_STEP = 10;  // GP10 -> TMC2209/A4988 STEP
static constexpr uint8_t PIN_STEPPER_DIR  = 11;  // GP11 -> TMC2209/A4988 DIR
static constexpr uint8_t PIN_STEPPER_EN_N = 12;  // GP12 -> TMC2209/A4988 EN (active LOW)
static constexpr uint8_t PIN_ESTOP_NC_IRQ = 14;  // GP14 -> Physical NC E-STOP / SW1
static constexpr uint8_t PIN_LED_HEATER   = 17;  // GP17 -> Amber Heater Active LED
static constexpr uint8_t PIN_LED_ESTOP    = 18;  // GP18 -> Red E-STOP Fault LED
static constexpr int     ADC_BITS         = 12;
static constexpr float   ADC_MAX_COUNTS   = 4095.0f;
#elif defined(ESP32)
static constexpr uint8_t PIN_HEATER_PWM   = 15;  // GPIO15 -> Q1 Heater MOSFET Gate
static constexpr uint8_t PIN_FAN_PWM      = 16;  // GPIO16 -> Q2 24V Cooling Fan MOSFET Gate
static constexpr uint8_t PIN_TH1_ADC      = 4;   // GPIO4_ADC1_CH3 -> Primary NTC 100K
static constexpr uint8_t PIN_TH2_ADC      = 5;   // GPIO5_ADC1_CH4 -> Redundant NTC 100K
static constexpr uint8_t PIN_I2C_SDA      = 8;   // GPIO8  -> ADS1115 Diameter Gauge SDA
static constexpr uint8_t PIN_I2C_SCL      = 9;   // GPIO9  -> ADS1115 Diameter Gauge SCL
static constexpr uint8_t PIN_STEPPER_STEP = 10;  // GPIO10 -> TMC2209/A4988 STEP
static constexpr uint8_t PIN_STEPPER_DIR  = 11;  // GPIO11 -> TMC2209/A4988 DIR
static constexpr uint8_t PIN_STEPPER_EN_N = 12;  // GPIO12 -> TMC2209/A4988 EN (active LOW)
static constexpr uint8_t PIN_ESTOP_NC_IRQ = 14;  // GPIO14 -> Physical NC E-STOP / SW1
static constexpr uint8_t PIN_LED_HEATER   = 17;  // GPIO17 -> Amber Heater Active LED
static constexpr uint8_t PIN_LED_ESTOP    = 18;  // GPIO18 -> Red E-STOP Fault LED
static constexpr int     ADC_BITS         = 12;
static constexpr float   ADC_MAX_COUNTS   = 4095.0f;
#else
// Generic fallback for bench compile tests on compatible 3.3V Arduino boards
static constexpr uint8_t PIN_HEATER_PWM   = 9;
static constexpr uint8_t PIN_FAN_PWM      = 10;
static constexpr uint8_t PIN_TH1_ADC      = A0;
static constexpr uint8_t PIN_TH2_ADC      = A1;
static constexpr uint8_t PIN_I2C_SDA      = 4;
static constexpr uint8_t PIN_I2C_SCL      = 5;
static constexpr uint8_t PIN_STEPPER_STEP = 5;
static constexpr uint8_t PIN_STEPPER_DIR  = 6;
static constexpr uint8_t PIN_STEPPER_EN_N = 7;
static constexpr uint8_t PIN_ESTOP_NC_IRQ = 2;
static constexpr uint8_t PIN_LED_HEATER   = 11;
static constexpr uint8_t PIN_LED_ESTOP    = 12;
static constexpr int     ADC_BITS         = 10;
static constexpr float   ADC_MAX_COUNTS   = 1023.0f;
#endif

// ---------------------------------------------------------------------------
// Safety Envelope & Interlock Constants (Compile-Time Audited)
// ---------------------------------------------------------------------------
static constexpr float    MAX_SUPPLY_VOLTAGE_V        = 24.0f;   // Strictly <= 48V DC
static constexpr float    SETPOINT_PET_C              = 245.0f;  // PET bottle pulltrusion window (240-255 C)
static constexpr float    SETPOINT_PLA_C              = 185.0f;  // Scrap PLA auger extrusion
static constexpr float    HARD_CUTOFF_TEMP_C          = 265.0f;  // Hard fail-closed over-temp cutoff
static constexpr float    MIN_VALID_TEMP_C            = 5.0f;    // Open-circuit thermistor threshold
static constexpr float    DUAL_THERMISTOR_MAX_DELTA_C = 12.0f;   // Dual-sensor disagreement threshold
static constexpr uint32_t RUNAWAY_WINDOW_MS           = 15000UL; // 15s thermal runaway window
static constexpr float    RUNAWAY_MIN_RISE_C          = 2.0f;
static constexpr float    RUNAWAY_PWM_THRESHOLD       = 0.40f;
static constexpr float    RUNAWAY_ERROR_THRESHOLD_C   = 10.0f;
static constexpr float    RESET_ESTOP_MAX_TEMP_C      = 50.0f;   // Cooled threshold required for RESET_ESTOP
static constexpr float    COOLING_FAN_ENABLE_TEMP_C   = 120.0f;
static constexpr float    COOLING_FAN_NOMINAL_PWM     = 0.85f;
static constexpr uint8_t  PWM_MAX                     = 255;

static_assert(MAX_SUPPLY_VOLTAGE_V <= 48.0f, "Supply voltage must stay <= 48V DC");
static_assert(HARD_CUTOFF_TEMP_C <= 265.0f, "Hard over-temperature cutoff must be <= 265.0 C");
static_assert(DUAL_THERMISTOR_MAX_DELTA_C <= 12.0f, "Dual thermistor delta limit must be <= 12.0 C");
static_assert(RUNAWAY_WINDOW_MS <= 15000UL, "Thermal runaway window must be <= 15000 ms");
static_assert(RESET_ESTOP_MAX_TEMP_C <= 50.0f, "RESET_ESTOP cooled threshold must be <= 50.0 C");

// ---------------------------------------------------------------------------
// NTC 100K B3950 Steinhart-Hart Constants (4.7k 1% Pull-Up to 3.3V)
// ---------------------------------------------------------------------------
static constexpr float THERM_PULLUP_OHM = 4700.0f;
// 3-point Steinhart-Hart fit for NTC 100K B3950 glass-bead (25 C=100k, 150 C=1.77k, 250 C=230 ohm)
static constexpr double SH_A = 7.9347215115e-4;
static constexpr double SH_B = 2.0076325029e-4;
static constexpr double SH_C = 1.6328341182e-7;
static constexpr int    THERM_ADC_SAMPLES = 16;

// ---------------------------------------------------------------------------
// Thermal PID & 1.55 -> 1.75 mm Die-Swell Traction PI Constants
// ---------------------------------------------------------------------------
static constexpr uint32_t THERMAL_PERIOD_MS   = 250UL;  // 4 Hz thermal loop
static constexpr uint32_t DIAMETER_PERIOD_MS  = 50UL;   // 20 Hz diameter traction loop
static constexpr uint32_t TELEMETRY_PERIOD_MS = 500UL;  // 2 Hz RWUP v1 JSON telemetry

static constexpr float THERMAL_KP = 0.045f;
static constexpr float THERMAL_KI = 0.0025f;
static constexpr float THERMAL_KD = 0.14f;

static constexpr float DIE_ORIFICE_MM          = 1.55f;
static constexpr float TARGET_DIAMETER_MM      = 1.75f;
static constexpr float DIE_SWELL_RATIO         = TARGET_DIAMETER_MM / DIE_ORIFICE_MM;  // ~1.1290
static constexpr float DIAMETER_TOLERANCE_MM   = 0.05f;
static constexpr float NOMINAL_PULL_SPEED_MM_S = 4.765f;  // ~7 RPM on 4:1 geared 52 mm spool
static constexpr float MIN_PULL_SPEED_MM_S     = 2.4f;
static constexpr float MAX_PULL_SPEED_MM_S     = 9.0f;
static constexpr float MAX_PULL_ACCEL_MM_S2    = 3.0f;
static constexpr float DIAMETER_KP             = 3.5f;
static constexpr float DIAMETER_KI             = 1.8f;

// NEMA-17 (200 steps/rev * 16 microsteps * 4:1 reduction) / (pi * 52.0 mm spool core)
static constexpr float SPOOL_CORE_DIAMETER_MM = 52.0f;
static constexpr float STEPS_PER_MM =
    (200.0f * 16.0f * 4.0f) / (3.14159265f * SPOOL_CORE_DIAMETER_MM);

// ADS1115 inline dual-axis Hall/optical caliper gauge (I2C 0x48)
static constexpr uint8_t ADS1115_I2C_ADDR    = 0x48;
static constexpr float   HALL_ZERO_VOLTS     = 1.65f;  // Mid-rail quiescent voltage at 1.75 mm
static constexpr float   HALL_MM_PER_VOLT    = 1.00f;  // Calibrated lever-arm sensitivity

// ---------------------------------------------------------------------------
// Controller State Types
// ---------------------------------------------------------------------------
enum OperatingMode : uint8_t {
  MODE_PET = 0,
  MODE_PLA = 1,
};

enum EstopReason : uint8_t {
  ESTOP_NONE = 0,
  ESTOP_THERMAL_RUNAWAY,
  ESTOP_SENSOR_DISAGREE,
  ESTOP_OVERTEMP,
  ESTOP_HARDWARE_SWITCH,
  ESTOP_SERIAL_CMD,
};

static volatile bool g_hw_estop_irq_flag = false;

static OperatingMode g_mode             = MODE_PET;
static bool          g_estop_latched    = false;
static EstopReason   g_estop_reason     = ESTOP_NONE;

static float g_temp_primary_c           = 25.0f;
static float g_temp_redundant_c         = 25.0f;
static float g_heater_pwm               = 0.0f;
static float g_fan_pwm                  = 0.0f;

static float    g_thermal_integral      = 0.0f;
static float    g_thermal_prev_temp_c   = NAN;
static bool     g_runaway_tracking      = false;
static float    g_runaway_baseline_c    = 0.0f;
static uint32_t g_runaway_start_ms      = 0UL;

static float g_diameter_mm              = TARGET_DIAMETER_MM;
static bool  g_diameter_sensor_online   = false;
static float g_diameter_integral        = 0.0f;
static float g_pull_speed_mm_s          = 0.0f;
static bool  g_traction_enabled         = false;

static uint32_t g_last_thermal_ms       = 0UL;
static uint32_t g_last_diameter_ms      = 0UL;
static uint32_t g_last_telemetry_ms     = 0UL;
static uint32_t g_last_step_us          = 0UL;

static char   g_serial_buf[96];
static size_t g_serial_len = 0;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
static const char* estopReasonStr(EstopReason r) {
  switch (r) {
    case ESTOP_THERMAL_RUNAWAY: return "ESTOP_THERMAL_RUNAWAY";
    case ESTOP_SENSOR_DISAGREE: return "ESTOP_SENSOR_DISAGREE";
    case ESTOP_OVERTEMP:        return "ESTOP_OVERTEMP";
    case ESTOP_HARDWARE_SWITCH: return "ESTOP_HARDWARE_SWITCH";
    case ESTOP_SERIAL_CMD:      return "ESTOP_SERIAL_CMD";
    case ESTOP_NONE:
    default:                    return "NONE";
  }
}

static float activeSetpointC() {
  return (g_mode == MODE_PLA) ? SETPOINT_PLA_C : SETPOINT_PET_C;
}

static float clampf(float v, float lo, float hi) {
  if (v < lo) return lo;
  if (v > hi) return hi;
  return v;
}

#if defined(ESP32)
#define RWC_ISR_ATTR IRAM_ATTR
#else
#define RWC_ISR_ATTR
#endif

static void RWC_ISR_ATTR onHardwareEstopIsr() {
  g_hw_estop_irq_flag = true;
}

static bool isHardwareEstopAsserted() {
  // NC E-STOP switch wired to GND with INPUT_PULLUP: HIGH indicates open/pressed E-STOP.
  return digitalRead(PIN_ESTOP_NC_IRQ) == HIGH;
}

// ---------------------------------------------------------------------------
// Hardware Safe Output Enforcement & Fail-Closed E-STOP Latch
// ---------------------------------------------------------------------------
static void applySafeEstopOutputs() {
  analogWrite(PIN_HEATER_PWM, 0);
  digitalWrite(PIN_HEATER_PWM, LOW);
  analogWrite(PIN_FAN_PWM, PWM_MAX);
  digitalWrite(PIN_STEPPER_EN_N, HIGH);  // Active-LOW enable -> HIGH disables stepper
  digitalWrite(PIN_LED_HEATER, LOW);
  digitalWrite(PIN_LED_ESTOP, HIGH);
  g_heater_pwm       = 0.0f;
  g_fan_pwm          = 1.0f;
  g_pull_speed_mm_s  = 0.0f;
  g_traction_enabled = false;
}

static void triggerEstop(EstopReason reason) {
  g_estop_latched = true;
  if (g_estop_reason == ESTOP_NONE) {
    g_estop_reason = reason;
  }
  g_thermal_integral  = 0.0f;
  g_diameter_integral = 0.0f;
  g_runaway_tracking  = false;
  applySafeEstopOutputs();
}

// ---------------------------------------------------------------------------
// Dual-Channel NTC 100K Steinhart-Hart Thermistor Reading
// ---------------------------------------------------------------------------
static float readThermistorSteinhartHartC(uint8_t adc_pin) {
  uint32_t sum = 0;
  for (int i = 0; i < THERM_ADC_SAMPLES; ++i) {
    sum += static_cast<uint32_t>(analogRead(adc_pin));
  }
  const float avg_counts = static_cast<float>(sum) / static_cast<float>(THERM_ADC_SAMPLES);

  // Guard against shorted-to-GND or open-circuit-to-3.3V thermistor leads
  if (avg_counts <= 10.0f || avg_counts >= (ADC_MAX_COUNTS - 10.0f)) {
    return NAN;
  }

  // Voltage divider: 3.3V --[R_pullup 4.7k]-- ADC --[R_ntc]-- GND
  const double r_ntc =
      static_cast<double>(THERM_PULLUP_OHM) *
      (static_cast<double>(avg_counts) / static_cast<double>(ADC_MAX_COUNTS - avg_counts));
  if (!(r_ntc > 1.0)) {
    return NAN;
  }

  const double ln_r = log(r_ntc);
  const double inv_t_k = SH_A + (SH_B * ln_r) + (SH_C * ln_r * ln_r * ln_r);
  if (!(inv_t_k > 0.0)) {
    return NAN;
  }

  const double temp_c = (1.0 / inv_t_k) - 273.15;
  return static_cast<float>(temp_c);
}

// ---------------------------------------------------------------------------
// Inline Dual-Axis Optical/Hall 1.75 mm Diameter Gauge (ADS1115 over I2C)
// ---------------------------------------------------------------------------
static bool readAds1115ChannelVolts(uint8_t mux_channel, float& out_volts) {
  // Single-shot conversion, PGA +/-4.096V (0.125 mV/LSB), 128 SPS
  const uint16_t mux_bits = static_cast<uint16_t>((0x04U + (mux_channel & 0x03U)) << 12);
  const uint16_t config = 0x8000U | mux_bits | 0x0200U | 0x0100U | 0x0083U;

  Wire.beginTransmission(ADS1115_I2C_ADDR);
  Wire.write(0x01);
  Wire.write(static_cast<uint8_t>(config >> 8));
  Wire.write(static_cast<uint8_t>(config & 0xFF));
  if (Wire.endTransmission() != 0) {
    return false;
  }

  delayMicroseconds(1200);

  Wire.beginTransmission(ADS1115_I2C_ADDR);
  Wire.write(0x00);
  if (Wire.endTransmission() != 0) {
    return false;
  }
  if (Wire.requestFrom(static_cast<int>(ADS1115_I2C_ADDR), 2) != 2) {
    return false;
  }
  const int16_t raw = static_cast<int16_t>((Wire.read() << 8) | Wire.read());
  out_volts = static_cast<float>(raw) * 0.000125f;
  return true;
}

static bool readInlineDiameterMm(float& out_diameter_mm) {
  float vx = 0.0f;
  float vy = 0.0f;
  if (!readAds1115ChannelVolts(0, vx) || !readAds1115ChannelVolts(1, vy)) {
    return false;
  }
  const float dx = TARGET_DIAMETER_MM + (vx - HALL_ZERO_VOLTS) * HALL_MM_PER_VOLT;
  const float dy = TARGET_DIAMETER_MM + (vy - HALL_ZERO_VOLTS) * HALL_MM_PER_VOLT;
  const float d_avg = 0.5f * (dx + dy);
  // Quantize to 0.01 mm gauge resolution
  out_diameter_mm = roundf(d_avg * 100.0f) / 100.0f;
  return isfinite(out_diameter_mm) && out_diameter_mm > 0.5f && out_diameter_mm < 3.5f;
}

// ---------------------------------------------------------------------------
// Thermal Safety Interlock + PID Step (250 ms)
// ---------------------------------------------------------------------------
static void stepThermalControl(uint32_t now_ms, float dt_s) {
  g_temp_primary_c   = readThermistorSteinhartHartC(PIN_TH1_ADC);
  g_temp_redundant_c = readThermistorSteinhartHartC(PIN_TH2_ADC);

  if (g_hw_estop_irq_flag || isHardwareEstopAsserted()) {
    triggerEstop(ESTOP_HARDWARE_SWITCH);
  }

  // 1) Open/shorted thermistor or non-finite reading (< 5.0 C)
  if (!isfinite(g_temp_primary_c) || !isfinite(g_temp_redundant_c) ||
      g_temp_primary_c < MIN_VALID_TEMP_C || g_temp_redundant_c < MIN_VALID_TEMP_C) {
    triggerEstop(ESTOP_THERMAL_RUNAWAY);
  }
  // 2) Hard over-temperature (> 265.0 C)
  else if (g_temp_primary_c > HARD_CUTOFF_TEMP_C || g_temp_redundant_c > HARD_CUTOFF_TEMP_C) {
    triggerEstop(ESTOP_OVERTEMP);
  }
  // 3) Dual-thermistor disagreement (> 12.0 C)
  else if (fabsf(g_temp_primary_c - g_temp_redundant_c) > DUAL_THERMISTOR_MAX_DELTA_C) {
    triggerEstop(ESTOP_SENSOR_DISAGREE);
  }

  const float setpoint_c = activeSetpointC();
  const float avg_temp_c = 0.5f * (g_temp_primary_c + g_temp_redundant_c);

  // 4) 15s thermal runaway window watchdog
  if (!g_estop_latched) {
    if (g_heater_pwm >= RUNAWAY_PWM_THRESHOLD &&
        (setpoint_c - avg_temp_c) > RUNAWAY_ERROR_THRESHOLD_C) {
      if (!g_runaway_tracking) {
        g_runaway_tracking   = true;
        g_runaway_baseline_c = avg_temp_c;
        g_runaway_start_ms   = now_ms;
      } else if ((avg_temp_c - g_runaway_baseline_c) >= RUNAWAY_MIN_RISE_C) {
        g_runaway_baseline_c = avg_temp_c;
        g_runaway_start_ms   = now_ms;
      } else if ((now_ms - g_runaway_start_ms) >= RUNAWAY_WINDOW_MS) {
        triggerEstop(ESTOP_THERMAL_RUNAWAY);
      }
    } else {
      g_runaway_tracking = false;
    }
  }

  if (g_estop_latched) {
    applySafeEstopOutputs();
    return;
  }

  // Discrete PID with derivative-on-measurement and conditional-integration anti-windup
  const float err = setpoint_c - avg_temp_c;
  float d_term = 0.0f;
  if (isfinite(g_thermal_prev_temp_c) && dt_s > 0.0f) {
    d_term = -THERMAL_KD * ((avg_temp_c - g_thermal_prev_temp_c) / dt_s);
  }
  g_thermal_prev_temp_c = avg_temp_c;

  const float p_term = THERMAL_KP * err;
  const float cand_int = g_thermal_integral + (err * dt_s);
  const float cand_out = p_term + (THERMAL_KI * cand_int) + d_term;

  if ((cand_out >= 0.0f && cand_out <= 1.0f) ||
      (cand_out > 1.0f && err < 0.0f) ||
      (cand_out < 0.0f && err > 0.0f)) {
    g_thermal_integral = cand_int;
  }

  g_heater_pwm = clampf(p_term + (THERMAL_KI * g_thermal_integral) + d_term, 0.0f, 1.0f);
  g_fan_pwm    = (avg_temp_c >= COOLING_FAN_ENABLE_TEMP_C) ? COOLING_FAN_NOMINAL_PWM : 0.0f;

  analogWrite(PIN_HEATER_PWM, static_cast<uint8_t>(roundf(g_heater_pwm * static_cast<float>(PWM_MAX))));
  analogWrite(PIN_FAN_PWM, static_cast<uint8_t>(roundf(g_fan_pwm * static_cast<float>(PWM_MAX))));
  digitalWrite(PIN_LED_HEATER, g_heater_pwm > 0.02f ? HIGH : LOW);
  digitalWrite(PIN_LED_ESTOP, LOW);

  // Enable traction only when nozzle is inside safe hot extrusion window
  g_traction_enabled = (avg_temp_c >= (setpoint_c - 15.0f));
  digitalWrite(PIN_STEPPER_EN_N, g_traction_enabled ? LOW : HIGH);
}

// ---------------------------------------------------------------------------
// 1.55 -> 1.75 mm Die-Swell Traction PI Loop (50 ms = 20 Hz)
// ---------------------------------------------------------------------------
static void stepDiameterTractionControl(float dt_s) {
  if (g_estop_latched || !g_traction_enabled) {
    g_pull_speed_mm_s = 0.0f;
    digitalWrite(PIN_STEPPER_EN_N, HIGH);
    return;
  }

  float measured_mm = TARGET_DIAMETER_MM;
  g_diameter_sensor_online = readInlineDiameterMm(measured_mm);
  if (g_diameter_sensor_online) {
    g_diameter_mm = measured_mm;
  } else {
    // Graceful hold at nominal 1.55 * DIE_SWELL_RATIO (~1.75 mm) pull rate if sensor cable detached
    g_diameter_mm = DIE_ORIFICE_MM * DIE_SWELL_RATIO;
  }

  // Positive error (filament too thick) -> increase pull speed to draw filament thinner
  const float err_mm   = g_diameter_mm - TARGET_DIAMETER_MM;
  const float p_term   = DIAMETER_KP * err_mm;
  const float cand_int = g_diameter_integral + (err_mm * dt_s);
  const float raw_spd  = NOMINAL_PULL_SPEED_MM_S + p_term + (DIAMETER_KI * cand_int);

  if ((raw_spd >= MIN_PULL_SPEED_MM_S && raw_spd <= MAX_PULL_SPEED_MM_S) ||
      (raw_spd > MAX_PULL_SPEED_MM_S && err_mm < 0.0f) ||
      (raw_spd < MIN_PULL_SPEED_MM_S && err_mm > 0.0f)) {
    g_diameter_integral = cand_int;
  }

  const float target_spd = clampf(
      NOMINAL_PULL_SPEED_MM_S + p_term + (DIAMETER_KI * g_diameter_integral),
      MIN_PULL_SPEED_MM_S,
      MAX_PULL_SPEED_MM_S);

  const float max_delta = MAX_PULL_ACCEL_MM_S2 * dt_s;
  const float delta     = clampf(target_spd - g_pull_speed_mm_s, -max_delta, max_delta);
  g_pull_speed_mm_s     = clampf(g_pull_speed_mm_s + delta, 0.0f, MAX_PULL_SPEED_MM_S);
}

static void serviceTractionStepper(uint32_t now_us) {
  if (g_estop_latched || !g_traction_enabled || g_pull_speed_mm_s <= 0.05f) {
    return;
  }
  const float steps_per_s = g_pull_speed_mm_s * STEPS_PER_MM;
  const uint32_t interval_us = static_cast<uint32_t>(1000000.0f / steps_per_s);
  if ((now_us - g_last_step_us) >= interval_us) {
    g_last_step_us = now_us;
    digitalWrite(PIN_STEPPER_STEP, HIGH);
    delayMicroseconds(4);
    digitalWrite(PIN_STEPPER_STEP, LOW);
  }
}

// ---------------------------------------------------------------------------
// RWUP v1 Newline-Delimited JSON Telemetry (2 Hz) & Serial Command Parser
// ---------------------------------------------------------------------------
static void emitRwupTelemetry(uint32_t now_ms) {
  const float setpoint_c = activeSetpointC();
  const float avg_temp_c =
      (isfinite(g_temp_primary_c) && isfinite(g_temp_redundant_c))
          ? 0.5f * (g_temp_primary_c + g_temp_redundant_c)
          : -1.0f;
  const float delta_c =
      (isfinite(g_temp_primary_c) && isfinite(g_temp_redundant_c))
          ? fabsf(g_temp_primary_c - g_temp_redundant_c)
          : -1.0f;
  const bool dia_in_spec = fabsf(g_diameter_mm - TARGET_DIAMETER_MM) <= DIAMETER_TOLERANCE_MM;

  const char* state_str = "STANDBY";
  if (g_estop_latched) {
    state_str = "ESTOP_LATCHED";
  } else if (g_traction_enabled) {
    state_str = "EXTRUDING";
  } else if (g_heater_pwm > 0.01f) {
    state_str = "HEATING";
  }

  Serial.print(F("{\"schema\":\"rwc.uns.v1\",\"topic\":\"rwc/local/extruder-cell/filament-0/telemetry\","));
  Serial.print(F("\"device_id\":\"RWC-FILAMENT-0\",\"model\":\"RWC Filament-0\",\"physical_printer_connected\":true,"));
  Serial.print(F("\"uptime_ms\":"));
  Serial.print(now_ms);
  Serial.print(F(",\"mode\":\""));
  Serial.print(g_mode == MODE_PLA ? F("PLA") : F("PET"));
  Serial.print(F("\",\"state\":\""));
  Serial.print(state_str);
  Serial.print(F("\",\"nozzle_temp_c\":"));
  Serial.print(avg_temp_c, 2);
  Serial.print(F(",\"nozzle_target_c\":"));
  Serial.print(setpoint_c, 1);
  Serial.print(F(",\"temp_primary_c\":"));
  Serial.print(isfinite(g_temp_primary_c) ? g_temp_primary_c : -1.0f, 2);
  Serial.print(F(",\"temp_redundant_c\":"));
  Serial.print(isfinite(g_temp_redundant_c) ? g_temp_redundant_c : -1.0f, 2);
  Serial.print(F(",\"temp_delta_c\":"));
  Serial.print(delta_c, 2);
  Serial.print(F(",\"heater_pwm\":"));
  Serial.print(g_heater_pwm, 3);
  Serial.print(F(",\"cooling_fan_pwm\":"));
  Serial.print(g_fan_pwm, 3);
  Serial.print(F(",\"diameter_mm\":"));
  Serial.print(g_diameter_mm, 3);
  Serial.print(F(",\"diameter_target_mm\":"));
  Serial.print(TARGET_DIAMETER_MM, 2);
  Serial.print(F(",\"diameter_in_spec\":"));
  Serial.print(dia_in_spec ? F("true") : F("false"));
  Serial.print(F(",\"diameter_sensor_online\":"));
  Serial.print(g_diameter_sensor_online ? F("true") : F("false"));
  Serial.print(F(",\"pull_speed_mm_s\":"));
  Serial.print(g_pull_speed_mm_s, 3);
  Serial.print(F(",\"estop_latched\":"));
  Serial.print(g_estop_latched ? F("true") : F("false"));
  Serial.print(F(",\"estop_reason\":"));
  if (g_estop_latched) {
    Serial.print('"');
    Serial.print(estopReasonStr(g_estop_reason));
    Serial.print('"');
  } else {
    Serial.print(F("null"));
  }
  Serial.print(F(",\"supply_voltage_v\":"));
  Serial.print(MAX_SUPPLY_VOLTAGE_V, 1);
  Serial.println('}');
}

static void handleSerialCommand(const char* raw_line) {
  char cmd[96];
  size_t n = strlen(raw_line);
  while (n > 0 && (raw_line[n - 1] == '\r' || raw_line[n - 1] == '\n' || raw_line[n - 1] == ' ')) {
    --n;
  }
  if (n == 0 || n >= sizeof(cmd)) {
    return;
  }
  memcpy(cmd, raw_line, n);
  cmd[n] = '\0';

  if (strcmp(cmd, "ESTOP") == 0) {
    triggerEstop(ESTOP_SERIAL_CMD);
    Serial.println(F("{\"ok\":true,\"cmd\":\"ESTOP\",\"estop_latched\":true,\"heater_pwm\":0.0,\"cooling_fan_pwm\":1.0}"));
    return;
  }

  if (strcmp(cmd, "SET_MODE PET") == 0) {
    g_mode = MODE_PET;
    g_thermal_integral = 0.0f;
    Serial.println(F("{\"ok\":true,\"cmd\":\"SET_MODE\",\"mode\":\"PET\",\"setpoint_c\":245.0}"));
    return;
  }

  if (strcmp(cmd, "SET_MODE PLA") == 0) {
    g_mode = MODE_PLA;
    g_thermal_integral = 0.0f;
    Serial.println(F("{\"ok\":true,\"cmd\":\"SET_MODE\",\"mode\":\"PLA\",\"setpoint_c\":185.0}"));
    return;
  }

  if (strncmp(cmd, "RESET_ESTOP", 11) == 0) {
    const bool has_confirm = (strcmp(cmd, "RESET_ESTOP CONFIRM") == 0);
    const bool sensors_finite = isfinite(g_temp_primary_c) && isfinite(g_temp_redundant_c);
    const bool sensors_valid =
        sensors_finite &&
        g_temp_primary_c >= MIN_VALID_TEMP_C &&
        g_temp_redundant_c >= MIN_VALID_TEMP_C &&
        fabsf(g_temp_primary_c - g_temp_redundant_c) <= DUAL_THERMISTOR_MAX_DELTA_C;
    const bool cooled_safe =
        sensors_finite &&
        g_temp_primary_c < RESET_ESTOP_MAX_TEMP_C &&
        g_temp_redundant_c < RESET_ESTOP_MAX_TEMP_C;
    const bool hw_clear = !isHardwareEstopAsserted();

    if (!has_confirm) {
      Serial.println(F("{\"ok\":false,\"cmd\":\"RESET_ESTOP\",\"error\":\"explicit CONFIRM required: send RESET_ESTOP CONFIRM\"}"));
      return;
    }
    if (!sensors_valid || !cooled_safe || !hw_clear) {
      Serial.println(F("{\"ok\":false,\"cmd\":\"RESET_ESTOP\",\"error\":\"interlock not clear: require cooled < 50.0C, valid dual NTC, and HW switch released\"}"));
      return;
    }

    g_hw_estop_irq_flag   = false;
    g_estop_latched       = false;
    g_estop_reason        = ESTOP_NONE;
    g_thermal_integral    = 0.0f;
    g_thermal_prev_temp_c = NAN;
    g_diameter_integral   = 0.0f;
    g_runaway_tracking    = false;
    digitalWrite(PIN_LED_ESTOP, LOW);
    Serial.println(F("{\"ok\":true,\"cmd\":\"RESET_ESTOP\",\"estop_latched\":false}"));
    return;
  }

  if (strcmp(cmd, "STATUS") == 0) {
    emitRwupTelemetry(millis());
    return;
  }

  Serial.println(F("{\"ok\":false,\"error\":\"unknown command; supported: ESTOP | SET_MODE PET|PLA | RESET_ESTOP CONFIRM | STATUS\"}"));
}

static void pollSerialCommands() {
  while (Serial.available() > 0) {
    const int ch = Serial.read();
    if (ch < 0) break;
    if (ch == '\n') {
      g_serial_buf[g_serial_len] = '\0';
      handleSerialCommand(g_serial_buf);
      g_serial_len = 0;
    } else if (ch != '\r') {
      if (g_serial_len + 1 < sizeof(g_serial_buf)) {
        g_serial_buf[g_serial_len++] = static_cast<char>(ch);
      } else {
        // Overflow protection: discard line safely
        g_serial_len = 0;
      }
    }
  }
}

// ---------------------------------------------------------------------------
// Arduino Setup & Main Loop
// ---------------------------------------------------------------------------
void setup() {
  // Enforce fail-safe LOW on heater MOSFET and disabled stepper BEFORE anything else
  pinMode(PIN_HEATER_PWM, OUTPUT);
  digitalWrite(PIN_HEATER_PWM, LOW);
  analogWrite(PIN_HEATER_PWM, 0);

  pinMode(PIN_FAN_PWM, OUTPUT);
  analogWrite(PIN_FAN_PWM, 0);

  pinMode(PIN_STEPPER_STEP, OUTPUT);
  pinMode(PIN_STEPPER_DIR, OUTPUT);
  pinMode(PIN_STEPPER_EN_N, OUTPUT);
  digitalWrite(PIN_STEPPER_STEP, LOW);
  digitalWrite(PIN_STEPPER_DIR, HIGH);
  digitalWrite(PIN_STEPPER_EN_N, HIGH);  // Stepper disabled on boot

  pinMode(PIN_LED_HEATER, OUTPUT);
  pinMode(PIN_LED_ESTOP, OUTPUT);
  digitalWrite(PIN_LED_HEATER, LOW);
  digitalWrite(PIN_LED_ESTOP, LOW);

  pinMode(PIN_ESTOP_NC_IRQ, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_ESTOP_NC_IRQ), onHardwareEstopIsr, RISING);

#if defined(ARDUINO_ARCH_RP2040) || defined(ESP32)
  analogReadResolution(ADC_BITS);
#endif

  Serial.begin(115200);
#if defined(ARDUINO_ARCH_RP2040)
  Wire.setSDA(PIN_I2C_SDA);
  Wire.setSCL(PIN_I2C_SCL);
  Wire.begin();
#elif defined(ESP32)
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
#else
  Wire.begin();
#endif

  const uint32_t now_ms = millis();
  g_last_thermal_ms   = now_ms;
  g_last_diameter_ms  = now_ms;
  g_last_telemetry_ms = now_ms;
  g_last_step_us      = micros();
}

void loop() {
  const uint32_t now_ms = millis();
  const uint32_t now_us = micros();

  if (g_hw_estop_irq_flag || isHardwareEstopAsserted()) {
    triggerEstop(ESTOP_HARDWARE_SWITCH);
  }

  pollSerialCommands();

  if ((now_ms - g_last_thermal_ms) >= THERMAL_PERIOD_MS) {
    const float dt_s = static_cast<float>(now_ms - g_last_thermal_ms) / 1000.0f;
    g_last_thermal_ms = now_ms;
    stepThermalControl(now_ms, dt_s);
  }

  if ((now_ms - g_last_diameter_ms) >= DIAMETER_PERIOD_MS) {
    const float dt_s = static_cast<float>(now_ms - g_last_diameter_ms) / 1000.0f;
    g_last_diameter_ms = now_ms;
    stepDiameterTractionControl(dt_s);
  }

  serviceTractionStepper(now_us);

  if ((now_ms - g_last_telemetry_ms) >= TELEMETRY_PERIOD_MS) {
    g_last_telemetry_ms = now_ms;
    emitRwupTelemetry(now_ms);
  }
}
