//! Typed message builders matching `h-core` and `rwc_h1a/core_client.py`.

use crate::frame::{Frame, MsgType, MAX_FRAME, SUPPORTED_VERSIONS};
use crate::mpack::MpVal;

pub fn hello(seq: u16, host_name: &str, host_version: &str) -> Frame {
    let versions = SUPPORTED_VERSIONS
        .iter()
        .copied()
        .map(MpVal::from)
        .collect();
    Frame::new(
        MsgType::Hello,
        seq,
        0,
        0,
        MpVal::map([
            ("versions", MpVal::Arr(versions)),
            ("max_frame", MpVal::from(MAX_FRAME)),
            (
                "host",
                MpVal::map([
                    ("name", MpVal::from(host_name)),
                    ("version", MpVal::from(host_version)),
                ]),
            ),
        ]),
    )
}

pub fn ping(seq: u16, t_host_us: u64) -> Frame {
    Frame::new(
        MsgType::Ping,
        seq,
        0,
        0,
        MpVal::map([("t_host_us", MpVal::from(t_host_us))]),
    )
}

pub fn list_ports(seq: u16) -> Frame {
    Frame::new(MsgType::ListPorts, seq, 0, 0, MpVal::empty_map())
}

pub fn get_identity(seq: u16, port: u8) -> Frame {
    Frame::new(
        MsgType::GetIdentity,
        seq,
        0,
        0,
        MpVal::map([("port", MpVal::from(port))]),
    )
}

pub fn read_props(seq: u16, port: u8, props: &[&str], caller: &str) -> Frame {
    Frame::new(
        MsgType::Read,
        seq,
        0,
        0,
        MpVal::map([
            ("port", MpVal::from(port)),
            (
                "props",
                MpVal::Arr(props.iter().copied().map(MpVal::from).collect()),
            ),
            ("caller", MpVal::from(caller)),
        ]),
    )
}

pub fn invoke(
    seq: u16,
    port: u8,
    action: &str,
    args: MpVal,
    caller: &str,
    call_id: &str,
    deadline_ms: Option<u32>,
) -> Frame {
    let mut entries = vec![
        (MpVal::from("port"), MpVal::from(port)),
        (MpVal::from("action"), MpVal::from(action)),
        (MpVal::from("args"), args),
        (MpVal::from("caller"), MpVal::from(caller)),
        (MpVal::from("call_id"), MpVal::from(call_id)),
    ];
    if let Some(dl) = deadline_ms {
        entries.push((MpVal::from("deadline_ms"), MpVal::from(dl)));
    }
    Frame::new(MsgType::Invoke, seq, 0, 0, MpVal::Map(entries))
}

pub fn stop_all(seq: u16, caller: &str) -> Frame {
    Frame::new(
        MsgType::StopAll,
        seq,
        0,
        0,
        MpVal::map([("caller", MpVal::from(caller))]),
    )
}

pub fn subscribe(seq: u16, port: u8, props: &[&str], rate_hz: f64, caller: &str) -> Frame {
    Frame::new(
        MsgType::Subscribe,
        seq,
        0,
        0,
        MpVal::map([
            ("port", MpVal::from(port)),
            (
                "props",
                MpVal::Arr(props.iter().copied().map(MpVal::from).collect()),
            ),
            ("rate_hz", MpVal::from(rate_hz)),
            ("caller", MpVal::from(caller)),
        ]),
    )
}

pub fn unsubscribe(seq: u16, sub_id: u16) -> Frame {
    Frame::new(
        MsgType::Unsubscribe,
        seq,
        0,
        0,
        MpVal::map([("sub_id", MpVal::from(sub_id))]),
    )
}

pub fn port_ctrl_resume(seq: u16) -> Frame {
    Frame::new(
        MsgType::PortCtrl,
        seq,
        0,
        0,
        MpVal::map([
            ("op", MpVal::from("resume")),
            ("port", MpVal::from(-1i32)),
            ("caller", MpVal::from("human")),
        ]),
    )
}

pub fn port_ctrl_set_host_timeout(seq: u16, seconds: f64) -> Frame {
    Frame::new(
        MsgType::PortCtrl,
        seq,
        0,
        0,
        MpVal::map([
            ("op", MpVal::from("set_host_timeout")),
            ("port", MpVal::from(-1i32)),
            ("caller", MpVal::from("human")),
            ("seconds", MpVal::from(seconds)),
        ]),
    )
}

pub fn limits_get(seq: u16, port: u8) -> Frame {
    Frame::new(
        MsgType::LimitsGet,
        seq,
        0,
        0,
        MpVal::map([("port", MpVal::from(port))]),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{cobs, frame_parse, ErrCode, MsgType};

    #[test]
    fn message_builders_roundtrip_wire() {
        let frames = [
            hello(1, "rwc-pilot", "0.1.0"),
            ping(2, 123_456),
            list_ports(3),
            get_identity(4, 1),
            read_props(5, 4, &["opening", "grip_force"], "human"),
            invoke(
                6,
                0,
                "look",
                MpVal::map([("yaw", MpVal::from(10.0))]),
                "agent",
                "call-6",
                Some(1000),
            ),
            stop_all(7, "agent"),
            subscribe(8, 3, &["vx"], 20.0, "human"),
            unsubscribe(9, 1),
            port_ctrl_resume(10),
            port_ctrl_set_host_timeout(11, 0.5),
            limits_get(12, 4),
        ];
        for fr in frames {
            let wire = fr.to_wire().unwrap();
            assert_eq!(*wire.last().unwrap(), 0x00);
            let raw = cobs::decode(&wire[..wire.len() - 1]).unwrap();
            let back = frame_parse(&raw).unwrap();
            assert_eq!(back, fr);
            assert!(MsgType::from_u8(back.msg_type).is_some());
        }
        assert_eq!(ErrCode::from_u8(20), Some(ErrCode::SafeStop));
        assert_eq!(ErrCode::SafeStop.name(), "E_SAFE_STOP");
    }
}
