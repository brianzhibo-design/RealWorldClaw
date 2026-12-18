//! Deterministic 200 Hz tabletop pick-and-place physics sandbox (host simulation only).
//!
//! Models a tabletop workspace with 3 colored 34 mm cubes (`red_cube`, `teal_cube`, `amber_cube`)
//! and an open-top target drop bin (`bin_a`), tightly coupled to `SimTransport`'s force-controlled
//! `hand-p1` gripper (`8.0 N` FinRay soft-tip cap) and `VisualServo` synthetic camera projection.
//!
//! Zero heap allocations occur inside [`TabletopScene::step`].

use serde::{Deserialize, Serialize};

use crate::kin::{self, Side, HEAD_CAM, HEAD_PITCH_Z};
use crate::servo::TargetBox;

pub const NUM_BLOCKS: usize = 3;
pub const GRAVITY_MM_S2: f64 = 9810.0;
pub const CUBE_SIZE_MM: f64 = 34.0;
pub const CUBE_STIFFNESS_N_PER_MM: f64 = 2.0;
pub const GRASP_ATTACH_FORCE_N: f64 = 1.5;
pub const GRASP_HOLD_FORCE_N: f64 = 0.8;
pub const ALIGN_TOL_XY_MM: f64 = 22.0;
pub const ALIGN_TOL_Z_MM: f64 = 24.0;
pub const HOVER_Z_MM: f64 = 588.0;
pub const CAM_HFOV_DEG: f64 = 110.0;
pub const CAM_VFOV_DEG: f64 = 95.0;

/// Deterministic reachable tabletop XY perturbations (mm) cycled across multi-episode rollouts.
pub const EPISODE_OFFSETS_MM: [(f64, f64); 6] = [
    (0.0, 0.0),
    (-8.0, 6.0),
    (5.0, -5.0),
    (-6.0, -5.0),
    (4.0, 7.0),
    (-10.0, 2.0),
];

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct TableBounds {
    pub x_min_mm: f64,
    pub x_max_mm: f64,
    pub y_min_mm: f64,
    pub y_max_mm: f64,
    pub z_mm: f64,
}

impl Default for TableBounds {
    fn default() -> Self {
        Self {
            x_min_mm: -320.0,
            x_max_mm: 370.0,
            y_min_mm: 250.0,
            y_max_mm: 420.0,
            z_mm: 500.0,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct BinSpec {
    pub id: String,
    pub x_min_mm: f64,
    pub x_max_mm: f64,
    pub y_min_mm: f64,
    pub y_max_mm: f64,
    pub floor_z_mm: f64,
    pub wall_height_mm: f64,
    pub wall_thickness_mm: f64,
}

impl Default for BinSpec {
    fn default() -> Self {
        Self {
            id: "bin_a".to_owned(),
            x_min_mm: 252.0,
            x_max_mm: 348.0,
            y_min_mm: 292.0,
            y_max_mm: 382.0,
            floor_z_mm: 504.0,
            wall_height_mm: 42.0,
            wall_thickness_mm: 4.0,
        }
    }
}

impl BinSpec {
    pub fn rim_z_mm(&self) -> f64 {
        self.floor_z_mm + self.wall_height_mm
    }

    pub fn inner_xy(&self) -> (f64, f64, f64, f64) {
        (
            self.x_min_mm + self.wall_thickness_mm,
            self.x_max_mm - self.wall_thickness_mm,
            self.y_min_mm + self.wall_thickness_mm,
            self.y_max_mm - self.wall_thickness_mm,
        )
    }

    pub fn center_xy(&self) -> [f64; 2] {
        [
            0.5 * (self.x_min_mm + self.x_max_mm),
            0.5 * (self.y_min_mm + self.y_max_mm),
        ]
    }

    /// Three side-by-side non-overlapping hover drop slots inside `bin_a`.
    pub fn drop_slot(&self, slot_idx: usize) -> [f64; 3] {
        match slot_idx % NUM_BLOCKS {
            0 => [280.0, 324.0, HOVER_Z_MM],
            1 => [320.0, 324.0, HOVER_Z_MM],
            _ => [300.0, 358.0, HOVER_Z_MM],
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum CubeColor {
    Red,
    Teal,
    Amber,
}

impl CubeColor {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Red => "red",
            Self::Teal => "teal",
            Self::Amber => "amber",
        }
    }

    pub const fn rgb(self) -> [u8; 3] {
        match self {
            Self::Red => [0xE0, 0x52, 0x52],
            Self::Teal => [0x26, 0xC6, 0xBA],
            Self::Amber => [0xE5, 0xA9, 0x3C],
        }
    }
}

/// Phase of the built-in local 200 Hz autonomous pick-and-place state machine (zero cloud API).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum DemoPhase {
    #[default]
    Idle,
    OpenPre,
    ApproachAbove,
    Descend,
    Grasp,
    Lift,
    TransitBin,
    Release,
    Retreat,
    Complete,
    Aborted,
}

impl DemoPhase {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Idle => "idle",
            Self::OpenPre => "open_pre",
            Self::ApproachAbove => "approach_above",
            Self::Descend => "descend",
            Self::Grasp => "grasp",
            Self::Lift => "lift",
            Self::TransitBin => "transit_bin",
            Self::Release => "release",
            Self::Retreat => "retreat",
            Self::Complete => "complete",
            Self::Aborted => "aborted",
        }
    }

    pub const fn is_running(self) -> bool {
        matches!(
            self,
            Self::OpenPre
                | Self::ApproachAbove
                | Self::Descend
                | Self::Grasp
                | Self::Lift
                | Self::TransitBin
                | Self::Release
                | Self::Retreat
        )
    }
}

/// Fixed-layout internal block state stored inline for zero-allocation 200 Hz stepping.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SceneBlock {
    pub id: &'static str,
    pub label: &'static str,
    pub color: CubeColor,
    pub pos_mm: [f64; 3],
    pub vel_mm_s: [f64; 3],
    pub size_mm: f64,
    pub mass_g: f64,
    pub held_by: Option<Side>,
    pub in_bin: bool,
}

/// Gripper feedback sample consumed by [`TabletopScene::step`].
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct GripFeedback {
    pub width_mm: f64,
    pub force_n: f64,
    pub holding: bool,
}

/// Zero-allocation contact feedback pushed back into `SimTransport::set_sim_object`.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct SceneStepFeedback {
    pub left_contact_width_mm: Option<f64>,
    pub left_stiffness_n_per_mm: f64,
    pub right_contact_width_mm: Option<f64>,
    pub right_stiffness_n_per_mm: f64,
}

/// Serializable snapshot of a single scene block (including synthetic camera target box).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SceneBlockSnapshot {
    pub id: String,
    pub label: String,
    pub color: CubeColor,
    pub pos_mm: [f64; 3],
    pub vel_mm_s: [f64; 3],
    pub size_mm: f64,
    pub mass_g: f64,
    pub held_by: Option<Side>,
    pub in_bin: bool,
    pub camera_box: Option<TargetBox>,
}

/// Serializable snapshot of the tabletop pick-and-place sandbox.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SceneSnapshot {
    pub table: TableBounds,
    pub bin: BinSpec,
    pub blocks: Vec<SceneBlockSnapshot>,
    pub blocks_in_bin: usize,
    pub total_blocks: usize,
    pub task_complete: bool,
    pub elapsed_s: f64,
    pub drops_on_estop: u32,
    pub locked_block: Option<String>,
    pub demo_phase: DemoPhase,
    pub demo_peak_force_n: f64,
}

/// Deterministic tabletop physics sandbox with 3 colored blocks and target drop bin `bin_a`.
#[derive(Debug, Clone)]
pub struct TabletopScene {
    table: TableBounds,
    bin: BinSpec,
    blocks: [SceneBlock; NUM_BLOCKS],
    elapsed_s: f64,
    drops_on_estop: u32,
    blocks_in_bin: usize,
    task_complete: bool,
}

impl Default for TabletopScene {
    fn default() -> Self {
        Self::new()
    }
}

impl TabletopScene {
    pub fn new() -> Self {
        let table = TableBounds::default();
        let bin = BinSpec::default();
        let blocks = initial_blocks(table.z_mm);
        Self {
            table,
            bin,
            blocks,
            elapsed_s: 0.0,
            drops_on_estop: 0,
            blocks_in_bin: 0,
            task_complete: false,
        }
    }

    pub fn reset(&mut self) {
        self.reset_with_xy_offset(0.0, 0.0);
    }

    /// Reset all 3 cubes with a clamped deterministic XY offset (mm) for multi-episode rollouts.
    pub fn reset_with_xy_offset(&mut self, dx_mm: f64, dy_mm: f64) {
        let dx = if dx_mm.is_finite() {
            dx_mm.clamp(-12.0, 7.0)
        } else {
            0.0
        };
        let dy = if dy_mm.is_finite() {
            dy_mm.clamp(-8.0, 10.0)
        } else {
            0.0
        };
        self.blocks = initial_blocks(self.table.z_mm);
        for b in &mut self.blocks {
            b.pos_mm[0] += dx;
            b.pos_mm[1] += dy;
        }
        self.elapsed_s = 0.0;
        self.drops_on_estop = 0;
        self.blocks_in_bin = 0;
        self.task_complete = false;
    }

    pub const fn table(&self) -> TableBounds {
        self.table
    }

    pub fn bin(&self) -> &BinSpec {
        &self.bin
    }

    pub const fn blocks(&self) -> &[SceneBlock; NUM_BLOCKS] {
        &self.blocks
    }

    pub fn block(&self, id: &str) -> Option<&SceneBlock> {
        self.blocks.iter().find(|b| b.id == id)
    }

    pub fn next_unplaced_block(&self) -> Option<&SceneBlock> {
        self.blocks.iter().find(|b| !b.in_bin)
    }

    pub const fn blocks_in_bin(&self) -> usize {
        self.blocks_in_bin
    }

    pub const fn task_complete(&self) -> bool {
        self.task_complete
    }

    pub const fn elapsed_s(&self) -> f64 {
        self.elapsed_s
    }

    pub const fn drops_on_estop(&self) -> u32 {
        self.drops_on_estop
    }

    /// Immediately drop any held blocks due to E-STOP; gravity integrates on subsequent ticks.
    pub fn release_all_on_estop(&mut self) -> u32 {
        let mut dropped = 0u32;
        for b in &mut self.blocks {
            if b.held_by.is_some() {
                b.held_by = None;
                b.vel_mm_s = [0.0; 3];
                self.drops_on_estop = self.drops_on_estop.saturating_add(1);
                dropped += 1;
            }
        }
        dropped
    }

    /// Advance physics by `dt_s` seconds with zero heap allocations.
    pub fn step(
        &mut self,
        dt_s: f64,
        left_tcp: [f64; 3],
        left_grip: GripFeedback,
        right_tcp: [f64; 3],
        right_grip: GripFeedback,
        estop: bool,
    ) -> SceneStepFeedback {
        let dt = dt_s.clamp(1e-4, 0.05);
        if !self.task_complete {
            self.elapsed_s += dt;
        }

        // 1. Update already-held blocks (follow holding TCP or drop on release / E-STOP).
        let mut held_idx: [Option<usize>; 2] = [None, None];
        for (idx, b) in self.blocks.iter_mut().enumerate() {
            let Some(side) = b.held_by else { continue };
            let (tcp, grip, s_idx) = match side {
                Side::Left => (left_tcp, left_grip, 0usize),
                Side::Right => (right_tcp, right_grip, 1usize),
            };
            if estop {
                b.held_by = None;
                b.vel_mm_s = [0.0; 3];
                self.drops_on_estop = self.drops_on_estop.saturating_add(1);
                continue;
            }
            if grip.force_n < GRASP_HOLD_FORCE_N || grip.width_mm > b.size_mm + 2.0 {
                b.held_by = None;
                b.vel_mm_s = [0.0; 3];
                continue;
            }
            let half = b.size_mm * 0.5;
            b.pos_mm = [tcp[0], tcp[1], tcp[2].max(self.table.z_mm + half)];
            b.vel_mm_s = [0.0; 3];
            b.in_bin = false;
            held_idx[s_idx] = Some(idx);
        }

        // 2. Detect jaw contact & grasp engagement for each side (closest unheld aligned cube).
        let mut fb = SceneStepFeedback {
            left_contact_width_mm: None,
            left_stiffness_n_per_mm: CUBE_STIFFNESS_N_PER_MM,
            right_contact_width_mm: None,
            right_stiffness_n_per_mm: CUBE_STIFFNESS_N_PER_MM,
        };

        for (s_idx, side, tcp, grip) in [
            (0usize, Side::Left, left_tcp, left_grip),
            (1usize, Side::Right, right_tcp, right_grip),
        ] {
            let contact_width = if let Some(bi) = held_idx[s_idx] {
                Some(self.blocks[bi].size_mm)
            } else {
                let mut best: Option<(usize, f64)> = None;
                for (i, b) in self.blocks.iter().enumerate() {
                    if b.held_by.is_some() {
                        continue;
                    }
                    let dxy = (tcp[0] - b.pos_mm[0]).hypot(tcp[1] - b.pos_mm[1]);
                    let dz = (tcp[2] - b.pos_mm[2]).abs();
                    if dxy <= ALIGN_TOL_XY_MM && dz <= ALIGN_TOL_Z_MM {
                        let d3 = dxy.hypot(dz);
                        if best.map_or(true, |(_, bd)| d3 < bd) {
                            best = Some((i, d3));
                        }
                    }
                }
                if let Some((bi, _)) = best {
                    let b = &mut self.blocks[bi];
                    if !estop
                        && grip.force_n >= GRASP_ATTACH_FORCE_N
                        && grip.width_mm <= b.size_mm + 1.0
                    {
                        b.held_by = Some(side);
                        let half = b.size_mm * 0.5;
                        b.pos_mm = [tcp[0], tcp[1], tcp[2].max(self.table.z_mm + half)];
                        b.vel_mm_s = [0.0; 3];
                        b.in_bin = false;
                        held_idx[s_idx] = Some(bi);
                    }
                    Some(b.size_mm)
                } else {
                    None
                }
            };
            if s_idx == 0 {
                fb.left_contact_width_mm = contact_width;
            } else {
                fb.right_contact_width_mm = contact_width;
            }
        }

        // 3. Free-body gravity + tabletop & bin floor/wall collisions.
        let (ix0, ix1, iy0, iy1) = self.bin.inner_xy();
        let rim_z = self.bin.rim_z_mm();
        for b in &mut self.blocks {
            if b.held_by.is_some() {
                continue;
            }
            let half = b.size_mm * 0.5;
            b.vel_mm_s[2] -= GRAVITY_MM_S2 * dt;
            b.pos_mm[0] += b.vel_mm_s[0] * dt;
            b.pos_mm[1] += b.vel_mm_s[1] * dt;
            b.pos_mm[2] += b.vel_mm_s[2] * dt;

            resolve_block_environment(b, &self.table, &self.bin, ix0, ix1, iy0, iy1, rim_z, half);
        }

        // 4. Pairwise non-overlapping AABB separation (fixed-size loop, zero allocation).
        for i in 0..NUM_BLOCKS {
            for j in (i + 1)..NUM_BLOCKS {
                if self.blocks[i].held_by.is_some() || self.blocks[j].held_by.is_some() {
                    continue;
                }
                let hi = self.blocks[i].size_mm * 0.5;
                let hj = self.blocks[j].size_mm * 0.5;
                let min_sep = hi + hj;
                let dz = (self.blocks[i].pos_mm[2] - self.blocks[j].pos_mm[2]).abs();
                if dz >= min_sep {
                    continue;
                }
                let dx = self.blocks[j].pos_mm[0] - self.blocks[i].pos_mm[0];
                let dy = self.blocks[j].pos_mm[1] - self.blocks[i].pos_mm[1];
                let ox = min_sep - dx.abs();
                let oy = min_sep - dy.abs();
                if ox > 0.0 && oy > 0.0 {
                    if ox <= oy {
                        let sign = if dx >= 0.0 { 1.0 } else { -1.0 };
                        let push = 0.5 * ox;
                        self.blocks[i].pos_mm[0] -= sign * push;
                        self.blocks[j].pos_mm[0] += sign * push;
                    } else {
                        let sign = if dy >= 0.0 { 1.0 } else { -1.0 };
                        let push = 0.5 * oy;
                        self.blocks[i].pos_mm[1] -= sign * push;
                        self.blocks[j].pos_mm[1] += sign * push;
                    }
                    let hi2 = self.blocks[i].size_mm * 0.5;
                    let hj2 = self.blocks[j].size_mm * 0.5;
                    resolve_block_environment(
                        &mut self.blocks[i],
                        &self.table,
                        &self.bin,
                        ix0,
                        ix1,
                        iy0,
                        iy1,
                        rim_z,
                        hi2,
                    );
                    resolve_block_environment(
                        &mut self.blocks[j],
                        &self.table,
                        &self.bin,
                        ix0,
                        ix1,
                        iy0,
                        iy1,
                        rim_z,
                        hj2,
                    );
                }
            }
        }

        // 5. Evaluate goal tracker (`blocks_in_bin`, `task_complete`).
        let mut count = 0usize;
        for b in &mut self.blocks {
            let half = b.size_mm * 0.5;
            let settled_in_bin = b.held_by.is_none()
                && b.pos_mm[0] >= ix0 + half - 1.0
                && b.pos_mm[0] <= ix1 - half + 1.0
                && b.pos_mm[1] >= iy0 + half - 1.0
                && b.pos_mm[1] <= iy1 - half + 1.0
                && b.pos_mm[2] >= self.bin.floor_z_mm + half - 1.0
                && b.pos_mm[2] <= rim_z + half
                && b.vel_mm_s[2].abs() < 20.0;
            b.in_bin = settled_in_bin;
            if settled_in_bin {
                count += 1;
            }
        }
        self.blocks_in_bin = count;
        self.task_complete = count == NUM_BLOCKS;

        fb
    }

    /// Project a scene block into normalized head-camera `(u, v, w, h)` in `[0, 1]` for `VisualServo`.
    pub fn detect_target_box(
        &self,
        block_id: &str,
        head_yaw_deg: f64,
        head_pitch_deg: f64,
    ) -> Option<TargetBox> {
        let b = self.block(block_id)?;
        Self::project_point_box(b.pos_mm, b.size_mm, head_yaw_deg, head_pitch_deg)
    }

    /// Project an arbitrary 3D robot-frame cube `(pos_mm, size_mm)` into head-camera `(u, v, w, h)`.
    pub fn project_point_box(
        pos_mm: [f64; 3],
        size_mm: f64,
        head_yaw_deg: f64,
        head_pitch_deg: f64,
    ) -> Option<TargetBox> {
        let (sy, cy) = head_yaw_deg.to_radians().sin_cos();
        let (sp, cp) = head_pitch_deg.to_radians().sin_cos();
        // Matching `kin::head_look_at`: +yaw rotates left around +z, +pitch tilts up.
        let right = [cy, sy, 0.0];
        let fwd = [-sy * cp, cy * cp, sp];
        let up = [sy * sp, -cy * sp, cp];
        let cam_pos = [
            right[0] * HEAD_CAM[0] + fwd[0] * HEAD_CAM[1] + up[0] * HEAD_CAM[2],
            right[1] * HEAD_CAM[0] + fwd[1] * HEAD_CAM[1] + up[1] * HEAD_CAM[2],
            HEAD_PITCH_Z + right[2] * HEAD_CAM[0] + fwd[2] * HEAD_CAM[1] + up[2] * HEAD_CAM[2],
        ];
        let dp = kin::sub3(pos_mm, cam_pos);
        let xc = dp[0] * right[0] + dp[1] * right[1] + dp[2] * right[2];
        let yc = dp[0] * fwd[0] + dp[1] * fwd[1] + dp[2] * fwd[2];
        let zc = dp[0] * up[0] + dp[1] * up[1] + dp[2] * up[2];
        if yc <= 20.0 {
            return None;
        }
        let half_w = (0.5 * CAM_HFOV_DEG).to_radians().tan();
        let half_h = (0.5 * CAM_VFOV_DEG).to_radians().tan();
        let u = (0.5 + (xc / yc) / (2.0 * half_w)).clamp(0.02, 0.98);
        let v = (0.5 - (zc / yc) / (2.0 * half_h)).clamp(0.02, 0.98);
        let w = ((size_mm / yc) / (2.0 * half_w)).clamp(0.04, 0.45);
        let h = ((size_mm / yc) / (2.0 * half_h)).clamp(0.04, 0.45);
        Some(TargetBox { u, v, w, h })
    }

    pub fn snapshot(
        &self,
        head_yaw_deg: f64,
        head_pitch_deg: f64,
        locked_block: Option<&str>,
        demo_phase: DemoPhase,
        demo_peak_force_n: f64,
    ) -> SceneSnapshot {
        let blocks = self
            .blocks
            .iter()
            .map(|b| SceneBlockSnapshot {
                id: b.id.to_owned(),
                label: b.label.to_owned(),
                color: b.color,
                pos_mm: b.pos_mm,
                vel_mm_s: b.vel_mm_s,
                size_mm: b.size_mm,
                mass_g: b.mass_g,
                held_by: b.held_by,
                in_bin: b.in_bin,
                camera_box: Self::project_point_box(
                    b.pos_mm,
                    b.size_mm,
                    head_yaw_deg,
                    head_pitch_deg,
                ),
            })
            .collect();
        SceneSnapshot {
            table: self.table,
            bin: self.bin.clone(),
            blocks,
            blocks_in_bin: self.blocks_in_bin,
            total_blocks: NUM_BLOCKS,
            task_complete: self.task_complete,
            elapsed_s: self.elapsed_s,
            drops_on_estop: self.drops_on_estop,
            locked_block: locked_block.map(str::to_owned),
            demo_phase,
            demo_peak_force_n,
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn resolve_block_environment(
    b: &mut SceneBlock,
    table: &TableBounds,
    bin: &BinSpec,
    ix0: f64,
    ix1: f64,
    iy0: f64,
    iy1: f64,
    rim_z: f64,
    half: f64,
) {
    let in_bin_xy = b.pos_mm[0] >= bin.x_min_mm
        && b.pos_mm[0] <= bin.x_max_mm
        && b.pos_mm[1] >= bin.y_min_mm
        && b.pos_mm[1] <= bin.y_max_mm;

    if in_bin_xy {
        if b.pos_mm[2] - half < rim_z {
            let min_x = ix0 + half;
            let max_x = ix1 - half;
            let min_y = iy0 + half;
            let max_y = iy1 - half;
            if b.pos_mm[0] < min_x {
                b.pos_mm[0] = min_x;
                b.vel_mm_s[0] = b.vel_mm_s[0].max(0.0);
            } else if b.pos_mm[0] > max_x {
                b.pos_mm[0] = max_x;
                b.vel_mm_s[0] = b.vel_mm_s[0].min(0.0);
            }
            if b.pos_mm[1] < min_y {
                b.pos_mm[1] = min_y;
                b.vel_mm_s[1] = b.vel_mm_s[1].max(0.0);
            } else if b.pos_mm[1] > max_y {
                b.pos_mm[1] = max_y;
                b.vel_mm_s[1] = b.vel_mm_s[1].min(0.0);
            }
        }
        let floor = bin.floor_z_mm + half;
        if b.pos_mm[2] <= floor {
            b.pos_mm[2] = floor;
            if b.vel_mm_s[2].abs() < 40.0 {
                b.vel_mm_s[2] = 0.0;
            } else {
                b.vel_mm_s[2] = -b.vel_mm_s[2] * 0.12;
            }
            b.vel_mm_s[0] *= 0.8;
            b.vel_mm_s[1] *= 0.8;
        }
    } else {
        // Keep outside blocks from intersecting the bin's exterior walls below rim height.
        if b.pos_mm[2] - half < rim_z {
            let ex0 = bin.x_min_mm - half;
            let ex1 = bin.x_max_mm + half;
            let ey0 = bin.y_min_mm - half;
            let ey1 = bin.y_max_mm + half;
            if b.pos_mm[0] > ex0 && b.pos_mm[0] < ex1 && b.pos_mm[1] > ey0 && b.pos_mm[1] < ey1 {
                let pen_l = b.pos_mm[0] - ex0;
                let pen_r = ex1 - b.pos_mm[0];
                let pen_b = b.pos_mm[1] - ey0;
                let pen_f = ey1 - b.pos_mm[1];
                let min_pen = pen_l.min(pen_r).min(pen_b).min(pen_f);
                if (min_pen - pen_l).abs() < 1e-9 {
                    b.pos_mm[0] = ex0;
                    b.vel_mm_s[0] = b.vel_mm_s[0].min(0.0);
                } else if (min_pen - pen_r).abs() < 1e-9 {
                    b.pos_mm[0] = ex1;
                    b.vel_mm_s[0] = b.vel_mm_s[0].max(0.0);
                } else if (min_pen - pen_b).abs() < 1e-9 {
                    b.pos_mm[1] = ey0;
                    b.vel_mm_s[1] = b.vel_mm_s[1].min(0.0);
                } else {
                    b.pos_mm[1] = ey1;
                    b.vel_mm_s[1] = b.vel_mm_s[1].max(0.0);
                }
            }
        }
        b.pos_mm[0] = b.pos_mm[0].clamp(table.x_min_mm + half, table.x_max_mm - half);
        b.pos_mm[1] = b.pos_mm[1].clamp(table.y_min_mm + half, table.y_max_mm - half);
        let floor = table.z_mm + half;
        if b.pos_mm[2] <= floor {
            b.pos_mm[2] = floor;
            if b.vel_mm_s[2].abs() < 40.0 {
                b.vel_mm_s[2] = 0.0;
            } else {
                b.vel_mm_s[2] = -b.vel_mm_s[2] * 0.12;
            }
            b.vel_mm_s[0] *= 0.8;
            b.vel_mm_s[1] *= 0.8;
        }
    }
}

fn initial_blocks(table_z_mm: f64) -> [SceneBlock; NUM_BLOCKS] {
    let rest_z = table_z_mm + CUBE_SIZE_MM * 0.5;
    [
        SceneBlock {
            id: "red_cube",
            label: "R",
            color: CubeColor::Red,
            pos_mm: [190.0, 315.0, rest_z],
            vel_mm_s: [0.0; 3],
            size_mm: CUBE_SIZE_MM,
            mass_g: 60.0,
            held_by: None,
            in_bin: false,
        },
        SceneBlock {
            id: "teal_cube",
            label: "T",
            color: CubeColor::Teal,
            pos_mm: [194.0, 362.0, rest_z],
            vel_mm_s: [0.0; 3],
            size_mm: CUBE_SIZE_MM,
            mass_g: 55.0,
            held_by: None,
            in_bin: false,
        },
        SceneBlock {
            id: "amber_cube",
            label: "A",
            color: CubeColor::Amber,
            pos_mm: [224.0, 336.0, rest_z],
            vel_mm_s: [0.0; 3],
            size_mm: CUBE_SIZE_MM,
            mass_g: 65.0,
            held_by: None,
            in_bin: false,
        },
    ]
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::kin::{arm_ik, keep_out_violations, POSE_READY, POSE_REST};
    use crate::state::FingertipKit;

    #[test]
    fn scene_waypoints_are_ik_reachable_without_keepout_violations() {
        let scene = TabletopScene::new();
        for kit in [FingertipKit::Hard, FingertipKit::FinRay] {
            let toff = kit.tcp_offset_mm();
            for b in scene.blocks() {
                assert!(!b.in_bin);
                for pt in [b.pos_mm, [b.pos_mm[0], b.pos_mm[1], HOVER_Z_MM]] {
                    let ik = arm_ik(
                        pt,
                        Side::Right,
                        None,
                        Some(POSE_READY),
                        toff,
                        Some(0.0),
                        120,
                    );
                    assert!(
                        ik.pos_err_mm < 0.5,
                        "cube {} pt {pt:?} kit {:?} err {:.2}",
                        b.id,
                        kit,
                        ik.pos_err_mm
                    );
                    let hits = keep_out_violations(ik.q, Side::Right, toff, 15.0);
                    assert!(
                        hits.is_empty(),
                        "cube {} pt {pt:?} kit {:?} keep-out {hits:?}",
                        b.id,
                        kit
                    );
                    assert!(!kin::arms_too_close(ik.q, POSE_REST, toff, toff, 90.0));
                }
            }
            for slot_idx in 0..NUM_BLOCKS {
                let pt = scene.bin().drop_slot(slot_idx);
                let ik = arm_ik(
                    pt,
                    Side::Right,
                    None,
                    Some(POSE_READY),
                    toff,
                    Some(0.0),
                    120,
                );
                assert!(
                    ik.pos_err_mm < 0.5,
                    "bin slot {slot_idx} pt {pt:?} kit {:?} err {:.2}",
                    kit,
                    ik.pos_err_mm
                );
                let hits = keep_out_violations(ik.q, Side::Right, toff, 15.0);
                assert!(
                    hits.is_empty(),
                    "bin slot {slot_idx} kit {:?} keep-out {hits:?}",
                    kit
                );
            }
        }

        // Verify every deterministic episode offset keeps all 3 cubes IK-reachable with FinRay.
        let mut perturbed = TabletopScene::new();
        let toff = FingertipKit::FinRay.tcp_offset_mm();
        for (dx, dy) in EPISODE_OFFSETS_MM {
            perturbed.reset_with_xy_offset(dx, dy);
            for b in perturbed.blocks() {
                assert!(!b.in_bin);
                assert!(
                    b.pos_mm[0] + b.size_mm * 0.5 < perturbed.bin().x_min_mm,
                    "perturbed cube {} touches bin wall at offset ({dx}, {dy})",
                    b.id
                );
                for pt in [b.pos_mm, [b.pos_mm[0], b.pos_mm[1], HOVER_Z_MM]] {
                    let ik = arm_ik(
                        pt,
                        Side::Right,
                        None,
                        Some(POSE_READY),
                        toff,
                        Some(0.0),
                        120,
                    );
                    assert!(
                        ik.pos_err_mm < 0.5,
                        "offset ({dx},{dy}) cube {} err {:.2}",
                        b.id,
                        ik.pos_err_mm
                    );
                    assert!(keep_out_violations(ik.q, Side::Right, toff, 15.0).is_empty());
                }
            }
        }
    }

    #[test]
    fn gravity_drop_bin_settlement_and_reset_work() {
        let mut scene = TabletopScene::new();
        let start_pos = scene.block("red_cube").unwrap().pos_mm;
        let idle = GripFeedback {
            width_mm: 56.0,
            force_n: 0.0,
            holding: false,
        };
        let grasping = GripFeedback {
            width_mm: 31.0,
            force_n: 6.0,
            holding: true,
        };
        let far_left = [-214.0, 120.0, 254.0];

        // Grasp red_cube and lift above bin_a slot 0.
        let fb = scene.step(0.005, far_left, idle, start_pos, grasping, false);
        assert_eq!(fb.right_contact_width_mm, Some(CUBE_SIZE_MM));
        assert_eq!(scene.block("red_cube").unwrap().held_by, Some(Side::Right));

        let drop_pt = scene.bin().drop_slot(0);
        scene.step(0.005, far_left, idle, drop_pt, grasping, false);
        assert_eq!(scene.block("red_cube").unwrap().pos_mm, drop_pt);

        // Open jaws -> cube falls under gravity and settles inside bin_a.
        for _ in 0..120 {
            scene.step(0.005, far_left, idle, drop_pt, idle, false);
        }
        let red = scene.block("red_cube").unwrap();
        assert_eq!(red.held_by, None);
        assert!(red.in_bin, "red cube did not settle in bin: {red:?}");
        assert!((red.pos_mm[2] - (scene.bin().floor_z_mm + CUBE_SIZE_MM * 0.5)).abs() < 1e-6);
        assert_eq!(scene.blocks_in_bin(), 1);

        // Reset restores all 3 cubes cleanly.
        scene.reset();
        assert_eq!(scene.blocks_in_bin(), 0);
        assert_eq!(scene.drops_on_estop(), 0);
        assert_eq!(scene.block("red_cube").unwrap().pos_mm, start_pos);
        assert!(!scene.block("red_cube").unwrap().in_bin);
    }

    #[test]
    fn detect_target_box_returns_valid_normalized_coords() {
        let scene = TabletopScene::new();
        for b in scene.blocks() {
            let box_neutral = scene
                .detect_target_box(b.id, 0.0, 0.0)
                .expect("visible from neutral");
            assert!((0.0..=1.0).contains(&box_neutral.u));
            assert!((0.0..=1.0).contains(&box_neutral.v));
            assert!(box_neutral.w > 0.0 && box_neutral.w <= 1.0);
            assert!(box_neutral.h > 0.0 && box_neutral.h <= 1.0);

            // Aiming neck directly at block centers it near (0.5, 0.5).
            let (yaw, pitch) = kin::head_look_at(b.pos_mm);
            let box_aimed = scene.detect_target_box(b.id, yaw, pitch).unwrap();
            assert!((box_aimed.u - 0.5).abs() < 0.08, "u={}", box_aimed.u);
            assert!((box_aimed.v - 0.5).abs() < 0.12, "v={}", box_aimed.v);
        }
    }
}
