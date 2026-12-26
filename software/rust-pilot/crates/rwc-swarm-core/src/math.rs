//! Pure `#![no_std]` floating-point math, 2D/3D vectors, and geometric distance primitives.
//!
//! All elementary functions avoid `std` and `unsafe` while maintaining full `f32` precision.

#[cfg(feature = "serde")]
use serde::{Deserialize, Serialize};

/// Mathematical constant pi (`f64`).
pub const PI_F64: f64 = core::f64::consts::PI;
/// Mathematical constant pi (`f32`).
pub const PI_F32: f32 = core::f32::consts::PI;
/// Half pi (`f64`).
pub const FRAC_PI_2_F64: f64 = core::f64::consts::FRAC_PI_2;
/// Quarter pi (`f64`).
pub const FRAC_PI_4_F64: f64 = core::f64::consts::FRAC_PI_4;
/// Two pi (`f32`).
pub const TAU_F32: f32 = core::f32::consts::TAU;

/// Panic-free absolute value for `f32` in `#![no_std]`.
#[inline]
pub fn abs_f32(x: f32) -> f32 {
    f32::from_bits(x.to_bits() & 0x7FFF_FFFF)
}

/// Panic-free absolute value for `f64` in `#![no_std]`.
#[inline]
pub fn abs_f64(x: f64) -> f64 {
    f64::from_bits(x.to_bits() & 0x7FFF_FFFF_FFFF_FFFF)
}

/// Panic-free clamp for `f32` (returns `lo` if `lo > hi` or `x` is NaN).
#[inline]
pub fn clamp_f32(x: f32, lo: f32, hi: f32) -> f32 {
    if !x.is_finite() || lo > hi {
        return lo;
    }
    if x < lo {
        lo
    } else if x > hi {
        hi
    } else {
        x
    }
}

/// Panic-free minimum of two `f32` values (ignores NaN when one side is finite).
#[inline]
pub fn min_f32(a: f32, b: f32) -> f32 {
    if a.is_nan() {
        b
    } else if b.is_nan() || a <= b {
        a
    } else {
        b
    }
}

/// Panic-free maximum of two `f32` values (ignores NaN when one side is finite).
#[inline]
pub fn max_f32(a: f32, b: f32) -> f32 {
    if a.is_nan() {
        b
    } else if b.is_nan() || a >= b {
        a
    } else {
        b
    }
}

/// Pure `#![no_std]` floor for `f32`.
#[inline]
pub fn floor_f32(x: f32) -> f32 {
    if !x.is_finite() || abs_f32(x) >= 8_388_608.0 {
        return x;
    }
    let i = x as i32;
    let f = i as f32;
    if x < f {
        f - 1.0
    } else {
        f
    }
}

/// Pure `#![no_std]` ceiling for `f32`.
#[inline]
pub fn ceil_f32(x: f32) -> f32 {
    if !x.is_finite() || abs_f32(x) >= 8_388_608.0 {
        return x;
    }
    let i = x as i32;
    let f = i as f32;
    if x > f {
        f + 1.0
    } else {
        f
    }
}

/// Pure `#![no_std]` round-to-nearest integer for `f64` (ties away from zero).
#[inline]
pub fn round_f64(x: f64) -> f64 {
    if !x.is_finite() || abs_f64(x) >= 4_503_599_627_370_496.0 {
        return x;
    }
    if x >= 0.0 {
        let i = (x + 0.5) as i64;
        i as f64
    } else {
        let i = (x - 0.5) as i64;
        i as f64
    }
}

/// Pure `#![no_std]` IEEE-754 square root for `f64` via bit-seed + Newton-Raphson.
#[inline]
pub fn sqrt_f64(x: f64) -> f64 {
    if x.is_nan() || x < 0.0 {
        return f64::NAN;
    }
    if x == 0.0 || x.is_infinite() {
        return x;
    }
    // Scale subnormal inputs by 2^54 so bit-seed is well-conditioned, then undo by 2^-27.
    let (val, scale) = if x < 2.225_073_858_507_201_4e-308_f64 {
        (
            x * 18_014_398_509_481_984.0_f64,
            7.450_580_596_923_828e-9_f64,
        )
    } else {
        (x, 1.0_f64)
    };
    let bits = val.to_bits();
    let guess_bits = (bits >> 1) + 0x1FF8_0000_0000_0000_u64;
    let mut y = f64::from_bits(guess_bits);
    // 6 Newton-Raphson iterations reach full 53-bit double precision.
    for _ in 0..6 {
        y = 0.5 * (y + val / y);
    }
    y * scale
}

/// Pure `#![no_std]` square root for `f32` (computed in `f64` for exact rounding).
#[inline]
pub fn sqrt_f32(x: f32) -> f32 {
    if x.is_nan() || x < 0.0 {
        return f32::NAN;
    }
    if x == 0.0 || x.is_infinite() {
        return x;
    }
    sqrt_f64(x as f64) as f32
}

/// Pure `#![no_std]` simultaneous `(sin(x), cos(x))` in `f64`.
pub fn sin_cos_f64(x: f64) -> (f64, f64) {
    if !x.is_finite() {
        return (f64::NAN, f64::NAN);
    }
    // Range-reduce to [-pi/4, pi/4] around quadrant k.
    let kf = round_f64(x / FRAC_PI_2_F64);
    let r = x - kf * FRAC_PI_2_F64;
    let r2 = r * r;

    // Degree-11 sine polynomial on [-pi/4, pi/4]: error < 1e-10.
    let s = r
        * (1.0
            + r2 * (-1.0 / 6.0
                + r2 * (1.0 / 120.0
                    + r2 * (-1.0 / 5_040.0 + r2 * (1.0 / 362_880.0 - r2 / 39_916_800.0)))));

    // Degree-10 cosine polynomial on [-pi/4, pi/4]: error < 1e-10.
    let c = 1.0
        + r2 * (-0.5
            + r2 * (1.0 / 24.0 + r2 * (-1.0 / 720.0 + r2 * (1.0 / 40_320.0 - r2 / 3_628_800.0))));

    let quad = (kf as i64).rem_euclid(4);
    match quad {
        0 => (s, c),
        1 => (c, -s),
        2 => (-s, -c),
        _ => (-c, s),
    }
}

/// Pure `#![no_std]` sine for `f32`.
#[inline]
pub fn sin_f32(x: f32) -> f32 {
    sin_cos_f64(x as f64).0 as f32
}

/// Pure `#![no_std]` cosine for `f32`.
#[inline]
pub fn cos_f32(x: f32) -> f32 {
    sin_cos_f64(x as f64).1 as f32
}

/// Pure `#![no_std]` `atan(x)` in `f64` with double argument reduction (`|u| <= tan(pi/8)`).
pub fn atan_f64(x: f64) -> f64 {
    if x.is_nan() {
        return f64::NAN;
    }
    let sign = if x < 0.0 { -1.0 } else { 1.0 };
    let ax = abs_f64(x);
    if ax.is_infinite() {
        return sign * FRAC_PI_2_F64;
    }
    // tan(pi/8) = sqrt(2) - 1
    const TAN_PI_8: f64 = 0.414_213_562_373_095_03;
    const TAN_3PI_8: f64 = 2.414_213_562_373_095;

    let (base, u) = if ax > TAN_3PI_8 {
        (FRAC_PI_2_F64, -1.0 / ax)
    } else if ax > TAN_PI_8 {
        (FRAC_PI_4_F64, (ax - 1.0) / (ax + 1.0))
    } else {
        (0.0, ax)
    };

    let u2 = u * u;
    // Odd Maclaurin series up to u^19; for |u| <= 0.4142, error < 3e-10.
    let poly = u
        * (1.0
            + u2 * (-1.0 / 3.0
                + u2 * (1.0 / 5.0
                    + u2 * (-1.0 / 7.0
                        + u2 * (1.0 / 9.0
                            + u2 * (-1.0 / 11.0
                                + u2 * (1.0 / 13.0
                                    + u2 * (-1.0 / 15.0 + u2 * (1.0 / 17.0 - u2 / 19.0)))))))));
    sign * (base + poly)
}

/// Pure `#![no_std]` `atan2(y, x)` for `f32`.
pub fn atan2_f32(y: f32, x: f32) -> f32 {
    if y.is_nan() || x.is_nan() {
        return f32::NAN;
    }
    let yf = y as f64;
    let xf = x as f64;
    let res = if xf > 0.0 {
        atan_f64(yf / xf)
    } else if xf < 0.0 {
        if yf >= 0.0 {
            atan_f64(yf / xf) + PI_F64
        } else {
            atan_f64(yf / xf) - PI_F64
        }
    } else if yf > 0.0 {
        FRAC_PI_2_F64
    } else if yf < 0.0 {
        -FRAC_PI_2_F64
    } else {
        0.0
    };
    res as f32
}

/// 2D Euclidean vector in meters / meters-per-second.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct Vec2 {
    pub x: f32,
    pub y: f32,
}

impl Vec2 {
    pub const ZERO: Self = Self { x: 0.0, y: 0.0 };

    #[inline]
    pub const fn new(x: f32, y: f32) -> Self {
        Self { x, y }
    }

    #[inline]
    pub fn is_finite(self) -> bool {
        self.x.is_finite() && self.y.is_finite()
    }

    #[inline]
    pub fn add_vec(self, other: Self) -> Self {
        Self::new(self.x + other.x, self.y + other.y)
    }

    #[inline]
    pub fn sub_vec(self, other: Self) -> Self {
        Self::new(self.x - other.x, self.y - other.y)
    }

    #[inline]
    pub fn scale(self, s: f32) -> Self {
        Self::new(self.x * s, self.y * s)
    }

    #[inline]
    pub fn dot(self, other: Self) -> f32 {
        self.x * other.x + self.y * other.y
    }

    #[inline]
    pub fn cross(self, other: Self) -> f32 {
        self.x * other.y - self.y * other.x
    }

    #[inline]
    pub fn norm_sq(self) -> f32 {
        self.dot(self)
    }

    #[inline]
    pub fn norm(self) -> f32 {
        sqrt_f32(self.norm_sq())
    }

    #[inline]
    pub fn dist_sq(self, other: Self) -> f32 {
        (self - other).norm_sq()
    }

    #[inline]
    pub fn dist(self, other: Self) -> f32 {
        sqrt_f32(self.dist_sq(other))
    }

    #[inline]
    pub fn normalized_or_zero(self) -> Self {
        let n = self.norm();
        if n > 1e-9 {
            self.scale(1.0 / n)
        } else {
            Self::ZERO
        }
    }

    #[inline]
    pub fn clamp_norm(self, max_norm: f32) -> Self {
        if max_norm <= 0.0 || !self.is_finite() {
            return Self::ZERO;
        }
        let n2 = self.norm_sq();
        let m2 = max_norm * max_norm;
        if n2 > m2 {
            let n = sqrt_f32(n2);
            if n > 1e-9 {
                self.scale(max_norm / n)
            } else {
                Self::ZERO
            }
        } else {
            self
        }
    }
}

impl core::ops::Add for Vec2 {
    type Output = Self;
    #[inline]
    fn add(self, rhs: Self) -> Self::Output {
        Self::new(self.x + rhs.x, self.y + rhs.y)
    }
}

impl core::ops::Sub for Vec2 {
    type Output = Self;
    #[inline]
    fn sub(self, rhs: Self) -> Self::Output {
        Self::new(self.x - rhs.x, self.y - rhs.y)
    }
}

impl core::ops::Neg for Vec2 {
    type Output = Self;
    #[inline]
    fn neg(self) -> Self::Output {
        Self::new(-self.x, -self.y)
    }
}

/// 3D Euclidean vector in meters / meters-per-second (right-handed ENU / Z-up).
#[derive(Debug, Clone, Copy, PartialEq, Default)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct Vec3 {
    pub x: f32,
    pub y: f32,
    pub z: f32,
}

impl Vec3 {
    pub const ZERO: Self = Self {
        x: 0.0,
        y: 0.0,
        z: 0.0,
    };

    #[inline]
    pub const fn new(x: f32, y: f32, z: f32) -> Self {
        Self { x, y, z }
    }

    #[inline]
    pub const fn from_xy(xy: Vec2, z: f32) -> Self {
        Self {
            x: xy.x,
            y: xy.y,
            z,
        }
    }

    #[inline]
    pub const fn xy(self) -> Vec2 {
        Vec2::new(self.x, self.y)
    }

    #[inline]
    pub fn is_finite(self) -> bool {
        self.x.is_finite() && self.y.is_finite() && self.z.is_finite()
    }

    #[inline]
    pub fn scale(self, s: f32) -> Self {
        Self::new(self.x * s, self.y * s, self.z * s)
    }

    #[inline]
    pub fn dot(self, other: Self) -> f32 {
        self.x * other.x + self.y * other.y + self.z * other.z
    }

    #[inline]
    pub fn cross(self, other: Self) -> Self {
        Self::new(
            self.y * other.z - self.z * other.y,
            self.z * other.x - self.x * other.z,
            self.x * other.y - self.y * other.x,
        )
    }

    #[inline]
    pub fn norm_sq(self) -> f32 {
        self.dot(self)
    }

    #[inline]
    pub fn norm(self) -> f32 {
        sqrt_f32(self.norm_sq())
    }

    #[inline]
    pub fn dist_sq(self, other: Self) -> f32 {
        (self - other).norm_sq()
    }

    #[inline]
    pub fn dist(self, other: Self) -> f32 {
        sqrt_f32(self.dist_sq(other))
    }

    #[inline]
    pub fn lerp(self, other: Self, t: f32) -> Self {
        self + (other - self).scale(t)
    }

    #[inline]
    pub fn normalized_or_zero(self) -> Self {
        let n = self.norm();
        if n > 1e-9 {
            self.scale(1.0 / n)
        } else {
            Self::ZERO
        }
    }

    #[inline]
    pub fn clamp_norm(self, max_norm: f32) -> Self {
        if max_norm <= 0.0 || !self.is_finite() {
            return Self::ZERO;
        }
        let n2 = self.norm_sq();
        let m2 = max_norm * max_norm;
        if n2 > m2 {
            let n = sqrt_f32(n2);
            if n > 1e-9 {
                self.scale(max_norm / n)
            } else {
                Self::ZERO
            }
        } else {
            self
        }
    }
}

impl core::ops::Add for Vec3 {
    type Output = Self;
    #[inline]
    fn add(self, rhs: Self) -> Self::Output {
        Self::new(self.x + rhs.x, self.y + rhs.y, self.z + rhs.z)
    }
}

impl core::ops::Sub for Vec3 {
    type Output = Self;
    #[inline]
    fn sub(self, rhs: Self) -> Self::Output {
        Self::new(self.x - rhs.x, self.y - rhs.y, self.z - rhs.z)
    }
}

impl core::ops::Neg for Vec3 {
    type Output = Self;
    #[inline]
    fn neg(self) -> Self::Output {
        Self::new(-self.x, -self.y, -self.z)
    }
}

/// Ray-casting point-in-polygon test in 2D (includes vertices/edges via small tolerance).
pub fn point_in_polygon_2d(pt: Vec2, poly: &[Vec2]) -> bool {
    let n = poly.len();
    if n < 3 {
        return false;
    }
    let mut inside = false;
    let mut j = n - 1;
    for i in 0..n {
        let a = poly[i];
        let b = poly[j];
        // Boundary check
        if point_segment_dist_sq_2d(pt, a, b) <= 1e-10 {
            return true;
        }
        let cond = (a.y > pt.y) != (b.y > pt.y);
        if cond {
            let denom = b.y - a.y;
            if abs_f32(denom) > 1e-12 {
                let x_intersect = (b.x - a.x) * (pt.y - a.y) / denom + a.x;
                if pt.x < x_intersect {
                    inside = !inside;
                }
            }
        }
        j = i;
    }
    inside
}

/// Squared distance from 2D point `p` to segment `[a, b]`.
pub fn point_segment_dist_sq_2d(p: Vec2, a: Vec2, b: Vec2) -> f32 {
    let ab = b - a;
    let denom = ab.norm_sq();
    if denom <= 1e-12 {
        return p.dist_sq(a);
    }
    let t = clamp_f32((p - a).dot(ab) / denom, 0.0, 1.0);
    let proj = a + ab.scale(t);
    p.dist_sq(proj)
}

/// Closest parameter `t in [0, 1]` and closest point on 3D segment `[a, b]` to `p`.
pub fn closest_point_on_segment(p: Vec3, a: Vec3, b: Vec3) -> (f32, Vec3) {
    let ab = b - a;
    let denom = ab.norm_sq();
    if denom <= 1e-12 {
        return (0.0, a);
    }
    let t = clamp_f32((p - a).dot(ab) / denom, 0.0, 1.0);
    (t, a + ab.scale(t))
}

/// Squared distance from 3D point `p` to segment `[a, b]`.
#[inline]
pub fn point_segment_dist_sq(p: Vec3, a: Vec3, b: Vec3) -> f32 {
    let (_, q) = closest_point_on_segment(p, a, b);
    p.dist_sq(q)
}

/// Squared distance from 3D `f64` point `p` to segment `[a, b]` (internal exact helper).
fn point_segment_dist_sq_f64(p: [f64; 3], a: [f64; 3], b: [f64; 3]) -> f64 {
    let ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    let ap = [p[0] - a[0], p[1] - a[1], p[2] - a[2]];
    let denom = ab[0] * ab[0] + ab[1] * ab[1] + ab[2] * ab[2];
    let t = if denom <= 1e-30 {
        0.0
    } else {
        let raw = (ap[0] * ab[0] + ap[1] * ab[1] + ap[2] * ab[2]) / denom;
        if raw.is_finite() {
            raw.clamp(0.0, 1.0)
        } else {
            0.0
        }
    };
    let dx = p[0] - (a[0] + ab[0] * t);
    let dy = p[1] - (a[1] + ab[1] * t);
    let dz = p[2] - (a[2] + ab[2] * t);
    dx * dx + dy * dy + dz * dz
}

/// Minimum squared Euclidean distance between two 3D line segments `[p1, q1]` and `[p2, q2]`.
///
/// Evaluated in full `f64` precision with a scale-invariant relative collinearity test
/// (`denom > 1e-12 * a * e`) so sub-millimeter substep segments never falsely enter the
/// parallel branch; genuinely parallel segments evaluate all 4 endpoint-to-segment distances.
pub fn min_seg_dist2(p1: Vec3, q1: Vec3, p2: Vec3, q2: Vec3) -> f32 {
    let p1d = [p1.x as f64, p1.y as f64, p1.z as f64];
    let q1d = [q1.x as f64, q1.y as f64, q1.z as f64];
    let p2d = [p2.x as f64, p2.y as f64, p2.z as f64];
    let q2d = [q2.x as f64, q2.y as f64, q2.z as f64];

    let d1 = [q1d[0] - p1d[0], q1d[1] - p1d[1], q1d[2] - p1d[2]];
    let d2 = [q2d[0] - p2d[0], q2d[1] - p2d[1], q2d[2] - p2d[2]];
    let r = [p1d[0] - p2d[0], p1d[1] - p2d[1], p1d[2] - p2d[2]];

    let a = d1[0] * d1[0] + d1[1] * d1[1] + d1[2] * d1[2];
    let e = d2[0] * d2[0] + d2[1] * d2[1] + d2[2] * d2[2];
    let f = d2[0] * r[0] + d2[1] * r[1] + d2[2] * r[2];

    const ZERO_LEN_SQ: f64 = 1e-24;
    if a <= ZERO_LEN_SQ && e <= ZERO_LEN_SQ {
        return (r[0] * r[0] + r[1] * r[1] + r[2] * r[2]) as f32;
    }
    if a <= ZERO_LEN_SQ {
        return point_segment_dist_sq_f64(p1d, p2d, q2d) as f32;
    }
    if e <= ZERO_LEN_SQ {
        return point_segment_dist_sq_f64(p2d, p1d, q1d) as f32;
    }

    let c = d1[0] * r[0] + d1[1] * r[1] + d1[2] * r[2];
    let b = d1[0] * d2[0] + d1[1] * d2[1] + d1[2] * d2[2];
    let denom = a * e - b * b;

    // Scale-invariant relative parallel threshold (dimensionless, immune to short substeps).
    if denom <= 1e-12 * a * e {
        let d_a = point_segment_dist_sq_f64(p1d, p2d, q2d);
        let d_b = point_segment_dist_sq_f64(q1d, p2d, q2d);
        let d_c = point_segment_dist_sq_f64(p2d, p1d, q1d);
        let d_d = point_segment_dist_sq_f64(q2d, p1d, q1d);
        let m1 = if d_a < d_b { d_a } else { d_b };
        let m2 = if d_c < d_d { d_c } else { d_d };
        return (if m1 < m2 { m1 } else { m2 }) as f32;
    }

    let clamp01 = |v: f64| -> f64 {
        if v.is_finite() {
            v.clamp(0.0, 1.0)
        } else {
            0.0
        }
    };

    let mut s_val = clamp01((b * f - c * e) / denom);
    let mut t_val = (b * s_val + f) / e;
    if t_val < 0.0 {
        t_val = 0.0;
        s_val = clamp01(-c / a);
    } else if t_val > 1.0 {
        t_val = 1.0;
        s_val = clamp01((b - c) / a);
    }

    let dx = (p1d[0] + d1[0] * s_val) - (p2d[0] + d2[0] * t_val);
    let dy = (p1d[1] + d1[1] * s_val) - (p2d[1] + d2[1] * t_val);
    let dz = (p1d[2] + d1[2] * s_val) - (p2d[2] + d2[2] * t_val);
    (dx * dx + dy * dy + dz * dz) as f32
}

/// Exact simultaneous-time minimum squared distance between two linearly moving particles
/// `p_A(t) = p1 + t * (q1 - p1)` and `p_B(t) = p2 + t * (q2 - p2)` over `t in [0, 1]`.
///
/// Computed in full `f64` precision: `r(t) = r0 + t * dr`,
/// `t* = clamp(-r0.dot(dr) / ||dr||^2, 0, 1)`.
pub fn min_sync_dist2(p1: Vec3, q1: Vec3, p2: Vec3, q2: Vec3) -> f32 {
    let r0 = [
        (p1.x as f64) - (p2.x as f64),
        (p1.y as f64) - (p2.y as f64),
        (p1.z as f64) - (p2.z as f64),
    ];
    let dr = [
        ((q1.x as f64) - (p1.x as f64)) - ((q2.x as f64) - (p2.x as f64)),
        ((q1.y as f64) - (p1.y as f64)) - ((q2.y as f64) - (p2.y as f64)),
        ((q1.z as f64) - (p1.z as f64)) - ((q2.z as f64) - (p2.z as f64)),
    ];
    let dr2 = dr[0] * dr[0] + dr[1] * dr[1] + dr[2] * dr[2];
    let t = if dr2 <= 1e-24 {
        0.0
    } else {
        let raw = -(r0[0] * dr[0] + r0[1] * dr[1] + r0[2] * dr[2]) / dr2;
        if raw.is_finite() {
            raw.clamp(0.0, 1.0)
        } else {
            0.0
        }
    };
    let dx = r0[0] + t * dr[0];
    let dy = r0[1] + t * dr[1];
    let dz = r0[2] + t * dr[2];
    (dx * dx + dy * dy + dz * dz) as f32
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sqrt_matches_reference_values() {
        let cases = [0.0_f64, 1e-12, 0.048, 0.138, 0.198, 1.0, 2.0, 100.0, 1e10];
        for x in cases {
            let y = sqrt_f64(x);
            if x == 0.0 {
                assert_eq!(y, 0.0);
            } else {
                let rel_err = abs_f64(y * y - x) / x;
                assert!(rel_err < 1e-14, "sqrt_f64({x}) err={rel_err}");
            }
        }
        assert!(sqrt_f32(-1.0).is_nan());
        assert_eq!(sqrt_f32(0.0), 0.0);
        assert!(abs_f32(sqrt_f32(0.138) - 0.371_483_5) < 1e-6);
    }

    #[test]
    fn trig_matches_identities() {
        for deg in (-360..=360).step_by(15) {
            let rad = (deg as f64) * PI_F64 / 180.0;
            let (s, c) = sin_cos_f64(rad);
            assert!(abs_f64(s * s + c * c - 1.0) < 1e-9);
            let recovered = atan2_f32(s as f32, c as f32);
            let s2 = sin_f32(recovered);
            let c2 = cos_f32(recovered);
            assert!(abs_f32(s2 - s as f32) < 1e-5);
            assert!(abs_f32(c2 - c as f32) < 1e-5);
        }
    }

    #[test]
    fn segment_segment_distance_handles_crossing_and_skew() {
        // Crossing in XY
        let d2 = min_seg_dist2(
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(1.0, 1.0, 0.0),
            Vec3::new(0.0, 1.0, 0.0),
            Vec3::new(1.0, 0.0, 0.0),
        );
        assert!(d2 < 1e-10);
        // Skew separated by dz = 0.5
        let d2_skew = min_seg_dist2(
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(1.0, 0.0, 0.0),
            Vec3::new(0.5, -1.0, 0.5),
            Vec3::new(0.5, 1.0, 0.5),
        );
        assert!(abs_f32(d2_skew - 0.25) < 1e-6);
    }

    #[test]
    fn codex_short_substep_segment_and_sync_collision_never_underreported() {
        // Codex B10.1 exact counterexample: 5ms substep, 0.5mm perpendicular segments
        let a0 = Vec3::new(0.0, 0.1202, 0.0);
        let a1 = Vec3::new(0.0, 0.1197, 0.0);
        let b0 = Vec3::new(-0.00025, 0.0, 0.0);
        let b1 = Vec3::new(0.00025, 0.0, 0.0);

        let d_seg = sqrt_f32(min_seg_dist2(a0, a1, b0, b1));
        let d_sync = sqrt_f32(min_sync_dist2(a0, a1, b0, b1));
        // True segment minimum is 0.119700 m; true simultaneous-time minimum at t=1 is ~0.11970026 m.
        assert!(
            d_seg < 0.1200 && abs_f32(d_seg - 0.1197) < 1e-5,
            "min_seg_dist2 missed short-segment collision: d_seg={d_seg}"
        );
        assert!(
            d_sync < 0.1200 && abs_f32(d_sync - 0.119_700_26) < 1e-5,
            "min_sync_dist2 mismatch: d_sync={d_sync}"
        );

        // Parallel segments overlapping near s=1 must also report exact minimum
        let d_par = sqrt_f32(min_seg_dist2(
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(1.0, 0.0, 0.0),
            Vec3::new(0.9, 0.1, 0.0),
            Vec3::new(2.0, 0.1, 0.0),
        ));
        assert!(abs_f32(d_par - 0.1) < 1e-5);

        // Zero relative velocity returns initial separation
        let d_zero_rv = sqrt_f32(min_sync_dist2(
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(1.0, 0.0, 0.0),
            Vec3::new(0.0, 0.25, 0.0),
            Vec3::new(1.0, 0.25, 0.0),
        ));
        assert!(abs_f32(d_zero_rv - 0.25) < 1e-5);
    }
}
