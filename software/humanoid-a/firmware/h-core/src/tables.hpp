// 离线清单表的结构（内容由 tools/gen_tables.py 从 manifests/*.json 生成到 manifest_tables.hpp）。
#pragma once
#include <cstdint>

namespace rwc {
enum ArgType : uint8_t { T_NUMBER = 0, T_INTEGER = 1, T_BOOL = 2, T_ENUM = 3 };
enum OnArg : uint8_t { CLAMP = 0, REJECT = 1 };
enum OnProp : uint8_t { P_NONE = 0, P_STOP = 1, P_POWER_OFF = 2 };
enum CallerBit : uint8_t { C_AGENT = 1, C_HUMAN = 2 };

struct LimitSpec { const char* id; double lo, hi; bool has_lo, has_hi; uint8_t on_arg, on_prop; bool human_adj;
                   double margin; };   // margin：属性监测余量（清单 monitor_margin），参数夹紧不用它
struct ArgSpec { const char* id; uint8_t type; double lo, hi; bool has_range; int8_t limit; const char* const* values; uint8_t nvalues; };
struct ActionSpec { const char* id; uint8_t index; uint8_t callers; bool confirm_physical, needs_output, interruptible;
                    uint32_t timeout_ms; uint8_t nargs; const ArgSpec* args; };
struct ServoSpec { uint8_t id; int8_t sign_r, sign_l; bool wheel; float phi_deg, mm_per_rad; };
struct EventSpec { const char* id; uint8_t severity; uint8_t reaction; };   // 0 info 1 warning 2 critical；0 无 1 停 2 断电
struct PropSpec { const char* id; uint8_t callers; int8_t limit; uint8_t type; };
struct ModuleSpec { uint16_t vendor, product; uint8_t digest[8]; const char* key; const char* model; uint8_t port_kind;
                    bool smart; const ActionSpec* actions; const PropSpec* props; const LimitSpec* limits;
                    const ServoSpec* servos; uint8_t nservos; const EventSpec* events; };
}  // namespace rwc
