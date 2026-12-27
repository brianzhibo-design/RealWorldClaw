//! Surface scheduling primitive: altitude layering (`Delta z >= r_z_cal`),
//! zone quotas & `staging_reserve`, capacity-capped feasible slot assignment,
//! and deterministic `park` / `redistribute` overflow routing.
//!
//! Pure Voronoi centroids are intentionally avoided to eliminate zero-density cell deadlocks.

use alloc::string::String;
use alloc::vec::Vec;
use core::cmp::Reverse;

#[cfg(feature = "serde")]
use serde::{Deserialize, Serialize};

use crate::math::{abs_f32, ceil_f32, floor_f32, point_in_polygon_2d, Vec2, Vec3};
use crate::point::StaticObstacleLock;
use crate::types::{ExclusionZone, LayerId, NodeId, NodeState, SafetyParams, SwarmError, ZoneId};

/// Overflow policy when available nodes exceed total admitted working quotas.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum OverflowPolicy {
    /// Deterministically route excess nodes into designated park zones.
    #[default]
    Park,
    /// Spill excess nodes into lower-priority zones with remaining capacity, then park.
    Redistribute,
}

/// Vertical traffic layer definition (`z_m` separated by at least `r_z_cal`).
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct TrafficLayer {
    pub layer_id: LayerId,
    pub z_m: f32,
    /// Dominant traffic flow heading on this layer (radians).
    pub heading_rad: f32,
}

/// Surface zone quota and capacity contract.
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SurfaceZone {
    pub zone_id: ZoneId,
    pub layer_id: LayerId,
    /// Closed 2D polygon vertices (at least 3 vertices).
    pub polygon_2d: Vec<Vec2>,
    /// Desired steady-state node count in this zone.
    pub target_quota: u16,
    /// Hard physical capacity ceiling (working slots + staging reserve).
    pub max_capacity: u16,
    /// Slots explicitly reserved as staging buffer for deadlock-free bidirectional exchange.
    pub staging_reserve: u16,
    /// Higher value = higher admission precedence.
    pub priority: u8,
    pub overflow: OverflowPolicy,
    /// Designates this zone as an overflow parking zone.
    pub is_park_zone: bool,
    /// Whether bidirectional cross-zone swaps are expected across this zone.
    pub allow_bidirectional_exchange: bool,
}

impl SurfaceZone {
    /// Maximum working slots available for steady-state quota admission (`max_capacity - staging_reserve`).
    #[inline]
    pub const fn working_capacity(&self) -> u16 {
        self.max_capacity.saturating_sub(self.staging_reserve)
    }

    /// Computes axis-aligned 2D bounding box `(min, max)` of the zone polygon.
    pub fn bounding_box(&self) -> Option<(Vec2, Vec2)> {
        let first = self.polygon_2d.first().copied()?;
        let mut min_x = first.x;
        let mut max_x = first.x;
        let mut min_y = first.y;
        let mut max_y = first.y;
        for p in self.polygon_2d.iter().skip(1) {
            if p.x < min_x {
                min_x = p.x;
            }
            if p.x > max_x {
                max_x = p.x;
            }
            if p.y < min_y {
                min_y = p.y;
            }
            if p.y > max_y {
                max_y = p.y;
            }
        }
        Some((Vec2::new(min_x, min_y), Vec2::new(max_x, max_y)))
    }

    /// Computes simple arithmetic centroid of polygon vertices (fallback anchor only).
    pub fn vertex_centroid(&self) -> Vec2 {
        if self.polygon_2d.is_empty() {
            return Vec2::ZERO;
        }
        let mut sx = 0.0_f32;
        let mut sy = 0.0_f32;
        for p in &self.polygon_2d {
            sx += p.x;
            sy += p.y;
        }
        let inv = 1.0 / (self.polygon_2d.len() as f32);
        Vec2::new(sx * inv, sy * inv)
    }
}

/// One node's assigned surface slot and target zone.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SlotAssignment {
    pub node_id: NodeId,
    pub zone_id: ZoneId,
    pub layer_id: LayerId,
    pub slot_pos: Vec3,
    pub is_park_overflow: bool,
}

/// Summary of quota satisfaction for one surface zone.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct ZoneQuotaStatus {
    pub zone_id: ZoneId,
    pub layer_id: LayerId,
    pub target_quota: u16,
    pub working_capacity: u16,
    pub staging_reserve: u16,
    pub feasible_slots: u16,
    pub assigned_count: u16,
}

/// Output of surface capacity-capped allocation & overflow routing.
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SurfaceAllocation {
    pub assignments: Vec<SlotAssignment>,
    pub zone_statuses: Vec<ZoneQuotaStatus>,
    /// Nodes that could not even fit in designated park zones (placed on safe perimeter hold).
    pub unplaced_overflow_nodes: Vec<NodeId>,
    /// Non-fatal governance warnings (e.g. bidirectional zone with `staging_reserve == 0`).
    pub warnings: Vec<String>,
}

/// Maximum allowed coordinate magnitude (meters) for surface layers and zone polygons.
/// Prevents `f32 -> i32` lattice index overflow on adversarial `1e9`-scale inputs.
pub const MAX_SURFACE_COORD_M: f32 = 10_000.0;

/// Validates pairwise layer altitude spacing: every distinct pair must satisfy `|z_a - z_b| >= r_z_cal`.
pub fn validate_layers(layers: &[TrafficLayer], required_rz_cal: f32) -> Result<(), SwarmError> {
    let req = required_rz_cal.max(0.0);
    for l in layers {
        if !l.z_m.is_finite() || abs_f32(l.z_m) > MAX_SURFACE_COORD_M || !l.heading_rad.is_finite()
        {
            return Err(SwarmError::LayerSeparationViolation {
                layer_a: l.layer_id,
                layer_b: l.layer_id,
                delta_z: 0.0,
                required_rz_cal: req,
            });
        }
    }
    for i in 0..layers.len() {
        for j in (i + 1)..layers.len() {
            let la = layers[i];
            let lb = layers[j];
            if la.layer_id == lb.layer_id {
                return Err(SwarmError::LayerSeparationViolation {
                    layer_a: la.layer_id,
                    layer_b: lb.layer_id,
                    delta_z: 0.0,
                    required_rz_cal: req,
                });
            }
            let dz = abs_f32(la.z_m - lb.z_m);
            if dz + 1e-5 < req {
                return Err(SwarmError::LayerSeparationViolation {
                    layer_a: la.layer_id,
                    layer_b: lb.layer_id,
                    delta_z: dz,
                    required_rz_cal: req,
                });
            }
        }
    }
    Ok(())
}

/// Validates a zone definition against the registered layers.
pub fn validate_zone(zone: &SurfaceZone, layers: &[TrafficLayer]) -> Result<(), SwarmError> {
    if zone.polygon_2d.len() < 3 {
        return Err(SwarmError::InvalidSurfaceZone {
            zone_id: zone.zone_id,
            reason: String::from("polygon_2d requires at least 3 vertices"),
        });
    }
    if !layers.iter().any(|l| l.layer_id == zone.layer_id) {
        return Err(SwarmError::InvalidSurfaceZone {
            zone_id: zone.zone_id,
            reason: String::from("referenced layer_id not found"),
        });
    }
    if zone.staging_reserve > zone.max_capacity {
        return Err(SwarmError::InvalidSurfaceZone {
            zone_id: zone.zone_id,
            reason: String::from("staging_reserve exceeds max_capacity"),
        });
    }
    for v in &zone.polygon_2d {
        if !v.is_finite()
            || abs_f32(v.x) > MAX_SURFACE_COORD_M
            || abs_f32(v.y) > MAX_SURFACE_COORD_M
        {
            return Err(SwarmError::InvalidSurfaceZone {
                zone_id: zone.zone_id,
                reason: String::from(
                    "polygon vertex is non-finite or exceeds MAX_SURFACE_COORD_M (10_000 m)",
                ),
            });
        }
    }
    Ok(())
}

/// Checks whether a candidate 3D slot position is clear of all frozen `StaticObstacleLock`s
/// and active `ExclusionZone`s.
pub fn is_slot_unobstructed(
    pos: Vec3,
    node_radius_xy: f32,
    locks: &[StaticObstacleLock],
    exclusions: &[ExclusionZone],
    now_ms: u32,
) -> bool {
    for lock in locks {
        let dz = abs_f32(pos.z - lock.center.z);
        if dz < lock.half_height_z_m {
            let d_xy = pos.xy().dist(lock.center.xy());
            if d_xy < lock.radius_xy_m + node_radius_xy {
                return false;
            }
        }
    }
    for ez in exclusions {
        if !ez.is_active(now_ms) {
            continue;
        }
        let (_, _, signed_dist) = ez.shape.signed_distance_and_normal(pos);
        if signed_dist < node_radius_xy {
            return false;
        }
    }
    true
}

/// Generates deterministic feasible interior slots inside a zone polygon respecting `d_slot`
/// spacing and avoiding all frozen `StaticObstacleLock`s and `ExclusionZone`s.
///
/// Returns at most `max_slots` unobstructed 3D positions at altitude `z_m`.
pub fn generate_feasible_slots(
    zone: &SurfaceZone,
    z_m: f32,
    max_slots: usize,
    params: &SafetyParams,
    locks: &[StaticObstacleLock],
    exclusions: &[ExclusionZone],
    now_ms: u32,
) -> Vec<Vec3> {
    if max_slots == 0 {
        return Vec::new();
    }
    let Some((bb_min, bb_max)) = zone.bounding_box() else {
        return Vec::new();
    };
    let spacing = params.d_slot_m.max(params.d_phys_m * 1.1).max(0.05);
    let inset = params.r_xy_m;
    let x0 = bb_min.x + inset;
    let x1 = bb_max.x - inset;
    let y0 = bb_min.y + inset;
    let y1 = bb_max.y - inset;

    let mut slots = Vec::new();

    if x0 <= x1 && y0 <= y1 {
        let span_x = (x1 - x0).min(2.0 * MAX_SURFACE_COORD_M);
        let span_y = (y1 - y0).min(2.0 * MAX_SURFACE_COORD_M);
        let raw_nx = floor_f32(span_x / spacing);
        let raw_ny = floor_f32(span_y / spacing);
        let nx = if raw_nx.is_finite() && raw_nx >= 0.0 {
            (raw_nx.min(1_000_000.0) as usize).saturating_add(1)
        } else {
            1
        };
        let ny = if raw_ny.is_finite() && raw_ny >= 0.0 {
            (raw_ny.min(1_000_000.0) as usize).saturating_add(1)
        } else {
            1
        };
        // Center the lattice inside the bounding box.
        let used_w = ((nx - 1) as f32) * spacing;
        let used_h = ((ny - 1) as f32) * spacing;
        let start_x = x0 + 0.5 * ((x1 - x0) - used_w);
        let start_y = y0 + 0.5 * ((y1 - y0) - used_h);

        // Cap lattice scan to avoid runaway iteration on huge polygons.
        let max_scan_x = nx.min(64);
        let max_scan_y = ny.min(64);
        let stride_x = if nx > 64 {
            (ceil_f32((nx as f32) / 64.0) as usize).max(1)
        } else {
            1
        };
        let stride_y = if ny > 64 {
            (ceil_f32((ny as f32) / 64.0) as usize).max(1)
        } else {
            1
        };

        for iy in 0..max_scan_y {
            let y = start_y + ((iy * stride_y) as f32) * spacing;
            for ix in 0..max_scan_x {
                let x = start_x + ((ix * stride_x) as f32) * spacing;
                let pt2 = Vec2::new(x, y);
                if !point_in_polygon_2d(pt2, &zone.polygon_2d) {
                    continue;
                }
                let pt3 = Vec3::from_xy(pt2, z_m);
                if is_slot_unobstructed(pt3, params.r_xy_m, locks, exclusions, now_ms) {
                    slots.push(pt3);
                    if slots.len() >= max_slots {
                        return slots;
                    }
                }
            }
        }
    }

    // Fallback for tight single-slot zones where inset grid misses the centroid.
    if slots.is_empty() {
        let c = zone.vertex_centroid();
        let pt3 = Vec3::from_xy(c, z_m);
        if point_in_polygon_2d(c, &zone.polygon_2d)
            && is_slot_unobstructed(pt3, params.r_xy_m, locks, exclusions, now_ms)
        {
            slots.push(pt3);
        }
    }

    slots
}

/// Manages layered traffic surfaces, zone capacities, and deterministic quota assignment.
#[derive(Debug, Clone, Default)]
pub struct SurfaceManager {
    layers: Vec<TrafficLayer>,
    zones: Vec<SurfaceZone>,
}

impl SurfaceManager {
    pub fn new() -> Self {
        Self {
            layers: Vec::new(),
            zones: Vec::new(),
        }
    }

    /// Replaces layers and zones atomically after full validation (`Delta z >= r_z_cal`, valid polygons).
    pub fn configure(
        &mut self,
        layers: Vec<TrafficLayer>,
        zones: Vec<SurfaceZone>,
        params: &SafetyParams,
    ) -> Result<(), SwarmError> {
        validate_layers(&layers, params.r_z_cal_m)?;
        for z in &zones {
            validate_zone(z, &layers)?;
        }
        // Check duplicate zone_ids
        for i in 0..zones.len() {
            for j in (i + 1)..zones.len() {
                if zones[i].zone_id == zones[j].zone_id {
                    return Err(SwarmError::InvalidSurfaceZone {
                        zone_id: zones[i].zone_id,
                        reason: String::from("duplicate zone_id"),
                    });
                }
            }
        }
        self.layers = layers;
        self.zones = zones;
        Ok(())
    }

    pub fn layers(&self) -> &[TrafficLayer] {
        &self.layers
    }

    pub fn zones(&self) -> &[SurfaceZone] {
        &self.zones
    }

    pub fn layer_z(&self, layer_id: LayerId) -> Option<f32> {
        self.layers
            .iter()
            .find(|l| l.layer_id == layer_id)
            .map(|l| l.z_m)
    }

    pub fn zone(&self, zone_id: ZoneId) -> Option<&SurfaceZone> {
        self.zones.iter().find(|z| z.zone_id == zone_id)
    }

    /// Finds the highest-priority surface zone physically containing `pos` (within layer tolerance).
    pub fn find_zone_containing(&self, pos: Vec3, z_tol_m: f32) -> Option<ZoneId> {
        let tol = z_tol_m.max(0.15);
        let mut best: Option<(u8, ZoneId)> = None;
        for z in &self.zones {
            let z_m = self.layer_z(z.layer_id).unwrap_or(0.0);
            if abs_f32(pos.z - z_m) > tol {
                continue;
            }
            if point_in_polygon_2d(pos.xy(), &z.polygon_2d) {
                let replace = match best {
                    None => true,
                    Some((bp, bid)) => z.priority > bp || (z.priority == bp && z.zone_id < bid),
                };
                if replace {
                    best = Some((z.priority, z.zone_id));
                }
            }
        }
        best.map(|(_, id)| id)
    }

    /// Performs capacity-capped admission across all non-park zones by `(Reverse(priority), zone_id)`,
    /// routes overflow via `OverflowPolicy::Redistribute` or `OverflowPolicy::Park`, and assigns
    /// anonymous-pool nodes to feasible slots via deterministic greedy + 2-opt min-cost matching.
    pub fn allocate(
        &self,
        nodes: &[NodeState],
        params: &SafetyParams,
        locks: &[StaticObstacleLock],
        exclusions: &[ExclusionZone],
        now_ms: u32,
    ) -> SurfaceAllocation {
        self.allocate_with_reservations(nodes, params, locks, exclusions, &[], &[], now_ms)
    }

    /// Capacity-capped allocation that deducts in-flight `reserved_incoming` counts per zone
    /// and avoids in-flight reserved target positions by at least `d_phys + 1e-4` (R2-B01).
    #[allow(clippy::too_many_arguments)]
    pub fn allocate_with_reservations(
        &self,
        nodes: &[NodeState],
        params: &SafetyParams,
        locks: &[StaticObstacleLock],
        exclusions: &[ExclusionZone],
        reserved_counts: &[(ZoneId, usize)],
        reserved_targets: &[(LayerId, Vec3)],
        now_ms: u32,
    ) -> SurfaceAllocation {
        let mut warnings = Vec::new();
        for z in &self.zones {
            if z.allow_bidirectional_exchange && z.staging_reserve == 0 && !z.is_park_zone {
                warnings.push(String::from(
                    "bidirectional zone configured with staging_reserve=0; saturated swaps may return E_INFEASIBLE_DEADLOCK",
                ));
            }
        }

        // Collect anonymous-pool eligible nodes (ticketed & isolated nodes are preserved untouched).
        let eligible: Vec<&NodeState> = nodes
            .iter()
            .filter(|n| n.is_anonymous_pool_eligible())
            .collect();

        // Separate working zones and park zones, sorted deterministically by (Reverse(priority), zone_id).
        let mut work_indices: Vec<usize> = self
            .zones
            .iter()
            .enumerate()
            .filter(|(_, z)| !z.is_park_zone)
            .map(|(i, _)| i)
            .collect();
        work_indices.sort_by_key(|&i| (Reverse(self.zones[i].priority), self.zones[i].zone_id));

        let mut park_indices: Vec<usize> = self
            .zones
            .iter()
            .enumerate()
            .filter(|(_, z)| z.is_park_zone)
            .map(|(i, _)| i)
            .collect();
        park_indices.sort_by_key(|&i| (Reverse(self.zones[i].priority), self.zones[i].zone_id));

        // Pre-generate feasible unobstructed slots per zone:
        // - Deduct in-flight reserved_incoming count from each zone's working capacity;
        // - Pre-seed claimed_slots with in-flight reserved 3D target coordinates;
        // - Deduplicate strictly by REAL 3D spatial distance (`|dz| < max(r_z_cal, 0.05)` AND
        //   `d_xy < d_phys + 1e-4`), so moving a zone across layers never strips 3D protection (R3-B01).
        let mut zone_slots: Vec<Vec<Vec3>> = alloc::vec![Vec::new(); self.zones.len()];
        let mut ordered_all: Vec<usize> = Vec::with_capacity(self.zones.len());
        ordered_all.extend_from_slice(&work_indices);
        ordered_all.extend_from_slice(&park_indices);
        let mut claimed_slots: Vec<Vec3> = Vec::with_capacity(reserved_targets.len());
        for &(_, pos) in reserved_targets {
            claimed_slots.push(pos);
        }
        let min_sep = params.d_phys_m + 1e-4;
        let z_sep = params.r_z_cal_m.max(0.05);

        for &zi in &ordered_all {
            let z = &self.zones[zi];
            let z_m = self.layer_z(z.layer_id).unwrap_or(0.0);
            let res_in = reserved_counts
                .iter()
                .find(|&&(zid, _)| zid == z.zone_id)
                .map(|&(_, cnt)| cnt)
                .unwrap_or(0);
            let cap = (z.working_capacity() as usize).saturating_sub(res_in);
            if cap == 0 {
                continue;
            }
            let raw_slots = generate_feasible_slots(
                z,
                z_m,
                cap.saturating_mul(2).saturating_add(reserved_targets.len()),
                params,
                locks,
                exclusions,
                now_ms,
            );
            let mut deduped = Vec::with_capacity(cap);
            for slot in raw_slots {
                if deduped.len() >= cap {
                    break;
                }
                let overlaps_existing = claimed_slots
                    .iter()
                    .any(|&c| abs_f32(slot.z - c.z) < z_sep && slot.xy().dist(c.xy()) < min_sep);
                if !overlaps_existing {
                    claimed_slots.push(slot);
                    deduped.push(slot);
                }
            }
            zone_slots[zi] = deduped;
        }

        // Phase 1: Admit up to min(target_quota, feasible_slots.len()) per working zone in priority order.
        let mut requested_slots: Vec<(ZoneId, LayerId, Vec3, bool)> = Vec::new();
        let mut zone_admitted: Vec<usize> = alloc::vec![0; self.zones.len()];
        let mut remaining_nodes = eligible.len();

        for &zi in &work_indices {
            if remaining_nodes == 0 {
                break;
            }
            let z = &self.zones[zi];
            let avail = zone_slots[zi].len();
            let cap = (z.target_quota as usize).min(avail).min(remaining_nodes);
            for slot in zone_slots[zi].iter().take(cap) {
                requested_slots.push((z.zone_id, z.layer_id, *slot, false));
            }
            zone_admitted[zi] = cap;
            remaining_nodes = remaining_nodes.saturating_sub(cap);
        }

        // Phase 2: Redistribute overflow into working zones that opt into `OverflowPolicy::Redistribute`.
        if remaining_nodes > 0 {
            for &zi in &work_indices {
                if remaining_nodes == 0 {
                    break;
                }
                let z = &self.zones[zi];
                if z.overflow != OverflowPolicy::Redistribute {
                    continue;
                }
                let used = zone_admitted[zi];
                let avail = zone_slots[zi].len().saturating_sub(used);
                let extra = avail.min(remaining_nodes);
                for slot in zone_slots[zi].iter().skip(used).take(extra) {
                    requested_slots.push((z.zone_id, z.layer_id, *slot, false));
                }
                zone_admitted[zi] += extra;
                remaining_nodes = remaining_nodes.saturating_sub(extra);
            }
        }

        // Phase 3: Deterministically route all remaining overflow nodes to designated `park` zones.
        if remaining_nodes > 0 {
            for &zi in &park_indices {
                if remaining_nodes == 0 {
                    break;
                }
                let z = &self.zones[zi];
                let avail = zone_slots[zi].len();
                let take = avail.min(remaining_nodes);
                for slot in zone_slots[zi].iter().take(take) {
                    requested_slots.push((z.zone_id, z.layer_id, *slot, true));
                }
                zone_admitted[zi] = take;
                remaining_nodes = remaining_nodes.saturating_sub(take);
            }
        }

        // Phase 4: Deterministic greedy + 2-opt min-cost assignment of eligible nodes to requested_slots.
        let m = eligible.len().min(requested_slots.len());
        let mut node_used = alloc::vec![false; eligible.len()];
        let mut slot_to_node: Vec<usize> = Vec::with_capacity(m);

        for &(_, _, slot_pos, _) in requested_slots.iter().take(m) {
            let mut best_ni = None;
            let mut best_d2 = f32::INFINITY;
            for (ni, node) in eligible.iter().enumerate() {
                if node_used[ni] {
                    continue;
                }
                let d2 = node.pos.dist_sq(slot_pos);
                if d2 < best_d2 {
                    best_d2 = d2;
                    best_ni = Some(ni);
                }
            }
            if let Some(ni) = best_ni {
                node_used[ni] = true;
                slot_to_node.push(ni);
            }
        }

        // 2-opt improvement passes to minimize total squared travel distance (deterministic).
        let assigned_len = slot_to_node.len();
        for _pass in 0..4 {
            let mut improved = false;
            for a in 0..assigned_len {
                for b in (a + 1)..assigned_len {
                    let na = eligible[slot_to_node[a]].pos;
                    let nb = eligible[slot_to_node[b]].pos;
                    let sa = requested_slots[a].2;
                    let sb = requested_slots[b].2;
                    let old_cost = na.dist_sq(sa) + nb.dist_sq(sb);
                    let new_cost = na.dist_sq(sb) + nb.dist_sq(sa);
                    if new_cost + 1e-6 < old_cost {
                        slot_to_node.swap(a, b);
                        improved = true;
                    }
                }
            }
            if !improved {
                break;
            }
        }

        let mut assignments = Vec::with_capacity(assigned_len);
        for (slot_idx, &ni) in slot_to_node.iter().enumerate() {
            let (zone_id, layer_id, slot_pos, is_park_overflow) = requested_slots[slot_idx];
            assignments.push(SlotAssignment {
                node_id: eligible[ni].node_id,
                zone_id,
                layer_id,
                slot_pos,
                is_park_overflow,
            });
        }

        let mut unplaced_overflow_nodes = Vec::new();
        for (ni, node) in eligible.iter().enumerate() {
            if !node_used[ni] {
                unplaced_overflow_nodes.push(node.node_id);
            }
        }

        let mut zone_statuses = Vec::with_capacity(self.zones.len());
        for (zi, z) in self.zones.iter().enumerate() {
            zone_statuses.push(ZoneQuotaStatus {
                zone_id: z.zone_id,
                layer_id: z.layer_id,
                target_quota: z.target_quota,
                working_capacity: z.working_capacity(),
                staging_reserve: z.staging_reserve,
                feasible_slots: zone_slots[zi].len() as u16,
                assigned_count: zone_admitted[zi] as u16,
            });
        }

        SurfaceAllocation {
            assignments,
            zone_statuses,
            unplaced_overflow_nodes,
            warnings,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::types::NodeMotionKind;

    fn rect_poly(x0: f32, y0: f32, x1: f32, y1: f32) -> Vec<Vec2> {
        alloc::vec![
            Vec2::new(x0, y0),
            Vec2::new(x1, y0),
            Vec2::new(x1, y1),
            Vec2::new(x0, y1),
        ]
    }

    #[test]
    fn rejects_layers_closer_than_rz_cal() {
        let params = SafetyParams {
            r_z_cal_m: 0.35,
            ..SafetyParams::default()
        };
        let layers_bad = alloc::vec![
            TrafficLayer {
                layer_id: 0,
                z_m: 0.50,
                heading_rad: 0.0,
            },
            TrafficLayer {
                layer_id: 1,
                z_m: 0.80, // delta_z = 0.30 < 0.35
                heading_rad: core::f32::consts::PI,
            },
        ];
        let mut sm = SurfaceManager::new();
        let res = sm.configure(layers_bad, Vec::new(), &params);
        assert!(matches!(
            res,
            Err(SwarmError::LayerSeparationViolation { .. })
        ));

        let layers_ok = alloc::vec![
            TrafficLayer {
                layer_id: 0,
                z_m: 0.50,
                heading_rad: 0.0,
            },
            TrafficLayer {
                layer_id: 1,
                z_m: 0.90, // delta_z = 0.40 >= 0.35
                heading_rad: core::f32::consts::PI,
            },
        ];
        assert!(sm.configure(layers_ok, Vec::new(), &params).is_ok());
    }

    #[test]
    fn capacity_capped_allocation_respects_staging_reserve_and_routes_overflow_to_park() {
        let params = SafetyParams::default();
        let layers = alloc::vec![TrafficLayer {
            layer_id: 0,
            z_m: 0.0,
            heading_rad: 0.0,
        }];
        let zones = alloc::vec![
            SurfaceZone {
                zone_id: 1,
                layer_id: 0,
                polygon_2d: rect_poly(0.0, 0.0, 2.0, 2.0),
                target_quota: 5,
                max_capacity: 4,
                staging_reserve: 1, // working_capacity = 3
                priority: 2,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: true,
            },
            SurfaceZone {
                zone_id: 99,
                layer_id: 0,
                polygon_2d: rect_poly(3.0, 0.0, 5.0, 2.0),
                target_quota: 0,
                max_capacity: 10,
                staging_reserve: 0,
                priority: 0,
                overflow: OverflowPolicy::Park,
                is_park_zone: true,
                allow_bidirectional_exchange: false,
            },
        ];
        let mut sm = SurfaceManager::new();
        assert!(sm.configure(layers, zones, &params).is_ok());

        let nodes: Vec<NodeState> = (0..6)
            .map(|id| {
                NodeState::new(
                    id,
                    NodeMotionKind::PlanarDiffDrive,
                    Vec3::new(0.2 * (id as f32), 0.2, 0.0),
                    &params,
                )
            })
            .collect();

        let alloc = sm.allocate(&nodes, &params, &[], &[], 0);
        let in_work = alloc
            .assignments
            .iter()
            .filter(|a| a.zone_id == 1 && !a.is_park_overflow)
            .count();
        let in_park = alloc
            .assignments
            .iter()
            .filter(|a| a.zone_id == 99 && a.is_park_overflow)
            .count();
        assert_eq!(in_work, 3); // capped at max_capacity - staging_reserve = 3
        assert_eq!(in_park, 3); // overflow routed to park
        assert!(alloc.unplaced_overflow_nodes.is_empty());
    }

    #[test]
    fn feasible_slot_generator_avoids_frozen_obstacle_locks_and_so101_cylinder() {
        let params = SafetyParams::default();
        let layers = alloc::vec![TrafficLayer {
            layer_id: 0,
            z_m: 0.0,
            heading_rad: 0.0,
        }];
        let zone = SurfaceZone {
            zone_id: 1,
            layer_id: 0,
            polygon_2d: rect_poly(-1.0, -1.0, 1.0, 1.0),
            target_quota: 20,
            max_capacity: 20,
            staging_reserve: 0,
            priority: 1,
            overflow: OverflowPolicy::Park,
            is_park_zone: false,
            allow_bidirectional_exchange: false,
        };
        let lock = StaticObstacleLock {
            lock_id: 1,
            source_node_id: Some(7),
            center: Vec3::new(0.6, 0.6, 0.0),
            radius_xy_m: 0.25,
            half_height_z_m: 0.3,
            blocks_corridor_id: None,
            frozen_at_ms: 0,
            reason: String::from("stalled"),
        };
        let so101 = ExclusionZone::so101_default_cylinder(String::from("so101"), 0.0, 0.0, 0, 0);

        let mut sm = SurfaceManager::new();
        assert!(sm
            .configure(layers, alloc::vec![zone.clone()], &params)
            .is_ok());
        let slots = generate_feasible_slots(
            &zone,
            0.0,
            20,
            &params,
            core::slice::from_ref(&lock),
            core::slice::from_ref(&so101),
            10,
        );
        assert!(!slots.is_empty());
        for s in slots {
            // Every generated slot must be strictly outside both the SO-101 cylinder and the frozen lock!
            assert!(s.xy().norm() >= 0.42 + params.r_xy_m - 1e-4);
            assert!(s.xy().dist(lock.center.xy()) >= lock.radius_xy_m + params.r_xy_m - 1e-4);
        }
    }

    #[test]
    fn rejects_extreme_1e9_polygon_coords_and_deduplicates_overlapping_zones() {
        let params = SafetyParams::default();
        let layers = alloc::vec![TrafficLayer {
            layer_id: 0,
            z_m: 0.0,
            heading_rad: 0.0,
        }];
        let huge_zone = SurfaceZone {
            zone_id: 1,
            layer_id: 0,
            polygon_2d: rect_poly(0.0, 0.0, 1e9, 1e9),
            target_quota: 2,
            max_capacity: 2,
            staging_reserve: 0,
            priority: 1,
            overflow: OverflowPolicy::Park,
            is_park_zone: false,
            allow_bidirectional_exchange: false,
        };
        let mut sm = SurfaceManager::new();
        assert!(matches!(
            sm.configure(layers.clone(), alloc::vec![huge_zone], &params),
            Err(SwarmError::InvalidSurfaceZone { .. })
        ));

        // Two overlapping zones with identical polygon must NOT assign identical coordinates to 2 nodes!
        let z1 = SurfaceZone {
            zone_id: 1,
            layer_id: 0,
            polygon_2d: rect_poly(0.0, 0.0, 1.0, 1.0),
            target_quota: 1,
            max_capacity: 1,
            staging_reserve: 0,
            priority: 2,
            overflow: OverflowPolicy::Park,
            is_park_zone: false,
            allow_bidirectional_exchange: false,
        };
        let z2 = SurfaceZone {
            zone_id: 2,
            layer_id: 0,
            polygon_2d: rect_poly(0.0, 0.0, 1.0, 1.0),
            target_quota: 1,
            max_capacity: 1,
            staging_reserve: 0,
            priority: 1,
            overflow: OverflowPolicy::Park,
            is_park_zone: false,
            allow_bidirectional_exchange: false,
        };
        assert!(sm.configure(layers, alloc::vec![z1, z2], &params).is_ok());
        let nodes = alloc::vec![
            NodeState::new(0, NodeMotionKind::PlanarDiffDrive, Vec3::ZERO, &params),
            NodeState::new(
                1,
                NodeMotionKind::PlanarDiffDrive,
                Vec3::new(0.5, 0.0, 0.0),
                &params,
            ),
        ];
        let alloc = sm.allocate(&nodes, &params, &[], &[], 0);
        assert_eq!(alloc.assignments.len(), 2);
        let sep = alloc.assignments[0]
            .slot_pos
            .dist(alloc.assignments[1].slot_pos);
        assert!(
            sep >= params.d_phys_m,
            "overlapping zones assigned slots closer than d_phys: sep={sep}"
        );
    }
}
