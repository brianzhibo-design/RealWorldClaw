//! What the pilot reports and does when the core or the line to it misbehaves.
//!
//! The core is the built-in simulator. The line in front of it is in the hands of the test, which
//! can lose, change and make up frames. Nothing here says anything about real hardware.

#![forbid(unsafe_code)]

use std::io;
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::{Duration, Instant};

use rwc_core::{
    CommandOutcome, ControlCommand, Controller, Feedback, PilotRuntime, SafetyLimits,
    SafetyStateName, Side, SimTransport, Transport, TransportError, ARRIVE_TOL_DEG, E_PENDING,
};
use rwc_proto::{ErrCode, Frame, MpVal, MsgType};

const RIGHT: i64 = 1;
const LEFT: i64 = 2;
/// What the core says about a port whose servo 3 is silent.
const S3_SILENT: &str = "舵机 3（s3）没有应答";
/// A move from the rest pose to here takes about 3 s at 45 deg/s.
const GOAL: [f64; 5] = [35.0, -8.0, 70.0, -15.0, 0.0];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Cut {
    No,
    /// The line takes everything, but nothing comes back.
    Silent,
    WriteFails,
    Closed,
}

/// What reaches the pilot in place of a frame from the core.
type Rule = Box<dyn FnMut(Frame) -> Vec<Frame> + Send>;

struct Line {
    core: SimTransport,
    cut: Cut,
    rule: Rule,
    /// Keep resume requests from the core, so that the test answers them.
    hold_resume: bool,
    /// Everything the pilot has sent.
    sent: Vec<Frame>,
    /// Made-up frames, delivered after those from the core.
    extra: Vec<Frame>,
}

#[derive(Clone)]
struct Robot(Arc<Mutex<Line>>);

impl Transport for Robot {
    fn name(&self) -> &str {
        "test-line"
    }

    /// Like a serial line: nobody presses the buttons on behalf of the pilot.
    fn is_simulation(&self) -> bool {
        false
    }

    fn send_frame(&mut self, frame: &Frame) -> Result<(), TransportError> {
        let mut line = self.line();
        if line.cut == Cut::WriteFails {
            return Err(io::Error::from(io::ErrorKind::BrokenPipe).into());
        }
        line.sent.push(frame.clone());
        let held = line.hold_resume && frame.kind() == Some(MsgType::PortCtrl);
        if line.cut == Cut::Silent || held {
            return Ok(());
        }
        line.core.send_frame(frame)
    }

    fn poll_frames(&mut self) -> Result<Vec<Frame>, TransportError> {
        let line = &mut *self.line();
        match line.cut {
            Cut::Closed => return Err(TransportError::Disconnected),
            Cut::Silent => return Ok(Vec::new()),
            Cut::No | Cut::WriteFails => {}
        }
        let from_core = line.core.poll_frames()?;
        let mut out: Vec<Frame> = from_core.into_iter().flat_map(&mut line.rule).collect();
        out.append(&mut line.extra);
        Ok(out)
    }

    fn step(&mut self, dt_s: f64) {
        self.line().core.step(dt_s);
    }
}

impl Robot {
    fn new() -> Self {
        Self(Arc::new(Mutex::new(Line {
            core: SimTransport::new_full_h1a(),
            cut: Cut::No,
            rule: Box::new(|f| vec![f]),
            hold_resume: false,
            sent: Vec::new(),
            extra: Vec::new(),
        })))
    }

    fn line(&self) -> MutexGuard<'_, Line> {
        self.0.lock().unwrap()
    }

    fn rule<I>(&self, mut rule: impl FnMut(Frame) -> I + Send + 'static)
    where
        I: IntoIterator<Item = Frame>,
    {
        self.line().rule = Box::new(move |f| rule(f).into_iter().collect());
    }

    fn deliver(&self, frame: Frame) {
        self.line().extra.push(frame);
    }

    /// Put this text on a port in every port list. Replaces the rule.
    fn port_text(&self, port: usize, text: &'static str) {
        self.rule(move |f| Some(with_port_text(f, port, text)));
    }

    /// What the core tells at the start of a session: an old event, if it was kept, and the text
    /// on a port. Replaces the rule.
    fn replay(&self, old: Option<Frame>, port: usize, text: &'static str) {
        self.rule(move |f| {
            let old = old.clone().filter(|_| f.kind() == Some(MsgType::HelloAck));
            [Some(with_port_text(f, port, text)), old]
                .into_iter()
                .flatten()
        });
    }

    /// Servo 3 of the right arm falls silent: there is an event and a text on the port.
    fn lose_servo(&self) {
        self.port_text(1, S3_SILENT);
        self.deliver(servo_event("servo_lost", "critical"));
    }

    fn connect(&self) -> Controller {
        let mut c = Controller::new(Box::new(self.clone()), SafetyLimits::default(), 200);
        c.connect().unwrap();
        c
    }

    fn sent(&self, kind: MsgType) -> Vec<Frame> {
        let line = self.line();
        let of_kind = line.sent.iter().filter(|f| f.kind() == Some(kind));
        of_kind.cloned().collect()
    }

    fn moves_sent(&self) -> usize {
        let is_move =
            |f: &Frame| f.payload.get("action").and_then(MpVal::as_str) == Some("move_joints");
        let invokes = self.sent(MsgType::Invoke);
        invokes.iter().filter(|f| is_move(f)).count()
    }

    /// Answer the resume request that was held back.
    fn answer_resume(&self, kind: MsgType, code: ErrCode, detail: &str) {
        let request = self.sent(MsgType::PortCtrl).pop().unwrap();
        let payload = MpVal::map([
            ("op", MpVal::from("resume")),
            ("code", MpVal::from(code as u8)),
            ("detail", MpVal::from(detail)),
        ]);
        self.deliver(Frame::new(kind, 1, request.seq, 0, payload));
    }
}

fn armed() -> (Controller, Robot) {
    let robot = Robot::new();
    let mut c = robot.connect();
    assert!(c.handle_command(ControlCommand::Arm).ok);
    robot.line().sent.clear();
    (c, robot)
}

fn run(c: &mut Controller, seconds: f64) {
    const DT: f64 = 0.005;
    for _ in 0..(seconds / DT).round() as usize {
        let _ = c.step_once(DT);
    }
}

fn move_right(c: &mut Controller, q_deg: [f64; 5]) -> CommandOutcome {
    c.handle_command(ControlCommand::MoveArmJoints {
        side: Side::Right,
        q_deg,
        speed_deg_s: 45.0,
    })
}

fn resume(c: &mut Controller) -> CommandOutcome {
    c.handle_command(ControlCommand::Resume { confirmed: true })
}

fn state(c: &Controller) -> SafetyStateName {
    c.snapshot().safety_state
}

fn port_of(f: &Frame) -> Option<i64> {
    f.payload.get("port").and_then(MpVal::as_i64)
}

fn is_reading_of(f: &Frame, port: i64) -> bool {
    f.kind() == Some(MsgType::ReadResult) && port_of(f) == Some(port)
}

fn event(port: i64, name: &str, severity: &str, data: MpVal) -> Frame {
    let payload = MpVal::map([
        ("port", MpVal::from(port)),
        ("event", MpVal::from(name)),
        ("source", MpVal::from("core")),
        ("t_us", MpVal::from(1u64)),
        ("data", data),
        ("severity", MpVal::from(severity)),
    ]);
    Frame::new(MsgType::Event, 1, 0, 0, payload)
}

fn servo_event(name: &str, severity: &str) -> Frame {
    let data = MpVal::map([
        ("servo", MpVal::from(3u8)),
        ("joint", MpVal::from("s3")),
        ("cause", MpVal::from("no_reply")),
        ("power_off", MpVal::from(false)),
    ]);
    event(RIGHT, name, severity, data)
}

/// A port list in which the core has a note about this port.
fn with_port_text(mut f: Frame, port: usize, text: &str) -> Frame {
    if f.kind() == Some(MsgType::Ports) {
        let MpVal::Map(entries) = &mut f.payload else {
            panic!("a port list is a map")
        };
        for (key, val) in entries {
            if let (Some("ports"), MpVal::Arr(ports)) = (key.as_str(), val) {
                let MpVal::Map(p) = &mut ports[port] else {
                    panic!("a port is a map")
                };
                p.retain(|(k, _)| k.as_str() != Some("detail"));
                p.push((MpVal::from("detail"), MpVal::from(text)));
            }
        }
    }
    f
}

fn largest_error(a: [f64; 5], b: [f64; 5]) -> f64 {
    (0..5).fold(0.0, |m, k| f64::max(m, (a[k] - b[k]).abs()))
}

// ---- Measured, not modelled

/// The servos do not move, and yet the core reports the move as done.
#[test]
fn a_reported_end_does_not_count_as_reached_without_the_readings() {
    let (mut c, robot) = armed();
    let mut first: Option<MpVal> = None;
    robot.rule(move |mut f| {
        if is_reading_of(&f, RIGHT) {
            f.payload = first.get_or_insert_with(|| f.payload.clone()).clone();
        }
        Some(f)
    });
    run(&mut c, 0.1);
    let start = c.snapshot().right_arm.q_deg.unwrap();

    assert!(move_right(&mut c, GOAL).ok);
    for _ in 0..50 {
        run(&mut c, 0.1);
        let arm = c.snapshot().right_arm;
        assert_eq!(arm.q_deg, Some(start), "the planned position was reported");
        assert!(!arm.target_reached);
    }
    let arm = c.snapshot().right_arm;
    assert!(!arm.moving, "the core has reported the end");
    assert_eq!(arm.target_deg, Some(GOAL));
}

#[test]
fn without_a_current_reading_there_is_no_position_and_no_move() {
    let robot = Robot::new();
    robot.rule(|f| (!is_reading_of(&f, LEFT)).then_some(f));
    let mut c = robot.connect();
    assert!(c.handle_command(ControlCommand::Arm).ok);
    run(&mut c, 1.0);

    let snap = c.snapshot();
    assert_eq!(snap.left_arm.feedback, Feedback::Unknown);
    assert_eq!((snap.left_arm.q_deg, snap.left_arm.tcp_mm), (None, None));
    assert_eq!(snap.right_arm.feedback, Feedback::Fresh);
    // The right arm has a position, but nobody knows what it has to keep clear of.
    let out = move_right(&mut c, GOAL);
    assert_eq!(out.code, "E_NOT_READY", "{out:?}");
    assert!(out.message.contains("left_arm"), "{out:?}");
    assert_eq!(robot.moves_sent(), 0);

    robot.rule(Some);
    run(&mut c, 0.1);
    let left = c.snapshot().left_arm;
    assert_eq!(left.feedback, Feedback::Fresh);
    assert!(left.q_deg.is_some() && left.tcp_mm.is_some());

    robot.rule(|f| (!is_reading_of(&f, LEFT)).then_some(f));
    run(&mut c, 0.5);
    let left = c.snapshot().left_arm;
    assert_eq!(left.feedback, Feedback::Stale);
    assert_eq!((left.q_deg, left.tcp_mm), (None, None), "an old position");
}

/// The core goes on answering `READ` with the last angle of a servo that is gone.
#[test]
fn a_lost_servo_makes_the_position_stale_and_is_a_fault() {
    let (mut c, robot) = armed();
    robot.lose_servo();
    run(&mut c, 1.5);
    let snap = c.snapshot();
    assert_eq!(snap.right_arm.feedback, Feedback::Stale);
    assert_eq!(snap.right_arm.q_deg, None);
    assert_eq!(snap.left_arm.feedback, Feedback::Fresh);
    assert_eq!(snap.safety_state, SafetyStateName::Fault);
    assert!(snap.safety_reason.contains("servo_lost on right_arm"));
    assert!(snap.safety_reason.contains("joint=s3"));

    robot.port_text(1, "");
    robot.deliver(servo_event("servo_back", "info"));
    run(&mut c, 0.1);
    let snap = c.snapshot();
    assert_eq!(snap.right_arm.feedback, Feedback::Fresh);
    assert_eq!(snap.safety_state, SafetyStateName::Fault, "armed by itself");
}

/// The core replays what happened before the session, but it keeps only 16 events. What is missing
/// has to come from the port list, which names one silent servo at a time.
#[test]
fn a_servo_lost_before_the_session_leaves_no_position() {
    for event_kept in [true, false] {
        let robot = Robot::new();
        robot.replay(
            event_kept.then(|| servo_event("servo_lost", "critical")),
            1,
            S3_SILENT,
        );
        let mut c = robot.connect();
        assert!(c.handle_command(ControlCommand::Arm).ok);
        run(&mut c, 1.5);
        let snap = c.snapshot();
        assert_eq!(snap.right_arm.feedback, Feedback::Stale);
        assert_eq!(snap.right_arm.q_deg, None);
        assert_eq!(snap.left_arm.feedback, Feedback::Fresh);
        let out = move_right(&mut c, GOAL);
        assert_eq!(out.code, "E_NOT_READY", "{out:?}");
        assert!(out.message.contains(S3_SILENT), "{out:?}");

        // Servo 3 is back, but another one behind the same loose plug is not.
        robot.port_text(1, "舵机 4（s4）没有应答");
        robot.deliver(servo_event("servo_back", "info"));
        run(&mut c, 0.1);
        assert_eq!(c.snapshot().right_arm.feedback, Feedback::Stale);
        robot.port_text(1, "");
        run(&mut c, 1.5);
        assert_eq!(c.snapshot().right_arm.feedback, Feedback::Fresh);
    }

    // The servo is back by now, but there was no room left for that event.
    let robot = Robot::new();
    robot.replay(Some(servo_event("servo_lost", "critical")), 1, "");
    assert_eq!(
        robot.connect().snapshot().right_arm.feedback,
        Feedback::Fresh
    );
}

/// A port has only one text, and not every text is about a servo.
#[test]
fn a_hand_without_its_load_cell_still_has_a_position() {
    const NO_LOAD_CELL: &str = "称重芯片没起来（NAU7802 初始化失败），只能按宽度夹";
    let lost = || {
        event(
            4,
            "servo_lost",
            "critical",
            MpVal::map([("servo", MpVal::from(1u8))]),
        )
    };
    for (events, feedback) in [(None, Feedback::Fresh), (Some(lost()), Feedback::Stale)] {
        let robot = Robot::new();
        robot.replay(events, 4, NO_LOAD_CELL);
        assert_eq!(robot.connect().snapshot().right_gripper.feedback, feedback);
    }
}

/// After an E-STOP the core reads every servo before it gives it power, and starts to watch them
/// anew. There is no `servo_back` for one that was lost before, and the port may keep its text.
#[test]
fn a_servo_repaired_during_the_estop_counts_again() {
    let (mut c, robot) = armed();
    robot.lose_servo();
    robot.line().core.set_sim_estop(true).unwrap();
    run(&mut c, 0.5);
    robot.line().core.set_sim_estop(false).unwrap();
    assert!(resume(&mut c).ok);
    run(&mut c, 1.5); // at least one more port list
    assert_eq!(c.snapshot().right_arm.feedback, Feedback::Fresh);
}

/// What the core said about the servos of the old arm does not hold for the new one.
#[test]
fn a_replaced_arm_counts_again() {
    let (mut c, robot) = armed();
    robot.lose_servo();
    run(&mut c, 0.5);
    assert_eq!(c.snapshot().right_arm.feedback, Feedback::Stale);
    for name in ["port_detached", "port_attached"] {
        robot.deliver(event(RIGHT, name, "info", MpVal::Map(Vec::new())));
    }
    run(&mut c, 0.1);
    assert_eq!(c.snapshot().right_arm.feedback, Feedback::Fresh);
}

/// With the power gone the arms sink, but the core still answers with the angles from before.
#[test]
fn during_an_estop_no_position_is_reported() {
    let (mut c, robot) = armed();
    robot.line().core.set_sim_estop(true).unwrap();
    run(&mut c, 0.5);
    let snap = c.snapshot();
    assert_eq!(snap.safety_state, SafetyStateName::EStopped);
    for arm in [snap.left_arm, snap.right_arm] {
        assert_eq!(arm.feedback, Feedback::Stale);
        assert_eq!(arm.q_deg, None);
    }
    assert_eq!(snap.head.feedback, Feedback::Stale);

    robot.line().core.set_sim_estop(false).unwrap();
    run(&mut c, 0.5);
    assert_eq!(
        c.snapshot().right_arm.feedback,
        Feedback::Stale,
        "released, but still without power"
    );
    let out = resume(&mut c);
    assert!(out.ok, "{out:?}");
    assert_eq!(c.snapshot().right_arm.feedback, Feedback::Fresh);
}

#[test]
fn a_recording_has_gaps_where_there_was_no_reading() {
    let path = std::env::temp_dir().join(format!("rwc-core-feedback-{}.jsonl", std::process::id()));
    let (mut c, robot) = armed();
    let start = ControlCommand::StartRecording {
        path: path.to_string_lossy().into_owned(),
    };
    assert!(c.handle_command(start).ok);
    run(&mut c, 0.05);
    robot.rule(|f| (!is_reading_of(&f, RIGHT)).then_some(f));
    run(&mut c, 0.5);
    assert!(c.handle_command(ControlCommand::StopRecording).ok);
    let text = std::fs::read_to_string(&path).unwrap();
    let _ = std::fs::remove_file(&path);

    let state = |line: &str| -> Vec<Option<f64>> {
        let v: serde_json::Value = serde_json::from_str(line).unwrap();
        let state = v["observation_state"].as_array().unwrap();
        state.iter().map(serde_json::Value::as_f64).collect()
    };
    let first = state(text.lines().nth(1).unwrap());
    assert!(first.iter().all(Option::is_some));
    let last = state(text.lines().last().unwrap());
    assert_eq!(last.len(), first.len());
    let gaps = last.iter().filter(|x| x.is_none()).count();
    assert!(gaps >= 5, "{gaps} gaps, expected at least the 5 joints");
    assert!(last.iter().any(Option::is_some), "the rest is still there");
}

// ---- The arm really moves

#[test]
fn each_target_is_sent_once() {
    let (mut c, robot) = armed();
    assert!(move_right(&mut c, GOAL).ok);
    // The same command again and again, as from a held key.
    for _ in 0..100 {
        run(&mut c, 0.01);
        assert!(move_right(&mut c, GOAL).ok);
    }
    assert_eq!(robot.moves_sent(), 1);
    let arm = c.snapshot().right_arm;
    assert!(arm.moving && !arm.target_reached);

    // A new target replaces the running move. The core reports that one as aborted: no fault.
    let other = [10.0, -8.0, 40.0, 0.0, 0.0];
    assert!(move_right(&mut c, other).ok);
    run(&mut c, 4.0);
    assert_eq!(robot.moves_sent(), 2);
    assert_eq!(state(&c), SafetyStateName::Armed);
    let arm = c.snapshot().right_arm;
    assert!(arm.target_reached && !arm.moving);
    assert!(largest_error(arm.q_deg.unwrap(), other) < ARRIVE_TOL_DEG);
}

/// Under load a servo stops a little short of its target. Steps go on from the target, or else the
/// arm would sink a little further with each one.
#[test]
fn a_step_waits_for_the_last_one_and_adds_no_sag() {
    let (mut c, robot) = armed();
    robot.rule(|mut f| {
        if let (Some(MsgType::ReadResult), MpVal::Map(items)) = (f.kind(), &mut f.payload) {
            let values = items.iter_mut().find(|(k, _)| k.as_str() == Some("values"));
            if let Some((_, MpVal::Map(values))) = values {
                for (key, v) in values {
                    if matches!(key.as_str(), Some("q_s3" | "pitch")) {
                        *v = MpVal::from(v.as_f64().unwrap() - 2.0);
                    }
                }
            }
        }
        Some(f)
    });
    let nudge = |c: &mut Controller, dz_mm: f64| {
        c.handle_command(ControlCommand::NudgeTcp {
            side: Side::Right,
            dx_mm: 0.0,
            dy_mm: 0.0,
            dz_mm,
            speed_deg_s: 45.0,
        })
    };
    let look = |c: &mut Controller, dpitch_deg: f64| {
        let step = c.snapshot().head.step_look(0.0, dpitch_deg, 60.0);
        step.map(|cmd| c.handle_command(cmd))
    };

    assert!(move_right(&mut c, GOAL).ok);
    let ahead = ControlCommand::LookAt {
        yaw_deg: 0.0,
        pitch_deg: 0.0,
        speed_deg_s: 60.0,
    };
    assert!(c.handle_command(ahead).ok);
    assert_eq!(nudge(&mut c, 10.0).code, "E_BUSY");
    assert!(look(&mut c, 8.0).is_none(), "the head is still moving");
    assert_eq!(robot.moves_sent(), 1);
    run(&mut c, 4.0);

    for _ in 0..5 {
        for step in [10.0, -10.0] {
            let out = nudge(&mut c, step);
            assert!(out.ok, "{out:?}");
            assert!(look(&mut c, step).unwrap().ok);
            run(&mut c, 1.0);
        }
    }
    let snap = c.snapshot();
    let tcp = |q| rwc_core::kin::arm_chain(q, Side::Right, 0.0).tcp;
    let (now, start) = (tcp(snap.right_arm.target_deg.unwrap()), tcp(GOAL));
    let off = (0..3).fold(0.0, |m, k| f64::max(m, (now[k] - start[k]).abs()));
    assert!(off < 3.0, "the arm has crept away by {off:.1} mm");
    let [_, pitch] = snap.head.target_deg.unwrap();
    assert!(pitch.abs() < 0.01, "the head has crept away by {pitch:.1}");
}

/// The visual servo turns the head in separate looks and lets each one finish.
#[test]
fn the_head_follows_a_block_without_cutting_its_looks_off() {
    let (mut c, robot) = armed();
    let cut_off = Arc::new(Mutex::new(0));
    let count = Arc::clone(&cut_off);
    robot.rule(move |f| {
        let done = f.payload.get("status").and_then(MpVal::as_str) == Some("done");
        if f.kind() == Some(MsgType::ActionDone) && !done {
            *count.lock().unwrap() += 1;
        }
        Some(f)
    });
    let id = "red_cube";
    let lock = ControlCommand::LockSceneBlock {
        block_id: Some(id.to_owned()),
    };
    assert!(c.handle_command(lock).ok);
    run(&mut c, 6.0);
    let snap = c.snapshot();
    let block = snap.scene.blocks.iter().find(|b| b.id == id).unwrap();
    let seen = block.camera_box.unwrap();
    let off_centre = (seen.u - 0.5).abs().max((seen.v - 0.5).abs());
    assert!(off_centre < 0.04, "{seen:?}");
    assert_eq!(*cut_off.lock().unwrap(), 0);
}

// ---- Refusals and faults count

#[derive(Debug, Clone, Copy)]
enum Bad {
    /// `INVOKE_ACK` with the status "rejected".
    Refused(ErrCode, &'static str),
    /// `ERROR` in place of the acknowledgement.
    Error(ErrCode, &'static str),
    /// `ACTION_DONE` with this status.
    Ended(&'static str, ErrCode, &'static str),
    /// Critical event from a port, or from the core itself (-1).
    Event(i64, &'static str),
}

impl Bad {
    fn spoil(self, robot: &Robot) {
        robot.rule(move |f| {
            let get = |key: &str| f.payload.get(key).cloned().unwrap_or(MpVal::Nil);
            let (kind, payload) = match (self, f.kind()) {
                (Self::Refused(code, detail), Some(MsgType::InvokeAck)) => (
                    MsgType::InvokeAck,
                    MpVal::map([
                        ("call_id", get("call_id")),
                        ("status", MpVal::from("rejected")),
                        ("applied", MpVal::empty_map()),
                        ("code", MpVal::from(code as u8)),
                        ("detail", MpVal::from(detail)),
                    ]),
                ),
                (Self::Error(code, detail), Some(MsgType::InvokeAck)) => (
                    MsgType::Error,
                    MpVal::map([
                        ("code", MpVal::from(code as u8)),
                        ("detail", MpVal::from(detail)),
                    ]),
                ),
                (Self::Ended(status, code, detail), Some(MsgType::ActionDone)) => (
                    MsgType::ActionDone,
                    MpVal::map([
                        ("call_id", get("call_id")),
                        ("port", get("port")),
                        ("status", MpVal::from(status)),
                        ("code", MpVal::from(code as u8)),
                        ("result", MpVal::map([("detail", MpVal::from(detail))])),
                    ]),
                ),
                _ => return Some(f),
            };
            Some(Frame::new(kind, f.seq, f.rref, 0, payload))
        });
    }
}

#[test]
fn every_refusal_failure_and_critical_event_is_a_fault() {
    let cases = [
        Bad::Refused(ErrCode::Bus, "舵机 3（s3）没有应答"),
        Bad::Refused(ErrCode::Limit, "temp_s1 过热（72 °C），降到 60 °C 以下再动"),
        Bad::Error(ErrCode::NotReady, "powering"),
        Bad::Ended(
            "failed",
            ErrCode::Timeout,
            "s3 没到位：目标 60.0°，实际 20.0°",
        ),
        Bad::Ended("failed", ErrCode::Bus, "舵机 3（s3）重启过"),
        Bad::Ended("aborted", ErrCode::Limit, "temp_s3 越限"),
        Bad::Ended("aborted", ErrCode::Ok, "overheat"),
        Bad::Ended("some new status", ErrCode::Ok, "whatever"),
        Bad::Event(RIGHT, "overheat"),
        Bad::Event(-1, "some_new_event"),
    ];
    for bad in cases {
        let (mut c, robot) = armed();
        bad.spoil(&robot);
        assert!(move_right(&mut c, GOAL).ok, "{bad:?}");
        run(&mut c, 0.5);
        let words = match bad {
            Bad::Event(port, name) => {
                robot.deliver(event(port, name, "critical", MpVal::empty_map()));
                name
            }
            Bad::Refused(_, detail) | Bad::Error(_, detail) | Bad::Ended(_, _, detail) => detail,
        };
        for _ in 0..50 {
            run(&mut c, 0.1);
            assert!(!c.snapshot().right_arm.target_reached, "{bad:?}");
        }

        let snap = c.snapshot();
        assert_eq!(snap.safety_state, SafetyStateName::Fault, "{bad:?}");
        assert!(snap.safety_reason.contains(words), "{}", snap.safety_reason);
        assert!(snap.safety_flags.iter().any(|f| f == "core_fault"));
        assert!(!snap.right_arm.moving && snap.right_arm.target_deg.is_none());
        assert_eq!(robot.sent(MsgType::StopAll).len(), 1, "{bad:?}");

        // Nothing leads back but a confirmed resume.
        assert!(!c.handle_command(ControlCommand::Arm).ok, "{bad:?}");
        let out = move_right(&mut c, GOAL);
        assert_eq!(out.code, "E_SAFE_STOP", "{bad:?}");
        assert!(out.message.contains(words), "{out:?}");
        assert_eq!(robot.moves_sent(), 1, "{bad:?}");
        robot.rule(Some);
        assert!(resume(&mut c).ok, "{bad:?}");
        assert_eq!(state(&c), SafetyStateName::Armed);
    }
}

/// An acknowledgement or a result that never comes is a fault as well.
#[test]
fn a_lost_answer_is_a_fault() {
    for (lost, words) in [
        (MsgType::InvokeAck, "did not acknowledge move_joints"),
        (MsgType::ActionDone, "never reported the end of move_joints"),
    ] {
        let (mut c, robot) = armed();
        robot.rule(move |f| (f.kind() != Some(lost)).then_some(f));
        assert!(move_right(&mut c, GOAL).ok);
        run(&mut c, 26.0);
        let snap = c.snapshot();
        assert_eq!(snap.safety_state, SafetyStateName::Fault);
        assert!(snap.safety_reason.contains(words), "{}", snap.safety_reason);
        assert!(!snap.right_arm.target_reached);
    }
}

// ---- Resume

fn estopped() -> (Controller, Robot) {
    let (mut c, robot) = armed();
    robot.line().core.set_sim_estop(true).unwrap();
    run(&mut c, 0.1);
    assert_eq!(state(&c), SafetyStateName::EStopped);
    (c, robot)
}

#[test]
fn resume_reports_a_missing_press_and_a_refusal() {
    // The E-STOP is still pressed: the core refuses at once.
    let (mut c, robot) = estopped();
    let out = resume(&mut c);
    assert_eq!((out.ok, out.code.as_str()), (false, "E_SAFE_STOP"));
    assert!(out.message.contains("estop still pressed"), "{out:?}");
    assert_eq!(state(&c), SafetyStateName::EStopped);

    // Released, but nobody presses the confirm button. The core says so after 10 s, more than a
    // thousand requests later.
    robot.line().core.set_sim_estop(false).unwrap();
    robot.line().hold_resume = true;
    assert_eq!(resume(&mut c).code, E_PENDING);
    assert_eq!(resume(&mut c).code, "E_BUSY", "one request at a time");
    run(&mut c, 10.0);
    assert!(c.snapshot().resume_pending);
    assert!(c.take_resume_outcome().is_none());
    robot.answer_resume(MsgType::Error, ErrCode::Confirm, "10 s 内没有按确认键");
    run(&mut c, 0.1);
    let out = c.take_resume_outcome().expect("an outcome");
    assert_eq!((out.ok, out.code.as_str()), (false, "E_CONFIRM"));
    assert!(out.message.contains("not pressed"), "{out:?}");
    assert_eq!(state(&c), SafetyStateName::EStopped);
    assert!(!c.snapshot().resume_pending);
}

#[test]
fn resume_does_not_trust_an_ok_while_the_safe_stop_is_still_set() {
    let (mut c, robot) = estopped();
    robot.line().core.set_sim_estop(false).unwrap();
    robot.line().hold_resume = true;
    assert_eq!(resume(&mut c).code, E_PENDING);
    robot.answer_resume(MsgType::PortCtrl, ErrCode::Ok, "");
    run(&mut c, 0.1);
    let out = c.take_resume_outcome().expect("an outcome");
    assert_eq!((out.ok, out.code.as_str()), (false, "E_SAFE_STOP"));
    assert!(out.message.contains("safe stop (estop)"), "{out:?}");
    assert_eq!(state(&c), SafetyStateName::EStopped);
}

#[test]
fn resume_gives_up_when_no_answer_comes() {
    // The core lives, but this answer got lost.
    let (mut c, robot) = estopped();
    robot.line().core.set_sim_estop(false).unwrap();
    robot.line().hold_resume = true;
    assert_eq!(resume(&mut c).code, E_PENDING);
    run(&mut c, 20.0);
    assert_eq!(c.take_resume_outcome().unwrap().code, "E_TIMEOUT");
    assert_eq!(state(&c), SafetyStateName::EStopped);

    // Nothing at all comes back: no need to wait for the button.
    robot.line().cut = Cut::Silent;
    assert_eq!(resume(&mut c).code, E_PENDING);
    run(&mut c, 1.5);
    assert_eq!(c.take_resume_outcome().unwrap().code, "E_TIMEOUT");
    assert_eq!(state(&c), SafetyStateName::EStopped);
}

#[test]
fn a_critical_event_during_the_resume_keeps_the_pilot_disarmed() {
    // A servo that is silent when the power comes back: the core switches that port off and then
    // reports the resume itself as carried out.
    let (mut c, robot) = estopped();
    robot.line().core.set_sim_estop(false).unwrap();
    robot.line().hold_resume = true;
    assert_eq!(resume(&mut c).code, E_PENDING);
    robot.deliver(servo_event("servo_lost", "critical"));
    robot.answer_resume(MsgType::PortCtrl, ErrCode::Ok, "");
    run(&mut c, 0.5);
    let out = c.take_resume_outcome().expect("an outcome");
    assert_eq!((out.ok, out.code.as_str()), (false, "E_SAFE_STOP"));
    assert!(out.message.contains("servo_lost"), "{out:?}");
    assert_ne!(state(&c), SafetyStateName::Armed);
}

/// The confirm button may take 10 s. Until then an emergency stop has to get through.
#[test]
fn a_stop_gets_through_while_a_resume_waits_for_the_button() {
    let robot = Robot::new();
    robot.line().hold_resume = true;
    let c = Controller::new(Box::new(robot.clone()), SafetyLimits::default(), 200);
    let rt = PilotRuntime::spawn(c).unwrap();
    let h = rt.handle();
    let answer = h.submit(ControlCommand::Resume { confirmed: true });
    std::thread::sleep(Duration::from_millis(50));
    assert!(h.snapshot().resume_pending);

    let t0 = Instant::now();
    let stop = ControlCommand::StopAll {
        reason: "test".to_owned(),
    };
    assert!(h.call(stop).ok);
    assert!(t0.elapsed() < Duration::from_secs(1), "{:?}", t0.elapsed());
    assert_eq!(h.snapshot().safety_state, SafetyStateName::EStopped);
    let out = answer.recv_timeout(Duration::from_secs(1)).unwrap();
    assert_eq!((out.ok, out.code.as_str()), (false, "E_SAFE_STOP"));
}

// ---- Lost link

#[test]
fn a_lost_link_leaves_the_armed_state_and_reaches_the_caller() {
    for (cut, within_s) in [
        (Cut::WriteFails, 0.3),
        (Cut::Closed, 0.01),
        (Cut::Silent, 1.1),
    ] {
        let (mut c, robot) = armed();
        assert!(move_right(&mut c, GOAL).ok);
        run(&mut c, 0.5);
        robot.line().cut = cut;
        run(&mut c, within_s);
        let snap = c.snapshot();
        assert_eq!(snap.safety_state, SafetyStateName::Fault, "{cut:?}");
        assert!(!snap.right_arm.moving, "{cut:?}");
        assert_ne!(snap.safety_reason, "", "{cut:?}");
        let gone = cut != Cut::Silent; // a silent line may still come back
        assert_eq!(snap.link_error.is_some(), gone, "{cut:?}");
        assert_eq!(c.step_once(0.005).is_err(), gone, "{cut:?}");

        run(&mut c, 0.5);
        let arm = c.snapshot().right_arm;
        assert_eq!((arm.feedback, arm.q_deg), (Feedback::Stale, None));
        let out = move_right(&mut c, GOAL);
        assert_eq!(out.code, if gone { "E_LINK" } else { "E_SAFE_STOP" });
        assert!(out.message.contains(&snap.safety_reason), "{out:?}");
        let stop = c.handle_command(ControlCommand::StopAll {
            reason: "test".to_owned(),
        });
        assert_eq!((stop.ok, stop.code.as_str()), (false, "E_LINK"), "{cut:?}");

        // The line works again: that alone must not arm anything.
        robot.line().cut = Cut::No;
        run(&mut c, 3.0);
        assert_ne!(state(&c), SafetyStateName::Armed, "{cut:?}");
        assert!(!c.handle_command(ControlCommand::Arm).ok, "{cut:?}");
        let out = resume(&mut c);
        assert_eq!(out.ok, !gone, "{cut:?}: {out:?}");
    }
}

// ---- Session

/// Something may still be running from before, and nobody here knows how far it got.
#[test]
fn a_new_session_first_stops_everything() {
    let robot = Robot::new();
    let _c = robot.connect();
    let first = [MsgType::Hello, MsgType::StopAll, MsgType::ListPorts];
    let line = robot.line();
    let kinds: Vec<_> = line.sent.iter().take(3).map(Frame::kind).collect();
    assert_eq!(kinds, first.map(Some));
}

/// The core keeps events while no session is open and sends them right after `HELLO_ACK`. The
/// outage they tell about is over.
#[test]
fn events_from_before_the_session_are_no_fault() {
    let timeout = || event(-1, "host_timeout", "critical", MpVal::empty_map());
    let robot = Robot::new();
    robot.rule(move |f| {
        let hello = f.kind() == Some(MsgType::HelloAck);
        let mut out = vec![f];
        if hello {
            out.push(timeout());
            out.push(event(-1, "safe_stop", "critical", MpVal::empty_map()));
        }
        out
    });
    let mut c = robot.connect();
    assert_eq!(state(&c), SafetyStateName::Disarmed);
    assert!(c.handle_command(ControlCommand::Arm).ok);
    run(&mut c, 2.0);
    assert_eq!(state(&c), SafetyStateName::Armed);

    // The same event later on is news.
    robot.deliver(timeout());
    run(&mut c, 2.0);
    assert_eq!(state(&c), SafetyStateName::Fault);
    assert_eq!(
        robot.sent(MsgType::Hello).len(),
        1,
        "no handshake by itself"
    );
}

/// The pilot starts while the robot stands in its E-STOP. The event is from before the session, but
/// the port list still tells it.
#[test]
fn an_estop_from_before_the_session_still_holds() {
    let robot = Robot::new();
    robot.line().core.set_sim_estop(true).unwrap();
    let mut c = robot.connect();
    assert_eq!(state(&c), SafetyStateName::EStopped);
    assert_eq!(c.snapshot().right_arm.feedback, Feedback::Unknown);

    robot.line().core.set_sim_estop(false).unwrap();
    run(&mut c, 2.0);
    assert_eq!(state(&c), SafetyStateName::EStopped);
    assert!(!c.handle_command(ControlCommand::Arm).ok);
    let out = resume(&mut c);
    assert!(out.ok, "{out:?}");
    assert_eq!(state(&c), SafetyStateName::Armed);
}

/// Answers to an earlier pilot may still be in the line, and they look just like those to this one.
#[test]
fn answers_from_before_the_session_do_not_count() {
    let robot = Robot::new();
    let earlier = Arc::new(Mutex::new(Vec::new()));
    let log = Arc::clone(&earlier);
    robot.rule(move |f| {
        log.lock().unwrap().push(f.clone());
        Some(f)
    });
    drop(robot.connect());

    robot.rule(move |f| match f.kind() {
        Some(MsgType::HelloAck) => {
            let mut out = std::mem::take(&mut *earlier.lock().unwrap());
            out.push(f);
            out.push(event(-1, "host_timeout", "critical", MpVal::empty_map()));
            out
        }
        Some(MsgType::ReadResult) => Vec::new(), // no reading in this session
        _ => vec![f],
    });
    let snap = robot.connect().snapshot();
    assert_eq!(snap.right_arm.feedback, Feedback::Stale);
    assert_eq!(snap.right_arm.q_deg, None);
    assert_eq!(snap.safety_state, SafetyStateName::Disarmed, "{snap:?}");
}

/// Number 0 in a reply means "not an answer", so no request may carry it.
#[test]
fn request_numbers_wrap_around_without_the_zero() {
    let robot = Robot::new();
    let mut c = robot.connect();
    let mut count = 0;
    while count <= 1 << 16 {
        for _ in 0..100 {
            c.step_once(0.05).unwrap();
        }
        let mut line = robot.line();
        assert!(line.sent.iter().all(|f| f.seq != 0));
        count += line.sent.len();
        line.sent.clear();
    }
}
