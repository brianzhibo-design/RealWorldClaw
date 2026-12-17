//! RWC-H1A kinematics matching `software/humanoid-a/rwc_h1a/kin.py`.
//!
//! Robot coordinate frame (mm, degrees): origin on floor directly below base center;
//! `+x` right, `+y` forward, `+z` up.

use serde::{Deserialize, Serialize};

/// Right shoulder center `[x, y, z]` in mm (left shoulder negates `x`).
pub const SHOULDER: [f64; 3] = [176.0, 0.0, 605.0];
pub const L_UPPER: f64 = 95.0;
pub const L_FORE: f64 = 90.0;
pub const L_WRIST: f64 = 96.0;
pub const HEAD_PITCH_Z: f64 = 785.0;
pub const HEAD_CAM: [f64; 3] = [47.0, 46.0, -6.0];
pub const BASE_R: f64 = 194.0;
pub const WHEEL_R: f64 = 50.0;
/// Front-right, front-left, rear-left, rear-right wheel azimuth angles (deg).
pub const WHEEL_PHI: [f64; 4] = [45.0, 135.0, 225.0, 315.0];

pub const ARM_LIMITS: [(f64, f64); 5] = [
    (-20.0, 120.0),
    (-70.0, 5.0),
    (0.0, 105.0),
    (-90.0, 90.0),
    (-150.0, 150.0),
];
pub const NECK_YAW_LIMIT: (f64, f64) = (-90.0, 90.0);
pub const NECK_PITCH_LIMIT: (f64, f64) = (-35.0, 35.0);

pub const POSE_REST: [f64; 5] = [10.0, -6.0, 40.0, -40.0, 0.0];
pub const POSE_DOWN: [f64; 5] = [0.0, -6.0, 0.0, 0.0, 0.0];
pub const POSE_READY: [f64; 5] = [35.0, -8.0, 70.0, -15.0, 0.0];
pub const POSE_REACH: [f64; 5] = [62.0, -6.0, 28.0, 0.0, 0.0];
pub const POSE_TABLE: [f64; 5] = [100.0, -8.0, 20.0, -30.0, 0.0];
pub const POSE_HANDOVER: [f64; 5] = [70.0, -10.0, 40.0, -20.0, 0.0];
pub const POSE_HOLD: [f64; 5] = [90.0, 0.0, 0.0, 0.0, 0.0];
pub const POSE_WAVE: [f64; 5] = [110.0, -35.0, 60.0, 0.0, 0.0];

pub const MARGIN_MM: f64 = 10.0;
const TORSO_LO: [f64; 3] = [-114.0, -101.0, 360.0];
const TORSO_HI: [f64; 3] = [114.0, 74.0, 671.0];
const KEEP_OUT_CYL: &[(&str, f64, f64, f64)] = &[
    ("head", 101.0, 647.0, 846.0),
    ("base", 209.0, 0.0, 120.0),
    ("base", 179.0, 120.0, 140.0),
    ("base", 162.0, 140.0, 160.0),
    ("base", 145.0, 160.0, 180.0),
    ("base", 123.0, 180.0, 200.0),
    ("base", 66.0, 200.0, 240.0),
    ("spine", 33.0, 240.0, 380.0),
];
const LINK_RADIUS: [(&str, f64); 4] = [
    ("upper", 30.0),
    ("fore", 28.0),
    ("wrist", 30.0),
    ("tool", 45.0),
];

pub type Mat4 = [[f64; 4]; 4];

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Side {
    Left,
    Right,
}

impl Side {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Left => "left",
            Self::Right => "right",
        }
    }

    pub const fn shoulder_port(self) -> u8 {
        match self {
            Self::Right => 1,
            Self::Left => 2,
        }
    }

    pub const fn wrist_port(self) -> u8 {
        match self {
            Self::Right => 4,
            Self::Left => 5,
        }
    }
}

pub fn named_pose(name: &str) -> Option<[f64; 5]> {
    Some(match name {
        "rest" => POSE_REST,
        "down" => POSE_DOWN,
        "ready" => POSE_READY,
        "reach" => POSE_REACH,
        "table" => POSE_TABLE,
        "handover" => POSE_HANDOVER,
        "hold" => POSE_HOLD,
        "wave" => POSE_WAVE,
        _ => return None,
    })
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ArmChain {
    pub shoulder: [f64; 3],
    pub elbow: [f64; 3],
    pub wrist: [f64; 3],
    pub port: [f64; 3],
    pub tcp: [f64; 3],
    pub tool_z: [f64; 3],
    pub tool_x: [f64; 3],
    pub frame: Mat4,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct IkResult {
    pub q: [f64; 5],
    pub pos_err_mm: f64,
    pub ori_err_deg: f64,
}

fn mat_mul(a: &Mat4, b: &Mat4) -> Mat4 {
    let mut out = [[0.0; 4]; 4];
    for i in 0..4 {
        for j in 0..4 {
            out[i][j] =
                a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j] + a[i][3] * b[3][j];
        }
    }
    out
}

fn mat_ident() -> Mat4 {
    [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]
}

fn mat_trans(x: f64, y: f64, z: f64) -> Mat4 {
    let mut m = mat_ident();
    m[0][3] = x;
    m[1][3] = y;
    m[2][3] = z;
    m
}

fn rot_axis(axis: [f64; 3], deg: f64, origin: [f64; 3]) -> Mat4 {
    let n = norm3(axis);
    let (ux, uy, uz) = (axis[0] / n, axis[1] / n, axis[2] / n);
    let t = deg.to_radians();
    let (s, c) = t.sin_cos();
    let k = 1.0 - c;
    let r = [
        [c + ux * ux * k, ux * uy * k - uz * s, ux * uz * k + uy * s],
        [uy * ux * k + uz * s, c + uy * uy * k, uy * uz * k - ux * s],
        [uz * ux * k - uy * s, uz * uy * k + ux * s, c + uz * uz * k],
    ];
    let mut m = mat_ident();
    for i in 0..3 {
        for j in 0..3 {
            m[i][j] = r[i][j];
        }
        m[i][3] = origin[i] - (r[i][0] * origin[0] + r[i][1] * origin[1] + r[i][2] * origin[2]);
    }
    m
}

fn apply(m: &Mat4, p: [f64; 3]) -> [f64; 3] {
    [
        m[0][0] * p[0] + m[0][1] * p[1] + m[0][2] * p[2] + m[0][3],
        m[1][0] * p[0] + m[1][1] * p[1] + m[1][2] * p[2] + m[1][3],
        m[2][0] * p[0] + m[2][1] * p[1] + m[2][2] * p[2] + m[2][3],
    ]
}

fn col(m: &Mat4, j: usize) -> [f64; 3] {
    [m[0][j], m[1][j], m[2][j]]
}

#[inline]
pub fn sub3(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

#[inline]
pub fn norm3(a: [f64; 3]) -> f64 {
    (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]).sqrt()
}

/// Forward kinematics for the 5-DOF arm (`q` in semantic degrees, `tool_offset` in mm).
pub fn arm_chain(q: [f64; 5], side: Side, tool_offset: f64) -> ArmChain {
    let [sx, sy, sz] = SHOULDER;
    let ze = sz - L_UPPER;
    let zw = sz - L_UPPER - L_FORE;
    let zp = sz - L_UPPER - L_FORE - L_WRIST;

    let m1 = rot_axis([1.0, 0.0, 0.0], q[0], [0.0, sy, sz]);
    let m2 = mat_mul(&m1, &rot_axis([0.0, 1.0, 0.0], q[1], [sx, sy, sz]));
    let m3 = mat_mul(&m2, &rot_axis([1.0, 0.0, 0.0], q[2], [0.0, sy, ze]));
    let m4 = mat_mul(&m3, &rot_axis([1.0, 0.0, 0.0], q[3], [0.0, sy, zw]));
    let m5 = mat_mul(&m4, &rot_axis([0.0, 0.0, 1.0], q[4], [sx, sy, 0.0]));

    let port_base = [
        [1.0, 0.0, 0.0, sx],
        [0.0, -1.0, 0.0, sy],
        [0.0, 0.0, -1.0, zp],
        [0.0, 0.0, 0.0, 1.0],
    ];
    let port_m = mat_mul(&m5, &port_base);
    let tcp_m = mat_mul(&port_m, &mat_trans(0.0, 0.0, tool_offset));

    let mut chain = ArmChain {
        shoulder: [sx, sy, sz],
        elbow: apply(&m2, [sx, sy, ze]),
        wrist: apply(&m4, [sx, sy, zw]),
        port: apply(&port_m, [0.0, 0.0, 0.0]),
        tcp: apply(&tcp_m, [0.0, 0.0, 0.0]),
        tool_z: col(&tcp_m, 2),
        tool_x: col(&tcp_m, 0),
        frame: tcp_m,
    };

    if side == Side::Left {
        let mir = |p: [f64; 3]| [-p[0], p[1], p[2]];
        chain.shoulder = mir(chain.shoulder);
        chain.elbow = mir(chain.elbow);
        chain.wrist = mir(chain.wrist);
        chain.port = mir(chain.port);
        chain.tcp = mir(chain.tcp);
        chain.tool_z = mir(chain.tool_z);
        chain.tool_x = [chain.tool_x[0], -chain.tool_x[1], -chain.tool_x[2]];
        let s = [-1.0, 1.0, 1.0, 1.0];
        for i in 0..4 {
            for j in 0..4 {
                chain.frame[i][j] *= s[i] * s[j];
            }
        }
    }
    chain
}

pub fn clamp_q(q: [f64; 5]) -> [f64; 5] {
    let mut out = [0.0; 5];
    for i in 0..5 {
        out[i] = q[i].clamp(ARM_LIMITS[i].0, ARM_LIMITS[i].1);
    }
    out
}

pub fn within_limits(q: [f64; 5], tol: f64) -> bool {
    (0..5).all(|i| q[i] >= ARM_LIMITS[i].0 - tol && q[i] <= ARM_LIMITS[i].1 + tol)
}

pub fn clamp_neck(yaw: f64, pitch: f64) -> (f64, f64) {
    (
        yaw.clamp(NECK_YAW_LIMIT.0, NECK_YAW_LIMIT.1),
        pitch.clamp(NECK_PITCH_LIMIT.0, NECK_PITCH_LIMIT.1),
    )
}

pub fn tcp_radius(q: [f64; 5], side: Side, tool_offset: f64) -> f64 {
    let p = arm_chain(q, side, tool_offset).tcp;
    p[0].hypot(p[1])
}

fn solve5(mut a: [[f64; 5]; 5], mut b: [f64; 5]) -> Option<[f64; 5]> {
    for c in 0..5 {
        let mut pivot = c;
        let mut best = a[c][c].abs();
        for (r, row) in a.iter().enumerate().skip(c + 1) {
            if row[c].abs() > best {
                best = row[c].abs();
                pivot = r;
            }
        }
        if best < 1e-12 {
            return None;
        }
        if pivot != c {
            a.swap(c, pivot);
            b.swap(c, pivot);
        }
        let diag = a[c][c];
        for r in 0..5 {
            if r != c {
                let f = a[r][c] / diag;
                for k in c..5 {
                    a[r][k] -= f * a[c][k];
                }
                b[r] -= f * b[c];
            }
        }
    }
    let mut x = [0.0; 5];
    for i in 0..5 {
        x[i] = b[i] / a[i][i];
    }
    Some(x)
}

fn ik_err(
    q: [f64; 5],
    target: [f64; 3],
    side: Side,
    approach: Option<[f64; 3]>,
    tool_offset: f64,
    roll: Option<f64>,
) -> ([f64; 7], usize) {
    const W_DIR: f64 = 150.0;
    const W_ROLL: f64 = 0.3;
    let c = arm_chain(q, side, tool_offset);
    let dp = sub3(target, c.tcp);
    let mut e = [0.0; 7];
    e[0] = dp[0];
    e[1] = dp[1];
    e[2] = dp[2];
    let mut m = 3usize;
    if let Some(app) = approach {
        e[m] = W_DIR * (app[0] - c.tool_z[0]);
        e[m + 1] = W_DIR * (app[1] - c.tool_z[1]);
        e[m + 2] = W_DIR * (app[2] - c.tool_z[2]);
        m += 3;
    }
    if let Some(r) = roll {
        e[m] = W_ROLL * (r - q[4]);
        m += 1;
    }
    (e, m)
}

fn ik_from(
    seed: [f64; 5],
    target: [f64; 3],
    side: Side,
    approach: Option<[f64; 3]>,
    tool_offset: f64,
    roll: Option<f64>,
    iters: usize,
) -> IkResult {
    let mut q = clamp_q(seed);
    let mut lam = 5.0_f64;
    let (mut e, m) = ik_err(q, target, side, approach, tool_offset, roll);
    let mut cost: f64 = e[..m].iter().map(|v| v * v).sum();
    let dq_eps = 1e-3 * 180.0 / std::f64::consts::PI;

    for _ in 0..iters {
        if cost < 1e-4 {
            break;
        }
        let mut jt = [[0.0_f64; 7]; 5];
        for j in 0..5 {
            let mut qp = q;
            let mut qm = q;
            qp[j] += dq_eps;
            qm[j] -= dq_eps;
            let (ep, _) = ik_err(qp, target, side, approach, tool_offset, roll);
            let (em, _) = ik_err(qm, target, side, approach, tool_offset, roll);
            for k in 0..m {
                jt[j][k] = -(ep[k] - em[k]) / (2.0 * dq_eps);
            }
        }
        let mut a = [[0.0_f64; 5]; 5];
        let mut g = [0.0_f64; 5];
        for i in 0..5 {
            for j in 0..5 {
                let mut sum = 0.0;
                for k in 0..m {
                    sum += jt[i][k] * jt[j][k];
                }
                if i == j {
                    sum += lam * lam;
                }
                a[i][j] = sum;
            }
            let mut gs = 0.0;
            for k in 0..m {
                gs += jt[i][k] * e[k];
            }
            g[i] = gs;
        }
        let Some(mut dq) = solve5(a, g) else {
            break;
        };
        let step = dq.iter().map(|v| v.abs()).fold(0.0_f64, f64::max);
        if step > 15.0 {
            let scale = 15.0 / step;
            for v in &mut dq {
                *v *= scale;
            }
        }
        let qn = clamp_q([
            q[0] + dq[0],
            q[1] + dq[1],
            q[2] + dq[2],
            q[3] + dq[3],
            q[4] + dq[4],
        ]);
        let (en, _) = ik_err(qn, target, side, approach, tool_offset, roll);
        let cn: f64 = en[..m].iter().map(|v| v * v).sum();
        if cn < cost {
            q = qn;
            e = en;
            cost = cn;
            lam = (lam * 0.5).max(0.05);
        } else {
            lam = (lam * 4.0).min(1e4);
            if lam >= 1e4 {
                break;
            }
        }
    }

    let c = arm_chain(q, side, tool_offset);
    let pos_err_mm = norm3(sub3(target, c.tcp));
    let ori_err_deg = if let Some(app) = approach {
        let an = norm3(app).max(1e-12);
        let dot = ((c.tool_z[0] * app[0] + c.tool_z[1] * app[1] + c.tool_z[2] * app[2]) / an)
            .clamp(-1.0, 1.0);
        dot.acos().to_degrees()
    } else {
        0.0
    };
    for v in &mut q {
        *v = (*v * 1000.0).round() / 1000.0;
    }
    IkResult {
        q,
        pos_err_mm,
        ori_err_deg,
    }
}

/// Multi-seed damped-least-squares IK matching `kin.py:arm_ik`.
pub fn arm_ik(
    target: [f64; 3],
    side: Side,
    approach: Option<[f64; 3]>,
    seed: Option<[f64; 5]>,
    tool_offset: f64,
    roll: Option<f64>,
    iters: usize,
) -> IkResult {
    let mut seeds = Vec::with_capacity(6);
    if let Some(s) = seed {
        seeds.push(s);
    }
    seeds.extend_from_slice(&[
        POSE_READY,
        POSE_REACH,
        POSE_REST,
        POSE_TABLE,
        [60.0, -30.0, 60.0, 0.0, 0.0],
    ]);
    let mut best: Option<(f64, IkResult)> = None;
    for s in seeds {
        let res = ik_from(s, target, side, approach, tool_offset, roll, iters);
        let drift: f64 = (0..5).map(|i| (res.q[i] - s[i]).abs()).sum();
        let score = res.pos_err_mm
            + if approach.is_some() {
                res.ori_err_deg * 2.0
            } else {
                0.0
            }
            + 0.002 * drift;
        if best.map_or(true, |(bs, _)| score < bs) {
            best = Some((score, res));
        }
        if res.pos_err_mm < 0.5 && (approach.is_none() || res.ori_err_deg < 0.5) {
            break;
        }
    }
    best.expect("at least one IK seed").1
}

/// Check coarse arm keep-out collisions against torso, head, base, spine, and floor.
pub fn keep_out_violations(
    q: [f64; 5],
    side: Side,
    tool_offset: f64,
    step_mm: f64,
) -> Vec<(&'static str, &'static str)> {
    let c = arm_chain(q, side, tool_offset);
    let segs = [
        (LINK_RADIUS[0], c.shoulder, c.elbow),
        (LINK_RADIUS[1], c.elbow, c.wrist),
        (LINK_RADIUS[2], c.wrist, c.port),
        (LINK_RADIUS[3], c.port, c.tcp),
    ];
    let mut hits: Vec<(&'static str, &'static str)> = Vec::new();
    for ((name, rad), a, b) in segs {
        let len = norm3(sub3(b, a));
        let n = (len / step_mm.max(1.0)).floor().max(1.0) as usize;
        let t0 = if name == "upper" { 0.35 } else { 0.0 };
        let m = MARGIN_MM + rad;
        for k in 0..=n {
            let t = k as f64 / n as f64;
            if t < t0 {
                continue;
            }
            let p = [
                a[0] + (b[0] - a[0]) * t,
                a[1] + (b[1] - a[1]) * t,
                a[2] + (b[2] - a[2]) * t,
            ];
            if p[2] - rad < 15.0 {
                hits.push((name, "floor"));
            }
            if p[0] >= TORSO_LO[0] - m
                && p[0] <= TORSO_HI[0] + m
                && p[1] >= TORSO_LO[1] - m
                && p[1] <= TORSO_HI[1] + m
                && p[2] >= TORSO_LO[2] - m
                && p[2] <= TORSO_HI[2] + m
            {
                hits.push((name, "torso"));
            }
            let r = p[0].hypot(p[1]);
            for &(cname, crad, z0, z1) in KEEP_OUT_CYL {
                if r <= crad + m && p[2] >= z0 - m && p[2] <= z1 + m {
                    hits.push((name, cname));
                }
            }
        }
    }
    hits.sort_unstable();
    hits.dedup();
    hits
}

/// Returns `true` when wrist/port/TCP points of the two arms are closer than `min_gap_mm`.
pub fn arms_too_close(
    q_right: [f64; 5],
    q_left: [f64; 5],
    tool_right: f64,
    tool_left: f64,
    min_gap_mm: f64,
) -> bool {
    let a = arm_chain(q_right, Side::Right, tool_right);
    let b = arm_chain(q_left, Side::Left, tool_left);
    let pa = [a.wrist, a.port, a.tcp];
    let pb = [b.wrist, b.port, b.tcp];
    for x in pa {
        for y in pb {
            if norm3(sub3(x, y)) < min_gap_mm {
                return true;
            }
        }
    }
    false
}

/// Compute neck `(yaw_deg, pitch_deg)` aiming the offset head camera at `point` (mm).
pub fn head_look_at(point: [f64; 3]) -> (f64, f64) {
    let [x, y, z] = point;
    let r = x.hypot(y);
    let yaw = if r > 1e-6 {
        let ratio = (HEAD_CAM[0] / r).clamp(-1.0, 1.0);
        let mut deg = ((-x).atan2(y) + ratio.asin()).to_degrees();
        if deg > 180.0 {
            deg -= 360.0;
        } else if deg < -180.0 {
            deg += 360.0;
        }
        deg
    } else {
        0.0
    };
    let pitch = (z - HEAD_PITCH_Z).atan2(r.max(1.0)).to_degrees();
    clamp_neck(yaw, pitch)
}

/// 4-wheel X-omni inverse kinematics: body `(vx, vy, wz_deg)` -> wheel rim speeds (mm/s).
pub fn wheel_speeds(vx: f64, vy: f64, wz_deg: f64) -> [f64; 4] {
    let wz = wz_deg.to_radians();
    let mut out = [0.0; 4];
    for (i, &phi) in WHEEL_PHI.iter().enumerate() {
        let p = phi.to_radians();
        out[i] = -p.sin() * vx + p.cos() * vy + BASE_R * wz;
    }
    out
}

/// 4-wheel X-omni forward kinematics: wheel rim speeds (mm/s) -> body `(vx, vy, wz_deg)`.
pub fn body_velocity(ws: [f64; 4]) -> [f64; 3] {
    let (mut vx, mut vy, mut w) = (0.0, 0.0, 0.0);
    for (v, &phi) in ws.iter().zip(&WHEEL_PHI) {
        let p = phi.to_radians();
        vx += -p.sin() * v;
        vy += p.cos() * v;
        w += v;
    }
    [vx / 2.0, vy / 2.0, (w / (4.0 * BASE_R)).to_degrees()]
}

/// Convert wheel rim tangential speed (mm/s) to STS3215 steps/s.
pub fn wheel_steps_per_s(rim_mm_s: f64, sign: f64, steps_per_rev: f64) -> f64 {
    sign * rim_mm_s / (2.0 * std::f64::consts::PI * WHEEL_R) * steps_per_rev
}

#[cfg(test)]
mod tests {
    use super::*;

    fn assert_close3(a: [f64; 3], b: [f64; 3], tol: f64) {
        for i in 0..3 {
            assert!((a[i] - b[i]).abs() < tol, "{a:?} vs {b:?} at {i}");
        }
    }

    #[test]
    fn fk_matches_python_kin_py() {
        let samples = [
            (
                Side::Right,
                POSE_REST,
                [214.512_885, 120.601_142, 254.186_904],
                [0.104_528, 0.172_697, -0.979_413],
            ),
            (
                Side::Right,
                POSE_DOWN,
                [216.713_836, 0.0, 217.633_722],
                [0.104_528, 0.0, -0.994_522],
            ),
            (
                Side::Right,
                POSE_READY,
                [209.829_946, 344.566_222, 552.412_073],
                [0.079_826, 0.996_798, 0.004_573],
            ),
            (
                Side::Right,
                POSE_TABLE,
                [229.020_153, 372.347_818, 665.852_771],
                [0.137_059, 0.990_562, -0.001_664],
            ),
            (
                Side::Left,
                POSE_WAVE,
                [-314.948_892, 99.241_861, 912.533_752],
                [-0.286_788, 0.088_677, 0.953_881],
            ),
        ];
        for (side, q, exp_tcp, exp_tz) in samples {
            let c = arm_chain(q, side, 108.5);
            assert_close3(c.tcp, exp_tcp, 1e-4);
            assert_close3(c.tool_z, exp_tz, 1e-4);
        }
    }

    #[test]
    fn ik_recovers_reachable_targets() {
        for side in [Side::Right, Side::Left] {
            let target = arm_chain(POSE_REACH, side, 108.5);
            let res = arm_ik(
                target.tcp,
                side,
                Some(target.tool_z),
                Some(POSE_READY),
                108.5,
                Some(0.0),
                150,
            );
            assert!(res.pos_err_mm < 0.5, "pos err {}", res.pos_err_mm);
            assert!(res.ori_err_deg < 0.5, "ori err {}", res.ori_err_deg);
            assert!(within_limits(res.q, 1e-6));
        }
    }

    #[test]
    fn head_look_and_omni_match_python() {
        let cases = [
            ([176.0, 300.0, 580.0], (-22.632_654, -30.514_758)),
            ([-176.0, 300.0, 580.0], (38.164_801, -30.514_758)),
            ([0.0, 500.0, 785.0], (5.393_766, 0.0)),
            ([47.0, 500.0, 700.0], (0.0, -9.606_491)),
            ([200.0, 0.0, 850.0], (-76.408_377, 18.004_162)),
        ];
        for (pt, (ey, ep)) in cases {
            let (y, p) = head_look_at(pt);
            assert!((y - ey).abs() < 1e-4);
            assert!((p - ep).abs() < 1e-4);
        }

        let ws = wheel_speeds(80.0, -40.0, 15.0);
        let exp = [-34.063_733, 22.504_81, 135.641_895, 79.073_352];
        for i in 0..4 {
            assert!((ws[i] - exp[i]).abs() < 1e-4);
        }
        assert_close3(body_velocity(ws), [80.0, -40.0, 15.0], 1e-9);
    }

    #[test]
    fn keep_out_allows_rest_and_catches_floor_or_crossing() {
        assert!(keep_out_violations(POSE_REST, Side::Right, 108.5, 15.0).is_empty());
        assert!(!arms_too_close(POSE_REST, POSE_REST, 108.5, 108.5, 90.0));
        assert!(arms_too_close(POSE_REST, POSE_REST, 108.5, 108.5, 500.0));
    }
}
