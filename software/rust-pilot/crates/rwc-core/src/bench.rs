//! Host-simulation and protocol-loopback latency benchmark (`rwc-pilot --bench`).
//!
//! All measurements run on host simulation / protocol loopback without physical hardware.

use std::time::{Duration, Instant};

use rwc_proto::{cobs, frame_build_into, frame_parse, msg, MAX_WIRE, PROTO_VER};
use serde::{Deserialize, Serialize};

use crate::kin::Side;
use crate::loop_ctrl::{sleep_until_precise, Controller, JitterHistogram};
use crate::safety::SafetyLimits;
use crate::sim::SimTransport;
use crate::state::ControlCommand;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LatencySummary {
    pub samples: usize,
    pub p50_us: f64,
    pub p95_us: f64,
    pub p99_us: f64,
    pub max_us: f64,
    pub elapsed_ms: f64,
    pub ops_per_sec: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BenchReport {
    pub mode: String,
    pub target_hz: u32,
    pub tick_compute: LatencySummary,
    pub timer_wake_jitter: LatencySummary,
    pub wire_roundtrip: LatencySummary,
}

/// Run the full benchmark suite:
/// - `compute_ticks` unthrottled control ticks (safety + kinematics + interpolators + `SimTransport`)
/// - `paced_ticks` monotonic sleep/spin-yield ticks at `target_hz` (measuring wake jitter)
/// - `wire_ops` full COBS + CRC-32 + MessagePack `INVOKE` encode/decode round-trips
pub fn run_benchmark(
    compute_ticks: usize,
    paced_ticks: usize,
    wire_ops: usize,
    target_hz: u32,
) -> BenchReport {
    // 1. Unthrottled control-step compute benchmark.
    let mut ctrl = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        target_hz,
    );
    ctrl.connect().expect("sim connect");
    ctrl.handle_command(ControlCommand::Arm);
    let dt = 1.0 / f64::from(target_hz.clamp(50, 1000));
    let mut step_hist = JitterHistogram::new(compute_ticks.max(16));
    let t0 = Instant::now();
    for i in 0..compute_ticks {
        if i % 40 == 0 {
            let angle = 20.0 + ((i / 40) % 20) as f64;
            ctrl.handle_command(ControlCommand::MoveArmJoints {
                side: Side::Right,
                q_deg: [angle, -6.0, 40.0, -30.0, 0.0],
                speed_deg_s: 55.0,
            });
        }
        let ts = Instant::now();
        ctrl.step_once(dt).expect("sim tick");
        step_hist.record_us(ts.elapsed().as_secs_f64() * 1_000_000.0);
    }
    let step_elapsed = t0.elapsed().as_secs_f64();
    let sq = step_hist.quantiles();
    let tick_compute = LatencySummary {
        samples: compute_ticks,
        p50_us: sq.p50,
        p95_us: sq.p95,
        p99_us: sq.p99,
        max_us: sq.max,
        elapsed_ms: step_elapsed * 1000.0,
        ops_per_sec: compute_ticks as f64 / step_elapsed.max(1e-9),
    };

    // 2. Paced monotonic sleep/spin-yield timer wake jitter benchmark.
    let period = Duration::from_secs_f64(dt);
    let mut wake_hist = JitterHistogram::new(paced_ticks.max(16));
    let wt0 = Instant::now();
    let mut deadline = wt0 + period;
    for _ in 0..paced_ticks {
        sleep_until_precise(deadline);
        let woke = Instant::now();
        let jit = woke.saturating_duration_since(deadline).as_secs_f64() * 1_000_000.0;
        wake_hist.record_us(jit);
        ctrl.step_once(dt).expect("paced sim tick");
        deadline += period;
        if woke > deadline + period * 4 {
            deadline = woke + period;
        }
    }
    let wake_elapsed = wt0.elapsed().as_secs_f64();
    let wq = wake_hist.quantiles();
    let timer_wake_jitter = LatencySummary {
        samples: paced_ticks,
        p50_us: wq.p50,
        p95_us: wq.p95,
        p99_us: wq.p99,
        max_us: wq.max,
        elapsed_ms: wake_elapsed * 1000.0,
        ops_per_sec: paced_ticks as f64 / wake_elapsed.max(1e-9),
    };

    // 3. Wire encode + decode round-trip benchmark (full MessagePack + CRC-32 + COBS).
    let sample = msg::invoke(
        42,
        1,
        "move_joints",
        rwc_proto::MpVal::map([
            ("s1", rwc_proto::MpVal::from(45.0)),
            ("s2", rwc_proto::MpVal::from(-8.0)),
            ("s3", rwc_proto::MpVal::from(55.0)),
            ("s4", rwc_proto::MpVal::from(-20.0)),
            ("s5", rwc_proto::MpVal::from(0.0)),
            ("speed", rwc_proto::MpVal::from(50.0)),
            ("duration_ms", rwc_proto::MpVal::from(200.0)),
        ]),
        "agent",
        "call-42",
        None,
    );
    let mut wire_buf = [0u8; MAX_WIRE];
    let mut raw_buf = [0u8; rwc_proto::MAX_FRAME + 8];
    let mut mp_buf = Vec::with_capacity(256);
    let mut wire_hist = JitterHistogram::new(wire_ops.clamp(16, 100_000));
    let mut checksum_acc = 0u64;
    let ft0 = Instant::now();
    for i in 0..wire_ops {
        let ts = Instant::now();
        mp_buf.clear();
        rwc_proto::pack_into(&sample.payload, &mut mp_buf).expect("pack");
        let wlen = frame_build_into(
            PROTO_VER,
            sample.msg_type,
            sample.flags,
            (i & 0xFFFF) as u16,
            0,
            &mp_buf,
            &mut wire_buf,
        )
        .expect("frame_build_into");
        let rlen = cobs::decode_into(&wire_buf[..wlen - 1], &mut raw_buf).expect("cobs_decode");
        let parsed = frame_parse(&raw_buf[..rlen]).expect("frame_parse");
        checksum_acc = checksum_acc.wrapping_add(u64::from(parsed.seq));
        wire_hist.record_us(ts.elapsed().as_secs_f64() * 1_000_000.0);
    }
    let wire_elapsed = ft0.elapsed().as_secs_f64();
    std::hint::black_box(checksum_acc);
    let fq = wire_hist.quantiles();
    let wire_roundtrip = LatencySummary {
        samples: wire_ops,
        p50_us: fq.p50,
        p95_us: fq.p95,
        p99_us: fq.p99,
        max_us: fq.max,
        elapsed_ms: wire_elapsed * 1000.0,
        ops_per_sec: wire_ops as f64 / wire_elapsed.max(1e-9),
    };

    BenchReport {
        mode: "host-simulation / protocol-loopback (no physical hardware)".to_owned(),
        target_hz,
        tick_compute,
        timer_wake_jitter,
        wire_roundtrip,
    }
}

pub fn format_report(r: &BenchReport) -> String {
    format!(
        "rwc-pilot benchmark — {}\n\
         target_hz: {} Hz\n\
         \n\
         | Benchmark | Samples | p50 (us) | p95 (us) | p99 (us) | max (us) | Throughput |\n\
         |---|---:|---:|---:|---:|---:|---:|\n\
         | control_tick_compute | {} | {:.2} | {:.2} | {:.2} | {:.2} | {:.0} ticks/s |\n\
         | timer_wake_jitter ({} Hz) | {} | {:.2} | {:.2} | {:.2} | {:.2} | {:.1} Hz |\n\
         | wire_encode_decode | {} | {:.2} | {:.2} | {:.2} | {:.2} | {:.0} ops/s |\n",
        r.mode,
        r.target_hz,
        r.tick_compute.samples,
        r.tick_compute.p50_us,
        r.tick_compute.p95_us,
        r.tick_compute.p99_us,
        r.tick_compute.max_us,
        r.tick_compute.ops_per_sec,
        r.target_hz,
        r.timer_wake_jitter.samples,
        r.timer_wake_jitter.p50_us,
        r.timer_wake_jitter.p95_us,
        r.timer_wake_jitter.p99_us,
        r.timer_wake_jitter.max_us,
        r.timer_wake_jitter.ops_per_sec,
        r.wire_roundtrip.samples,
        r.wire_roundtrip.p50_us,
        r.wire_roundtrip.p95_us,
        r.wire_roundtrip.p99_us,
        r.wire_roundtrip.max_us,
        r.wire_roundtrip.ops_per_sec,
    )
}
