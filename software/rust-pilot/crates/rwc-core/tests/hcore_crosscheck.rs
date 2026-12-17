//! Optional integration cross-check against a compiled `firmware/h-core` `core_host` binary.
//!
//! Run with:
//! `RWC_HCORE_BIN=/path/to/core_host cargo test -p rwc-core --test hcore_crosscheck -- --ignored`

#![forbid(unsafe_code)]

use std::path::Path;
use std::thread;
use std::time::{Duration, Instant};

use rwc_core::{SimTransport, SubprocessTransport, Transport};
use rwc_proto::{find_by_key, msg, parse_record, MpVal, MsgType};

fn wait_for<F: Fn(&rwc_proto::Frame) -> bool>(
    t: &mut SubprocessTransport,
    timeout: Duration,
    pred: F,
) -> Option<rwc_proto::Frame> {
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline {
        for fr in t.poll_frames().expect("poll_frames") {
            if pred(&fr) {
                return Some(fr);
            }
        }
        thread::sleep(Duration::from_millis(5));
    }
    None
}

#[test]
#[ignore = "requires compiled h-core core_host binary in RWC_HCORE_BIN"]
fn cross_check_real_hcore_host_main() {
    let bin = std::env::var("RWC_HCORE_BIN").expect("RWC_HCORE_BIN must be set");
    let mut t = SubprocessTransport::spawn(Path::new(&bin)).expect("spawn core_host");

    // 1. HELLO / HELLO_ACK
    t.send_frame(&msg::hello(1, "rwc-pilot-test", "0.1.0"))
        .expect("send HELLO");
    let ack = wait_for(&mut t, Duration::from_secs(2), |f| {
        f.kind() == Some(MsgType::HelloAck)
    })
    .expect("HELLO_ACK");
    assert_eq!(
        ack.payload.get("version").and_then(MpVal::as_str),
        Some("2.1")
    );
    assert_eq!(ack.payload.get("ports").and_then(MpVal::as_i64), Some(6));

    // 2. PING / PONG
    t.send_frame(&msg::ping(2, 999_111)).expect("send PING");
    let pong = wait_for(&mut t, Duration::from_secs(1), |f| {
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
    let mut seq = 10u16;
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
    let ports_fr = wait_for(&mut t, Duration::from_secs(1), |f| {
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
    let id_fr = wait_for(&mut t, Duration::from_secs(1), |f| {
        f.kind() == Some(MsgType::Identity)
    })
    .expect("IDENTITY");
    let raw = id_fr.payload.get("raw").and_then(MpVal::as_bin).unwrap();
    let parsed = parse_record(raw).expect("parse_record");
    let g1 = find_by_key("tool-g1").unwrap();
    assert_eq!(parsed.product_id, 0x1104);
    assert_eq!(parsed.manifest_digest, g1.digest);

    // 5. E-STOP + release + PORT_CTRL resume + physical confirm button simulation.
    assert_eq!(t.control_cmd("estop 1").unwrap(), "ok");
    thread::sleep(Duration::from_millis(40));
    assert!(t.control_cmd("state").unwrap().contains("safe=2"));
    assert_eq!(t.control_cmd("estop 0").unwrap(), "ok");
    seq += 1;
    t.send_frame(&msg::port_ctrl_resume(seq)).unwrap();
    thread::sleep(Duration::from_millis(30));
    assert_eq!(t.control_cmd("confirm").unwrap(), "ok");
    // core_host holds confirm button for 120 ms; firmware acts on release edge.
    let resumed = wait_for(&mut t, Duration::from_secs(1), |f| {
        f.kind() == Some(MsgType::PortCtrl)
            && f.payload.get("op").and_then(MpVal::as_str) == Some("resume")
            && f.payload.get("code").and_then(MpVal::as_i64) == Some(0)
    });
    assert!(
        resumed.is_some(),
        "expected resume ack after confirm release"
    );
    assert_eq!(t.frame_errors(), 0);
}
