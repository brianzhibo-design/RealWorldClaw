//! Optional integration cross-check against a compiled `firmware/h-core` `core_host` binary.
//!
//! That is the real firmware logic with simulated servos, power and buttons, not real hardware.
//! Build it with `sh software/humanoid-a/firmware/h-core/build.sh`, then run:
//! `RWC_CORE_HOST_BIN=/path/to/core_host cargo test -p rwc-core --test hcore_crosscheck -- --ignored`
//! (Also honors `RWC_HCORE_BIN`.)

#![forbid(unsafe_code)]

use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use rwc_core::{
    CommandOutcome, ControlCommand, Controller, Feedback, PilotHandle, PilotRuntime, SafetyLimits,
    SafetyStateName, Side, SimTransport, SubprocessTransport, Transport, TransportError,
};
use rwc_proto::{find_by_key, msg, parse_record, Frame, MpVal, MsgType};

fn resolve_core_host_bin() -> PathBuf {
    if let Ok(p) = std::env::var("RWC_CORE_HOST_BIN") {
        if !p.is_empty() {
            return PathBuf::from(p);
        }
    }
    if let Ok(p) = std::env::var("RWC_HCORE_BIN") {
        if !p.is_empty() {
            return PathBuf::from(p);
        }
    }
    panic!("RWC_CORE_HOST_BIN (or RWC_HCORE_BIN) must be set to compiled core_host binary");
}

fn wait_for<F: Fn(&rwc_proto::Frame) -> bool>(
    t: &mut SubprocessTransport,
    timeout: Duration,
    seq: &mut u16,
    pred: F,
) -> Option<rwc_proto::Frame> {
    let deadline = Instant::now() + timeout;
    let mut last_ping = Instant::now();
    while Instant::now() < deadline {
        for fr in t.poll_frames().expect("poll_frames") {
            if pred(&fr) {
                return Some(fr);
            }
        }
        if last_ping.elapsed() >= Duration::from_millis(200) {
            *seq = seq.wrapping_add(1);
            let _ = t.send_frame(&msg::ping(*seq, 777));
            last_ping = Instant::now();
        }
        thread::sleep(Duration::from_millis(5));
    }
    None
}

fn sleep_with_keepalive(t: &mut SubprocessTransport, seq: &mut u16, dur: Duration) {
    let deadline = Instant::now() + dur;
    while Instant::now() < deadline {
        *seq = seq.wrapping_add(1);
        let _ = t.send_frame(&msg::ping(*seq, 888));
        let _ = t.poll_frames();
        thread::sleep(Duration::from_millis(30));
    }
}

#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_CORE_HOST_BIN (or RWC_HCORE_BIN)"]
fn hcore_crosscheck_live_host_main() {
    let bin = resolve_core_host_bin();
    assert!(
        bin.is_file(),
        "core_host binary not found at {}",
        bin.display()
    );
    let mut t = SubprocessTransport::spawn(Path::new(&bin)).expect("spawn core_host");
    let mut seq = 1u16;

    // 1. HELLO / HELLO_ACK
    t.send_frame(&msg::hello(seq, "rwc-pilot-e2e", "0.1.0"))
        .expect("send HELLO");
    let ack = wait_for(&mut t, Duration::from_secs(2), &mut seq, |f| {
        f.kind() == Some(MsgType::HelloAck)
    })
    .expect("HELLO_ACK");
    assert_eq!(
        ack.payload.get("version").and_then(MpVal::as_str),
        Some("2.1")
    );
    assert_eq!(ack.payload.get("ports").and_then(MpVal::as_i64), Some(6));

    // 2. PING / PONG
    seq += 1;
    t.send_frame(&msg::ping(seq, 999_111)).expect("send PING");
    let pong = wait_for(&mut t, Duration::from_secs(1), &mut seq, |f| {
        f.kind() == Some(MsgType::Pong)
    })
    .expect("PONG");
    assert_eq!(
        pong.payload.get("t_host_us").and_then(MpVal::as_i64),
        Some(999_111)
    );

    // 3. Attach head, arms, base, and P1 + G1 (0x1104) on wrists using our Rust EEPROM builder.
    for (port, key) in [
        (0u8, "head-h1a"),
        (1, "arm-h1a"),
        (2, "arm-h1a"),
        (3, "base-h1a"),
    ] {
        let hex = SimTransport::eeprom_hex(key, 4242).unwrap();
        let reply = t
            .control_cmd(&format!("attach {port} {key} {hex}"))
            .expect("attach");
        assert_eq!(reply, "ok", "attach {key} on port {port}");
    }

    // Wait for primary ports to finish 1-Wire scan + 5V/12V power-up, keeping link alive.
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        assert!(
            Instant::now() < deadline,
            "primary ports did not become ready"
        );
        seq += 1;
        t.send_frame(&msg::ping(seq, 1)).unwrap();
        let st = t.control_cmd("state").unwrap();
        if st.contains("ports=ready,ready,ready,ready,") {
            break;
        }
        let _ = t.poll_frames();
        thread::sleep(Duration::from_millis(50));
    }

    // Now attach wrist modules (P1 right wrist, G1 0x1104 left wrist).
    for (port, key) in [(4u8, "hand-p1"), (5, "tool-g1")] {
        let hex = SimTransport::eeprom_hex(key, 4242).unwrap();
        assert_eq!(
            t.control_cmd(&format!("attach {port} {key} {hex}"))
                .unwrap(),
            "ok"
        );
    }
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        assert!(
            Instant::now() < deadline,
            "wrist ports did not become ready"
        );
        seq += 1;
        t.send_frame(&msg::ping(seq, 2)).unwrap();
        let st = t.control_cmd("state").unwrap();
        if st.contains("ports=ready,ready,ready,ready,ready,ready") {
            break;
        }
        let _ = t.poll_frames();
        thread::sleep(Duration::from_millis(50));
    }

    // 4. LIST_PORTS & GET_IDENTITY on port 5 (tool-g1, 0x1104)
    seq += 1;
    t.send_frame(&msg::list_ports(seq)).unwrap();
    let ports_fr = wait_for(&mut t, Duration::from_secs(1), &mut seq, |f| {
        f.kind() == Some(MsgType::Ports)
    })
    .expect("PORTS");
    let arr = ports_fr
        .payload
        .get("ports")
        .and_then(MpVal::as_arr)
        .unwrap();
    assert_eq!(arr.len(), 6);
    assert_eq!(arr[5].get("pid").and_then(MpVal::as_i64), Some(0x1104));

    seq += 1;
    t.send_frame(&msg::get_identity(seq, 5)).unwrap();
    let id_fr = wait_for(&mut t, Duration::from_secs(1), &mut seq, |f| {
        f.kind() == Some(MsgType::Identity)
    })
    .expect("IDENTITY");
    let raw = id_fr.payload.get("raw").and_then(MpVal::as_bin).unwrap();
    let parsed = parse_record(raw).expect("parse_record");
    let g1 = find_by_key("tool-g1").unwrap();
    assert_eq!(parsed.product_id, 0x1104);
    assert_eq!(parsed.manifest_digest, g1.digest);

    // 5. INA219 (0x45) optional `core.ibat_ma` telemetry + graceful ADC fallback.
    assert_eq!(t.control_cmd("ina219 1 11880 2450").unwrap(), "ok");
    sleep_with_keepalive(&mut t, &mut seq, Duration::from_millis(160));
    seq += 1;
    t.send_frame(&msg::list_ports(seq)).unwrap();
    let ina_fr = wait_for(&mut t, Duration::from_secs(1), &mut seq, |f| {
        f.kind() == Some(MsgType::Ports)
    })
    .expect("PORTS with INA219");
    let core_ina = ina_fr.payload.get("core").expect("core map");
    let vbat = core_ina.get("vbat").and_then(MpVal::as_f64).unwrap();
    let ibat = core_ina.get("ibat_ma").and_then(MpVal::as_i64);
    assert!((vbat - 11.88).abs() < 0.08, "unexpected INA219 vbat={vbat}");
    let ibat_val = ibat.expect("expected optional core.ibat_ma when INA219 online");
    assert!(
        (ibat_val - 2450).abs() <= 10,
        "unexpected quantized ibat_ma={ibat_val}"
    );

    assert_eq!(t.control_cmd("ina219 0").unwrap(), "ok");
    sleep_with_keepalive(&mut t, &mut seq, Duration::from_millis(160));
    seq += 1;
    t.send_frame(&msg::list_ports(seq)).unwrap();
    let adc_fr = wait_for(&mut t, Duration::from_secs(1), &mut seq, |f| {
        f.kind() == Some(MsgType::Ports)
    })
    .expect("PORTS after INA219 fallback");
    assert!(
        adc_fr
            .payload
            .get("core")
            .and_then(|c| c.get("ibat_ma"))
            .is_none(),
        "expected core.ibat_ma omitted after INA219 NACK"
    );

    // 6. E-STOP + release + PORT_CTRL resume + confirm button + staggered rearm_ports (~220 ms).
    assert_eq!(t.control_cmd("estop 1").unwrap(), "ok");
    thread::sleep(Duration::from_millis(40));
    let st_estop = t.control_cmd("state").unwrap();
    assert!(st_estop.contains("safe=2"), "state={st_estop}");
    assert!(st_estop.contains("out=000000"), "state={st_estop}");
    assert_eq!(t.control_cmd("estop 0").unwrap(), "ok");

    seq += 1;
    t.send_frame(&msg::ping(seq, 500)).unwrap();
    seq += 1;
    t.send_frame(&msg::port_ctrl_resume(seq)).unwrap();
    thread::sleep(Duration::from_millis(30));
    assert_eq!(t.control_cmd("confirm").unwrap(), "ok");

    // Confirm hold (120 ms) + staggered 6-port rearm (~220 ms) completes well inside 2 s.
    let resumed = wait_for(&mut t, Duration::from_secs(2), &mut seq, |f| {
        f.kind() == Some(MsgType::PortCtrl)
            && f.payload.get("op").and_then(MpVal::as_str) == Some("resume")
            && f.payload.get("code").and_then(MpVal::as_i64) == Some(0)
    });
    assert!(
        resumed.is_some(),
        "expected resume ack after confirm release and staggered rearm"
    );
    let st_resumed = t.control_cmd("state").unwrap();
    assert!(st_resumed.contains("safe=0"), "state={st_resumed}");
    assert!(
        st_resumed.contains("ports=ready,ready,ready,ready,ready,ready"),
        "state={st_resumed}"
    );
    assert!(st_resumed.contains("out=111111"), "state={st_resumed}");
    assert_eq!(t.frame_errors(), 0);
    drop(t);

    // 7. End-to-end Controller + SubprocessTransport ingesting live INA219 `core.ibat_ma`.
    let mut t2 = SubprocessTransport::spawn(Path::new(&bin)).expect("spawn core_host #2");
    assert_eq!(t2.control_cmd("ina219 1 12120 1850").unwrap(), "ok");
    thread::sleep(Duration::from_millis(160));
    let mut ctrl = Controller::new(Box::new(t2), SafetyLimits::default(), 200);
    ctrl.connect().expect("Controller connect to core_host");
    let snap = ctrl.snapshot();
    let ma = snap
        .ibat_ma
        .expect("Controller did not observe INA219 core.ibat_ma from live core_host");
    assert!(
        (ma - 1850).abs() <= 10,
        "unexpected Controller ibat_ma={ma}"
    );
    assert!(
        (snap.vbat_v - 12.12).abs() < 0.08,
        "unexpected Controller vbat={}",
        snap.vbat_v
    );
}

// ---- The whole pilot on the real firmware logic

/// The firmware behind a line like the serial one: the test presses its buttons and spoils its
/// servos, and the pilot sees nothing but frames.
#[derive(Clone)]
struct Core(Arc<Mutex<Line>>);

struct Line {
    fw: SubprocessTransport,
    moves_sent: usize,
}

impl Transport for Core {
    fn name(&self) -> &str {
        "h-core-host"
    }

    fn is_simulation(&self) -> bool {
        false
    }

    fn send_frame(&mut self, frame: &Frame) -> Result<(), TransportError> {
        let mut line = self.0.lock().unwrap();
        if frame.payload.get("action").and_then(MpVal::as_str) == Some("move_joints") {
            line.moves_sent += 1;
        }
        line.fw.send_frame(frame)
    }

    fn poll_frames(&mut self) -> Result<Vec<Frame>, TransportError> {
        self.0.lock().unwrap().fw.poll_frames()
    }
}

/// Bus of the right arm; its joints s1 to s5 are the servos 1 to 5.
const RIGHT_BUS: u8 = 1;
/// A move from the start pose to here takes about 3 s at 45 deg/s.
const GOAL: [f64; 5] = [35.0, -8.0, 70.0, -15.0, 0.0];
/// Largest joint error with which the firmware reports a move as done, and one step of a servo.
const THERE_DEG: f64 = 5.1;

impl Core {
    /// Start the firmware with a complete robot.
    fn boot() -> Self {
        let bin = resolve_core_host_bin();
        let fw = SubprocessTransport::spawn(Path::new(&bin)).expect("spawn core_host");
        let core = Self(Arc::new(Mutex::new(Line { fw, moves_sent: 0 })));
        let modules = [
            "head-h1a", "arm-h1a", "arm-h1a", "base-h1a", "hand-p1", "hand-p1",
        ];
        for (port, key) in modules.into_iter().enumerate() {
            core.attach(port, key);
        }
        until("six modules are ready", 5.0, || {
            core.cmd("state")
                .contains("ports=ready,ready,ready,ready,ready,ready")
        });
        core
    }

    fn attach(&self, port: usize, key: &str) {
        let hex = SimTransport::eeprom_hex(key, 4242).unwrap();
        self.ok(&format!("attach {port} {key} {hex}"));
    }

    /// Each time makes three events, which the firmware keeps while no pilot is connected.
    fn replug_hand(&self, times: usize) {
        for _ in 0..times {
            self.ok("detach 4");
            until("the hand is off", 1.0, || {
                self.cmd("state").contains("ready,ready,ready,ready,empty")
            });
            self.attach(4, "hand-p1");
            until("the hand is on", 5.0, || {
                self.cmd("state").contains("ready,ready,ready,ready,ready")
            });
        }
    }

    fn cmd(&self, cmd: &str) -> String {
        self.0.lock().unwrap().fw.control_cmd(cmd).expect(cmd)
    }

    fn ok(&self, cmd: &str) {
        assert_eq!(self.cmd(cmd), "ok", "{cmd}");
    }

    fn start_pilot(&self) -> PilotRuntime {
        let c = Controller::new(Box::new(self.clone()), SafetyLimits::default(), 200);
        PilotRuntime::spawn(c).expect("connect")
    }

    fn armed(&self) -> (PilotRuntime, PilotHandle) {
        let rt = self.start_pilot();
        let h = rt.handle();
        let out = h.call(ControlCommand::Arm);
        assert!(out.ok, "{out:?}");
        (rt, h)
    }

    fn moves_sent(&self) -> usize {
        self.0.lock().unwrap().moves_sent
    }

    /// Where the servos of the right arm really are, from their own registers.
    fn right_arm_deg(&self) -> [f64; 5] {
        std::array::from_fn(|k| {
            let steps = self.cmd(&format!("reg {RIGHT_BUS} {} 56", k + 1));
            (steps.parse::<f64>().unwrap() - 2048.0) * 360.0 / 4096.0
        })
    }

    /// Resume the way it is meant to be: someone presses the confirm button on the robot.
    fn resume(&self, h: &PilotHandle) -> CommandOutcome {
        let answer = h.submit(ControlCommand::Resume { confirmed: true });
        thread::sleep(Duration::from_millis(300));
        assert!(h.snapshot().resume_pending, "waits for the button");
        self.ok("confirm");
        answer.recv_timeout(Duration::from_secs(10)).unwrap()
    }
}

fn until(what: &str, timeout_s: f64, mut cond: impl FnMut() -> bool) {
    let t0 = Instant::now();
    while !cond() {
        assert!(t0.elapsed().as_secs_f64() < timeout_s, "never: {what}");
        thread::sleep(Duration::from_millis(5));
    }
}

fn move_right(h: &PilotHandle, q_deg: [f64; 5]) -> CommandOutcome {
    h.call(ControlCommand::MoveArmJoints {
        side: Side::Right,
        q_deg,
        speed_deg_s: 45.0,
    })
}

fn largest_error(a: [f64; 5], b: [f64; 5]) -> f64 {
    (0..5).fold(0.0, |m, k| f64::max(m, (a[k] - b[k]).abs()))
}

fn is_fault(h: &PilotHandle) -> bool {
    h.snapshot().safety_state == SafetyStateName::Fault
}

/// Reported angles against the servo registers, all the way through a move.
#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn position_and_arrival_are_those_of_the_servos() {
    let core = Core::boot();
    let (_rt, h) = core.armed();
    let out = move_right(&h, GOAL);
    assert!(out.ok, "{out:?}");
    let t0 = Instant::now();
    loop {
        let arm = h.snapshot().right_arm;
        let real = core.right_arm_deg();
        let reported = arm.q_deg.expect("a current reading");
        // The fastest joint makes 84 deg/s, and a reading may be 0.1 s old.
        let off = largest_error(reported, real);
        assert!(off < 15.0, "reported {reported:?}, but it is at {real:?}");
        if arm.target_reached {
            assert!(largest_error(real, GOAL) < THERE_DEG, "it is at {real:?}");
            break;
        }
        assert!(t0.elapsed() < Duration::from_secs(8), "{arm:?}");
        thread::sleep(Duration::from_millis(10));
    }
    assert!(t0.elapsed() > Duration::from_secs(2), "{:?}", t0.elapsed());
    assert_eq!(core.moves_sent(), 1);
    assert_eq!(h.snapshot().safety_state, SafetyStateName::Armed);
}

/// One servo gets too hot on the way, and stays too hot for a while.
#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn overheating_on_the_way_is_a_fault_and_not_an_arrival() {
    let core = Core::boot();
    let (_rt, h) = core.armed();
    assert!(move_right(&h, GOAL).ok);
    thread::sleep(Duration::from_millis(1200));
    core.ok(&format!("heat {RIGHT_BUS} 3 95"));
    until("the overheating is a fault", 2.0, || is_fault(&h));
    thread::sleep(Duration::from_secs(1));
    let snap = h.snapshot();
    let real = core.right_arm_deg();
    assert!(largest_error(real, GOAL) > 20.0, "it stopped at {real:?}");
    assert!(largest_error(snap.right_arm.q_deg.unwrap(), real) < 1.0);
    assert!(!snap.right_arm.target_reached && !snap.right_arm.moving);
    let why = &snap.safety_reason;
    assert!(why.contains("temp_s3") && why.contains("E_LIMIT"), "{why}");
    assert_eq!(move_right(&h, GOAL).code, "E_SAFE_STOP");

    // Still hot: the firmware refuses the next move, which is a fault again.
    let out = core.resume(&h);
    assert!(out.ok, "{out:?}");
    assert!(move_right(&h, GOAL).ok);
    until("the refusal is a fault", 2.0, || is_fault(&h));
    let why = h.snapshot().safety_reason;
    assert!(why.contains("refused move_joints on right_arm"), "{why}");

    core.ok(&format!("heat {RIGHT_BUS} 3 40"));
    thread::sleep(Duration::from_millis(500));
    assert!(core.resume(&h).ok);
    assert!(move_right(&h, GOAL).ok);
    until("the arm arrives", 8.0, || {
        h.snapshot().right_arm.target_reached
    });
}

/// A joint that something holds back: the planned curve ends, but the arm is not there.
#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn a_blocked_joint_is_not_an_arrival() {
    let core = Core::boot();
    let (_rt, h) = core.armed();
    core.ok(&format!("servostuck {RIGHT_BUS} 3 1"));
    assert!(move_right(&h, GOAL).ok);
    until("the missing arrival is a fault", 8.0, || {
        assert!(!h.snapshot().right_arm.target_reached);
        is_fault(&h)
    });
    let snap = h.snapshot();
    let why = &snap.safety_reason;
    assert!(why.contains("E_BLOCKED") && why.contains("s3"), "{why}");
    let reported = snap.right_arm.q_deg.unwrap();
    assert!(reported[2].abs() < 1.0, "s3 has not moved: {reported:?}");
}

#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn a_dead_servo_is_a_fault_and_its_arm_has_no_position() {
    let core = Core::boot();
    let (_rt, h) = core.armed();
    assert!(move_right(&h, GOAL).ok);
    thread::sleep(Duration::from_millis(1200));
    core.ok(&format!("servodead {RIGHT_BUS} 3 1"));
    until("the lost servo is a fault", 2.0, || is_fault(&h));
    thread::sleep(Duration::from_millis(500));
    let snap = h.snapshot();
    let arm = snap.right_arm;
    assert_eq!((arm.feedback, arm.q_deg), (Feedback::Stale, None));
    assert!(!arm.target_reached && !arm.moving);
    let why = &snap.safety_reason;
    assert!(why.contains("E_BUS") && why.contains("servo_lost"), "{why}");

    // It answers again: there is a position again, but nothing is armed by itself.
    core.ok(&format!("servodead {RIGHT_BUS} 3 0"));
    until("the arm has a position again", 3.0, || {
        h.snapshot().right_arm.q_deg.is_some()
    });
    assert!(largest_error(h.snapshot().right_arm.q_deg.unwrap(), core.right_arm_deg()) < 1.0);
    assert!(is_fault(&h));
    assert!(core.resume(&h).ok);
    assert!(move_right(&h, GOAL).ok);
    until("the arm arrives", 8.0, || {
        h.snapshot().right_arm.target_reached
    });
}

/// The event is replayed when the pilot connects. If the firmware has too many to keep, it drops
/// that one, and only the port list still names the servo.
#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn a_servo_lost_before_the_session_leaves_no_position() {
    for replugs in [0, 6] {
        let core = Core::boot();
        core.replug_hand(replugs);
        // It does not answer, and somebody has moved its joint.
        core.ok(&format!("servostuck {RIGHT_BUS} 3 1"));
        core.ok(&format!("servodead {RIGHT_BUS} 3 1"));
        core.ok(&format!("servopos {RIGHT_BUS} 3 2448"));
        thread::sleep(Duration::from_millis(1000));

        let (_rt, h) = core.armed();
        thread::sleep(Duration::from_millis(500));
        let snap = h.snapshot();
        let arm = snap.right_arm;
        assert_eq!(
            (arm.feedback, arm.q_deg),
            (Feedback::Stale, None),
            "after {replugs} replugs; s3 is at {:.0} deg",
            core.right_arm_deg()[2]
        );
        assert_eq!(snap.left_arm.feedback, Feedback::Fresh);
        assert_eq!(move_right(&h, GOAL).code, "E_NOT_READY");
        assert_eq!(core.moves_sent(), 0);

        core.ok(&format!("servostuck {RIGHT_BUS} 3 0"));
        core.ok(&format!("servodead {RIGHT_BUS} 3 0"));
        until("the arm has a position again", 3.0, || {
            h.snapshot().right_arm.q_deg.is_some()
        });
        assert!(move_right(&h, GOAL).ok);
        until("the arm arrives", 8.0, || {
            h.snapshot().right_arm.target_reached
        });
    }
}

/// The firmware keeps 16 events. Here the last one that fits says that a servo is lost, and the one
/// that says it is back is dropped.
#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn a_servo_that_came_back_before_the_session_counts() {
    let core = Core::boot(); // 6 events
    core.replug_hand(3);
    for dead in [1, 0] {
        core.ok(&format!("servodead {RIGHT_BUS} 3 {dead}"));
        thread::sleep(Duration::from_millis(1000));
    }
    let (_rt, h) = core.armed();
    until("the arm has a position", 0.5, || {
        h.snapshot().right_arm.q_deg.is_some()
    });
    assert!(move_right(&h, GOAL).ok);
}

/// The firmware does not report such a servo as back. It has read it before giving it power.
#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn a_servo_repaired_during_the_estop_is_read_again() {
    let core = Core::boot();
    let (_rt, h) = core.armed();
    core.ok(&format!("servodead {RIGHT_BUS} 3 1"));
    until("the lost servo is a fault", 2.0, || is_fault(&h));
    core.ok("estop 1");
    until("the E-STOP is seen", 1.0, || {
        h.snapshot().safety_state == SafetyStateName::EStopped
    });
    core.ok(&format!("servodead {RIGHT_BUS} 3 0"));
    core.ok("estop 0");
    let out = core.resume(&h);
    assert!(out.ok, "{out:?}");
    assert!(move_right(&h, GOAL).ok);
    until("the arm arrives", 8.0, || {
        h.snapshot().right_arm.target_reached
    });
}

/// A wheel servo that is lost while it turns goes on turning, so the firmware cuts its power.
#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn a_wheel_lost_while_driving_switches_the_base_off() {
    let core = Core::boot();
    let (_rt, h) = core.armed();
    let drive = || {
        h.call(ControlCommand::DriveBase {
            vx_mm_s: 0.0,
            vy_mm_s: 60.0,
            wz_deg_s: 0.0,
            ttl_ms: 500,
        })
    };
    let t0 = Instant::now();
    let mut dead = false;
    until("the lost wheel is a fault", 5.0, || {
        if t0.elapsed() > Duration::from_millis(600) && !dead {
            core.ok("servodead 3 11 1");
            dead = true;
        }
        let _ = drive();
        is_fault(&h)
    });
    until("the port is switched off", 1.0, || {
        h.snapshot().ports[3].state == "fault"
    });
    let snap = h.snapshot();
    assert_eq!(snap.base.feedback, Feedback::Unknown);
    assert!(snap.safety_reason.contains("servo_lost on base"));

    // The rest of the robot can be armed again, the base stays off.
    assert!(core.resume(&h).ok);
    assert_eq!(drive().code, "E_NOT_READY");
    assert!(move_right(&h, GOAL).ok);
}

/// Nobody presses the button, then someone does. Meanwhile the arm has sunk without power.
#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn resume_needs_the_confirm_button() {
    let core = Core::boot();
    let (_rt, h) = core.armed();
    core.ok("estop 1");
    until("the E-STOP is seen", 1.0, || {
        h.snapshot().safety_state == SafetyStateName::EStopped
    });
    // s1 sinks by 45 deg (512 of 4096 steps). The firmware still answers with the old angle.
    core.ok(&format!("servopos {RIGHT_BUS} 1 2560"));
    thread::sleep(Duration::from_millis(500));
    let arm = h.snapshot().right_arm;
    assert_eq!((arm.feedback, arm.q_deg), (Feedback::Stale, None));
    let out = h.call(ControlCommand::Resume { confirmed: true });
    assert_eq!((out.ok, out.code.as_str()), (false, "E_SAFE_STOP"));

    core.ok("estop 0");
    let t0 = Instant::now();
    let out = h.call(ControlCommand::Resume { confirmed: true });
    assert_eq!((out.ok, out.code.as_str()), (false, "E_CONFIRM"));
    assert!(t0.elapsed() > Duration::from_secs(9), "{:?}", t0.elapsed());
    assert_eq!(h.snapshot().safety_state, SafetyStateName::EStopped);
    assert!(core.cmd("state").contains("safe=2"));
    assert!(!move_right(&h, GOAL).ok);

    let out = core.resume(&h);
    assert!(out.ok, "{out:?}");
    let snap = h.snapshot();
    assert_eq!(snap.safety_state, SafetyStateName::Armed);
    let reported = snap.right_arm.q_deg.unwrap();
    assert!((reported[0] - 45.0).abs() < 1.0, "{reported:?}");
    assert!(core.cmd("state").contains("safe=0"));
    assert!(move_right(&h, GOAL).ok);
    until("the arm arrives", 8.0, || {
        h.snapshot().right_arm.target_reached
    });
}

/// The firmware powers the other ports and calls that a success. For the pilot it is a fault.
#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn a_servo_that_is_silent_after_the_estop_is_reported() {
    let core = Core::boot();
    let (_rt, h) = core.armed();
    core.ok("estop 1");
    until("the E-STOP is seen", 1.0, || {
        h.snapshot().safety_state == SafetyStateName::EStopped
    });
    core.ok(&format!("servodead {RIGHT_BUS} 3 1"));
    core.ok("estop 0");
    let out = core.resume(&h);
    assert_eq!((out.ok, out.code.as_str()), (false, "E_SAFE_STOP"));
    assert!(out.message.contains("servo_lost on right_arm"), "{out:?}");
    until("the port is switched off", 2.0, || {
        h.snapshot().ports[1].state == "fault"
    });
    let snap = h.snapshot();
    assert_ne!(snap.safety_state, SafetyStateName::Armed);
    assert_eq!(snap.right_arm.feedback, Feedback::Unknown);
    until("the other arm is read again", 2.0, || {
        h.snapshot().left_arm.feedback == Feedback::Fresh
    });
}

#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn a_dead_core_is_a_lost_link() {
    let core = Core::boot();
    let (_rt, h) = core.armed();
    assert!(move_right(&h, GOAL).ok);
    thread::sleep(Duration::from_millis(500));
    let _ = core.0.lock().unwrap().fw.control_cmd("quit");
    until("the lost link is a fault", 1.0, || is_fault(&h));
    let snap = h.snapshot();
    assert!(snap.link_error.is_some(), "{}", snap.safety_reason);
    assert!(!snap.right_arm.moving);
    until("the last reading runs out", 1.0, || {
        h.snapshot().right_arm.q_deg.is_none()
    });
    assert_eq!(move_right(&h, GOAL).code, "E_LINK");
    assert_eq!(
        h.call(ControlCommand::Resume { confirmed: true }).code,
        "E_LINK"
    );
}

/// The firmware tells a new pilot about the outage before it. That is no fault of the new session.
#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn a_new_pilot_stops_the_old_move_and_ignores_the_old_outage() {
    let core = Core::boot();
    let (rt, h) = core.armed();
    assert!(move_right(&h, GOAL).ok);
    thread::sleep(Duration::from_millis(700));
    // Started again at once: the arm must not go on with a move that nobody follows any more.
    drop(rt);
    let rt = core.start_pilot();
    let stopped = core.right_arm_deg();
    thread::sleep(Duration::from_millis(800));
    let now = core.right_arm_deg();
    assert!(
        largest_error(now, stopped) < 3.0,
        "{stopped:?} -> {now:?}: still moving"
    );
    assert!(largest_error(now, GOAL) > 20.0);

    // And started again after the core has given up on the old one.
    drop(rt);
    thread::sleep(Duration::from_millis(1500));
    assert!(core.cmd("state").contains("safe=1"));
    let (_rt, h) = core.armed();
    thread::sleep(Duration::from_millis(500));
    let snap = h.snapshot();
    assert_eq!(
        snap.safety_state,
        SafetyStateName::Armed,
        "{}",
        snap.safety_reason
    );
}
