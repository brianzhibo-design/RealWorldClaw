//! Real-time control core for RealWorldClaw RWC-H1A.
//!
//! Strictly `#![forbid(unsafe_code)]`.

#![forbid(unsafe_code)]

pub mod bench;
pub mod calibrate;
pub mod disarm;
pub mod feetech_bus;
pub mod kin;
pub mod lease;
pub mod loop_ctrl;
pub mod mcap;
pub mod recorder;
pub mod safety;
pub mod safety_ramp;
pub mod scene;
#[cfg(feature = "serial")]
pub mod serial;
pub mod servo;
pub mod sim;
pub mod so101;
pub mod state;
pub mod subprocess;
pub mod terminations;
pub mod track;
pub mod traj;
pub mod transport;
pub mod vetbook;

pub use bench::{format_report, run_benchmark, BenchReport, LatencySummary};
pub use calibrate::{
    apply_gripper_torque_protection, calibrate_joints_on_bus, check_eeprom_drift,
    compute_homing_offset, diff_serial_ports, generate_id_blob, run_sim_calibrate_bench,
    setup_motor_ids, solve_nau7802_two_point, verify_id_blob, CalibBenchReport, CalibError,
    CalibProfile, DriftCheckReport, GeneratedIdBlob, JointCalib, JointDriftEntry,
    MotorAssignmentOutcome, MotorSetupReport, Nau7802Calibration, PortDiff, VerifiedIdBlob,
    DEFAULT_GRIPPER_TORQUE_PERMILLE, DEFAULT_MAX_DRIFT_STEPS, NAU7802_MAX_REL_NOISE,
    NAU7802_MIN_SPAN_COUNTS, NAU7802_SATURATION_LIMIT, STD_GRAVITY_M_S2,
};
pub use disarm::{
    run_smooth_disarm_on_controller, DisarmPhase, DisarmSmoothly, DisarmSmoothlyConfig, DisarmStep,
    SmoothDisarmReport, DISARM_ANGLE_TOL_DEG, DISARM_MAX_SPEED_DEG_S, DISARM_PARK_POSE_DEG,
    DISARM_SETTLE_DWELL_S, DISARM_TIMEOUT_S, DISARM_VEL_TOL_DEG_S,
};
pub use feetech_bus::{
    list_serial_ports, run_sim_feetech_bench, serial_feature_compiled, FeetechBenchReport,
    FeetechBus, FeetechBus as FeetechTransport, FeetechBusError, FeetechDriver, ServoProfile,
    ServoTelemetry, VirtualFeetechBus,
};
#[cfg(feature = "serial")]
pub use feetech_bus::{SerialFeetechBus, SerialFeetechBus as SerialFeetechPort};
pub use kin::Side;
pub use lease::{
    ControlLease, ControlSource, LeaseError, LeaseToken, DEFAULT_LEASE_TTL_MS, MAX_LEASE_TTL_MS,
    MIN_LEASE_TTL_MS,
};
pub use loop_ctrl::{
    run_sim_demo_pick, sleep_until_precise, Controller, DemoPickReport, DemoPickStepLog,
    JitterHistogram, PilotHandle, PilotRuntime, Quantiles, DEFAULT_HZ, E_PENDING, MAX_HZ, MIN_HZ,
};
pub use mcap::{
    build_compressed_image_json, build_frame_transforms_json, build_guard_scan_json,
    build_joint_states_json, build_vetbook_log_json, encode_base64_std, export_sim_mcap,
    foxglove_channel, mcap_opcode, rwcrec_to_mcap, sim_guard_free16_mm, validate_mcap_bytes,
    validate_mcap_file, Crc32Hasher, FoxgloveChannelSpec, McapError, McapExportReport,
    McapValidationSummary, McapWriter, FOXGLOVE_CHANNEL_SPECS, MCAP_LIBRARY, MCAP_MAGIC,
    MCAP_URDF_JOINT_NAMES,
};
pub use recorder::{
    decode_fault_bits, fault_bits, guard_bits, run_sim_replay_check,
    run_sim_replay_check_with_output, BinaryRecorder, BinaryReplayer, EpisodeMetadata,
    EpisodeRecorder, ModuleManifestRef, ReplayVerifySummary, RwcRecError, RwcRecHeader,
    RwcRecInspectSummary, RwcRecRecord, SimReplayCheckReport, MAX_RWCREC_FRAME_BYTES,
    RWCREC_ARM_JOINT_NAMES, RWCREC_FOOTER_MAGIC, RWCREC_FRAME_MAGIC, RWCREC_MAGIC,
    RWCREC_NDJSON_SCHEMA, RWCREC_VERSION,
};
pub use safety::{
    safe_bits, Armed, AuthorizedMotion, Disarmed, EStopped, EstopReceipt, Fault, GuardContext,
    MotionRequest, SafetyLimits, SafetyMachine, SafetyRejection, StopStep, Supervisor,
    ARM_SPEED_DEFAULT_DEG_S,
};
pub use safety_ramp::{
    run_sim_safety_bench, RampError, SafetyRamp, SafetyRampState, SimSafetyBenchReport,
    ACTIVE_MAX_SPEED_DEG_S, DAMPED_HOLD_MAX_SPEED_DEG_S, DAMPED_HOLD_TORQUE_SCALE,
};
pub use scene::{
    BinSpec, CubeColor, DemoPhase, GripFeedback, SceneBlock, SceneBlockSnapshot, SceneSnapshot,
    SceneStepFeedback, TableBounds, TabletopScene, CUBE_SIZE_MM, EPISODE_OFFSETS_MM, HOVER_Z_MM,
    NUM_BLOCKS,
};
#[cfg(feature = "serial")]
pub use serial::SerialTransport;
pub use servo::{ServoOutput, TargetBox, VisualServo, VisualServoConfig};
pub use sim::SimTransport;
pub use so101::{
    apply_so101_gripper_protection, build_so101_joint_states_json, clamp_so101_q,
    so101_within_limits, write_so101_mcap_sample, FeetechLiveConfig, FeetechLiveController,
    FeetechMoveReport, OrganTrialOutcome, OrganTrialSample, OrganTrialStatus, OrganTrialTelemetry,
    RobotProfile, So101ArmReceipt, So101GripperProtectionReceipt, So101LiveError,
    ORGAN_TRIAL_SCHEMA, SO101_BAUD, SO101_DEFAULT_SWEEPS, SO101_DOF, SO101_FEATURE_NAMES,
    SO101_GRIPPER_ID, SO101_GRIPPER_MAX_TORQUE_LIMIT, SO101_GRIPPER_PROTECTION_CURRENT,
    SO101_JOINT_LIMITS_DEG, SO101_JOINT_NAMES, SO101_MAX_SLEW_DEG_S, SO101_SERVO_IDS,
};
pub use state::{
    ArmState, BaseState, BrainKind, CommandOutcome, ControlCommand, FaceExpr, Feedback,
    FingertipKit, GripperState, HeadState, LoopMetrics, PortInfo, RobotSnapshot, SafetyStateName,
};
pub use subprocess::SubprocessTransport;
pub use terminations::{
    bad_orientation, battery_status, bus_current_over_limit, evaluate_terminations,
    joint_over_limit, lost_connection, termination_bits, topology_mismatch, TerminationInput,
    TerminationLimits, TerminationReport, TerminationSeverity, TopologyLock,
};
pub use track::{ARRIVE_TOL_DEG, FRESH_S};
pub use traj::{min_jerk, trap_s, AxisInterpolator, VelocityRamp};
pub use transport::{Transport, TransportError};
pub use vetbook::{
    IncidentKind, IncidentRecord, IncidentSeverity, SharedVetbook, SubsystemHealth, SubsystemId,
    Vetbook, VetbookSnapshot, SUBSYSTEM_COUNT, VETBOOK_RING_CAPACITY,
};
