//! Point scheduling primitive: logical `Ticket` decoupled from physical `StaticObstacleLock`,
//! global strict total order `OrderKey`, and exclusion-zone registry.

use alloc::string::String;
use alloc::vec::Vec;
use core::cmp::{Ordering, Reverse};

#[cfg(feature = "serde")]
use serde::{Deserialize, Serialize};

use crate::math::Vec3;
use crate::types::{
    CorridorId, ExclusionBinding, ExclusionZone, LockId, NodeId, SafetyParams, StationId,
    SwarmError, TicketId, ZoneId,
};

/// Logical mission role carried by a point-scheduling ticket.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum TicketRole {
    /// Active payload delivery / manipulation carrier.
    Payload,
    /// Precision sensing / active field sampling anchor.
    PrecisionSensor,
    /// Low-battery return-to-base charging ticket (L3-injected, AI cannot cancel).
    RtbCharge,
    /// Heterogeneous robotic arm handoff station access.
    ArmHandoff,
}

/// Target specification of a logical point ticket.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum TicketTarget {
    /// Point coordinate target.
    Position(Vec3),
    /// Named terminal handoff / charging station.
    Station { station_id: StationId, pos: Vec3 },
    /// Cross-zone migration ticket routed via an optional corridor.
    ZoneTransfer {
        from_zone: ZoneId,
        to_zone: ZoneId,
        via_corridor: Option<CorridorId>,
        station_id: Option<StationId>,
        target_pos: Vec3,
    },
}

impl TicketTarget {
    #[inline]
    pub fn position(&self) -> Vec3 {
        match *self {
            TicketTarget::Position(p) => p,
            TicketTarget::Station { pos, .. } => pos,
            TicketTarget::ZoneTransfer { target_pos, .. } => target_pos,
        }
    }
}

/// Lifecycle state of a logical ticket.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum TicketState {
    Active,
    Completed,
    Revoked,
    Expired,
}

/// Exclusive logical mission ticket (strictly decoupled from physical occupancy).
///
/// Nodes with an active ticket are exempt from anonymous-pool pairwise swaps.
/// When a node goes `Isolated`, its logical `Ticket` is revoked while its physical space
/// remains frozen in a persistent `StaticObstacleLock`.
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct Ticket {
    pub ticket_id: TicketId,
    pub node_id: NodeId,
    /// Priority tier `0..=3` (higher value = higher precedence; `3` is critical / RTB).
    pub priority: u8,
    pub role: TicketRole,
    pub target: TicketTarget,
    pub issued_at_ms: u32,
    /// `0` means no expiration; otherwise expires when `now_ms - issued_at_ms >= ttl_ms`.
    pub ttl_ms: u32,
    pub state: TicketState,
}

impl Ticket {
    #[inline]
    pub fn is_active(&self, now_ms: u32) -> bool {
        if self.state != TicketState::Active {
            return false;
        }
        if self.ttl_ms == 0 {
            return true;
        }
        now_ms.wrapping_sub(self.issued_at_ms) < self.ttl_ms
    }

    #[inline]
    pub fn clamped_priority(&self) -> u8 {
        if self.priority > 3 {
            3
        } else {
            self.priority
        }
    }
}

/// Persistent physical occupancy lock created when a node goes `Isolated` (or for physical obstacles).
///
/// Decoupled from `Ticket`: revoking a failed node's logical ticket MUST NEVER release its
/// physical occupancy lock, preventing replacement vehicles from colliding with a stalled node.
/// Only explicit physical clearance confirmation (`confirm_physical_clearance`) may remove it.
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct StaticObstacleLock {
    pub lock_id: LockId,
    /// Node that stalled here, if frozen from an `Isolated` node.
    pub source_node_id: Option<NodeId>,
    /// Frozen physical center position (last known position).
    pub center: Vec3,
    /// Horizontal exclusion radius inflated by braking + uncertainty envelope.
    pub radius_xy_m: f32,
    /// Vertical exclusion half-height (m).
    pub half_height_z_m: f32,
    /// If the node stalled inside a corridor / narrow gate, that corridor is locked closed.
    pub blocks_corridor_id: Option<CorridorId>,
    pub frozen_at_ms: u32,
    /// Human-readable reason / provenance.
    pub reason: String,
}

impl StaticObstacleLock {
    /// Computes an inflated braking-envelope `StaticObstacleLock` for a newly isolated node.
    ///
    /// Covers the full unseen coasting window `tau_unseen = max(last_tau_fb_s, params.tau_hold_s)`
    /// plus velocity uncertainty, bounded acceleration disturbance, and guaranteed minimum braking:
    /// `R = r_xy + eps_p + v * tau_unseen + eps_v * tau_unseen + 0.5 * a_dist * tau_unseen^2 + v^2 / (2 * a_brake_min)`.
    #[allow(clippy::too_many_arguments)]
    pub fn freeze_for_isolated_node(
        lock_id: LockId,
        node_id: NodeId,
        last_pos: Vec3,
        last_vel: Vec3,
        last_tau_fb_s: f32,
        blocks_corridor_id: Option<CorridorId>,
        now_ms: u32,
        params: &SafetyParams,
    ) -> Self {
        let speed = last_vel.norm();
        let tau_unseen = last_tau_fb_s.max(params.tau_hold_s).max(0.0);
        let ab = params.a_brake_min_m_s2.max(0.1);
        let ep = params.eps_p_m.max(0.0);
        let ev = params.eps_v_m_s.max(0.0);
        let ad = params.a_dist_m_s2.max(0.0);
        let coast_dist = speed * tau_unseen + ev * tau_unseen + 0.5 * ad * tau_unseen * tau_unseen;
        let brake_dist = (speed * speed) / (2.0 * ab);
        let inflated_r = params.r_xy_m + ep + coast_dist + brake_dist;
        Self {
            lock_id,
            source_node_id: Some(node_id),
            center: last_pos,
            radius_xy_m: inflated_r,
            half_height_z_m: params.r_z_cal_m.max(0.15),
            blocks_corridor_id,
            frozen_at_ms: now_ms,
            reason: String::from("isolated_node_physical_lock"),
        }
    }
}

/// Global strict total order key for deterministic right-of-way resolution.
///
/// Tuple ordering: `(is_static_or_arm, ticket_priority, Reverse(issued_at_ms), Reverse(node_id))`.
/// Because `node_id` is unique across active entities, two distinct mobile nodes can never tie.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct OrderKey {
    pub is_static_or_arm: bool,
    pub ticket_priority: u8,
    pub issued_at_ms: u32,
    pub node_id: NodeId,
}

impl OrderKey {
    #[inline]
    pub const fn mobile(node_id: NodeId, ticket_priority: u8, issued_at_ms: u32) -> Self {
        Self {
            is_static_or_arm: false,
            ticket_priority: if ticket_priority > 3 {
                3
            } else {
                ticket_priority
            },
            issued_at_ms,
            node_id,
        }
    }

    #[inline]
    pub const fn static_obstacle(obstacle_id: NodeId) -> Self {
        Self {
            is_static_or_arm: true,
            ticket_priority: 3,
            issued_at_ms: 0,
            node_id: obstacle_id,
        }
    }

    #[inline]
    fn sort_tuple(&self) -> (bool, u8, Reverse<u32>, Reverse<NodeId>) {
        (
            self.is_static_or_arm,
            self.ticket_priority,
            Reverse(self.issued_at_ms),
            Reverse(self.node_id),
        )
    }
}

impl Ord for OrderKey {
    #[inline]
    fn cmp(&self, other: &Self) -> Ordering {
        self.sort_tuple().cmp(&other.sort_tuple())
    }
}

impl PartialOrd for OrderKey {
    #[inline]
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

/// Computes ORCA avoidance responsibility weights `(alpha_a, alpha_b)` from two `OrderKey`s.
///
/// Invariant: **`alpha_a + alpha_b == 1.0` ALWAYS** (fixes the equal high-priority `0 + 0` bug).
/// - Static/Arm vs Mobile: `(0.0, 1.0)` (mobile yields 100%).
/// - Different priority mobile nodes: higher priority gets `0.1` (keeps 10% defensive margin),
///   lower priority gets `0.9`.
/// - Equal priority mobile nodes (including two equal high-priority tickets): strictly `(0.5, 0.5)`.
#[inline]
pub fn orca_responsibility(a: &OrderKey, b: &OrderKey) -> (f32, f32) {
    match (a.is_static_or_arm, b.is_static_or_arm) {
        (true, false) => (0.0, 1.0),
        (false, true) => (1.0, 0.0),
        (true, true) => (0.5, 0.5),
        (false, false) => match a.ticket_priority.cmp(&b.ticket_priority) {
            Ordering::Greater => (0.1, 0.9),
            Ordering::Less => (0.9, 0.1),
            Ordering::Equal => (0.5, 0.5),
        },
    }
}

/// Deterministic decision for a single-vehicle-wide conflict point (e.g. narrow bottleneck entry).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum SingleWidthDecision {
    /// Node `a` proceeds while node `b` yields/holds.
    AProceedsBYields,
    /// Node `b` proceeds while node `a` yields/holds.
    BProceedsAYields,
}

/// Breaks any tie at a single-node-wide conflict point using the global strict total order `OrderKey`.
#[inline]
pub fn resolve_single_width_conflict(a: &OrderKey, b: &OrderKey) -> SingleWidthDecision {
    if a >= b {
        SingleWidthDecision::AProceedsBYields
    } else {
        SingleWidthDecision::BProceedsAYields
    }
}

/// Registry for logical point tickets, physical `StaticObstacleLock`s, and hard `ExclusionZone`s.
#[derive(Debug, Clone, Default)]
pub struct PointManager {
    tickets: Vec<Ticket>,
    obstacle_locks: Vec<StaticObstacleLock>,
    exclusion_zones: Vec<ExclusionZone>,
    next_ticket_id: TicketId,
    next_lock_id: LockId,
}

impl PointManager {
    pub fn new() -> Self {
        Self {
            tickets: Vec::new(),
            obstacle_locks: Vec::new(),
            exclusion_zones: Vec::new(),
            next_ticket_id: 1,
            next_lock_id: 1,
        }
    }

    /// Validates ticket eligibility BEFORE committing any cross-resource transaction.
    ///
    /// When `trusted_l3 == false` (AI / MCP path):
    /// - `TicketRole::RtbCharge` is unconditionally rejected (cannot forge/replace L3 RTB);
    /// - Any active L3 `RtbCharge` ticket on `node_id` cannot be overridden.
    pub fn can_grant_ticket(
        &self,
        node_id: NodeId,
        role: TicketRole,
        now_ms: u32,
        trusted_l3: bool,
    ) -> Result<(), SwarmError> {
        if !trusted_l3 && role == TicketRole::RtbCharge {
            return Err(SwarmError::OperationBlocked {
                reason: String::from(
                    "TicketRole::RtbCharge is restricted to trusted L3 supervisor injector",
                ),
            });
        }
        if !trusted_l3 {
            for existing in &self.tickets {
                if existing.node_id == node_id
                    && existing.role == TicketRole::RtbCharge
                    && existing.is_active(now_ms)
                {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from("cannot override active L3 RtbCharge ticket"),
                    });
                }
            }
        }
        Ok(())
    }

    /// Grants a new logical ticket via untrusted/AI path (rejects `TicketRole::RtbCharge`
    /// and refuses overriding an active L3 `RtbCharge` ticket).
    pub fn grant_ticket(
        &mut self,
        node_id: NodeId,
        priority: u8,
        role: TicketRole,
        target: TicketTarget,
        issued_at_ms: u32,
        ttl_ms: u32,
    ) -> Result<Ticket, SwarmError> {
        self.grant_ticket_internal(node_id, priority, role, target, issued_at_ms, ttl_ms, false)
    }

    /// Trusted L3 ticket grant path (permits injecting / updating `TicketRole::RtbCharge`).
    pub fn grant_ticket_trusted(
        &mut self,
        node_id: NodeId,
        priority: u8,
        role: TicketRole,
        target: TicketTarget,
        issued_at_ms: u32,
        ttl_ms: u32,
    ) -> Result<Ticket, SwarmError> {
        self.grant_ticket_internal(node_id, priority, role, target, issued_at_ms, ttl_ms, true)
    }

    #[allow(clippy::too_many_arguments)]
    fn grant_ticket_internal(
        &mut self,
        node_id: NodeId,
        priority: u8,
        role: TicketRole,
        target: TicketTarget,
        issued_at_ms: u32,
        ttl_ms: u32,
        trusted_l3: bool,
    ) -> Result<Ticket, SwarmError> {
        self.can_grant_ticket(node_id, role, issued_at_ms, trusted_l3)?;
        // Revoke previous active tickets on this node.
        for existing in &mut self.tickets {
            if existing.node_id == node_id && existing.state == TicketState::Active {
                existing.state = TicketState::Revoked;
            }
        }
        let ticket_id = self.next_ticket_id;
        self.next_ticket_id = self.next_ticket_id.wrapping_add(1).max(1);
        let ticket = Ticket {
            ticket_id,
            node_id,
            priority: if priority > 3 { 3 } else { priority },
            role,
            target,
            issued_at_ms,
            ttl_ms,
            state: TicketState::Active,
        };
        self.tickets.push(ticket.clone());
        Ok(ticket)
    }

    /// Marks expired tickets based on `now_ms` and returns the newly expired tickets for receipt cleanup.
    pub fn expire_tickets(&mut self, now_ms: u32) -> Vec<Ticket> {
        let mut expired = Vec::new();
        for t in &mut self.tickets {
            if t.state == TicketState::Active
                && t.ttl_ms > 0
                && now_ms.wrapping_sub(t.issued_at_ms) >= t.ttl_ms
            {
                t.state = TicketState::Expired;
                expired.push(t.clone());
            }
        }
        expired
    }

    /// Completes a ticket cleanly when the node reaches its destination.
    pub fn complete_ticket(&mut self, ticket_id: TicketId) -> bool {
        for t in &mut self.tickets {
            if t.ticket_id == ticket_id && t.state == TicketState::Active {
                t.state = TicketState::Completed;
                return true;
            }
        }
        false
    }

    /// Revokes a logical ticket (forbids cancelling `RtbCharge` unless `allow_rtb_cancel` is true).
    pub fn revoke_ticket(
        &mut self,
        ticket_id: TicketId,
        allow_rtb_cancel: bool,
    ) -> Result<(), SwarmError> {
        for t in &mut self.tickets {
            if t.ticket_id == ticket_id {
                if t.role == TicketRole::RtbCharge && !allow_rtb_cancel {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from("AI cannot cancel L3 RtbCharge ticket"),
                    });
                }
                if t.state == TicketState::Active {
                    t.state = TicketState::Revoked;
                }
                return Ok(());
            }
        }
        Err(SwarmError::NotFound {
            entity: String::from("ticket"),
        })
    }

    /// Atomically handles node isolation:
    /// 1. Revokes all logical tickets held by `node_id` (allowing mission reassignment elsewhere);
    /// 2. Freezes physical occupancy into a persistent `StaticObstacleLock` (never auto-released).
    #[allow(clippy::too_many_arguments)]
    pub fn isolate_node(
        &mut self,
        node_id: NodeId,
        last_pos: Vec3,
        last_vel: Vec3,
        last_tau_fb_s: f32,
        blocks_corridor_id: Option<CorridorId>,
        now_ms: u32,
        params: &SafetyParams,
    ) -> StaticObstacleLock {
        for t in &mut self.tickets {
            if t.node_id == node_id && t.state == TicketState::Active {
                t.state = TicketState::Revoked;
            }
        }
        // If already locked for this isolated node, return existing lock (idempotent).
        for existing in &self.obstacle_locks {
            if existing.source_node_id == Some(node_id) {
                return existing.clone();
            }
        }
        let lock_id = self.next_lock_id;
        self.next_lock_id = self.next_lock_id.wrapping_add(1).max(1);
        let lock = StaticObstacleLock::freeze_for_isolated_node(
            lock_id,
            node_id,
            last_pos,
            last_vel,
            last_tau_fb_s,
            blocks_corridor_id,
            now_ms,
            params,
        );
        self.obstacle_locks.push(lock.clone());
        lock
    }

    /// Adds an explicit physical static obstacle lock (not bound to any node).
    pub fn add_static_obstacle_lock(
        &mut self,
        center: Vec3,
        radius_xy_m: f32,
        half_height_z_m: f32,
        blocks_corridor_id: Option<CorridorId>,
        now_ms: u32,
        reason: String,
    ) -> StaticObstacleLock {
        let lock_id = self.next_lock_id;
        self.next_lock_id = self.next_lock_id.wrapping_add(1).max(1);
        let lock = StaticObstacleLock {
            lock_id,
            source_node_id: None,
            center,
            radius_xy_m: radius_xy_m.max(0.01),
            half_height_z_m: half_height_z_m.max(0.01),
            blocks_corridor_id,
            frozen_at_ms: now_ms,
            reason,
        };
        self.obstacle_locks.push(lock.clone());
        lock
    }

    /// Explicitly clears a `StaticObstacleLock` ONLY after verified physical clearance
    /// (operator / external vision confirmation). Never callable automatically by AI.
    pub fn confirm_physical_clearance(&mut self, lock_id: LockId) -> Option<StaticObstacleLock> {
        let mut idx_opt = None;
        for (i, l) in self.obstacle_locks.iter().enumerate() {
            if l.lock_id == lock_id {
                idx_opt = Some(i);
                break;
            }
        }
        idx_opt.map(|idx| self.obstacle_locks.remove(idx))
    }

    /// Inserts or replaces an exclusion zone with full safety-binding and protection checks.
    ///
    /// - Unconditionally rejects unimplemented `ExclusionBinding::So101SweptFk` in S0.1;
    /// - Validates finite, bounded shape geometry;
    /// - When `allow_protected_override == false`, refuses modifying/shrinking/moving/expiring
    ///   any existing protected safety zone (such as an L3-mounted SO-101 arm envelope).
    pub fn upsert_exclusion_zone_checked(
        &mut self,
        mut zone: ExclusionZone,
        allow_protected_override: bool,
    ) -> Result<(), SwarmError> {
        if zone.binding == ExclusionBinding::So101SweptFk {
            return Err(SwarmError::OperationBlocked {
                reason: String::from("ExclusionBinding::So101SweptFk is not implemented in S0.1"),
            });
        }
        zone.shape.validate()?;
        if allow_protected_override {
            zone.protected = true;
        }
        for existing in &mut self.exclusion_zones {
            if existing.zone_id == zone.zone_id {
                if existing.is_protected() && !allow_protected_override {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from(
                            "cannot modify, shrink, move, or expire protected exclusion zone",
                        ),
                    });
                }
                *existing = zone;
                return Ok(());
            }
        }
        self.exclusion_zones.push(zone);
        Ok(())
    }

    /// Removes expired non-protected exclusion zones at `now_ms`.
    /// Protected zones with `ttl_ms == 0` are permanent; protected zones with explicit TTL
    /// also obey `is_active(now_ms)`.
    pub fn prune_expired_exclusion_zones(&mut self, now_ms: u32) {
        self.exclusion_zones.retain(|z| z.is_active(now_ms));
    }

    pub fn active_ticket_for_node(&self, node_id: NodeId, now_ms: u32) -> Option<&Ticket> {
        self.tickets
            .iter()
            .rev()
            .find(|t| t.node_id == node_id && t.is_active(now_ms))
    }

    pub fn active_tickets(&self, now_ms: u32) -> Vec<&Ticket> {
        self.tickets
            .iter()
            .filter(|t| t.is_active(now_ms))
            .collect()
    }

    pub fn obstacle_locks(&self) -> &[StaticObstacleLock] {
        &self.obstacle_locks
    }

    pub fn exclusion_zones(&self) -> &[ExclusionZone] {
        &self.exclusion_zones
    }

    pub fn is_corridor_blocked_by_obstacle(&self, corridor_id: CorridorId) -> bool {
        self.obstacle_locks
            .iter()
            .any(|l| l.blocks_corridor_id == Some(corridor_id))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn order_key_is_strict_total_order_and_equal_high_priority_uses_half_split() {
        let hi_a = OrderKey::mobile(10, 3, 100);
        let hi_b = OrderKey::mobile(20, 3, 100);
        let hi_earlier = OrderKey::mobile(30, 3, 50);
        let lo_c = OrderKey::mobile(1, 1, 10);
        let static_arm = OrderKey::static_obstacle(99);

        // Strict precedence: static > higher priority > earlier timestamp > smaller node_id
        assert!(static_arm > hi_earlier);
        assert!(hi_earlier > hi_a);
        assert!(hi_a > hi_b);
        assert!(hi_b > lo_c);

        // Equal high-priority tickets MUST yield (0.5, 0.5) (sum = 1.0, never 0+0!)
        assert_eq!(orca_responsibility(&hi_a, &hi_b), (0.5, 0.5));
        assert_eq!(orca_responsibility(&hi_a, &hi_earlier), (0.5, 0.5));

        // Different priorities yield (0.1, 0.9) and (0.9, 0.1) (sum = 1.0)
        assert_eq!(orca_responsibility(&hi_a, &lo_c), (0.1, 0.9));
        assert_eq!(orca_responsibility(&lo_c, &hi_a), (0.9, 0.1));

        // Static obstacle vs mobile yields (0.0, 1.0)
        assert_eq!(orca_responsibility(&static_arm, &hi_a), (0.0, 1.0));
        assert_eq!(orca_responsibility(&hi_a, &static_arm), (1.0, 0.0));

        // Single-width conflict deterministically picks one winner
        assert_eq!(
            resolve_single_width_conflict(&hi_a, &hi_b),
            SingleWidthDecision::AProceedsBYields
        );
        assert_eq!(
            resolve_single_width_conflict(&hi_b, &hi_a),
            SingleWidthDecision::BProceedsAYields
        );
    }

    #[test]
    fn isolate_node_revokes_logical_ticket_but_freezes_physical_obstacle_lock() {
        let params = SafetyParams::default();
        let mut pm = PointManager::new();
        let t = pm
            .grant_ticket(
                7,
                2,
                TicketRole::Payload,
                TicketTarget::Position(Vec3::new(1.0, 0.0, 0.0)),
                100,
                5_000,
            )
            .ok();
        assert!(t.is_some());
        assert!(pm.active_ticket_for_node(7, 200).is_some());

        let lock = pm.isolate_node(
            7,
            Vec3::new(0.5, 0.2, 0.0),
            Vec3::new(0.3, 0.0, 0.0),
            0.1,
            Some(3),
            300,
            &params,
        );

        // Logical ticket is revoked
        assert!(pm.active_ticket_for_node(7, 300).is_none());
        // Physical obstacle lock remains frozen and closes corridor 3
        assert_eq!(pm.obstacle_locks().len(), 1);
        assert_eq!(lock.source_node_id, Some(7));
        assert!(lock.radius_xy_m > params.r_xy_m + params.eps_p_m);
        assert!(pm.is_corridor_blocked_by_obstacle(3));

        // Only explicit physical clearance releases the lock & reopens corridor
        assert!(pm.confirm_physical_clearance(lock.lock_id).is_some());
        assert!(pm.obstacle_locks().is_empty());
        assert!(!pm.is_corridor_blocked_by_obstacle(3));
    }

    #[test]
    fn isolated_lock_radius_covers_full_unseen_coast_plus_brake_envelope() {
        // Codex B09 counterexample: v=0.30, last_tau_fb=0.035, tau_hold=0.300, a_b=1.5
        let params = SafetyParams::default();
        let lock = StaticObstacleLock::freeze_for_isolated_node(
            1,
            5,
            Vec3::ZERO,
            Vec3::new(0.30, 0.0, 0.0),
            0.035,
            None,
            1_000,
            &params,
        );
        // Must cover >= 0.06 + 0.015 + 0.30*0.30 + 0.02*0.30 + 0.5*0.2*0.09 + 0.09/3.0 = 0.210 m (> 0.165 m!)
        assert!(
            lock.radius_xy_m >= 0.209,
            "freeze radius too small for unseen coasting: {}",
            lock.radius_xy_m
        );
    }

    #[test]
    fn untrusted_grant_rejects_rtb_charge_and_protects_exclusion_zones() {
        let mut pm = PointManager::new();
        // AI path cannot forge RtbCharge
        let forged = pm.grant_ticket(
            1,
            3,
            TicketRole::RtbCharge,
            TicketTarget::Position(Vec3::ZERO),
            100,
            1,
        );
        assert!(matches!(forged, Err(SwarmError::OperationBlocked { .. })));

        // Trusted L3 path CAN inject RtbCharge, and AI cannot override it
        assert!(pm
            .grant_ticket_trusted(
                1,
                3,
                TicketRole::RtbCharge,
                TicketTarget::Position(Vec3::ZERO),
                100,
                0,
            )
            .is_ok());
        assert!(matches!(
            pm.grant_ticket(
                1,
                3,
                TicketRole::Payload,
                TicketTarget::Position(Vec3::new(1.0, 0.0, 0.0)),
                120,
                1_000,
            ),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // Protected SO-101 cylinder cannot be shrunk/replaced by untrusted caller
        let so101 = ExclusionZone::so101_default_cylinder(String::from("arm"), 0.0, 0.0, 0, 0);
        assert!(pm.upsert_exclusion_zone_checked(so101, true).is_ok());
        let shrink_attempt = ExclusionZone {
            zone_id: String::from("arm"),
            shape: crate::types::ExclusionShape::Cylinder {
                center_x: 0.0,
                center_y: 0.0,
                z_min: 0.0,
                z_max: 0.5,
                radius_m: 0.01,
            },
            binding: ExclusionBinding::Static,
            created_at_ms: 50,
            ttl_ms: 1,
            protected: false,
        };
        assert!(matches!(
            pm.upsert_exclusion_zone_checked(shrink_attempt, false),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // Unimplemented So101SweptFk is unconditionally rejected
        let fk_attempt = ExclusionZone {
            zone_id: String::from("arm_fk"),
            shape: crate::types::ExclusionShape::Capsule {
                p0: Vec3::ZERO,
                p1: Vec3::new(0.1, 0.0, 0.1),
                radius_m: 0.05,
            },
            binding: ExclusionBinding::So101SweptFk,
            created_at_ms: 50,
            ttl_ms: 0,
            protected: false,
        };
        assert!(matches!(
            pm.upsert_exclusion_zone_checked(fk_attempt, true),
            Err(SwarmError::OperationBlocked { .. })
        ));
    }
}
