//! `SkydiveBridge`: zero-API-cost adapter pairing with the native desktop GUI's deterministic
//! keymap, high-contrast vision overlay metadata, and structured single-line status ribbon.

use rwc_core::{
    BrainKind, ControlCommand, FaceExpr, RobotProfile, RobotSnapshot, Side, ARM_SPEED_DEFAULT_DEG_S,
};
use serde::Serialize;
use serde_json::{json, Value};

use crate::backend::{BrainAction, BrainBackend, BrainError, BrainObservation, ToolCall, ToolSpec};

#[derive(Debug, Clone, Serialize)]
pub struct KeyBinding {
    pub key: &'static str,
    pub label: &'static str,
    pub group: &'static str,
}

/// Deterministic keymap shared between `SkydiveBridge` and the native `egui` desktop UI.
pub const KEYMAP: &[KeyBinding] = &[
    KeyBinding {
        key: "SPACE",
        label: "E-STOP",
        group: "safety",
    },
    KeyBinding {
        key: "1",
        label: "SELECT LEFT ARM",
        group: "arm",
    },
    KeyBinding {
        key: "2",
        label: "SELECT RIGHT ARM",
        group: "arm",
    },
    KeyBinding {
        key: "W",
        label: "TCP +Y (FWD)",
        group: "nudge",
    },
    KeyBinding {
        key: "S",
        label: "TCP -Y (BACK)",
        group: "nudge",
    },
    KeyBinding {
        key: "A",
        label: "TCP -X (LEFT)",
        group: "nudge",
    },
    KeyBinding {
        key: "D",
        label: "TCP +X (RIGHT)",
        group: "nudge",
    },
    KeyBinding {
        key: "Q",
        label: "TCP -Z (DOWN)",
        group: "nudge",
    },
    KeyBinding {
        key: "E",
        label: "TCP +Z (UP)",
        group: "nudge",
    },
    KeyBinding {
        key: "I",
        label: "BASE +Y (FWD)",
        group: "base",
    },
    KeyBinding {
        key: "K",
        label: "BASE -Y (BACK)",
        group: "base",
    },
    KeyBinding {
        key: "J",
        label: "BASE -X (LEFT)",
        group: "base",
    },
    KeyBinding {
        key: "L",
        label: "BASE +X (RIGHT)",
        group: "base",
    },
    KeyBinding {
        key: "U",
        label: "BASE CCW (+WZ)",
        group: "base",
    },
    KeyBinding {
        key: "O",
        label: "BASE CW (-WZ)",
        group: "base",
    },
    KeyBinding {
        key: "G",
        label: "GRIPPER OPEN",
        group: "gripper",
    },
    KeyBinding {
        key: "F",
        label: "GRIPPER GRIP",
        group: "gripper",
    },
    KeyBinding {
        key: "UP",
        label: "NECK PITCH +",
        group: "neck",
    },
    KeyBinding {
        key: "DOWN",
        label: "NECK PITCH -",
        group: "neck",
    },
    KeyBinding {
        key: "LEFT",
        label: "NECK YAW +",
        group: "neck",
    },
    KeyBinding {
        key: "RIGHT",
        label: "NECK YAW -",
        group: "neck",
    },
];

/// High-contrast single-line status ribbon engineered for deterministic desktop-agent OCR.
///
/// Every measured value reads `UNKNOWN` or `STALE` while there is no current reading of it.
pub fn format_status_ribbon(snap: &RobotSnapshot, active_side: Side, step_mm: f64) -> String {
    format_status_ribbon_for_profile(RobotProfile::H1a, snap, active_side, step_mm)
}

/// Profile-aware status ribbon: emits `RWC-H1A` for `H1a` and strictly isolated
/// `RWC-SO101 (6-DOF)` (zero base/neck/H1A bleed) for `So101`.
pub fn format_status_ribbon_for_profile(
    profile: RobotProfile,
    snap: &RobotSnapshot,
    active_side: Side,
    step_mm: f64,
) -> String {
    let flags = if snap.safety_flags.is_empty() {
        "NONE".to_owned()
    } else {
        snap.safety_flags.join(",")
    };
    if profile == RobotProfile::So101 {
        let mut ribbon = format!(
            "RWC-SO101 (6-DOF) | STATE={} | SIM={} | HZ={:.0}/{} | P99={:.2}ms | PROFILE=so101 | SLEW<=16deg/s | FLAGS={}",
            snap.safety_state.banner(),
            u8::from(snap.simulation),
            snap.metrics.actual_hz,
            snap.metrics.target_hz,
            snap.metrics.jitter_p99_us / 1000.0,
            flags,
        );
        if !snap.safety_reason.is_empty() {
            ribbon.push_str(" | REASON=");
            ribbon.push_str(&snap.safety_reason);
        }
        return ribbon;
    }
    let arm = snap.arm(active_side);
    let grip = match active_side {
        Side::Left => &snap.left_gripper,
        Side::Right => &snap.right_gripper,
    };
    let base = snap.base.feedback;
    let mut ribbon = format!(
        "RWC-H1A | STATE={} | SIM={} | HZ={:.0}/{} | P99={:.2}ms | ARM={} | STEP={:.0}mm | \
         TCP={} | GRIP={} | NECK={} | BASE={} | TILT={} | BIN={}/{} | FLAGS={}",
        snap.safety_state.banner(),
        u8::from(snap.simulation),
        snap.metrics.actual_hz,
        snap.metrics.target_hz,
        snap.metrics.jitter_p99_us / 1000.0,
        active_side.as_str().to_ascii_uppercase(),
        step_mm,
        arm.feedback
            .show(arm.tcp_mm, |[x, y, z]| format!("({x:+.0},{y:+.0},{z:+.0})")),
        grip.feedback.show(Some(grip), |g| format!(
            "{:.0}mm {:.1}/{:.0}N({})",
            g.width_mm,
            g.force_n,
            g.force_cap_n,
            g.kit.as_str().to_ascii_uppercase()
        )),
        snap.head
            .feedback
            .show(snap.head.measured_deg(), |[yaw, pitch]| format!(
                "({yaw:+.0},{pitch:+.0})"
            )),
        base.show(Some(&snap.base), |b| format!(
            "({:+.0},{:+.0},{:+.0})",
            b.vx_mm_s, b.vy_mm_s, b.wz_deg_s
        )),
        base.show(Some(snap.base.tilt_deg), |t| format!("{t:.1}")),
        snap.scene.blocks_in_bin,
        snap.scene.total_blocks,
        flags,
    );
    if snap.resume_pending {
        ribbon.push_str(" | RESUME=PRESS CONFIRM BUTTON ON ROBOT");
    }
    if !snap.safety_reason.is_empty() {
        ribbon.push_str(" | REASON=");
        ribbon.push_str(&snap.safety_reason);
    }
    ribbon
}

/// Overlay calibration descriptor emitted in `SkydiveBridge` metadata.
#[derive(Debug, Clone, Serialize)]
pub struct OverlaySpec {
    pub grid_spacing_mm: f64,
    pub reach_radius_mm: f64,
    pub shoulder_right_mm: [f64; 3],
    pub shoulder_left_mm: [f64; 3],
    pub status_ribbon: String,
    pub palette: OverlayPalette,
}

#[derive(Debug, Clone, Serialize)]
pub struct OverlayPalette {
    pub ground: &'static str,
    pub panel: &'static str,
    pub ink: &'static str,
    pub accent: &'static str,
    pub caution: &'static str,
    pub estop: &'static str,
}

pub const STUDIO_PALETTE: OverlayPalette = OverlayPalette {
    ground: "#141518",
    panel: "#1d1f24",
    ink: "#f5f4ef",
    accent: "#26c6ba",
    caution: "#e5a93c",
    estop: "#e05252",
};

/// Map a deterministic key name (`"W"`, `"SPACE"`, `"UP"`, etc.) to a [`ControlCommand`].
///
/// The neck keys give `None` while the head is still moving or its position is not known.
pub fn key_to_command(
    key: &str,
    active_side: Side,
    step_mm: f64,
    snap: &RobotSnapshot,
) -> Option<ControlCommand> {
    let base_v = 100.0;
    let base_w = 30.0;
    let neck_step = 8.0;
    Some(match key.to_ascii_uppercase().as_str() {
        "SPACE" => ControlCommand::StopAll {
            reason: "skydive_space_estop".to_owned(),
        },
        "W" => ControlCommand::NudgeTcp {
            side: active_side,
            dx_mm: 0.0,
            dy_mm: step_mm,
            dz_mm: 0.0,
            speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
        },
        "S" => ControlCommand::NudgeTcp {
            side: active_side,
            dx_mm: 0.0,
            dy_mm: -step_mm,
            dz_mm: 0.0,
            speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
        },
        "A" => ControlCommand::NudgeTcp {
            side: active_side,
            dx_mm: -step_mm,
            dy_mm: 0.0,
            dz_mm: 0.0,
            speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
        },
        "D" => ControlCommand::NudgeTcp {
            side: active_side,
            dx_mm: step_mm,
            dy_mm: 0.0,
            dz_mm: 0.0,
            speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
        },
        "Q" => ControlCommand::NudgeTcp {
            side: active_side,
            dx_mm: 0.0,
            dy_mm: 0.0,
            dz_mm: -step_mm,
            speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
        },
        "E" => ControlCommand::NudgeTcp {
            side: active_side,
            dx_mm: 0.0,
            dy_mm: 0.0,
            dz_mm: step_mm,
            speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
        },
        "I" => ControlCommand::DriveBase {
            vx_mm_s: 0.0,
            vy_mm_s: base_v,
            wz_deg_s: 0.0,
            ttl_ms: 250,
        },
        "K" => ControlCommand::DriveBase {
            vx_mm_s: 0.0,
            vy_mm_s: -base_v,
            wz_deg_s: 0.0,
            ttl_ms: 250,
        },
        "J" => ControlCommand::DriveBase {
            vx_mm_s: -base_v,
            vy_mm_s: 0.0,
            wz_deg_s: 0.0,
            ttl_ms: 250,
        },
        "L" => ControlCommand::DriveBase {
            vx_mm_s: base_v,
            vy_mm_s: 0.0,
            wz_deg_s: 0.0,
            ttl_ms: 250,
        },
        "U" => ControlCommand::DriveBase {
            vx_mm_s: 0.0,
            vy_mm_s: 0.0,
            wz_deg_s: base_w,
            ttl_ms: 250,
        },
        "O" => ControlCommand::DriveBase {
            vx_mm_s: 0.0,
            vy_mm_s: 0.0,
            wz_deg_s: -base_w,
            ttl_ms: 250,
        },
        "G" => ControlCommand::SetGripper {
            side: active_side,
            width_mm: 56.0,
            speed_mm_s: 30.0,
        },
        "F" => ControlCommand::GripUntilForce {
            side: active_side,
            force_n: 6.0,
            speed_mm_s: 20.0,
        },
        "UP" => snap.head.step_look(0.0, neck_step, 60.0)?,
        "DOWN" => snap.head.step_look(0.0, -neck_step, 60.0)?,
        "LEFT" => snap.head.step_look(neck_step, 0.0, 60.0)?,
        "RIGHT" => snap.head.step_look(-neck_step, 0.0, 60.0)?,
        "FACE:HAPPY" => ControlCommand::SetFace {
            expr: FaceExpr::Happy,
        },
        "FACE:NEUTRAL" => ControlCommand::SetFace {
            expr: FaceExpr::Neutral,
        },
        _ => return None,
    })
}

/// Zero-API-cost bridge pairing with macOS/Linux desktop GUI agents such as Skydive.
#[derive(Debug, Clone)]
pub struct SkydiveBridge {
    pub active_side: Side,
    pub step_mm: f64,
    pub grid_spacing_mm: f64,
}

impl Default for SkydiveBridge {
    fn default() -> Self {
        Self {
            active_side: Side::Right,
            step_mm: 20.0,
            grid_spacing_mm: 50.0,
        }
    }
}

impl SkydiveBridge {
    pub fn overlay_spec(&self, snap: &RobotSnapshot) -> OverlaySpec {
        OverlaySpec {
            grid_spacing_mm: self.grid_spacing_mm,
            reach_radius_mm: rwc_core::kin::L_UPPER
                + rwc_core::kin::L_FORE
                + rwc_core::kin::L_WRIST,
            shoulder_right_mm: rwc_core::kin::SHOULDER,
            shoulder_left_mm: [
                -rwc_core::kin::SHOULDER[0],
                rwc_core::kin::SHOULDER[1],
                rwc_core::kin::SHOULDER[2],
            ],
            status_ribbon: format_status_ribbon(snap, self.active_side, self.step_mm),
            palette: STUDIO_PALETTE,
        }
    }
}

impl BrainBackend for SkydiveBridge {
    fn name(&self) -> &str {
        "skydive-ui"
    }

    fn kind(&self) -> BrainKind {
        BrainKind::SkydiveUi
    }

    fn is_paid(&self) -> bool {
        false
    }

    fn build_request_json(
        &mut self,
        obs: &BrainObservation,
        tools: &[ToolSpec],
    ) -> Result<Option<Value>, BrainError> {
        Ok(Some(json!({
            "bridge": "skydive-ui",
            "cost": "zero-api-local-gui",
            "instruction": obs.instruction,
            "overlay": self.overlay_spec(&obs.snapshot),
            "keymap": KEYMAP,
            "available_tools": tools.iter().map(|t| &t.name).collect::<Vec<_>>()
        })))
    }

    fn parse_response_json(&self, response: &Value) -> Result<BrainAction, BrainError> {
        let key = response.get("key").and_then(Value::as_str);
        if let Some(k) = key {
            let tool = match k.to_ascii_uppercase().as_str() {
                "SPACE" => ToolCall {
                    id: "skydive-key".to_owned(),
                    name: "stop_all".to_owned(),
                    arguments: json!({"reason": "skydive_space"}),
                },
                "G" => ToolCall {
                    id: "skydive-key".to_owned(),
                    name: "set_gripper".to_owned(),
                    arguments: json!({"side": self.active_side.as_str(), "width_mm": 56.0}),
                },
                "F" => ToolCall {
                    id: "skydive-key".to_owned(),
                    name: "grip_until_force".to_owned(),
                    arguments: json!({"side": self.active_side.as_str(), "force_n": 6.0}),
                },
                other => {
                    return Err(BrainError::Codec(format!(
                        "unsupported skydive key token '{other}'"
                    )));
                }
            };
            return Ok(BrainAction {
                thought: format!("key:{k}"),
                tool_calls: vec![tool],
                skipped_by_gate: false,
            });
        }
        Ok(BrainAction::default())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::backend::compact_state_summary;
    use crate::mcp::dynamic_tool_schemas;
    use rwc_core::{Controller, SafetyLimits, SimTransport};

    #[test]
    fn skydive_ribbon_and_keymap_work_offline() {
        let mut c = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        c.connect().unwrap();
        let snap = c.snapshot();
        let ribbon = format_status_ribbon(&snap, Side::Right, 20.0);
        assert!(ribbon.contains("RWC-H1A | STATE=DISARMED"));
        let so_ribbon =
            format_status_ribbon_for_profile(RobotProfile::So101, &snap, Side::Right, 20.0);
        assert!(so_ribbon.contains("RWC-SO101 (6-DOF)"));
        assert!(!so_ribbon.contains("RWC-H1A"));
        assert!(!so_ribbon.contains("BASE="));
        assert!(!so_ribbon.contains("NECK="));
        assert!(ribbon.contains("STEP=20mm"));
        assert!(matches!(
            key_to_command("SPACE", Side::Right, 20.0, &snap),
            Some(ControlCommand::StopAll { .. })
        ));
        assert!(matches!(
            key_to_command("w", Side::Left, 5.0, &snap),
            Some(ControlCommand::NudgeTcp { side: Side::Left, dy_mm, .. }) if (dy_mm - 5.0).abs() < 1e-9
        ));
        let mut bridge = SkydiveBridge::default();
        assert!(!bridge.is_paid());
        let obs = BrainObservation {
            snapshot: snap.clone(),
            instruction: "open hand".to_owned(),
            frame: None,
            t_ms: 0,
        };
        let req = bridge
            .build_request_json(&obs, &dynamic_tool_schemas(&snap, false))
            .unwrap()
            .unwrap();
        assert_eq!(req["cost"], "zero-api-local-gui");
        let act = bridge.parse_response_json(&json!({"key": "G"})).unwrap();
        assert_eq!(act.tool_calls[0].name, "set_gripper");
    }

    #[test]
    fn texts_say_so_when_there_is_no_current_reading() {
        let mut c = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        let check = |c: &Controller, word: &str| {
            let snap = c.snapshot();
            let ribbon = format_status_ribbon(&snap, Side::Right, 20.0);
            for item in ["TCP", "GRIP", "NECK", "BASE", "TILT"] {
                let want = format!(" | {item}={word}");
                assert!(ribbon.contains(&want), "{want} in {ribbon}");
            }
            let text = compact_state_summary(&snap);
            for item in ["tilt", "L_tcp", "R_tcp", "L_grip", "R_grip", "neck", "odom"] {
                let want = format!(" {item}={word}");
                assert!(text.contains(&want), "{want} in {text}");
            }
            assert!(key_to_command("UP", Side::Right, 20.0, &snap).is_none());
            ribbon + &text
        };
        check(&c, "UNKNOWN"); // not connected yet
        c.connect().unwrap();
        let ribbon = format_status_ribbon(&c.snapshot(), Side::Right, 20.0);
        assert!(!ribbon.contains("UNKNOWN") && !ribbon.contains("STALE"));

        // The E-STOP takes the power from the servos: nothing is read any more.
        c.execute_estop("test");
        for _ in 0..20 {
            c.step_once(0.005).unwrap();
        }
        let text = check(&c, "STALE");
        assert!(text.contains(" | REASON=test") && text.contains(" reason=test"));
    }
}
