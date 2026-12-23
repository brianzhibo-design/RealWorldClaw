// 自动生成：tools/gen_tables.py。不要手改。
#pragma once
#include "tables.hpp"
namespace rwc {
static const LimitSpec L_arm_h1a[] = {
  {"s1_range", -20.0, 120.0, true, true, 0, 1, false, 3.0},
  {"s2_range", -70.0, 5.0, true, true, 0, 1, false, 3.0},
  {"s3_range", 0.0, 105.0, true, true, 0, 1, false, 3.0},
  {"s4_range", -90.0, 90.0, true, true, 0, 1, false, 3.0},
  {"s5_range", -150.0, 150.0, true, true, 0, 1, false, 3.0},
  {"joint_speed_max", 0.0, 90.0, false, true, 0, 0, true, 0.0},
  {"arm_temp_max", 0.0, 70.0, false, true, 1, 1, false, 0.0},
  {"duration_min", 200.0, 0.0, true, false, 0, 0, false, 0.0},
  {nullptr, 0, 0, false, false, 0, 0, false, 0}};
static const ArgSpec A_arm_h1a_move_joints[] = {
  {"s1", 0, -20.0, 120.0, true, 0, nullptr, 0},
  {"s2", 0, -70.0, 5.0, true, 1, nullptr, 0},
  {"s3", 0, 0.0, 105.0, true, 2, nullptr, 0},
  {"s4", 0, -90.0, 90.0, true, 3, nullptr, 0},
  {"s5", 0, -150.0, 150.0, true, 4, nullptr, 0},
  {"speed", 0, 5.0, 180.0, true, 5, nullptr, 0},
  {"duration_ms", 0, 0.0, 20000.0, true, 7, nullptr, 0},
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ArgSpec A_arm_h1a_stop[] = {
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ArgSpec A_arm_h1a_teach_mode[] = {
  {"on", 2, 0.0, 0.0, false, -1, nullptr, 0},
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ActionSpec ACT_arm_h1a[] = {
  {"move_joints", 0, 3, false, true, true, 22000u, 7, A_arm_h1a_move_joints},
  {"stop", 1, 3, false, false, false, 100u, 0, A_arm_h1a_stop},
  {"teach_mode", 2, 2, false, false, true, 3000u, 1, A_arm_h1a_teach_mode},
  {nullptr, 0, 0, false, false, false, 0u, 0, nullptr}};
static const PropSpec P_arm_h1a[] = {
  {"q_s1", 3, 0, 0},
  {"q_s2", 3, 1, 0},
  {"q_s3", 3, 2, 0},
  {"q_s4", 3, 3, 0},
  {"q_s5", 3, 4, 0},
  {"dq_s1", 3, -1, 0},
  {"dq_s2", 3, -1, 0},
  {"dq_s3", 3, -1, 0},
  {"dq_s4", 3, -1, 0},
  {"dq_s5", 3, -1, 0},
  {"load_s1", 3, -1, 0},
  {"load_s2", 3, -1, 0},
  {"load_s3", 3, -1, 0},
  {"load_s4", 3, -1, 0},
  {"load_s5", 3, -1, 0},
  {"temp_s1", 3, 6, 0},
  {"temp_s2", 3, 6, 0},
  {"temp_s3", 3, 6, 0},
  {"temp_s4", 3, 6, 0},
  {"temp_s5", 3, 6, 0},
  {"teach_button", 3, -1, 2},
  {"busy", 3, -1, 2},
  {nullptr, 0, -1, 0}};
static const ServoSpec S_arm_h1a[] = {
  {1, 1, -1, false, 0.0, 0.0},
  {2, 1, 1, false, 0.0, 0.0},
  {3, 1, -1, false, 0.0, 0.0},
  {4, 1, -1, false, 0.0, 0.0},
  {5, 1, 1, false, 0.0, 0.0},
  {0, 0, 0, false, 0.0, 0.0}};
static const EventSpec E_arm_h1a[] = {
  {"teach_pressed", 0, 0},
  {"teach_released", 0, 0},
  {"overheat", 2, 1},
  {"limit_exceeded", 2, 1},
  {"disconnected", 1, 0},
  {nullptr, 0, 0}};
static const LimitSpec L_base_h1a[] = {
  {"speed_max", 0.0, 170.0, false, true, 0, 0, true, 0.0},
  {"yaw_rate_max", 0.0, 60.0, false, true, 0, 0, true, 0.0},
  {"accel_max", 0.0, 800.0, false, true, 0, 0, true, 0.0},
  {"step_max", -1000.0, 1000.0, true, true, 1, 0, false, 0.0},
  {"turn_max", -180.0, 180.0, true, true, 1, 0, false, 0.0},
  {"ttl_max", 0.0, 500.0, false, true, 0, 0, false, 0.0},
  {"wheel_temp_max", 0.0, 70.0, false, true, 1, 1, false, 0.0},
  {"tilt_max", 0.0, 6.0, false, true, 1, 1, false, 0.0},
  {nullptr, 0, 0, false, false, 0, 0, false, 0}};
static const ArgSpec A_base_h1a_move_relative[] = {
  {"dx", 0, -1000.0, 1000.0, true, 3, nullptr, 0},
  {"dy", 0, -1000.0, 1000.0, true, 3, nullptr, 0},
  {"dyaw", 0, -180.0, 180.0, true, 4, nullptr, 0},
  {"speed", 0, 10.0, 170.0, true, 0, nullptr, 0},
  {"yaw_rate", 0, 5.0, 60.0, true, 1, nullptr, 0},
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ArgSpec A_base_h1a_set_velocity[] = {
  {"vx", 0, -170.0, 170.0, true, 0, nullptr, 0},
  {"vy", 0, -170.0, 170.0, true, 0, nullptr, 0},
  {"wz", 0, -60.0, 60.0, true, 1, nullptr, 0},
  {"accel", 0, 50.0, 800.0, true, 2, nullptr, 0},
  {"ttl_ms", 0, 50.0, 500.0, true, 5, nullptr, 0},
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ArgSpec A_base_h1a_stop[] = {
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ActionSpec ACT_base_h1a[] = {
  {"move_relative", 0, 3, false, true, true, 30000u, 5, A_base_h1a_move_relative},
  {"set_velocity", 1, 3, false, true, true, 600u, 5, A_base_h1a_set_velocity},
  {"stop", 2, 3, false, false, false, 100u, 0, A_base_h1a_stop},
  {nullptr, 0, 0, false, false, false, 0u, 0, nullptr}};
static const PropSpec P_base_h1a[] = {
  {"odom_x", 3, -1, 0},
  {"odom_y", 3, -1, 0},
  {"odom_yaw", 3, -1, 0},
  {"vx", 3, -1, 0},
  {"vy", 3, -1, 0},
  {"wz", 3, -1, 0},
  {"temp_w1", 3, 6, 0},
  {"temp_w2", 3, 6, 0},
  {"temp_w3", 3, 6, 0},
  {"temp_w4", 3, 6, 0},
  {"load_w1", 3, -1, 0},
  {"load_w2", 3, -1, 0},
  {"load_w3", 3, -1, 0},
  {"load_w4", 3, -1, 0},
  {"tilt", 3, 7, 0},
  {"tilt_dir", 3, -1, 0},
  {"imu_present", 3, -1, 2},
  {"busy", 3, -1, 2},
  {"guard", 3, -1, 3},
  {"free_r", 3, -1, 0},
  {"free_fr", 3, -1, 0},
  {"free_f", 3, -1, 0},
  {"free_fl", 3, -1, 0},
  {"free_l", 3, -1, 0},
  {"free_bl", 3, -1, 0},
  {"free_b", 3, -1, 0},
  {"free_br", 3, -1, 0},
  {"edge", 3, -1, 1},
  {"bump", 3, -1, 1},
  {nullptr, 0, -1, 0}};
static const ServoSpec S_base_h1a[] = {
  {11, -1, -1, true, 45.0, 0.0},
  {12, -1, -1, true, 135.0, 0.0},
  {13, -1, -1, true, 225.0, 0.0},
  {14, -1, -1, true, 315.0, 0.0},
  {0, 0, 0, false, 0.0, 0.0}};
static const EventSpec E_base_h1a[] = {
  {"tilt_warning", 1, 0},
  {"tilt_stop", 2, 1},
  {"overheat", 2, 1},
  {"edge", 2, 1},
  {"bump", 2, 1},
  {"guard_lost", 2, 1},
  {"base_blocked", 2, 1},
  {"limit_exceeded", 2, 1},
  {"disconnected", 1, 0},
  {nullptr, 0, 0}};
static const LimitSpec L_hand_p1[] = {
  {"force_max", 0.0, 20.0, false, true, 1, 1, true, 0.0},
  {"speed_max", 0.0, 40.0, false, true, 0, 0, true, 0.0},
  {"width_range", 0.0, 56.0, true, true, 0, 0, false, 0.0},
  {"grip_temp_max", 0.0, 70.0, false, true, 1, 1, false, 0.0},
  {nullptr, 0, 0, false, false, 0, 0, false, 0}};
static const ArgSpec A_hand_p1_open[] = {
  {"width", 0, 0.0, 56.0, true, 2, nullptr, 0},
  {"speed", 0, 2.0, 60.0, true, 1, nullptr, 0},
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ArgSpec A_hand_p1_close_to_force[] = {
  {"force", 0, 0.5, 40.0, true, 0, nullptr, 0},
  {"speed", 0, 2.0, 60.0, true, 1, nullptr, 0},
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ArgSpec A_hand_p1_stop[] = {
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const char* const E_hand_p1_set_fingertip_kit_kit[] = {"hard", "finray"};
static const ArgSpec A_hand_p1_set_fingertip_kit[] = {
  {"kit", 3, 0.0, 0.0, false, -1, E_hand_p1_set_fingertip_kit_kit, 2},
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ActionSpec ACT_hand_p1[] = {
  {"open", 0, 3, false, true, true, 3000u, 2, A_hand_p1_open},
  {"close_to_force", 1, 3, false, true, true, 5000u, 2, A_hand_p1_close_to_force},
  {"stop", 2, 3, false, false, false, 100u, 0, A_hand_p1_stop},
  {"set_fingertip_kit", 3, 2, false, false, true, 3000u, 1, A_hand_p1_set_fingertip_kit},
  {nullptr, 0, 0, false, false, false, 0u, 0, nullptr}};
static const PropSpec P_hand_p1[] = {
  {"opening", 3, -1, 0},
  {"grip_force", 3, 0, 0},
  {"temp", 3, 3, 0},
  {"load", 3, -1, 0},
  {"holding", 3, -1, 2},
  {"fingertip_kit", 3, -1, 3},
  {nullptr, 0, -1, 0}};
static const ServoSpec S_hand_p1[] = {
  {6, 1, 1, false, 0.0, 20.0},
  {0, 0, 0, false, 0.0, 0.0}};
static const EventSpec E_hand_p1[] = {
  {"over_force", 2, 1},
  {"limit_exceeded", 2, 1},
  {"grasp_lost", 1, 0},
  {"overheat", 2, 1},
  {"disconnected", 1, 0},
  {nullptr, 0, 0}};
static const LimitSpec L_hand_v1[] = {
  {"vacuum_min", -70000.0, 0.0, true, false, 0, 0, false, 0.0},
  {"pump_time_max", 0.0, 120.0, false, true, 0, 0, true, 0.0},
  {"pump_temp_max", 0.0, 60.0, false, true, 1, 1, false, 0.0},
  {"pump_current_max", 0.0, 900.0, false, true, 1, 2, false, 0.0},
  {nullptr, 0, 0, false, false, 0, 0, false, 0}};
static const ArgSpec A_hand_v1_grip[] = {
  {"target", 0, -70000.0, -10000.0, true, 0, nullptr, 0},
  {"hold_s", 0, 1.0, 600.0, true, 1, nullptr, 0},
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ArgSpec A_hand_v1_release[] = {
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ArgSpec A_hand_v1_stop[] = {
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ActionSpec ACT_hand_v1[] = {
  {"grip", 0, 3, false, true, true, 4000u, 2, A_hand_v1_grip},
  {"release", 1, 3, false, true, true, 3000u, 0, A_hand_v1_release},
  {"stop", 2, 3, false, false, false, 100u, 0, A_hand_v1_stop},
  {nullptr, 0, 0, false, false, false, 0u, 0, nullptr}};
static const PropSpec P_hand_v1[] = {
  {"vacuum", 3, -1, 0},
  {"holding", 3, -1, 2},
  {"pump_on", 3, -1, 2},
  {"temp", 3, 2, 0},
  {"pump_current", 3, 3, 0},
  {nullptr, 0, -1, 0}};
static const ServoSpec S_hand_v1[] = {
  {0, 0, 0, false, 0.0, 0.0}};
static const EventSpec E_hand_v1[] = {
  {"no_seal", 1, 0},
  {"seal_lost", 1, 0},
  {"overheat", 2, 1},
  {"limit_exceeded", 2, 1},
  {"disconnected", 1, 0},
  {nullptr, 0, 0}};
static const LimitSpec L_head_h1a[] = {
  {"yaw_range", -90.0, 90.0, true, true, 0, 1, false, 3.0},
  {"pitch_range", -35.0, 35.0, true, true, 0, 1, false, 3.0},
  {"neck_speed_max", 0.0, 120.0, false, true, 0, 0, true, 0.0},
  {"neck_temp_max", 0.0, 70.0, false, true, 1, 1, false, 0.0},
  {nullptr, 0, 0, false, false, 0, 0, false, 0}};
static const ArgSpec A_head_h1a_look[] = {
  {"yaw", 0, -90.0, 90.0, true, 0, nullptr, 0},
  {"pitch", 0, -35.0, 35.0, true, 1, nullptr, 0},
  {"speed", 0, 5.0, 180.0, true, 2, nullptr, 0},
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ArgSpec A_head_h1a_stop[] = {
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ArgSpec A_head_h1a_relax[] = {
  {nullptr, 0, 0, 0, false, -1, nullptr, 0}};
static const ActionSpec ACT_head_h1a[] = {
  {"look", 0, 3, false, true, true, 4000u, 3, A_head_h1a_look},
  {"stop", 1, 3, false, false, false, 100u, 0, A_head_h1a_stop},
  {"relax", 2, 2, false, false, true, 3000u, 0, A_head_h1a_relax},
  {nullptr, 0, 0, false, false, false, 0u, 0, nullptr}};
static const PropSpec P_head_h1a[] = {
  {"yaw", 3, 0, 0},
  {"pitch", 3, 1, 0},
  {"temp_yaw", 3, 3, 0},
  {"temp_pitch", 3, 3, 0},
  {"load_yaw", 3, -1, 0},
  {"load_pitch", 3, -1, 0},
  {nullptr, 0, -1, 0}};
static const ServoSpec S_head_h1a[] = {
  {7, 1, 1, false, 0.0, 0.0},
  {8, 1, 1, false, 0.0, 0.0},
  {0, 0, 0, false, 0.0, 0.0}};
static const EventSpec E_head_h1a[] = {
  {"overheat", 2, 1},
  {"limit_exceeded", 2, 1},
  {"disconnected", 1, 0},
  {nullptr, 0, 0}};
static const LimitSpec L_tool_g1[] = {
  {nullptr, 0, 0, false, false, 0, 0, false, 0}};
static const ActionSpec ACT_tool_g1[] = {
  {nullptr, 0, 0, false, false, false, 0u, 0, nullptr}};
static const PropSpec P_tool_g1[] = {
  {nullptr, 0, -1, 0}};
static const ServoSpec S_tool_g1[] = {
  {0, 0, 0, false, 0.0, 0.0}};
static const EventSpec E_tool_g1[] = {
  {"disconnected", 1, 0},
  {nullptr, 0, 0}};
static const LimitSpec L_tool_t1[] = {
  {nullptr, 0, 0, false, false, 0, 0, false, 0}};
static const ActionSpec ACT_tool_t1[] = {
  {nullptr, 0, 0, false, false, false, 0u, 0, nullptr}};
static const PropSpec P_tool_t1[] = {
  {nullptr, 0, -1, 0}};
static const ServoSpec S_tool_t1[] = {
  {0, 0, 0, false, 0.0, 0.0}};
static const EventSpec E_tool_t1[] = {
  {"disconnected", 1, 0},
  {nullptr, 0, 0}};
static const ModuleSpec MODULES[] = {
  {1, 4098, {0x55, 0xCD, 0xC8, 0xBE, 0xF1, 0x74, 0x6D, 0x0E}, "arm-h1a", "RWC-H1A-ARM", 2, false, ACT_arm_h1a, P_arm_h1a, L_arm_h1a, S_arm_h1a, 5, E_arm_h1a},
  {1, 4099, {0x91, 0xB9, 0x7B, 0xB4, 0x62, 0xBC, 0x60, 0xE3}, "base-h1a", "RWC-H1A-BASE", 3, false, ACT_base_h1a, P_base_h1a, L_base_h1a, S_base_h1a, 4, E_base_h1a},
  {1, 4353, {0xA3, 0xD3, 0x21, 0xC4, 0x92, 0xE3, 0x40, 0x66}, "hand-p1", "RWC-HAND-P1", 4, false, ACT_hand_p1, P_hand_p1, L_hand_p1, S_hand_p1, 1, E_hand_p1},
  {1, 4354, {0x22, 0x8E, 0x08, 0xCB, 0x65, 0x8B, 0xBC, 0x21}, "hand-v1", "RWC-HAND-V1", 4, true, ACT_hand_v1, P_hand_v1, L_hand_v1, S_hand_v1, 0, E_hand_v1},
  {1, 4097, {0x67, 0x10, 0x28, 0xAE, 0xCB, 0x18, 0x8F, 0xAC}, "head-h1a", "RWC-H1A-HEAD", 1, false, ACT_head_h1a, P_head_h1a, L_head_h1a, S_head_h1a, 2, E_head_h1a},
  {1, 4356, {0x41, 0x9E, 0x2D, 0xAA, 0xFE, 0x61, 0xB6, 0x44}, "tool-g1", "RWC-TOOL-G1", 4, false, ACT_tool_g1, P_tool_g1, L_tool_g1, S_tool_g1, 0, E_tool_g1},
  {1, 4355, {0x43, 0x37, 0x74, 0xFF, 0x41, 0x3C, 0x7E, 0x14}, "tool-t1", "RWC-TOOL-T1", 4, false, ACT_tool_t1, P_tool_t1, L_tool_t1, S_tool_t1, 0, E_tool_t1},
};
static constexpr int N_MODULES = 7;
}  // namespace rwc
