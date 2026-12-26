//! L2 embodiment-agnostic swarm HAL, compact wire protocol, L3 safety reflex supervisor,
//! anti-cheating `SimPhysicsAdapter` (ported from `sim_core.c`), reproducible Phase S0.1
//! benchmark suites, and zero-external-dependency MCAP v0 recorder for RealWorldClaw.
//!
//! Strictly `#![forbid(unsafe_code)]` with zero `.unwrap()` / `.expect()` / `panic!()` /
//! `todo!()` / `unimplemented!()` in non-test production code.

#![forbid(unsafe_code)]

pub use rwc_swarm_core;

pub mod adapter;
pub mod bench;
pub mod error;
pub mod mcap;
pub mod sim;
pub mod supervisor;
pub mod wire;
pub mod world;

pub use adapter::{
    CalibrationStatus, CapabilityEnvelope, EmbodimentAdapter, So101ExclusionAdapter, SwarmRunMode,
    CALIBRATION_RIG_MAX_DEADMAN_MS, CALIBRATION_RIG_MAX_NODES, SO101_WORKSPACE_RADIUS_M,
    SO101_WORKSPACE_Z_MAX_M, SO101_WORKSPACE_Z_MIN_M,
};
pub use bench::{
    run_bench1_line_latency_sweep, run_bench2_surface_shaft_and_codex_deadlock,
    run_bench3_point_obstacle_lock_and_so101, run_bench_suite, Bench1LatencyPoint, Bench1Report,
    Bench2Report, Bench3Report, BenchSelector, SwarmBenchSuiteReport, BENCH_PROVENANCE,
};
pub use error::HalError;
pub use mcap::{
    build_poses_in_frame_json, build_scene_update_json, opcode as mcap_opcode, swarm_channel,
    validate_swarm_mcap_bytes, validate_swarm_mcap_file, Crc32Stream, SwarmFrameSnapshot,
    SwarmMcapRecorder, SwarmMcapValidation, SwarmPoseSample, MCAP_MAGIC, SCHEMA_POSES_IN_FRAME,
    SCHEMA_SCENE_UPDATE, SWARM_MCAP_LIBRARY,
};
pub use sim::{
    SimGroundTruthStats, SimPhysicsAdapter, SimPhysicsConfig, SimRng, MAX_DELAY_STEPS,
    SIM_PHYSICS_DT_S,
};
pub use supervisor::{
    GatewayEstopHandle, LocalReflexGate, OnboardWatchdog, ResetAuthorization, SupervisorMetrics,
    SwarmSupervisor, WatchdogState, NODE_LOC_LOSS_STOP_MS, NODE_TIMEOUT_HOLD_MS,
    NODE_TIMEOUT_ISOLATE_MS, WATCHDOG_LAND_SPEED_M_S,
};
pub use wire::{
    downlink_sched_flags, downlink_ver_flags, meters_to_i16_mm, speed_to_u16_mm_s,
    uplink_fault_bits, vel_to_i8_2cm_s, BroadcastSchedMode, DownlinkBroadcastFrame,
    UplinkTelemetryFrame, CRTP_DOWNLINK_PAYLOAD_LEN, CRTP_MAX_PAYLOAD_LEN, DOWNLINK_FRAME_LEN,
    DOWNLINK_MAGIC, MIN_BATT_FLOOR_S, UPLINK_FRAME_LEN, WIRE_PROTO_VERSION,
};
pub use world::SwarmWorld;
