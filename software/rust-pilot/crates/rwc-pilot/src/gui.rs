//! Native 60 fps `eframe` / `egui` industrial studio desktop console for RWC-H1A.
//!
//! Engineered with large high-contrast hit boxes, explicit `[KEY]` badges, a calibrated dual
//! orthographic viewport, and a structured single-line status ribbon so both human operators
//! and desktop vision agents (such as macOS Skydive) can teleoperate cleanly at zero API cost.

use std::sync::mpsc::{Receiver, TryRecvError};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use eframe::egui::{
    self, Align2, Color32, ColorImage, CornerRadius, FontId, Key, Margin, Pos2, Rect, RichText,
    Sense, Shape, Stroke, StrokeKind, TextureHandle, TextureOptions, Vec2,
};
use rwc_brain::{
    format_status_ribbon_for_profile, FrameDiffConfig, FrameDiffGate, FrameSource, GateDecision,
    SimCameraSource,
};
use rwc_core::{
    kin::{self, BASE_R, HEAD_PITCH_Z, L_FORE, L_UPPER, L_WRIST, SHOULDER},
    ArmState, BrainKind, CommandOutcome, ControlCommand, FaceExpr, Feedback, FingertipKit,
    GripperState, PilotHandle, RobotProfile, RobotSnapshot, SafetyStateName, SceneBlockSnapshot,
    Side, TargetBox, ARM_SPEED_DEFAULT_DEG_S,
};

const BG_GROUND: Color32 = Color32::from_rgb(0x14, 0x15, 0x18);
const BG_PANEL: Color32 = Color32::from_rgb(0x1D, 0x1F, 0x24);
const BG_CARD: Color32 = Color32::from_rgb(0x24, 0x27, 0x2E);
const INK_PRIMARY: Color32 = Color32::from_rgb(0xF5, 0xF4, 0xEF);
const INK_MUTED: Color32 = Color32::from_rgb(0x9E, 0xA4, 0xB0);
const GRID_LINE: Color32 = Color32::from_rgb(0x2B, 0x2F, 0x38);
const BORDER_SUBTLE: Color32 = Color32::from_rgb(0x37, 0x3C, 0x47);
const ACCENT_TEAL: Color32 = Color32::from_rgb(0x26, 0xC6, 0xBA);
const ACCENT_LEFT: Color32 = Color32::from_rgb(0x5E, 0xB1, 0xFF);
const CAUTION_AMBER: Color32 = Color32::from_rgb(0xE5, 0xA9, 0x3C);
const ESTOP_RED: Color32 = Color32::from_rgb(0xE0, 0x52, 0x52);

pub struct GuiConfig {
    pub profile: RobotProfile,
    pub allow_paid_api: bool,
    pub smoke_ms: Option<u64>,
}

pub fn run_gui(handle: PilotHandle, cfg: GuiConfig) -> eframe::Result<()> {
    let window_title = format!("RealWorldClaw · rwc-pilot ({})", cfg.profile.short_label());
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title(window_title)
            .with_inner_size([1380.0, 840.0])
            .with_min_inner_size([1080.0, 680.0]),
        ..Default::default()
    };
    eframe::run_native(
        "rwc-pilot",
        options,
        Box::new(move |cc| {
            apply_studio_theme(&cc.egui_ctx);
            Ok(Box::new(PilotApp::new(handle, cfg)))
        }),
    )
}

fn apply_studio_theme(ctx: &egui::Context) {
    let mut visuals = egui::Visuals::dark();
    visuals.window_fill = BG_GROUND;
    visuals.panel_fill = BG_PANEL;
    visuals.faint_bg_color = BG_CARD;
    visuals.extreme_bg_color = BG_GROUND;
    visuals.override_text_color = Some(INK_PRIMARY);
    visuals.widgets.noninteractive.bg_fill = BG_PANEL;
    visuals.widgets.noninteractive.bg_stroke = Stroke::new(1.0_f32, BORDER_SUBTLE);
    visuals.widgets.inactive.bg_fill = BG_CARD;
    visuals.widgets.inactive.bg_stroke = Stroke::new(1.0_f32, BORDER_SUBTLE);
    visuals.widgets.inactive.corner_radius = CornerRadius::same(6);
    visuals.widgets.hovered.bg_fill = Color32::from_rgb(0x2F, 0x34, 0x3E);
    visuals.widgets.hovered.bg_stroke = Stroke::new(1.2_f32, ACCENT_TEAL);
    visuals.widgets.hovered.corner_radius = CornerRadius::same(6);
    visuals.widgets.active.bg_fill = Color32::from_rgb(0x1E, 0x45, 0x43);
    visuals.widgets.active.bg_stroke = Stroke::new(1.5_f32, ACCENT_TEAL);
    visuals.widgets.active.corner_radius = CornerRadius::same(6);
    visuals.selection.bg_fill = Color32::from_rgba_unmultiplied(0x26, 0xC6, 0xBA, 0x44);
    visuals.selection.stroke = Stroke::new(1.5_f32, ACCENT_TEAL);
    ctx.set_visuals(visuals);
}

struct PilotApp {
    handle: PilotHandle,
    cfg: GuiConfig,
    started_at: Instant,
    active_side: Side,
    step_mm: f64,
    overlay_enabled: bool,
    cam_enabled: bool,
    sim_cam: SimCameraSource,
    cam_gate: FrameDiffGate,
    cam_texture: Option<TextureHandle>,
    cam_last_update: Instant,
    cam_last_jpeg_bytes: usize,
    cam_last_decision: Option<GateDecision>,
    cam_last_seq: u64,
    last_status: String,
    /// Commands whose outcome has not arrived yet.
    pending: Vec<Receiver<CommandOutcome>>,
    active_rec_path: Option<String>,
}

impl PilotApp {
    fn new(handle: PilotHandle, cfg: GuiConfig) -> Self {
        let now = Instant::now();
        Self {
            handle,
            cfg,
            started_at: now,
            active_side: Side::Right,
            step_mm: 20.0,
            overlay_enabled: true,
            cam_enabled: true,
            sim_cam: SimCameraSource::new(),
            cam_gate: FrameDiffGate::new(FrameDiffConfig {
                mad_threshold: 0.4,
                min_interval_ms: 150,
                max_heartbeat_ms: 4000,
                ..FrameDiffConfig::default()
            }),
            cam_texture: None,
            cam_last_update: now - Duration::from_secs(1),
            cam_last_jpeg_bytes: 0,
            cam_last_decision: None,
            cam_last_seq: 0,
            last_status: "Ready (host simulation — no physical hardware attached).".to_owned(),
            pending: Vec::new(),
            active_rec_path: None,
        }
    }

    fn update_camera_preview(&mut self, ctx: &egui::Context, snap: &RobotSnapshot) {
        if !self.cam_enabled || self.cam_last_update.elapsed() < Duration::from_millis(100) {
            return;
        }
        self.cam_last_update = Instant::now();
        if let Ok(frame) = self.sim_cam.capture(snap) {
            let t_ms = self.started_at.elapsed().as_millis() as u64;
            let dec =
                self.cam_gate
                    .evaluate(&frame.rgb24, frame.width, frame.height, 3, t_ms, false);
            self.cam_last_jpeg_bytes = frame.jpeg.len();
            self.cam_last_decision = Some(dec);
            self.cam_last_seq = frame.seq;
            let img = ColorImage::from_rgb([frame.width, frame.height], &frame.rgb24);
            match &mut self.cam_texture {
                Some(tex) => tex.set(img, TextureOptions::LINEAR),
                None => {
                    self.cam_texture =
                        Some(ctx.load_texture("sim_cam_feed", img, TextureOptions::LINEAR));
                }
            }
        }
    }

    /// Send a command without waiting for its outcome: a resume can take many seconds, and the
    /// E-STOP has to stay usable meanwhile.
    fn dispatch(&mut self, cmd: ControlCommand) {
        self.pending.push(self.handle.submit(cmd));
    }

    fn estop(&mut self, reason: &str) {
        self.last_status = "[ESTOP] triggered".to_owned();
        self.dispatch(ControlCommand::StopAll {
            reason: reason.to_owned(),
        });
    }

    /// Show the outcomes that have arrived since the last frame.
    fn collect_outcomes(&mut self) {
        let status = &mut self.last_status;
        self.pending.retain(|rx| match rx.try_recv() {
            Ok(out) => {
                *status = format!("[{}] {}", out.code, out.message);
                false
            }
            Err(TryRecvError::Empty) => true,
            Err(TryRecvError::Disconnected) => {
                *status = "[E_INTERNAL] control loop exited".to_owned();
                false
            }
        });
    }

    fn step_look(&mut self, snap: &RobotSnapshot, dyaw_deg: f64, dpitch_deg: f64) {
        match snap.head.step_look(dyaw_deg, dpitch_deg, 60.0) {
            Some(cmd) => self.dispatch(cmd),
            None => {
                self.last_status =
                    "[E_BUSY] the head is still moving or reports no current position".to_owned();
            }
        }
    }

    fn handle_keyboard(&mut self, ctx: &egui::Context, snap: &RobotSnapshot) {
        if ctx.wants_keyboard_input() {
            return;
        }
        let mut space = false;
        let mut cmds: Vec<ControlCommand> = Vec::new();
        ctx.input(|i| {
            if i.key_pressed(Key::Space) {
                space = true;
            }
            if i.key_pressed(Key::Num1) {
                self.active_side = Side::Left;
            }
            if i.key_pressed(Key::Num2) {
                self.active_side = Side::Right;
            }
            if i.key_pressed(Key::V) {
                self.overlay_enabled = !self.overlay_enabled;
            }
            if i.key_pressed(Key::C) {
                self.cam_enabled = !self.cam_enabled;
            }
            let nudge = |dx, dy, dz, side| ControlCommand::NudgeTcp {
                side,
                dx_mm: dx,
                dy_mm: dy,
                dz_mm: dz,
                speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
            };
            let s = self.step_mm;
            let side = self.active_side;
            if i.key_pressed(Key::W) {
                cmds.push(nudge(0.0, s, 0.0, side));
            }
            if i.key_pressed(Key::S) {
                cmds.push(nudge(0.0, -s, 0.0, side));
            }
            if i.key_pressed(Key::A) {
                cmds.push(nudge(-s, 0.0, 0.0, side));
            }
            if i.key_pressed(Key::D) {
                cmds.push(nudge(s, 0.0, 0.0, side));
            }
            if i.key_pressed(Key::Q) {
                cmds.push(nudge(0.0, 0.0, -s, side));
            }
            if i.key_pressed(Key::E) {
                cmds.push(nudge(0.0, 0.0, s, side));
            }
            if self.cfg.profile == RobotProfile::H1a {
                let mut vx = 0.0;
                let mut vy = 0.0;
                let mut wz = 0.0;
                if i.key_down(Key::I) {
                    vy += 110.0;
                }
                if i.key_down(Key::K) {
                    vy -= 110.0;
                }
                if i.key_down(Key::J) {
                    vx -= 110.0;
                }
                if i.key_down(Key::L) {
                    vx += 110.0;
                }
                if i.key_down(Key::U) {
                    wz += 30.0;
                }
                if i.key_down(Key::O) {
                    wz -= 30.0;
                }
                if vx != 0.0 || vy != 0.0 || wz != 0.0 {
                    cmds.push(ControlCommand::DriveBase {
                        vx_mm_s: vx,
                        vy_mm_s: vy,
                        wz_deg_s: wz,
                        ttl_ms: 150,
                    });
                }
            }
            if i.key_pressed(Key::G) {
                cmds.push(ControlCommand::SetGripper {
                    side,
                    width_mm: 56.0,
                    speed_mm_s: 30.0,
                });
            }
            if i.key_pressed(Key::F) {
                cmds.push(ControlCommand::GripUntilForce {
                    side,
                    force_n: 6.0,
                    speed_mm_s: 20.0,
                });
            }
            if self.cfg.profile == RobotProfile::H1a {
                let ns = 8.0;
                if i.key_pressed(Key::ArrowUp) {
                    cmds.extend(snap.head.step_look(0.0, ns, 60.0));
                }
                if i.key_pressed(Key::ArrowDown) {
                    cmds.extend(snap.head.step_look(0.0, -ns, 60.0));
                }
                if i.key_pressed(Key::ArrowLeft) {
                    cmds.extend(snap.head.step_look(ns, 0.0, 60.0));
                }
                if i.key_pressed(Key::ArrowRight) {
                    cmds.extend(snap.head.step_look(-ns, 0.0, 60.0));
                }
            }
        });
        if space {
            self.estop("gui_space_estop");
            return;
        }
        // A held key repeats; the arm takes the next step when it has finished the last one.
        if snap.arm(self.active_side).moving {
            cmds.retain(|c| !matches!(c, ControlCommand::NudgeTcp { .. }));
        }
        for c in cmds {
            self.dispatch(c);
        }
    }

    fn draw_top_banner(&mut self, ctx: &egui::Context, snap: &RobotSnapshot) {
        let (banner_bg, banner_ink, banner_text) = match snap.safety_state {
            SafetyStateName::Disarmed => (
                Color32::from_rgb(0x3B, 0x2F, 0x16),
                CAUTION_AMBER,
                format!("DISARMED · {} Hz STANDBY", snap.metrics.target_hz),
            ),
            SafetyStateName::Armed => (
                Color32::from_rgb(0x11, 0x3A, 0x37),
                ACCENT_TEAL,
                format!("ARMED · {:.0} Hz", snap.metrics.actual_hz),
            ),
            SafetyStateName::EStopped => (ESTOP_RED, INK_PRIMARY, "E-STOP ACTIVE".to_owned()),
            SafetyStateName::Fault => (
                Color32::from_rgb(0x6E, 0x23, 0x23),
                INK_PRIMARY,
                format!(
                    "FAULT · {}",
                    shorten(&snap.safety_reason, 48).to_ascii_uppercase()
                ),
            ),
        };
        let banner_text = if snap.link_error.is_some() {
            "LINK LOST · USE THE E-STOP BUTTON ON THE ROBOT".to_owned()
        } else if snap.resume_pending {
            "PRESS THE CONFIRM BUTTON ON THE ROBOT".to_owned()
        } else {
            banner_text
        };

        egui::TopBottomPanel::top("top_banner")
            .frame(
                egui::Frame::new()
                    .fill(BG_GROUND)
                    .inner_margin(Margin::symmetric(10, 6)),
            )
            .show(ctx, |ui| {
                egui::Frame::new()
                    .fill(banner_bg)
                    .stroke(Stroke::new(1.5_f32, banner_ink))
                    .corner_radius(CornerRadius::same(6))
                    .inner_margin(Margin::symmetric(14, 8))
                    .show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.label(
                                RichText::new(format!(
                                    "REALWORLDCLAW · {}",
                                    self.cfg.profile.short_label()
                                ))
                                .size(13.0)
                                .strong()
                                .color(INK_MUTED)
                                .monospace(),
                            );
                            ui.separator();
                            ui.label(
                                RichText::new(&banner_text)
                                    .size(20.0)
                                    .strong()
                                    .color(banner_ink)
                                    .monospace(),
                            );
                            ui.with_layout(
                                egui::Layout::right_to_left(egui::Align::Center),
                                |ui| {
                                    let (link_text, link_col) = if snap.link_error.is_some() {
                                        ("LINK LOST", ESTOP_RED)
                                    } else if snap.simulation {
                                        ("HOST SIM · NO HARDWARE", CAUTION_AMBER)
                                    } else {
                                        ("SERIAL LINK", CAUTION_AMBER)
                                    };
                                    pill(ui, link_text, BG_CARD, link_col);
                                    if snap.recording {
                                        pill(
                                            ui,
                                            &format!("REC {}", snap.recorded_frames),
                                            Color32::from_rgb(0x5B, 0x1E, 0x1E),
                                            ESTOP_RED,
                                        );
                                    }
                                    pill(
                                        ui,
                                        &format!(
                                            "BRAIN: {}",
                                            snap.active_brain.label().to_ascii_uppercase()
                                        ),
                                        BG_CARD,
                                        ACCENT_TEAL,
                                    );
                                    if self.cfg.profile == RobotProfile::H1a {
                                        let (bin_txt, bin_bg, bin_fg) = if snap.scene.task_complete
                                        {
                                            (
                                                format!(
                                                    "{}/{} COMPLETE",
                                                    snap.scene.blocks_in_bin,
                                                    snap.scene.total_blocks
                                                ),
                                                Color32::from_rgb(0x11, 0x3A, 0x37),
                                                ACCENT_TEAL,
                                            )
                                        } else {
                                            (
                                                format!(
                                                    "{}/{} IN BIN",
                                                    snap.scene.blocks_in_bin,
                                                    snap.scene.total_blocks
                                                ),
                                                BG_CARD,
                                                CAUTION_AMBER,
                                            )
                                        };
                                        pill(ui, &bin_txt, bin_bg, bin_fg);
                                    } else {
                                        pill(ui, "6-DOF SO-101", BG_CARD, ACCENT_TEAL);
                                    }
                                    if snap.scene.demo_phase.is_running() {
                                        pill(
                                            ui,
                                            &format!(
                                                "DEMO: {}",
                                                snap.scene.demo_phase.as_str().to_ascii_uppercase()
                                            ),
                                            Color32::from_rgb(0x16, 0x4A, 0x46),
                                            ACCENT_TEAL,
                                        );
                                    }
                                },
                            );
                        });
                    });

                ui.add_space(4.0);
                // Structured single-line status ribbon for deterministic Skydive OCR.
                let ribbon = format_status_ribbon_for_profile(
                    self.cfg.profile,
                    snap,
                    self.active_side,
                    self.step_mm,
                );
                egui::Frame::new()
                    .fill(BG_PANEL)
                    .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
                    .corner_radius(CornerRadius::same(4))
                    .inner_margin(Margin::symmetric(8, 3))
                    .show(ui, |ui| {
                        ui.label(
                            RichText::new(ribbon)
                                .size(11.0)
                                .monospace()
                                .color(INK_PRIMARY),
                        );
                    });
            });
    }

    fn draw_bottom_strip(&mut self, ctx: &egui::Context, snap: &RobotSnapshot) {
        let base = snap.base.feedback;
        // Without an answer from the core nobody knows whether the motors have power.
        let core = match &snap.link_error {
            None if !snap.safety_flags.iter().any(|f| f == "host_timeout") => Feedback::Fresh,
            _ => Feedback::Stale,
        };
        egui::TopBottomPanel::bottom("telemetry_strip")
            .frame(
                egui::Frame::new()
                    .fill(BG_PANEL)
                    .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
                    .inner_margin(Margin::symmetric(12, 6)),
            )
            .show(ctx, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.label(
                        RichText::new(format!(
                            "LOOP {:.0}/{} Hz   p99 {:.2} ms   VBAT {}   TILT {}   ODOM {}   LATCH {}",
                            snap.metrics.actual_hz,
                            snap.metrics.target_hz,
                            snap.metrics.jitter_p99_us / 1000.0,
                            core.show(Some(snap.vbat_v), |v| format!("{v:.1} V")),
                            base.show(Some(snap.base.tilt_deg), |t| format!("{t:.1}°")),
                            base.show(Some(&snap.base), |b| format!(
                                "({:.0}, {:.0}, {:.0}°)",
                                b.odom_x_mm, b.odom_y_mm, b.odom_yaw_deg
                            )),
                            core.show(Some(snap.sys_arm_latch), |on| {
                                if on { "ARMED" } else { "OPEN" }.to_owned()
                            }),
                        ))
                        .size(11.5)
                        .monospace()
                        .color(INK_MUTED),
                    );
                    ui.separator();
                    let wport = self.active_side.wrist_port();
                    let seated = snap.wrist_module(self.active_side).unwrap_or("none");
                    ui.label(
                        RichText::new(format!("{} WRIST:", self.active_side.as_str().to_ascii_uppercase()))
                            .size(11.0)
                            .strong()
                            .color(INK_PRIMARY),
                    );
                    for (label, key) in [
                        ("P1", "hand-p1"),
                        ("V1", "hand-v1"),
                        ("T1", "tool-t1"),
                        ("G1", "tool-g1"),
                    ] {
                        let active = seated == key;
                        let btn = egui::Button::new(
                            RichText::new(label)
                                .size(11.0)
                                .strong()
                                .color(if active { BG_GROUND } else { INK_PRIMARY }),
                        )
                        .fill(if active { ACCENT_TEAL } else { BG_CARD })
                        .min_size(Vec2::new(34.0, 22.0));
                        if ui.add(btn).clicked() {
                            self.dispatch(ControlCommand::SimHotplug {
                                port: wport,
                                module_key: Some(key.to_owned()),
                            });
                        }
                    }
                    ui.separator();
                    if snap.safety_flags.is_empty() {
                        pill(ui, "FLAGS: CLEAR", BG_CARD, ACCENT_TEAL);
                    } else {
                        pill(
                            ui,
                            &format!("FLAGS: {}", snap.safety_flags.join(",")),
                            Color32::from_rgb(0x55, 0x1E, 0x1E),
                            ESTOP_RED,
                        );
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.label(
                            RichText::new(&self.last_status)
                                .size(11.0)
                                .monospace()
                                .color(INK_MUTED),
                        );
                    });
                });
            });
    }

    fn draw_command_deck(&mut self, ctx: &egui::Context, snap: &RobotSnapshot) {
        egui::SidePanel::right("command_deck")
            .resizable(false)
            .exact_width(356.0)
            .frame(
                egui::Frame::new()
                    .fill(BG_PANEL)
                    .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
                    .inner_margin(Margin::same(12)),
            )
            .show(ctx, |ui| {
                egui::ScrollArea::vertical().show(ui, |ui| {
                    // Giant unmistakable E-STOP.
                    let estop_btn = egui::Button::new(
                        RichText::new("[SPACE]   E-STOP")
                            .size(18.0)
                            .strong()
                            .color(INK_PRIMARY),
                    )
                    .fill(ESTOP_RED)
                    .stroke(Stroke::new(2.0_f32, INK_PRIMARY))
                    .min_size(Vec2::new(ui.available_width(), 46.0));
                    if ui.add(estop_btn).clicked() {
                        self.estop("gui_estop_button");
                    }

                    ui.add_space(6.0);
                    ui.horizontal(|ui| {
                        let arm_label = match snap.safety_state {
                            SafetyStateName::Armed => "DISARM",
                            SafetyStateName::Disarmed => "ARM",
                            SafetyStateName::EStopped | SafetyStateName::Fault => "RESUME & ARM",
                        };
                        let arm_fill = if snap.safety_state == SafetyStateName::Armed {
                            BG_CARD
                        } else {
                            Color32::from_rgb(0x16, 0x52, 0x4E)
                        };
                        let w = (ui.available_width() - 8.0) * 0.62;
                        if ui
                            .add(
                                egui::Button::new(
                                    RichText::new(arm_label)
                                        .size(13.5)
                                        .strong()
                                        .color(INK_PRIMARY),
                                )
                                .fill(arm_fill)
                                .stroke(Stroke::new(1.2_f32, ACCENT_TEAL))
                                .min_size(Vec2::new(w, 34.0)),
                            )
                            .clicked()
                        {
                            match snap.safety_state {
                                SafetyStateName::Armed => self.dispatch(ControlCommand::Disarm),
                                SafetyStateName::Disarmed => self.dispatch(ControlCommand::Arm),
                                _ => self.dispatch(ControlCommand::Resume { confirmed: true }),
                            }
                        }

                        let rec_label = if snap.recording { "STOP REC" } else { "REC" };
                        let rec_fill = if snap.recording { ESTOP_RED } else { BG_CARD };
                        if ui
                            .add(
                                egui::Button::new(
                                    RichText::new(rec_label)
                                        .size(13.0)
                                        .strong()
                                        .color(INK_PRIMARY),
                                )
                                .fill(rec_fill)
                                .min_size(Vec2::new(ui.available_width(), 34.0)),
                            )
                            .clicked()
                        {
                            if snap.recording {
                                self.dispatch(ControlCommand::StopRecording);
                                self.active_rec_path = None;
                            } else {
                                let ts = SystemTime::now()
                                    .duration_since(UNIX_EPOCH)
                                    .map_or(0, |d| d.as_secs());
                                let path = format!("rwc-episode-{ts}.jsonl");
                                self.active_rec_path = Some(path.clone());
                                self.dispatch(ControlCommand::StartRecording { path });
                            }
                        }
                    });

                    section_header(ui, "TABLETOP SANDBOX (PICK & PLACE)");
                    ui.horizontal(|ui| {
                        let hw = (ui.available_width() - 6.0) * 0.5;
                        let running = snap.scene.demo_phase.is_running();
                        let (demo_lbl, demo_fill, demo_stroke) = if running {
                            (
                                "CANCEL DEMO",
                                Color32::from_rgb(0x52, 0x3A, 0x14),
                                CAUTION_AMBER,
                            )
                        } else {
                            (
                                "DEMO PICK",
                                Color32::from_rgb(0x16, 0x52, 0x4E),
                                ACCENT_TEAL,
                            )
                        };
                        if ui
                            .add(
                                egui::Button::new(
                                    RichText::new(demo_lbl)
                                        .size(12.5)
                                        .strong()
                                        .color(INK_PRIMARY),
                                )
                                .fill(demo_fill)
                                .stroke(Stroke::new(1.2_f32, demo_stroke))
                                .min_size(Vec2::new(hw, 34.0)),
                            )
                            .clicked()
                        {
                            if running {
                                self.dispatch(ControlCommand::CancelDemo);
                            } else {
                                self.dispatch(ControlCommand::StartDemoPick {
                                    block_id: None,
                                    finray_soft_tip: true,
                                });
                            }
                        }
                        if ui
                            .add(
                                egui::Button::new(
                                    RichText::new("RESET SCENE")
                                        .size(12.5)
                                        .strong()
                                        .color(INK_PRIMARY),
                                )
                                .fill(BG_CARD)
                                .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
                                .min_size(Vec2::new(hw, 34.0)),
                            )
                            .clicked()
                        {
                            self.dispatch(ControlCommand::ResetScene);
                        }
                    });
                    ui.add_space(3.0);
                    ui.label(
                        RichText::new(format!(
                            "BIN A: {}/{} {}  |  DEMO: {}  |  E-STOP DROPS: {}",
                            snap.scene.blocks_in_bin,
                            snap.scene.total_blocks,
                            if snap.scene.task_complete {
                                "COMPLETE"
                            } else {
                                "ACTIVE"
                            },
                            snap.scene.demo_phase.as_str().to_ascii_uppercase(),
                            snap.scene.drops_on_estop,
                        ))
                        .size(10.5)
                        .monospace()
                        .color(if snap.scene.task_complete {
                            ACCENT_TEAL
                        } else {
                            INK_MUTED
                        }),
                    );

                    if self.cam_enabled {
                        section_header(ui, "CAM FEED (320×240 SIM JPEG)");
                        ui.horizontal(|ui| {
                            let (gate_txt, gate_bg, gate_fg) = match self.cam_last_decision {
                                Some(GateDecision::Send { .. }) => (
                                    "GATE: PASS",
                                    Color32::from_rgb(0x11, 0x3A, 0x37),
                                    ACCENT_TEAL,
                                ),
                                _ => ("GATE: SKIP", BG_CARD, CAUTION_AMBER),
                            };
                            pill(ui, gate_txt, gate_bg, gate_fg);
                            pill(
                                ui,
                                &format!("{:.1} KB", self.cam_last_jpeg_bytes as f64 / 1024.0),
                                BG_CARD,
                                INK_PRIMARY,
                            );
                            ui.label(
                                RichText::new(format!(
                                    "#{:03} DROP {:.0}%",
                                    self.cam_last_seq,
                                    self.cam_gate.drop_ratio() * 100.0
                                ))
                                .size(10.0)
                                .monospace()
                                .color(INK_MUTED),
                            );
                        });
                        ui.add_space(4.0);
                        if let Some(tex) = &self.cam_texture {
                            egui::Frame::new()
                                .fill(BG_GROUND)
                                .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
                                .corner_radius(CornerRadius::same(4))
                                .inner_margin(Margin::same(2))
                                .show(ui, |ui| {
                                    ui.add(
                                        egui::Image::new(tex)
                                            .fit_to_exact_size(Vec2::new(264.0, 198.0)),
                                    );
                                });
                        }
                    }

                    section_header(ui, "ACTIVE ARM & STEP");
                    ui.horizontal(|ui| {
                        let hw = (ui.available_width() - 6.0) * 0.5;
                        for (label, side, col) in [
                            ("[1] LEFT ARM", Side::Left, ACCENT_LEFT),
                            ("[2] RIGHT ARM", Side::Right, ACCENT_TEAL),
                        ] {
                            let sel = self.active_side == side;
                            if ui
                                .add(
                                    egui::Button::new(
                                        RichText::new(label).size(12.5).strong().color(if sel {
                                            BG_GROUND
                                        } else {
                                            INK_PRIMARY
                                        }),
                                    )
                                    .fill(if sel { col } else { BG_CARD })
                                    .min_size(Vec2::new(hw, 32.0)),
                                )
                                .clicked()
                            {
                                self.active_side = side;
                            }
                        }
                    });
                    ui.add_space(4.0);
                    ui.horizontal(|ui| {
                        let sw = (ui.available_width() - 12.0) / 3.0;
                        for mm in [5.0, 20.0, 50.0] {
                            let sel = (self.step_mm - mm).abs() < 0.1;
                            if ui
                                .add(
                                    egui::Button::new(
                                        RichText::new(format!("{mm:.0} mm"))
                                            .size(12.0)
                                            .strong()
                                            .color(if sel { BG_GROUND } else { INK_PRIMARY }),
                                    )
                                    .fill(if sel { CAUTION_AMBER } else { BG_CARD })
                                    .min_size(Vec2::new(sw, 28.0)),
                                )
                                .clicked()
                            {
                                self.step_mm = mm;
                            }
                        }
                    });

                    section_header(ui, "TCP NUDGE (MM)");
                    let bw = (ui.available_width() - 12.0) / 3.0;
                    let bh = 38.0;
                    let s = self.step_mm;
                    let side = self.active_side;
                    egui::Grid::new("nudge_grid")
                        .spacing([6.0, 6.0])
                        .show(ui, |ui| {
                            if key_btn(ui, "Q", "Z -", bw, bh).clicked() {
                                self.dispatch(ControlCommand::NudgeTcp {
                                    side,
                                    dx_mm: 0.0,
                                    dy_mm: 0.0,
                                    dz_mm: -s,
                                    speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
                                });
                            }
                            if key_btn(ui, "W", "Y +", bw, bh).clicked() {
                                self.dispatch(ControlCommand::NudgeTcp {
                                    side,
                                    dx_mm: 0.0,
                                    dy_mm: s,
                                    dz_mm: 0.0,
                                    speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
                                });
                            }
                            if key_btn(ui, "E", "Z +", bw, bh).clicked() {
                                self.dispatch(ControlCommand::NudgeTcp {
                                    side,
                                    dx_mm: 0.0,
                                    dy_mm: 0.0,
                                    dz_mm: s,
                                    speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
                                });
                            }
                            ui.end_row();
                            if key_btn(ui, "A", "X -", bw, bh).clicked() {
                                self.dispatch(ControlCommand::NudgeTcp {
                                    side,
                                    dx_mm: -s,
                                    dy_mm: 0.0,
                                    dz_mm: 0.0,
                                    speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
                                });
                            }
                            if key_btn(ui, "S", "Y -", bw, bh).clicked() {
                                self.dispatch(ControlCommand::NudgeTcp {
                                    side,
                                    dx_mm: 0.0,
                                    dy_mm: -s,
                                    dz_mm: 0.0,
                                    speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
                                });
                            }
                            if key_btn(ui, "D", "X +", bw, bh).clicked() {
                                self.dispatch(ControlCommand::NudgeTcp {
                                    side,
                                    dx_mm: s,
                                    dy_mm: 0.0,
                                    dz_mm: 0.0,
                                    speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
                                });
                            }
                            ui.end_row();
                        });
                    ui.add_space(4.0);
                    ui.horizontal(|ui| {
                        let pw = (ui.available_width() - 18.0) / 4.0;
                        for pose in ["rest", "ready", "reach", "wave"] {
                            if ui
                                .add(
                                    egui::Button::new(RichText::new(pose).size(11.5))
                                        .min_size(Vec2::new(pw, 26.0)),
                                )
                                .clicked()
                            {
                                self.dispatch(ControlCommand::MoveArmPose {
                                    side,
                                    pose: pose.to_owned(),
                                    speed_deg_s: ARM_SPEED_DEFAULT_DEG_S,
                                });
                            }
                        }
                    });

                    section_header(ui, "BASE OMNI-DRIVE");
                    egui::Grid::new("base_grid")
                        .spacing([6.0, 6.0])
                        .show(ui, |ui| {
                            if key_btn(ui, "U", "CCW", bw, bh).is_pointer_button_down_on() {
                                self.dispatch(ControlCommand::DriveBase {
                                    vx_mm_s: 0.0,
                                    vy_mm_s: 0.0,
                                    wz_deg_s: 30.0,
                                    ttl_ms: 200,
                                });
                            }
                            if key_btn(ui, "I", "FWD", bw, bh).is_pointer_button_down_on() {
                                self.dispatch(ControlCommand::DriveBase {
                                    vx_mm_s: 0.0,
                                    vy_mm_s: 110.0,
                                    wz_deg_s: 0.0,
                                    ttl_ms: 200,
                                });
                            }
                            if key_btn(ui, "O", "CW", bw, bh).is_pointer_button_down_on() {
                                self.dispatch(ControlCommand::DriveBase {
                                    vx_mm_s: 0.0,
                                    vy_mm_s: 0.0,
                                    wz_deg_s: -30.0,
                                    ttl_ms: 200,
                                });
                            }
                            ui.end_row();
                            if key_btn(ui, "J", "LEFT", bw, bh).is_pointer_button_down_on() {
                                self.dispatch(ControlCommand::DriveBase {
                                    vx_mm_s: -110.0,
                                    vy_mm_s: 0.0,
                                    wz_deg_s: 0.0,
                                    ttl_ms: 200,
                                });
                            }
                            if key_btn(ui, "K", "BACK", bw, bh).is_pointer_button_down_on() {
                                self.dispatch(ControlCommand::DriveBase {
                                    vx_mm_s: 0.0,
                                    vy_mm_s: -110.0,
                                    wz_deg_s: 0.0,
                                    ttl_ms: 200,
                                });
                            }
                            if key_btn(ui, "L", "RIGHT", bw, bh).is_pointer_button_down_on() {
                                self.dispatch(ControlCommand::DriveBase {
                                    vx_mm_s: 110.0,
                                    vy_mm_s: 0.0,
                                    wz_deg_s: 0.0,
                                    ttl_ms: 200,
                                });
                            }
                            ui.end_row();
                        });

                    section_header(ui, "GRIPPER & FORCE CAP");
                    let grip = match side {
                        Side::Left => snap.left_gripper,
                        Side::Right => snap.right_gripper,
                    };
                    ui.horizontal(|ui| {
                        let hw = (ui.available_width() - 6.0) * 0.5;
                        if key_btn(ui, "G", "OPEN", hw, 36.0).clicked() {
                            self.dispatch(ControlCommand::SetGripper {
                                side,
                                width_mm: 56.0,
                                speed_mm_s: 30.0,
                            });
                        }
                        if key_btn(ui, "F", "GRIP 6N", hw, 36.0).clicked() {
                            self.dispatch(ControlCommand::GripUntilForce {
                                side,
                                force_n: 6.0,
                                speed_mm_s: 20.0,
                            });
                        }
                    });
                    ui.add_space(4.0);
                    draw_force_bar(ui, &grip);
                    ui.add_space(3.0);
                    ui.horizontal(|ui| {
                        let hw = (ui.available_width() - 6.0) * 0.5;
                        for (lbl, kit) in [
                            ("Hard Tip (15 N)", FingertipKit::Hard),
                            ("FinRay Soft (8 N)", FingertipKit::FinRay),
                        ] {
                            let sel = grip.feedback.is_fresh() && grip.kit == kit;
                            if ui
                                .add(
                                    egui::Button::new(
                                        RichText::new(lbl).size(11.0).color(if sel {
                                            BG_GROUND
                                        } else {
                                            INK_PRIMARY
                                        }),
                                    )
                                    .fill(if sel { ACCENT_TEAL } else { BG_CARD })
                                    .min_size(Vec2::new(hw, 24.0)),
                                )
                                .clicked()
                            {
                                self.dispatch(ControlCommand::SetFingertipKit { side, kit });
                            }
                        }
                    });

                    section_header(ui, "NECK & FACE");
                    egui::Grid::new("neck_grid")
                        .spacing([6.0, 6.0])
                        .show(ui, |ui| {
                            if key_btn(ui, "←", "YAW+", bw, 32.0).clicked() {
                                self.step_look(snap, 8.0, 0.0);
                            }
                            if key_btn(ui, "↑", "UP", bw, 32.0).clicked() {
                                self.step_look(snap, 0.0, 8.0);
                            }
                            if key_btn(ui, "→", "YAW-", bw, 32.0).clicked() {
                                self.step_look(snap, -8.0, 0.0);
                            }
                            ui.end_row();
                            ui.label("");
                            if key_btn(ui, "↓", "DOWN", bw, 32.0).clicked() {
                                self.step_look(snap, 0.0, -8.0);
                            }
                            if ui
                                .add(
                                    egui::Button::new(RichText::new("CENTER").size(11.0))
                                        .min_size(Vec2::new(bw, 32.0)),
                                )
                                .clicked()
                            {
                                self.dispatch(ControlCommand::LookAt {
                                    yaw_deg: 0.0,
                                    pitch_deg: 0.0,
                                    speed_deg_s: 60.0,
                                });
                            }
                            ui.end_row();
                        });
                    ui.add_space(4.0);
                    ui.horizontal(|ui| {
                        let fw = (ui.available_width() - 20.0) / 5.0;
                        for expr in [
                            FaceExpr::Neutral,
                            FaceExpr::Happy,
                            FaceExpr::Speaking,
                            FaceExpr::Thinking,
                            FaceExpr::Alert,
                        ] {
                            let sel = snap.head.face == expr;
                            if ui
                                .add(
                                    egui::Button::new(
                                        RichText::new(expr.as_str()).size(10.0).color(if sel {
                                            BG_GROUND
                                        } else {
                                            INK_PRIMARY
                                        }),
                                    )
                                    .fill(if sel { ACCENT_TEAL } else { BG_CARD })
                                    .min_size(Vec2::new(fw, 24.0)),
                                )
                                .clicked()
                            {
                                self.dispatch(ControlCommand::SetFace { expr });
                            }
                        }
                    });

                    section_header(ui, "BRAIN BACKEND");
                    let all_brains = [
                        BrainKind::Human,
                        BrainKind::SkydiveUi,
                        BrainKind::Mcp,
                        BrainKind::LocalVlm,
                        BrainKind::OpenAiTerra,
                        BrainKind::GeminiLive,
                    ];
                    egui::Grid::new("brain_grid")
                        .spacing([6.0, 5.0])
                        .show(ui, |ui| {
                            let cw = (ui.available_width() - 6.0) * 0.5;
                            for (idx, bk) in all_brains.iter().copied().enumerate() {
                                let sel = snap.active_brain == bk;
                                let locked = bk.is_paid_cloud() && !self.cfg.allow_paid_api;
                                let txt = if locked {
                                    format!("{} [LOCK]", bk.label())
                                } else {
                                    bk.label().to_owned()
                                };
                                let fill = if sel {
                                    if locked {
                                        CAUTION_AMBER
                                    } else {
                                        ACCENT_TEAL
                                    }
                                } else {
                                    BG_CARD
                                };
                                if ui
                                    .add(
                                        egui::Button::new(
                                            RichText::new(txt).size(11.0).strong().color(if sel {
                                                BG_GROUND
                                            } else if locked {
                                                INK_MUTED
                                            } else {
                                                INK_PRIMARY
                                            }),
                                        )
                                        .fill(fill)
                                        .min_size(Vec2::new(cw, 28.0)),
                                    )
                                    .clicked()
                                {
                                    let cmd = ControlCommand::SetBrain { kind: bk };
                                    if locked {
                                        self.handle.send_fire_and_forget(cmd);
                                        self.last_status =
                                            "Cloud API locked: pass --allow-paid-api + env key"
                                                .to_owned();
                                    } else {
                                        self.dispatch(cmd);
                                    }
                                }
                                if idx % 2 == 1 {
                                    ui.end_row();
                                }
                            }
                        });
                });
            });
    }

    fn draw_viewport(&mut self, ctx: &egui::Context, snap: &RobotSnapshot) {
        egui::CentralPanel::default()
            .frame(
                egui::Frame::new()
                    .fill(BG_GROUND)
                    .inner_margin(Margin::same(10)),
            )
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.checkbox(
                        &mut self.overlay_enabled,
                        RichText::new("[V] Skydive Vision Overlay (calibrated mm grid + bounds)")
                            .size(12.0)
                            .color(INK_PRIMARY),
                    );
                    ui.checkbox(
                        &mut self.cam_enabled,
                        RichText::new("[C] CAM FEED")
                            .size(12.0)
                            .color(ACCENT_TEAL),
                    );
                    if (snap.servo_target.is_some() || snap.scene.locked_block.is_some())
                        && ui.button("Clear Target Box").clicked()
                    {
                        self.dispatch(ControlCommand::LockSceneBlock { block_id: None });
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.label(
                            RichText::new(
                                "Click cube (R/T/A) to lock VisualServo, or empty space for manual (u, v)",
                            )
                            .size(11.5)
                            .color(INK_MUTED),
                        );
                    });
                });
                ui.add_space(6.0);

                let avail = ui.available_size();
                let pane_w = ((avail.x - 10.0) * 0.5).max(200.0);
                let pane_h = avail.y.max(260.0);
                ui.horizontal(|ui| {
                    self.draw_top_down(ui, snap, Vec2::new(pane_w, pane_h));
                    ui.add_space(10.0);
                    self.draw_front_elevation(ui, snap, Vec2::new(pane_w, pane_h));
                });
            });
    }

    fn draw_top_down(&mut self, ui: &mut egui::Ui, snap: &RobotSnapshot, size: Vec2) {
        let (resp, painter) = ui.allocate_painter(size, Sense::click());
        let rect = resp.rect;
        painter.rect(
            rect,
            CornerRadius::same(8),
            BG_PANEL,
            Stroke::new(1.0_f32, BORDER_SUBTLE),
            StrokeKind::Inside,
        );

        let span_mm = 1100.0_f32;
        let scale = rect.width().min(rect.height()) / span_mm;
        let origin = Pos2::new(rect.center().x, rect.center().y + 90.0 * scale);
        let to_px = |x_mm: f64, y_mm: f64| {
            Pos2::new(
                origin.x + x_mm as f32 * scale,
                origin.y - y_mm as f32 * scale,
            )
        };

        if self.overlay_enabled {
            draw_grid(&painter, rect, origin, scale, 100.0);
        }

        // Reach circles from left/right shoulders.
        let reach = (L_UPPER + L_FORE + L_WRIST + 108.5) as f32 * scale;
        painter.circle_stroke(
            to_px(SHOULDER[0], 0.0),
            reach,
            Stroke::new(
                1.0_f32,
                Color32::from_rgba_unmultiplied(0x26, 0xC6, 0xBA, 0x55),
            ),
        );
        painter.circle_stroke(
            to_px(-SHOULDER[0], 0.0),
            reach,
            Stroke::new(
                1.0_f32,
                Color32::from_rgba_unmultiplied(0x5E, 0xB1, 0xFF, 0x55),
            ),
        );

        // Safety keep-out outer base circle (R=209 mm) + omni wheel circle (R=194 mm).
        painter.circle_filled(origin, 209.0 * scale, Color32::from_rgb(0x23, 0x26, 0x2E));
        painter.circle_stroke(origin, 209.0 * scale, Stroke::new(1.2_f32, CAUTION_AMBER));
        painter.circle_stroke(
            origin,
            BASE_R as f32 * scale,
            Stroke::new(1.0_f32, BORDER_SUBTLE),
        );
        for (i, &phi) in kin::WHEEL_PHI.iter().enumerate() {
            let rad = phi.to_radians();
            let wx = BASE_R * rad.cos();
            let wy = BASE_R * rad.sin();
            let wp = to_px(wx, wy);
            painter.circle_filled(wp, 7.0, BG_GROUND);
            painter.circle_stroke(wp, 7.0, Stroke::new(1.5_f32, INK_MUTED));
            let v = snap.base.wheel_rim_mm_s[i];
            if snap.base.feedback.is_fresh() && v.abs() > 2.0 {
                let tx = -rad.sin() * v * 0.4;
                let ty = rad.cos() * v * 0.4;
                painter.line_segment(
                    [wp, to_px(wx + tx, wy + ty)],
                    Stroke::new(2.0_f32, CAUTION_AMBER),
                );
            }
        }

        // Torso footprint (x ±114, y -101..74).
        let torso = Rect::from_two_pos(to_px(-114.0, 74.0), to_px(114.0, -101.0));
        painter.rect(
            torso,
            CornerRadius::same(4),
            BG_CARD,
            Stroke::new(1.5_f32, INK_MUTED),
            StrokeKind::Inside,
        );

        // Head circle + yaw gaze cone (only while the yaw is known).
        painter.circle_filled(origin, 101.0 * scale, Color32::from_rgb(0x2D, 0x31, 0x3B));
        painter.circle_stroke(origin, 101.0 * scale, Stroke::new(1.5_f32, INK_PRIMARY));
        if let Some(yaw_deg) = snap.head.yaw_deg {
            let dir = |off: f64| {
                let a = yaw_deg.to_radians() + off;
                to_px(-a.sin() * 240.0, a.cos() * 240.0)
            };
            let cone = Shape::convex_polygon(
                vec![origin, dir(-0.28), dir(0.28)],
                Color32::from_rgba_unmultiplied(0x26, 0xC6, 0xBA, 0x26),
                Stroke::NONE,
            );
            painter.add(cone);
        }

        // Tabletop workspace & BIN A drop zone (top-down X-Y).
        let tbl = snap.scene.table;
        let table_rect = Rect::from_two_pos(
            to_px(tbl.x_min_mm, tbl.y_max_mm),
            to_px(tbl.x_max_mm, tbl.y_min_mm),
        );
        painter.rect(
            table_rect,
            CornerRadius::same(4),
            Color32::from_rgba_unmultiplied(0x28, 0x2D, 0x37, 0xCC),
            Stroke::new(1.2_f32, BORDER_SUBTLE),
            StrokeKind::Inside,
        );
        painter.text(
            Pos2::new(table_rect.left() + 6.0, table_rect.top() + 4.0),
            Align2::LEFT_TOP,
            format!("TABLETOP (z={:.0} mm)", tbl.z_mm),
            FontId::monospace(9.5),
            INK_MUTED,
        );

        let bin = &snap.scene.bin;
        let bin_outer = Rect::from_two_pos(
            to_px(bin.x_min_mm, bin.y_max_mm),
            to_px(bin.x_max_mm, bin.y_min_mm),
        );
        let (ix0, ix1, iy0, iy1) = bin.inner_xy();
        let bin_inner = Rect::from_two_pos(to_px(ix0, iy1), to_px(ix1, iy0));
        let bin_col = if snap.scene.task_complete {
            ACCENT_TEAL
        } else {
            CAUTION_AMBER
        };
        painter.rect(
            bin_outer,
            CornerRadius::same(3),
            Color32::from_rgba_unmultiplied(0x18, 0x26, 0x2B, 0xDD),
            Stroke::new(1.8_f32, bin_col),
            StrokeKind::Inside,
        );
        painter.rect_stroke(
            bin_inner,
            CornerRadius::same(2),
            Stroke::new(
                1.0_f32,
                Color32::from_rgba_unmultiplied(0x9E, 0xA4, 0xB0, 0x66),
            ),
            StrokeKind::Inside,
        );
        painter.text(
            Pos2::new(bin_outer.center().x, bin_outer.top() - 3.0),
            Align2::CENTER_BOTTOM,
            format!(
                "BIN A ({}/{})",
                snap.scene.blocks_in_bin, snap.scene.total_blocks
            ),
            FontId::monospace(10.0),
            bin_col,
        );

        let mut cube_hits: Vec<(Rect, String)> = Vec::with_capacity(snap.scene.blocks.len());
        for blk in &snap.scene.blocks {
            let center = to_px(blk.pos_mm[0], blk.pos_mm[1]);
            let side_px = (blk.size_mm as f32 * scale).max(16.0_f32);
            let cr = Rect::from_center_size(center, Vec2::splat(side_px));
            let locked = snap.scene.locked_block.as_deref() == Some(blk.id.as_str());
            draw_scene_cube(&painter, cr, blk, locked);
            cube_hits.push((cr.expand(6.0_f32), blk.id.clone()));
        }

        // Arms (top-down).
        draw_arm_2d(
            &painter,
            &snap.left_arm,
            Side::Left,
            |p| to_px(p[0], p[1]),
            ACCENT_LEFT,
            self.active_side == Side::Left,
        );
        draw_arm_2d(
            &painter,
            &snap.right_arm,
            Side::Right,
            |p| to_px(p[0], p[1]),
            ACCENT_TEAL,
            self.active_side == Side::Right,
        );

        // Visual-servo click (cube hit locks VisualServo onto block; empty space sets manual box).
        if resp.clicked() {
            if let Some(pos) = resp.interact_pointer_pos() {
                if let Some((_, bid)) = cube_hits.iter().find(|(r, _)| r.contains(pos)) {
                    self.dispatch(ControlCommand::LockSceneBlock {
                        block_id: Some(bid.clone()),
                    });
                } else {
                    let u = f64::from((pos.x - rect.left()) / rect.width());
                    let v = f64::from((pos.y - rect.top()) / rect.height());
                    self.dispatch(ControlCommand::TrackTarget {
                        target: Some(TargetBox {
                            u,
                            v,
                            w: 0.12,
                            h: 0.12,
                        }),
                    });
                }
            }
        }
        draw_target_box(
            &painter,
            rect,
            snap.servo_target,
            snap.servo_active,
            snap.scene.locked_block.as_deref(),
        );

        draw_view_title(&painter, rect, "TOP-DOWN (X-Y · +Y FWD · mm)");
        draw_tcp_badges(&painter, rect, snap);
    }

    fn draw_front_elevation(&mut self, ui: &mut egui::Ui, snap: &RobotSnapshot, size: Vec2) {
        let (resp, painter) = ui.allocate_painter(size, Sense::click());
        let rect = resp.rect;
        painter.rect(
            rect,
            CornerRadius::same(8),
            BG_PANEL,
            Stroke::new(1.0_f32, BORDER_SUBTLE),
            StrokeKind::Inside,
        );

        let scale = (rect.height() / 1080.0).min(rect.width() / 1060.0);
        let floor_y = rect.bottom() - 36.0;
        let to_px = |x_mm: f64, z_mm: f64| {
            Pos2::new(
                rect.center().x + x_mm as f32 * scale,
                floor_y - z_mm as f32 * scale,
            )
        };

        if self.overlay_enabled {
            draw_grid(
                &painter,
                rect,
                Pos2::new(rect.center().x, floor_y),
                scale,
                100.0,
            );
        }

        // Floor line and 740 mm reference desk line.
        painter.line_segment(
            [
                Pos2::new(rect.left() + 8.0, floor_y),
                Pos2::new(rect.right() - 8.0, floor_y),
            ],
            Stroke::new(2.0_f32, BORDER_SUBTLE),
        );
        let desk_y = to_px(0.0, 740.0).y;
        painter.line_segment(
            [
                Pos2::new(rect.left() + 12.0, desk_y),
                Pos2::new(rect.right() - 12.0, desk_y),
            ],
            Stroke::new(
                1.0_f32,
                Color32::from_rgba_unmultiplied(0xE5, 0xA9, 0x3C, 0x77),
            ),
        );
        painter.text(
            Pos2::new(rect.right() - 14.0, desk_y - 4.0),
            Align2::RIGHT_BOTTOM,
            "DESK 740 mm",
            FontId::monospace(10.0),
            CAUTION_AMBER,
        );

        // Base, spine, torso, head keep-out silhouette.
        let base_r = Rect::from_two_pos(to_px(-209.0, 120.0), to_px(209.0, 0.0));
        painter.rect(
            base_r,
            CornerRadius::same(4),
            BG_CARD,
            Stroke::new(1.2_f32, INK_MUTED),
            StrokeKind::Inside,
        );
        let spine_r = Rect::from_two_pos(to_px(-33.0, 380.0), to_px(33.0, 120.0));
        painter.rect(
            spine_r,
            CornerRadius::same(2),
            BG_CARD,
            Stroke::new(1.0_f32, INK_MUTED),
            StrokeKind::Inside,
        );
        let torso_r = Rect::from_two_pos(to_px(-114.0, 671.0), to_px(114.0, 360.0));
        painter.rect(
            torso_r,
            CornerRadius::same(6),
            Color32::from_rgb(0x28, 0x2C, 0x35),
            Stroke::new(1.5_f32, INK_MUTED),
            StrokeKind::Inside,
        );
        let head_r = Rect::from_two_pos(to_px(-101.0, 846.0), to_px(101.0, 647.0));
        painter.rect(
            head_r,
            CornerRadius::same(12),
            Color32::from_rgb(0x2D, 0x31, 0x3B),
            Stroke::new(1.6_f32, INK_PRIMARY),
            StrokeKind::Inside,
        );

        // Expressive mini-visor showing current face expression + pitch cue (centred and grey
        // while the pitch is not known).
        let visor_y = HEAD_PITCH_Z + snap.head.pitch_deg.unwrap_or(0.0) * 0.6;
        let visor = Rect::from_two_pos(to_px(-68.0, visor_y + 26.0), to_px(68.0, visor_y - 26.0));
        let face_col = match snap.head.face {
            _ if snap.head.pitch_deg.is_none() => INK_MUTED,
            FaceExpr::Alert | FaceExpr::Error => ESTOP_RED,
            FaceExpr::Thinking => CAUTION_AMBER,
            _ => ACCENT_TEAL,
        };
        painter.rect(
            visor,
            CornerRadius::same(4),
            BG_GROUND,
            Stroke::new(1.0_f32, face_col),
            StrokeKind::Inside,
        );
        painter.text(
            visor.center(),
            Align2::CENTER_CENTER,
            snap.head.face.as_str().to_ascii_uppercase(),
            FontId::monospace(9.5),
            face_col,
        );

        // Tabletop slab (z = 500 mm) & BIN A U-profile walls (front elevation X-Z).
        let tbl = snap.scene.table;
        let table_slab = Rect::from_two_pos(
            to_px(tbl.x_min_mm, tbl.z_mm),
            to_px(tbl.x_max_mm, tbl.z_mm - 12.0),
        );
        painter.rect(
            table_slab,
            CornerRadius::same(2),
            Color32::from_rgb(0x32, 0x38, 0x45),
            Stroke::new(1.2_f32, INK_MUTED),
            StrokeKind::Inside,
        );
        painter.text(
            Pos2::new(table_slab.left() + 4.0, table_slab.bottom() + 2.0),
            Align2::LEFT_TOP,
            format!("TABLE {:.0} mm", tbl.z_mm),
            FontId::monospace(9.5),
            INK_MUTED,
        );

        let bin = &snap.scene.bin;
        let rim_z = bin.rim_z_mm();
        let bin_col = if snap.scene.task_complete {
            ACCENT_TEAL
        } else {
            CAUTION_AMBER
        };
        let bin_fill = Rect::from_two_pos(
            to_px(bin.x_min_mm, rim_z),
            to_px(bin.x_max_mm, bin.floor_z_mm),
        );
        painter.rect_filled(
            bin_fill,
            CornerRadius::same(2),
            Color32::from_rgba_unmultiplied(0x18, 0x26, 0x2B, 0xBB),
        );
        let bin_u = vec![
            to_px(bin.x_min_mm, rim_z),
            to_px(bin.x_min_mm, bin.floor_z_mm),
            to_px(bin.x_max_mm, bin.floor_z_mm),
            to_px(bin.x_max_mm, rim_z),
        ];
        painter.add(Shape::line(bin_u, Stroke::new(2.0_f32, bin_col)));
        painter.text(
            Pos2::new(bin_fill.center().x, bin_fill.bottom() + 12.0),
            Align2::CENTER_TOP,
            "BIN A",
            FontId::monospace(9.5),
            bin_col,
        );

        let mut cube_hits: Vec<(Rect, String)> = Vec::with_capacity(snap.scene.blocks.len());
        for blk in &snap.scene.blocks {
            let center = to_px(blk.pos_mm[0], blk.pos_mm[2]);
            let side_px = (blk.size_mm as f32 * scale).max(15.0_f32);
            let cr = Rect::from_center_size(center, Vec2::splat(side_px));
            let locked = snap.scene.locked_block.as_deref() == Some(blk.id.as_str());
            draw_scene_cube(&painter, cr, blk, locked);
            cube_hits.push((cr.expand(6.0_f32), blk.id.clone()));
        }

        // Arms (front elevation).
        draw_arm_2d(
            &painter,
            &snap.left_arm,
            Side::Left,
            |p| to_px(p[0], p[2]),
            ACCENT_LEFT,
            self.active_side == Side::Left,
        );
        draw_arm_2d(
            &painter,
            &snap.right_arm,
            Side::Right,
            |p| to_px(p[0], p[2]),
            ACCENT_TEAL,
            self.active_side == Side::Right,
        );

        if resp.clicked() {
            if let Some(pos) = resp.interact_pointer_pos() {
                if let Some((_, bid)) = cube_hits.iter().find(|(r, _)| r.contains(pos)) {
                    self.dispatch(ControlCommand::LockSceneBlock {
                        block_id: Some(bid.clone()),
                    });
                } else {
                    let u = f64::from((pos.x - rect.left()) / rect.width());
                    let v = f64::from((pos.y - rect.top()) / rect.height());
                    self.dispatch(ControlCommand::TrackTarget {
                        target: Some(TargetBox {
                            u,
                            v,
                            w: 0.12,
                            h: 0.12,
                        }),
                    });
                }
            }
        }
        draw_target_box(
            &painter,
            rect,
            snap.servo_target,
            snap.servo_active,
            snap.scene.locked_block.as_deref(),
        );

        draw_view_title(&painter, rect, "FRONT ELEVATION (X-Z · +Z UP · mm)");
    }
}

impl eframe::App for PilotApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        if let Some(ms) = self.cfg.smoke_ms {
            if self.started_at.elapsed() >= Duration::from_millis(ms) {
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                return;
            }
        }
        self.collect_outcomes();
        let snap = self.handle.snapshot();
        self.update_camera_preview(ctx, &snap);
        self.handle_keyboard(ctx, &snap);
        self.draw_top_banner(ctx, &snap);
        self.draw_bottom_strip(ctx, &snap);
        self.draw_command_deck(ctx, &snap);
        self.draw_viewport(ctx, &snap);
        ctx.request_repaint_after(Duration::from_millis(16));
    }
}

fn draw_arm_2d<F: Fn([f64; 3]) -> Pos2>(
    painter: &egui::Painter,
    arm: &ArmState,
    side: Side,
    proj: F,
    color: Color32,
    active: bool,
) {
    let sh = match side {
        Side::Right => SHOULDER,
        Side::Left => [-SHOULDER[0], SHOULDER[1], SHOULDER[2]],
    };
    let (Some(elbow), Some(wrist), Some(tcp)) = (arm.elbow_mm, arm.wrist_mm, arm.tcp_mm) else {
        // Where the arm is, is not known: say so at the shoulder instead of drawing a pose.
        painter.circle_stroke(proj(sh), 6.0, Stroke::new(1.5_f32, CAUTION_AMBER));
        painter.text(
            proj(sh) + Vec2::new(0.0, 10.0),
            Align2::CENTER_TOP,
            format!("ARM {}", arm.feedback.as_str().to_ascii_uppercase()),
            FontId::monospace(10.0),
            CAUTION_AMBER,
        );
        return;
    };
    let pts = [proj(sh), proj(elbow), proj(wrist), proj(tcp)];
    let width: f32 = if active { 4.0 } else { 2.5 };
    painter.add(Shape::line(pts.to_vec(), Stroke::new(width, color)));
    for &p in &pts[..3] {
        painter.circle_filled(p, 4.0, BG_GROUND);
        painter.circle_stroke(p, 4.0, Stroke::new(1.5_f32, color));
    }
    painter.circle_filled(pts[3], if active { 6.5 } else { 4.5 }, color);
}

fn draw_grid(painter: &egui::Painter, rect: Rect, origin: Pos2, scale: f32, step_mm: f32) {
    let step_px = step_mm * scale;
    if step_px < 10.0 {
        return;
    }
    let clipped = painter.with_clip_rect(rect.shrink(4.0));
    let mut x = origin.x;
    while x <= rect.right() {
        clipped.line_segment(
            [Pos2::new(x, rect.top()), Pos2::new(x, rect.bottom())],
            Stroke::new(1.0_f32, GRID_LINE),
        );
        x += step_px;
    }
    let mut x = origin.x - step_px;
    while x >= rect.left() {
        clipped.line_segment(
            [Pos2::new(x, rect.top()), Pos2::new(x, rect.bottom())],
            Stroke::new(1.0_f32, GRID_LINE),
        );
        x -= step_px;
    }
    let mut y = origin.y;
    while y <= rect.bottom() {
        clipped.line_segment(
            [Pos2::new(rect.left(), y), Pos2::new(rect.right(), y)],
            Stroke::new(1.0_f32, GRID_LINE),
        );
        y += step_px;
    }
    let mut y = origin.y - step_px;
    while y >= rect.top() {
        clipped.line_segment(
            [Pos2::new(rect.left(), y), Pos2::new(rect.right(), y)],
            Stroke::new(1.0_f32, GRID_LINE),
        );
        y -= step_px;
    }
}

fn draw_scene_cube(painter: &egui::Painter, rect: Rect, blk: &SceneBlockSnapshot, locked: bool) {
    let [r, g, b] = blk.color.rgb();
    let fill = Color32::from_rgb(r, g, b);
    let border = if blk.held_by.is_some() {
        Stroke::new(2.4_f32, INK_PRIMARY)
    } else if blk.in_bin {
        Stroke::new(1.8_f32, ACCENT_TEAL)
    } else {
        Stroke::new(1.2_f32, BG_GROUND)
    };
    painter.rect(
        rect,
        CornerRadius::same(3),
        fill,
        border,
        StrokeKind::Inside,
    );
    if blk.held_by.is_some() {
        painter.rect_stroke(
            rect.expand(3.0_f32),
            CornerRadius::same(4),
            Stroke::new(1.8_f32, INK_PRIMARY),
            StrokeKind::Outside,
        );
    }
    if locked {
        painter.rect_stroke(
            rect.expand(5.0_f32),
            CornerRadius::same(4),
            Stroke::new(1.8_f32, CAUTION_AMBER),
            StrokeKind::Outside,
        );
    }
    painter.text(
        rect.center(),
        Align2::CENTER_CENTER,
        &blk.label,
        FontId::monospace(10.5),
        BG_GROUND,
    );
    if blk.in_bin {
        painter.text(
            Pos2::new(rect.right() + 2.0, rect.top() - 1.0),
            Align2::LEFT_BOTTOM,
            "✓",
            FontId::monospace(10.5),
            ACCENT_TEAL,
        );
    }
}

fn draw_target_box(
    painter: &egui::Painter,
    rect: Rect,
    target: Option<TargetBox>,
    active: bool,
    locked_block: Option<&str>,
) {
    let Some(t) = target else { return };
    let cx = rect.left() + t.u as f32 * rect.width();
    let cy = rect.top() + t.v as f32 * rect.height();
    let hw = (t.w as f32 * rect.width() * 0.5).max(16.0);
    let hh = (t.h as f32 * rect.height() * 0.5).max(16.0);
    let b = Rect::from_center_size(Pos2::new(cx, cy), Vec2::new(hw * 2.0, hh * 2.0));
    let col = if active { CAUTION_AMBER } else { INK_MUTED };
    painter.rect_stroke(
        b,
        CornerRadius::same(2),
        Stroke::new(2.0_f32, col),
        StrokeKind::Outside,
    );
    let tag = match locked_block {
        Some(id) => format!("LOCK:{id} ({:.2},{:.2})", t.u, t.v),
        None => format!("TARGET ({:.2},{:.2})", t.u, t.v),
    };
    painter.text(
        Pos2::new(b.left(), b.top() - 3.0),
        Align2::LEFT_BOTTOM,
        tag,
        FontId::monospace(10.0),
        col,
    );
}

fn draw_view_title(painter: &egui::Painter, rect: Rect, title: &str) {
    painter.text(
        Pos2::new(rect.left() + 10.0, rect.top() + 8.0),
        Align2::LEFT_TOP,
        title,
        FontId::monospace(11.0),
        INK_MUTED,
    );
}

fn draw_tcp_badges(painter: &egui::Painter, rect: Rect, snap: &RobotSnapshot) {
    let tcp = |arm: &ArmState| {
        let pos = arm.feedback.show(arm.tcp_mm, |[x, y, z]| {
            format!("({x:+.0}, {y:+.0}, {z:+.0}) mm")
        });
        let motion = match (arm.moving, arm.target_reached) {
            (true, _) => " MOVING",
            (false, true) => " AT TARGET",
            (false, false) => "",
        };
        format!("{pos}{motion}")
    };
    let text = format!(
        "L TCP {}   |   R TCP {}",
        tcp(&snap.left_arm),
        tcp(&snap.right_arm)
    );
    painter.text(
        Pos2::new(rect.left() + 10.0, rect.bottom() - 10.0),
        Align2::LEFT_BOTTOM,
        text,
        FontId::monospace(11.0),
        INK_PRIMARY,
    );
}

fn draw_force_bar(ui: &mut egui::Ui, grip: &GripperState) {
    let (force_n, cap_n) = (grip.force_n, grip.force_cap_n);
    let (rect, _) = ui.allocate_exact_size(Vec2::new(ui.available_width(), 20.0), Sense::hover());
    let painter = ui.painter();
    painter.rect(
        rect,
        CornerRadius::same(4),
        BG_GROUND,
        Stroke::new(1.0_f32, BORDER_SUBTLE),
        StrokeKind::Inside,
    );
    if !grip.feedback.is_fresh() {
        painter.text(
            rect.center(),
            Align2::CENTER_CENTER,
            format!("GRIPPER {}", grip.feedback.as_str().to_ascii_uppercase()),
            FontId::monospace(10.5),
            CAUTION_AMBER,
        );
        return;
    }
    let frac = (force_n / cap_n.max(0.1)).clamp(0.0, 1.0) as f32;
    let fill = if frac > 0.85 {
        ESTOP_RED
    } else if frac > 0.6 {
        CAUTION_AMBER
    } else {
        ACCENT_TEAL
    };
    let bar = Rect::from_min_size(rect.min, Vec2::new(rect.width() * frac, rect.height()));
    painter.rect_filled(bar, CornerRadius::same(4), fill);
    // Mark 8.0 N soft-tip threshold when operating in 15 N hard-tip mode.
    if cap_n > 8.1 {
        let x8 = rect.left() + (8.0 / cap_n) as f32 * rect.width();
        painter.line_segment(
            [Pos2::new(x8, rect.top()), Pos2::new(x8, rect.bottom())],
            Stroke::new(1.5_f32, CAUTION_AMBER),
        );
    }
    painter.text(
        rect.center(),
        Align2::CENTER_CENTER,
        format!(
            "FORCE {force_n:.1} / {cap_n:.1} N   OPENING {:.1} mm",
            grip.width_mm
        ),
        FontId::monospace(10.5),
        INK_PRIMARY,
    );
}

/// At most `max` characters; the full text is in the status ribbon.
fn shorten(text: &str, max: usize) -> String {
    match text.char_indices().nth(max) {
        Some((end, _)) => format!("{}…", &text[..end]),
        None => text.to_owned(),
    }
}

fn section_header(ui: &mut egui::Ui, title: &str) {
    ui.add_space(10.0);
    ui.label(
        RichText::new(title)
            .size(11.0)
            .strong()
            .color(INK_MUTED)
            .monospace(),
    );
    ui.add_space(3.0);
}

fn key_btn(ui: &mut egui::Ui, key: &str, label: &str, w: f32, h: f32) -> egui::Response {
    ui.add(
        egui::Button::new(
            RichText::new(format!("[{key}] {label}"))
                .size(12.0)
                .strong()
                .monospace()
                .color(INK_PRIMARY),
        )
        .min_size(Vec2::new(w, h)),
    )
}

fn pill(ui: &mut egui::Ui, text: &str, bg: Color32, fg: Color32) {
    egui::Frame::new()
        .fill(bg)
        .stroke(Stroke::new(1.0_f32, fg))
        .corner_radius(CornerRadius::same(4))
        .inner_margin(Margin::symmetric(6, 2))
        .show(ui, |ui| {
            ui.label(
                RichText::new(text)
                    .size(10.5)
                    .strong()
                    .monospace()
                    .color(fg),
            );
        });
}
