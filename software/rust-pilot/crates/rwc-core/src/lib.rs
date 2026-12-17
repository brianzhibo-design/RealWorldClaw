//! Real-time control core for RealWorldClaw RWC-H1A.
//!
//! Strictly `#![forbid(unsafe_code)]`.

#![forbid(unsafe_code)]

pub mod bench;
pub mod kin;
pub mod loop_ctrl;
pub mod recorder;
pub mod safety;
#[cfg(feature = "serial")]
pub mod serial;
pub mod servo;
pub mod sim;
pub mod state;
pub mod subprocess;
pub mod traj;
pub mod transport;

pub use bench::{format_report, run_benchmark, BenchReport, LatencySummary};
pub use kin::Side;
pub use loop_ctrl::{
    sleep_until_precise, Controller, JitterHistogram, PilotHandle, PilotRuntime, Quantiles,
    DEFAULT_HZ, MAX_HZ, MIN_HZ,
};
pub use recorder::{EpisodeMetadata, EpisodeRecorder, ModuleManifestRef};
pub use safety::{
    safe_bits, Armed, AuthorizedMotion, Disarmed, EStopped, EstopReceipt, Fault, GuardContext,
    MotionRequest, SafetyLimits, SafetyMachine, SafetyRejection, StopStep, Supervisor,
};
#[cfg(feature = "serial")]
pub use serial::SerialTransport;
pub use servo::{ServoOutput, TargetBox, VisualServo, VisualServoConfig};
pub use sim::SimTransport;
pub use state::{
    ArmState, BaseState, BrainKind, CommandOutcome, ControlCommand, FaceExpr, FingertipKit,
    GripperState, HeadState, LoopMetrics, PortInfo, RobotSnapshot, SafetyStateName,
};
pub use subprocess::SubprocessTransport;
pub use traj::{min_jerk, trap_s, AxisInterpolator, VelocityRamp};
pub use transport::{Transport, TransportError};
