//! Cross-resource atomic transaction planner:
//! - Canonical total lock ordering: `ZoneQuota < StagingBay < CorridorEntry < StationLock`
//! - Unique transaction IDs (`tx_id: u64`) with idempotent `complete_migration` and `rollback_receipt`
//! - Two-phase prepare/commit on transactional copies with zero partial hold on failure
//! - Real lock acquisition for `DirectCommit`, `StagedSwap`, `ParallelRingCommit`, and `reserve_station`
//! - Explicit `O(V + E)` wait-for graph cycle detection returning deterministic `E_INFEASIBLE_DEADLOCK`
//! - Safe surface reconfiguration via `reconcile_zones` preserving in-flight reservations.

use alloc::string::String;
use alloc::vec::Vec;

#[cfg(feature = "serde")]
use serde::{Deserialize, Serialize};

use crate::types::{CorridorId, NodeId, StagingBayId, StationId, SwarmError, ZoneId};

/// Standardized deterministic error code for cross-resource saturation deadlocks.
pub const ERR_INFEASIBLE_DEADLOCK: &str = "E_INFEASIBLE_DEADLOCK";

/// Canonical lock-order resource identifier.
///
/// Variant declaration order enforces the strict global lock acquisition hierarchy:
/// `ZoneQuota < StagingBay < CorridorEntry < StationLock`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum ResourceId {
    ZoneQuota(ZoneId),
    StagingBay(StagingBayId),
    CorridorEntry(CorridorId),
    StationLock(StationId),
}

/// Runtime capacity snapshot of a surface zone inside the transaction planner.
#[derive(Debug, Clone, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct ZoneResourceState {
    pub zone_id: ZoneId,
    /// Total physical capacity (`working_capacity + staging_reserve`).
    pub max_capacity: u16,
    /// Dedicated staging buffer slots reserved for deadlock-free bidirectional swaps.
    pub staging_reserve: u16,
    /// Nodes currently occupying working slots in this zone.
    pub occupants: Vec<NodeId>,
    /// Nodes holding incoming working-slot reservations for this zone.
    pub reserved_incoming: Vec<NodeId>,
    /// Nodes currently occupying staging-bay slots attached to this zone.
    pub staging_occupants: Vec<NodeId>,
}

impl ZoneResourceState {
    #[inline]
    pub const fn working_capacity(&self) -> u16 {
        self.max_capacity.saturating_sub(self.staging_reserve)
    }

    #[inline]
    pub fn free_working_slots(&self) -> usize {
        let used = self
            .occupants
            .len()
            .saturating_add(self.reserved_incoming.len());
        (self.working_capacity() as usize).saturating_sub(used)
    }

    #[inline]
    pub fn free_staging_slots(&self) -> usize {
        (self.staging_reserve as usize).saturating_sub(self.staging_occupants.len())
    }
}

/// External standalone staging bay (e.g. corridor port turnout) usable by cross-zone swaps.
#[derive(Debug, Clone, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct ExternalStagingBay {
    pub bay_id: StagingBayId,
    pub capacity: u16,
    pub occupants: Vec<NodeId>,
}

impl ExternalStagingBay {
    #[inline]
    pub fn free_slots(&self) -> usize {
        (self.capacity as usize).saturating_sub(self.occupants.len())
    }
}

/// Corridor topology metadata needed to distinguish single-file bottlenecks from parallel one-way rings.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct CorridorResourceState {
    pub corridor_id: CorridorId,
    pub is_single_file: bool,
    pub is_one_way_only: bool,
    pub closed_by_obstacle: bool,
}

/// Terminal station exclusive lock state.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct StationResourceState {
    pub station_id: StationId,
    pub holder: Option<NodeId>,
}

/// A cross-resource migration request (point ticket moving a node across zones / corridors / stations).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct MigrationRequest {
    pub node_id: NodeId,
    pub from_zone: ZoneId,
    pub to_zone: ZoneId,
    pub via_corridor: Option<CorridorId>,
    pub station_id: Option<StationId>,
}

/// Atomic reservation receipt holding resources strictly in canonical `ResourceId` order.
#[derive(Debug, Clone, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct ReservationReceipt {
    /// Unique monotonic transaction ID for idempotent commit/rollback (never conflates same-node txs).
    pub tx_id: u64,
    pub node_id: NodeId,
    pub from_zone: ZoneId,
    pub to_zone: ZoneId,
    /// Actual staging bay reserved by this receipt (if any), used for exact cleanup on completion/rollback.
    pub reserved_staging_bay: Option<StagingBayId>,
    pub locks_in_canonical_order: Vec<ResourceId>,
}

/// Single step in a deadlock-free multi-phase staged swap plan.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SwapPhaseStep {
    /// 1-indexed sequential phase number (`u16` to prevent wraparound on large cycles).
    pub phase: u16,
    pub node_id: NodeId,
    pub from_resource: ResourceId,
    pub to_resource: ResourceId,
    pub via_corridor: Option<CorridorId>,
}

/// Result of cross-resource atomic transaction evaluation.
#[derive(Debug, Clone, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum TransactionOutcome {
    /// All requested migrations fit directly into free capacities and committed atomically.
    DirectCommit { receipts: Vec<ReservationReceipt> },
    /// Saturated cycle resolved deterministically via a reserved `StagingBay` multi-phase swap.
    StagedSwap {
        staging_bay_id: StagingBayId,
        steps: Vec<SwapPhaseStep>,
        receipts: Vec<ReservationReceipt>,
    },
    /// Saturated cycle resolved via disjoint parallel one-way corridors (conflict-free ring permutation).
    ParallelRingCommit {
        cycle_nodes: Vec<NodeId>,
        receipts: Vec<ReservationReceipt>,
    },
}

/// Internal per-transaction ownership ledger guaranteeing exact, idempotent cleanup by `tx_id`.
#[derive(Debug, Clone, PartialEq, Eq)]
struct ActiveTxRecord {
    tx_id: u64,
    group_id: Option<u64>,
    is_parallel_ring: bool,
    /// For `StagedSwap`: `0` = not yet in staging, `1` = Phase 1 completed (vacated `from_zone`, parked in staging).
    staged_phase: u8,
    node_id: NodeId,
    from_zone: Option<ZoneId>,
    to_zone: Option<ZoneId>,
    corridor_id: Option<CorridorId>,
    reserved_incoming_zone: Option<ZoneId>,
    reserved_staging_zone: Option<ZoneId>,
    reserved_external_bay: Option<StagingBayId>,
    reserved_station: Option<StationId>,
}

/// Cross-resource transaction planner with canonical lock order, atomic rollback,
/// exact `tx_id` tracking, and `O(V + E)` wait-for graph cycle detection.
#[derive(Debug, Clone, Default)]
pub struct TransactionPlanner {
    zones: Vec<ZoneResourceState>,
    external_bays: Vec<ExternalStagingBay>,
    corridors: Vec<CorridorResourceState>,
    stations: Vec<StationResourceState>,
    /// Active pending requests tracked across incremental ticket submissions.
    pending_waiters: Vec<MigrationRequest>,
    /// Live committed transactions indexed by unique `tx_id`.
    active_txs: Vec<ActiveTxRecord>,
    next_tx_id: u64,
    next_group_id: u64,
}

impl TransactionPlanner {
    pub fn new() -> Self {
        Self {
            zones: Vec::new(),
            external_bays: Vec::new(),
            corridors: Vec::new(),
            stations: Vec::new(),
            pending_waiters: Vec::new(),
            active_txs: Vec::new(),
            next_tx_id: 1,
            next_group_id: 1,
        }
    }

    pub fn upsert_zone(&mut self, zone: ZoneResourceState) {
        if let Some(z) = self.zones.iter_mut().find(|z| z.zone_id == zone.zone_id) {
            *z = zone;
        } else {
            self.zones.push(zone);
        }
    }

    /// Reconciles zone topology atomically during `set_surface_quota`:
    /// - Preserves in-flight `reserved_incoming` and `staging_occupants` on retained zones;
    /// - Unconditionally rejects shrinking ANY zone below `occupants.len() + reserved_incoming.len()`
    ///   (R3-B04: prevents `current_occupants > working_capacity` even when no migration is in flight);
    /// - Rejects removing any zone while in-flight reservations remain;
    /// - Purges deleted idle zones (eliminating ghost zones) and invalidates stale waiters.
    pub fn reconcile_zones(
        &mut self,
        mut new_zones: Vec<ZoneResourceState>,
    ) -> Result<(), SwarmError> {
        for old_z in &self.zones {
            let has_inflight =
                !old_z.reserved_incoming.is_empty() || !old_z.staging_occupants.is_empty();
            if let Some(nz) = new_zones.iter_mut().find(|z| z.zone_id == old_z.zone_id) {
                // Preserve live in-flight reservations and staging occupants!
                nz.reserved_incoming = old_z.reserved_incoming.clone();
                nz.staging_occupants = old_z.staging_occupants.clone();
            } else if has_inflight {
                return Err(SwarmError::OperationBlocked {
                    reason: String::from(
                        "cannot remove zone while active in-flight reservations remain",
                    ),
                });
            }
        }
        // R3-B04: Unconditionally check EVERY candidate zone's working & staging capacities!
        for nz in &new_zones {
            let needed_work = nz
                .occupants
                .len()
                .saturating_add(nz.reserved_incoming.len());
            if needed_work > nz.working_capacity() as usize {
                return Err(SwarmError::OperationBlocked {
                    reason: String::from(
                        "cannot shrink zone working_capacity below current occupants + in-flight reservations",
                    ),
                });
            }
            if nz.staging_occupants.len() > nz.staging_reserve as usize {
                return Err(SwarmError::OperationBlocked {
                    reason: String::from(
                        "cannot shrink staging_reserve below active staging occupants",
                    ),
                });
            }
        }

        // Atomically replace zone table (zero ghost zones) and prune stale waiters.
        self.zones = new_zones;
        self.prune_stale_waiters();
        Ok(())
    }

    pub fn upsert_external_staging_bay(&mut self, bay: ExternalStagingBay) {
        if let Some(b) = self
            .external_bays
            .iter_mut()
            .find(|b| b.bay_id == bay.bay_id)
        {
            *b = bay;
        } else {
            self.external_bays.push(bay);
        }
    }

    pub fn upsert_corridor(&mut self, corridor: CorridorResourceState) {
        if let Some(c) = self
            .corridors
            .iter_mut()
            .find(|c| c.corridor_id == corridor.corridor_id)
        {
            *c = corridor;
        } else {
            self.corridors.push(corridor);
        }
    }

    pub fn upsert_station(&mut self, station: StationResourceState) {
        if let Some(s) = self
            .stations
            .iter_mut()
            .find(|s| s.station_id == station.station_id)
        {
            *s = station;
        } else {
            self.stations.push(station);
        }
    }

    pub fn zones(&self) -> &[ZoneResourceState] {
        &self.zones
    }

    pub fn stations(&self) -> &[StationResourceState] {
        &self.stations
    }

    pub fn pending_waiters(&self) -> &[MigrationRequest] {
        &self.pending_waiters
    }

    pub fn active_tx_count(&self) -> usize {
        self.active_txs.len()
    }

    /// True if any live uncommitted transaction currently holds a reservation on `corridor_id` (R3-B04).
    pub fn is_corridor_reserved(&self, corridor_id: CorridorId) -> bool {
        self.active_txs
            .iter()
            .any(|t| t.corridor_id == Some(corridor_id))
    }

    /// Clears pending waiter record for a node (e.g. when its ticket completes, is replaced, or is isolated).
    pub fn clear_waiter(&mut self, node_id: NodeId) {
        self.pending_waiters.retain(|r| r.node_id != node_id);
    }

    /// Removes any pending waiter whose referenced zones/corridors no longer exist, are closed,
    /// or where `node_id` no longer occupies `from_zone`.
    pub fn prune_stale_waiters(&mut self) {
        let zones = &self.zones;
        let corridors = &self.corridors;
        self.pending_waiters.retain(|w| {
            let from_ok = zones
                .iter()
                .find(|z| z.zone_id == w.from_zone)
                .map(|z| z.occupants.contains(&w.node_id))
                .unwrap_or(false);
            let to_ok = zones.iter().any(|z| z.zone_id == w.to_zone);
            let cor_ok = match w.via_corridor {
                None => true,
                Some(cid) => corridors
                    .iter()
                    .find(|c| c.corridor_id == cid)
                    .map(|c| !c.closed_by_obstacle)
                    .unwrap_or(false),
            };
            from_ok && to_ok && cor_ok
        });
    }

    /// Atomically reserves an exclusive `StationLock(station_id)` for a standalone station ticket.
    pub fn reserve_station(
        &mut self,
        node_id: NodeId,
        station_id: StationId,
    ) -> Result<ReservationReceipt, SwarmError> {
        if let Some(st) = self
            .stations
            .iter_mut()
            .find(|s| s.station_id == station_id)
        {
            if let Some(holder) = st.holder {
                if holder != node_id {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from("station already held by another node"),
                    });
                }
            }
            st.holder = Some(node_id);
        } else {
            self.stations.push(StationResourceState {
                station_id,
                holder: Some(node_id),
            });
        }
        let tx_id = self.alloc_tx_id();
        self.active_txs.push(ActiveTxRecord {
            tx_id,
            group_id: None,
            is_parallel_ring: false,
            staged_phase: 0,
            node_id,
            from_zone: None,
            to_zone: None,
            corridor_id: None,
            reserved_incoming_zone: None,
            reserved_staging_zone: None,
            reserved_external_bay: None,
            reserved_station: Some(station_id),
        });
        Ok(ReservationReceipt {
            tx_id,
            node_id,
            from_zone: 0,
            to_zone: 0,
            reserved_staging_bay: None,
            locks_in_canonical_order: alloc::vec![ResourceId::StationLock(station_id)],
        })
    }

    /// Commits a coordinated batch of migration requests atomically (permits multi-node
    /// `StagedSwap` / `ParallelRingCommit` when all cycle participants are present in the batch).
    pub fn prepare_and_commit(
        &mut self,
        requests: &[MigrationRequest],
    ) -> Result<TransactionOutcome, SwarmError> {
        let allow_multi_cycle = requests.len() >= 2;
        self.prepare_and_commit_internal(requests, allow_multi_cycle)
    }

    /// Evaluates a single-node migration request (used by `SwarmScheduler::grant_ticket`).
    ///
    /// - If the request completes an unbuffered wait-for cycle with a pending waiter, deterministically
    ///   returns `E_INFEASIBLE_DEADLOCK` (preserving the Codex incremental counterexample);
    /// - Never unilaterally commits a multi-node `StagedSwap` / `ParallelRingCommit` for only the
    ///   second arriving node without coordinated batch authorization.
    pub fn prepare_and_commit_single(
        &mut self,
        request: MigrationRequest,
    ) -> Result<TransactionOutcome, SwarmError> {
        self.prepare_and_commit_internal(&[request], false)
    }

    fn prepare_and_commit_internal(
        &mut self,
        requests: &[MigrationRequest],
        allow_multi_node_cycle_commit: bool,
    ) -> Result<TransactionOutcome, SwarmError> {
        if requests.is_empty() {
            return Ok(TransactionOutcome::DirectCommit {
                receipts: Vec::new(),
            });
        }

        // Prune stale waiters before validating or constructing wait-for dependencies.
        self.prune_stale_waiters();

        // Phase 1a: Full static validation of incoming requests (ZERO mutation yet).
        for (i, req) in requests.iter().enumerate() {
            // R2-B04: Reject if node already has an unfinished active transaction.
            if self.active_txs.iter().any(|t| t.node_id == req.node_id) {
                return Err(SwarmError::OperationBlocked {
                    reason: String::from("node already has an active unfinished transaction"),
                });
            }
            // Batch node uniqueness (M01)
            for other in requests.iter().skip(i + 1) {
                if other.node_id == req.node_id {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from("duplicate node_id inside migration batch"),
                    });
                }
                // Station exclusivity within same batch (B05)
                if let (Some(s1), Some(s2)) = (req.station_id, other.station_id) {
                    if s1 == s2 {
                        return Err(SwarmError::OperationBlocked {
                            reason: String::from(
                                "multiple nodes in batch requested the same exclusive StationId",
                            ),
                        });
                    }
                }
            }

            // Both zones must exist
            let Some(from_z) = self.zones.iter().find(|z| z.zone_id == req.from_zone) else {
                return Err(SwarmError::NotFound {
                    entity: String::from("from_zone"),
                });
            };
            if !self.zones.iter().any(|z| z.zone_id == req.to_zone) {
                return Err(SwarmError::NotFound {
                    entity: String::from("to_zone"),
                });
            }
            // R2-B02: Unconditionally verify `from_zone` actually contains `req.node_id`
            // (NEVER bypass when `from_zone == to_zone`!).
            if !from_z.occupants.contains(&req.node_id) {
                return Err(SwarmError::OperationBlocked {
                    reason: String::from("node does not currently occupy declared from_zone"),
                });
            }
            // Referenced corridor MUST exist and MUST NOT be closed by StaticObstacleLock (B07)
            if let Some(cid) = req.via_corridor {
                let Some(cor) = self.corridors.iter().find(|c| c.corridor_id == cid) else {
                    return Err(SwarmError::NotFound {
                        entity: String::from("corridor"),
                    });
                };
                if cor.closed_by_obstacle {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from("corridor closed by StaticObstacleLock"),
                    });
                }
            }
        }

        // Phase 1b: Try direct two-phase commit on cloned state (succeeds iff ALL requests fit cleanly).
        if let Some(receipts) = self.try_direct_commit_all(requests) {
            for req in requests {
                self.pending_waiters.retain(|r| r.node_id != req.node_id);
            }
            return Ok(TransactionOutcome::DirectCommit { receipts });
        }

        // Build combined set of live pending waiters + incoming requests for Wait-For Graph cycle detection.
        let mut combined: Vec<MigrationRequest> = self.pending_waiters.clone();
        for &req in requests {
            if let Some(existing) = combined.iter_mut().find(|r| r.node_id == req.node_id) {
                *existing = req;
            } else {
                combined.push(req);
            }
        }

        if let Some(cycle_idx) = self.detect_wait_for_cycle(&combined) {
            let cycle_reqs: Vec<MigrationRequest> =
                cycle_idx.iter().map(|&i| combined[i]).collect();
            let cycle_nodes: Vec<NodeId> = cycle_reqs.iter().map(|r| r.node_id).collect();
            let mut bottleneck_zones: Vec<ZoneId> = Vec::new();
            let mut bottleneck_corridors: Vec<CorridorId> = Vec::new();
            for r in &cycle_reqs {
                if !bottleneck_zones.contains(&r.to_zone) {
                    bottleneck_zones.push(r.to_zone);
                }
                if !bottleneck_zones.contains(&r.from_zone) {
                    bottleneck_zones.push(r.from_zone);
                }
                if let Some(cid) = r.via_corridor {
                    if !bottleneck_corridors.contains(&cid) {
                        bottleneck_corridors.push(cid);
                    }
                }
            }

            // Check whether cycle members collide on the SAME exclusive StationId (B05).
            let mut cycle_station_conflict = false;
            for i in 0..cycle_reqs.len() {
                for j in (i + 1)..cycle_reqs.len() {
                    if let (Some(s1), Some(s2)) =
                        (cycle_reqs[i].station_id, cycle_reqs[j].station_id)
                    {
                        if s1 == s2 {
                            cycle_station_conflict = true;
                        }
                    }
                }
            }

            // Determine non-cycle requests from `requests` that must ALSO commit atomically (B05).
            let non_cycle_reqs: Vec<MigrationRequest> = requests
                .iter()
                .copied()
                .filter(|r| !cycle_nodes.contains(&r.node_id))
                .collect();

            // Check if all cycle members are present in `requests` (coordinated batch).
            let all_cycle_in_batch = cycle_nodes
                .iter()
                .all(|nid| requests.iter().any(|r| r.node_id == *nid));

            let has_free_staging = self.peek_free_staging_bay(&bottleneck_zones).is_some();
            let has_parallel_ring = self.is_conflict_free_parallel_ring(&cycle_reqs);

            // If no relief exists at all -> deterministic E_INFEASIBLE_DEADLOCK (ZERO partial hold!).
            if !has_free_staging && !has_parallel_ring {
                return Err(SwarmError::InfeasibleDeadlock {
                    code: String::from(ERR_INFEASIBLE_DEADLOCK),
                    cycle_nodes,
                    bottleneck_zones,
                    bottleneck_corridors,
                    suggestion: String::from(
                        "add staging_reserve >= 1 or parallel one-way return corridor, or release 1 working slot before bidirectional transfer",
                    ),
                });
            }

            // If cycle members contend on the same exclusive StationId, reject without partial locks!
            if cycle_station_conflict {
                return Err(SwarmError::OperationBlocked {
                    reason: String::from(
                        "cycle members contend on the same exclusive StationId; cannot grant dual StationLock",
                    ),
                });
            }

            // Single-node grant_ticket cannot unilaterally commit a multi-node swap for an earlier
            // waiter without coordinated batch approval (prevents orphan node 1 without a ticket!).
            if !allow_multi_node_cycle_commit || !all_cycle_in_batch {
                return Err(SwarmError::OperationBlocked {
                    reason: String::from(
                        "multi-node cyclic swap requires coordinated batch submission via plan_cross_zone_batch",
                    ),
                });
            }

            // Relief path 1: Transactional StagedSwap (commits cycle + non-cycle requests atomically!).
            if has_free_staging {
                if let Some(outcome) =
                    self.try_commit_staged_swap(&bottleneck_zones, &cycle_reqs, &non_cycle_reqs)
                {
                    for &nid in &cycle_nodes {
                        self.pending_waiters.retain(|r| r.node_id != nid);
                    }
                    for r in &non_cycle_reqs {
                        self.pending_waiters.retain(|w| w.node_id != r.node_id);
                    }
                    return Ok(outcome);
                }
            }

            // Relief path 2: Transactional ParallelRingCommit (commits cycle + non-cycle atomically!).
            if has_parallel_ring {
                if let Some(outcome) = self.try_commit_parallel_ring(&cycle_reqs, &non_cycle_reqs) {
                    for &nid in &cycle_nodes {
                        self.pending_waiters.retain(|r| r.node_id != nid);
                    }
                    for r in &non_cycle_reqs {
                        self.pending_waiters.retain(|w| w.node_id != r.node_id);
                    }
                    return Ok(outcome);
                }
            }

            // Relief attempt failed (e.g. station held externally or non-cycle request blocked) -> ZERO mutation!
            return Err(SwarmError::OperationBlocked {
                reason: String::from(
                    "cyclic batch could not acquire all required zone, staging, and station locks atomically",
                ),
            });
        }

        // Acyclic wait: record/update pending waiter WITHOUT holding any partial locks!
        for &req in requests {
            if let Some(existing) = self
                .pending_waiters
                .iter_mut()
                .find(|r| r.node_id == req.node_id)
            {
                *existing = req;
            } else {
                self.pending_waiters.push(req);
            }
        }
        Err(SwarmError::OperationBlocked {
            reason: String::from(
                "target zone or station temporarily full; request queued without partial lock hold",
            ),
        })
    }

    /// Advances Phase 1 of a `StagedSwap` atomically (R2-B04):
    /// moves the staging node out of `from_zone.occupants` into the already-reserved staging bay,
    /// freeing its origin working slot so Phase 2 can enter without ever exceeding `working_capacity`.
    pub fn advance_staged_swap_phase1(&mut self, first_tx_id: u64) -> Result<(), SwarmError> {
        let Some(tx_idx) = self.active_txs.iter().position(|t| t.tx_id == first_tx_id) else {
            return Err(SwarmError::NotFound {
                entity: String::from("staged_swap_tx"),
            });
        };
        if self.active_txs[tx_idx].reserved_staging_zone.is_none()
            && self.active_txs[tx_idx].reserved_external_bay.is_none()
        {
            return Err(SwarmError::OperationBlocked {
                reason: String::from("transaction does not hold a staging bay for Phase 1"),
            });
        }
        if self.active_txs[tx_idx].staged_phase >= 1 {
            return Ok(());
        }
        let node_id = self.active_txs[tx_idx].node_id;
        if let Some(from_id) = self.active_txs[tx_idx].from_zone {
            if let Some(z) = self.zones.iter_mut().find(|z| z.zone_id == from_id) {
                remove_one(&mut z.occupants, node_id);
            }
        }
        self.active_txs[tx_idx].staged_phase = 1;
        Ok(())
    }

    /// Explicitly removes a node from a staging bay after Phase-3 abort recovery.
    pub fn release_staging_occupant(&mut self, bay_id: StagingBayId, node_id: NodeId) -> bool {
        let mut removed = false;
        if let Some(z) = self.zones.iter_mut().find(|z| z.zone_id == bay_id) {
            let before = z.staging_occupants.len();
            remove_one(&mut z.staging_occupants, node_id);
            if z.staging_occupants.len() < before {
                removed = true;
            }
        }
        if let Some(b) = self.external_bays.iter_mut().find(|b| b.bay_id == bay_id) {
            let before = b.occupants.len();
            remove_one(&mut b.occupants, node_id);
            if b.occupants.len() < before {
                removed = true;
            }
        }
        removed
    }

    /// Completes a previously committed transaction by its unique `tx_id` (100% idempotent).
    ///
    /// Strictly preserves the physical invariant `occupants.len() <= working_capacity` on every
    /// working zone at all intermediate states (R2-B04):
    /// - For `StagedSwap`, Phase 2 requires Phase 1 (`advance_staged_swap_phase1`) to have vacated
    ///   the destination zone first, and Phase 3 requires Phase 2 to have vacated its target first;
    /// - Returns `false` without mutating state if the target working zone is still physically full.
    pub fn complete_migration(&mut self, receipt: &ReservationReceipt) -> bool {
        let Some(pos) = self
            .active_txs
            .iter()
            .position(|tx| tx.tx_id == receipt.tx_id)
        else {
            return false;
        };

        // Check physical working-capacity invariant on `to_zone` BEFORE mutating!
        let to_zone_opt = self.active_txs[pos].to_zone;
        let from_zone_opt = self.active_txs[pos].from_zone;
        let is_ring = self.active_txs[pos].is_parallel_ring;
        let group_opt = self.active_txs[pos].group_id;
        let node_id = self.active_txs[pos].node_id;

        if let Some(to_id) = to_zone_opt {
            if Some(to_id) != from_zone_opt {
                let target_full = self
                    .zones
                    .iter()
                    .find(|z| z.zone_id == to_id)
                    .map(|z| {
                        !z.occupants.contains(&node_id)
                            && z.occupants.len() >= z.working_capacity() as usize
                    })
                    .unwrap_or(true);
                if target_full {
                    // For simultaneous ParallelRingCommit, all members depart their origin zones together.
                    if is_ring {
                        if let Some(gid) = group_opt {
                            let peer_ids: Vec<(NodeId, ZoneId)> = self
                                .active_txs
                                .iter()
                                .filter(|t| t.group_id == Some(gid) && t.from_zone == Some(to_id))
                                .map(|t| (t.node_id, to_id))
                                .collect();
                            for (pid, fz) in peer_ids {
                                if let Some(z) = self.zones.iter_mut().find(|z| z.zone_id == fz) {
                                    remove_one(&mut z.occupants, pid);
                                }
                            }
                        }
                        let still_full = self
                            .zones
                            .iter()
                            .find(|z| z.zone_id == to_id)
                            .map(|z| {
                                !z.occupants.contains(&node_id)
                                    && z.occupants.len() >= z.working_capacity() as usize
                            })
                            .unwrap_or(true);
                        if still_full {
                            return false;
                        }
                    } else {
                        // Non-ring (including StagedSwap out-of-order phase!): refuse over-capacity!
                        return false;
                    }
                }
            }
        }

        let tx = self.active_txs.remove(pos);

        if let Some(from_id) = tx.from_zone {
            if let Some(z) = self.zones.iter_mut().find(|z| z.zone_id == from_id) {
                remove_one(&mut z.occupants, tx.node_id);
            }
        }
        if let Some(res_z) = tx.reserved_incoming_zone {
            if let Some(z) = self.zones.iter_mut().find(|z| z.zone_id == res_z) {
                remove_one(&mut z.reserved_incoming, tx.node_id);
            }
        }
        if let Some(to_id) = tx.to_zone {
            if let Some(z) = self.zones.iter_mut().find(|z| z.zone_id == to_id) {
                if !z.occupants.contains(&tx.node_id) {
                    z.occupants.push(tx.node_id);
                }
            }
        }
        if let Some(stg_z) = tx.reserved_staging_zone {
            if let Some(z) = self.zones.iter_mut().find(|z| z.zone_id == stg_z) {
                remove_one(&mut z.staging_occupants, tx.node_id);
            }
        }
        if let Some(bay_id) = tx.reserved_external_bay {
            if let Some(b) = self.external_bays.iter_mut().find(|b| b.bay_id == bay_id) {
                remove_one(&mut b.occupants, tx.node_id);
            }
        }
        if let Some(sid) = tx.reserved_station {
            self.release_station_if_unused(sid, tx.node_id);
        }
        true
    }

    /// Idempotently rolls back a committed transaction by `receipt.tx_id`.
    ///
    /// Releases ONLY the locks belonging to `receipt.tx_id`, leaving any other transactions
    /// for the same node completely intact. If a `StagedSwap` node already completed Phase 1
    /// (`staged_phase == 1`, parked in staging), keeps it safely in `staging_occupants` while
    /// releasing its `to_zone` reservation so no working zone ever exceeds `working_capacity`.
    pub fn rollback_receipt(&mut self, receipt: &ReservationReceipt) -> bool {
        self.rollback_by_tx_id(receipt.tx_id).is_some()
    }

    /// Idempotently rolls back an active transaction directly by `tx_id`, returning the owning
    /// `Some(node_id)` on rollback (or `None` if `tx_id` was not active) (R3-B04).
    pub fn rollback_by_tx_id(&mut self, tx_id: u64) -> Option<NodeId> {
        let pos = self.active_txs.iter().position(|tx| tx.tx_id == tx_id)?;
        let tx = self.active_txs.remove(pos);

        if let Some(res_z) = tx.reserved_incoming_zone {
            if let Some(z) = self.zones.iter_mut().find(|z| z.zone_id == res_z) {
                remove_one(&mut z.reserved_incoming, tx.node_id);
            }
        }
        // R2-B04: If Phase 1 already physically moved `node_id` out of `from_zone` into staging,
        // keep `node_id` safely parked in `staging_occupants` (never re-overflow `from_zone`!).
        if tx.staged_phase == 0 {
            if let Some(stg_z) = tx.reserved_staging_zone {
                if let Some(z) = self.zones.iter_mut().find(|z| z.zone_id == stg_z) {
                    remove_one(&mut z.staging_occupants, tx.node_id);
                }
            }
            if let Some(bay_id) = tx.reserved_external_bay {
                if let Some(b) = self.external_bays.iter_mut().find(|b| b.bay_id == bay_id) {
                    remove_one(&mut b.occupants, tx.node_id);
                }
            }
        }
        if let Some(sid) = tx.reserved_station {
            self.release_station_if_unused(sid, tx.node_id);
        }
        Some(tx.node_id)
    }

    /// Idempotently completes an active transaction directly by `tx_id`.
    pub fn complete_by_tx_id(&mut self, tx_id: u64) -> bool {
        let Some(tx) = self.active_txs.iter().find(|t| t.tx_id == tx_id) else {
            return false;
        };
        let stub = ReservationReceipt {
            tx_id: tx.tx_id,
            node_id: tx.node_id,
            from_zone: tx.from_zone.unwrap_or(0),
            to_zone: tx.to_zone.unwrap_or(0),
            reserved_staging_bay: tx.reserved_staging_zone.or(tx.reserved_external_bay),
            locks_in_canonical_order: Vec::new(),
        };
        self.complete_migration(&stub)
    }

    fn release_station_if_unused(&mut self, sid: StationId, node_id: NodeId) {
        let still_held_by_other_tx = self
            .active_txs
            .iter()
            .any(|t| t.reserved_station == Some(sid) && t.node_id == node_id);
        if !still_held_by_other_tx {
            if let Some(st) = self.stations.iter_mut().find(|s| s.station_id == sid) {
                if st.holder == Some(node_id) {
                    st.holder = None;
                }
            }
        }
    }

    fn alloc_tx_id(&mut self) -> u64 {
        let id = self.next_tx_id.max(1);
        self.next_tx_id = id.wrapping_add(1).max(1);
        id
    }

    /// Two-phase atomic try-commit on a transactional copy; swaps in ONLY if 100% succeed.
    fn try_direct_commit_all(
        &mut self,
        requests: &[MigrationRequest],
    ) -> Option<Vec<ReservationReceipt>> {
        let mut zones_copy = self.zones.clone();
        let mut stations_copy = self.stations.clone();
        let mut active_txs_copy = self.active_txs.clone();
        let mut next_tx = self.next_tx_id.max(1);
        let mut receipts = Vec::with_capacity(requests.len());

        // Check single-file opposing corridor conflict inside the same batch when both targets are full.
        for i in 0..requests.len() {
            for j in (i + 1)..requests.len() {
                if let (Some(c1), Some(c2)) = (requests[i].via_corridor, requests[j].via_corridor) {
                    if c1 == c2
                        && requests[i].from_zone == requests[j].to_zone
                        && requests[i].to_zone == requests[j].from_zone
                    {
                        let single_file = self
                            .corridors
                            .iter()
                            .find(|c| c.corridor_id == c1)
                            .map(|c| c.is_single_file)
                            .unwrap_or(true);
                        if single_file {
                            let z1_free = zones_copy
                                .iter()
                                .find(|z| z.zone_id == requests[i].to_zone)
                                .map(|z| z.free_working_slots())
                                .unwrap_or(0);
                            let z2_free = zones_copy
                                .iter()
                                .find(|z| z.zone_id == requests[j].to_zone)
                                .map(|z| z.free_working_slots())
                                .unwrap_or(0);
                            if z1_free == 0 && z2_free == 0 {
                                return None;
                            }
                        }
                    }
                }
            }
        }

        for req in requests {
            let mut locks = Vec::new();
            let mut res_in_zone = None;
            if req.to_zone != req.from_zone {
                let z = zones_copy.iter_mut().find(|z| z.zone_id == req.to_zone)?;
                if z.free_working_slots() == 0 {
                    return None;
                }
                z.reserved_incoming.push(req.node_id);
                res_in_zone = Some(req.to_zone);
                locks.push(ResourceId::ZoneQuota(req.to_zone));
            }
            if let Some(cid) = req.via_corridor {
                locks.push(ResourceId::CorridorEntry(cid));
            }
            let mut res_station = None;
            if let Some(sid) = req.station_id {
                if let Some(st) = stations_copy.iter_mut().find(|s| s.station_id == sid) {
                    if st.holder.is_some() && st.holder != Some(req.node_id) {
                        return None;
                    }
                    st.holder = Some(req.node_id);
                } else {
                    stations_copy.push(StationResourceState {
                        station_id: sid,
                        holder: Some(req.node_id),
                    });
                }
                res_station = Some(sid);
                locks.push(ResourceId::StationLock(sid));
            }
            locks.sort();
            locks.dedup();
            let tx_id = next_tx;
            next_tx = next_tx.wrapping_add(1).max(1);
            active_txs_copy.push(ActiveTxRecord {
                tx_id,
                group_id: None,
                is_parallel_ring: false,
                staged_phase: 0,
                node_id: req.node_id,
                from_zone: if req.from_zone != req.to_zone {
                    Some(req.from_zone)
                } else {
                    None
                },
                to_zone: if req.from_zone != req.to_zone {
                    Some(req.to_zone)
                } else {
                    None
                },
                corridor_id: req.via_corridor,
                reserved_incoming_zone: res_in_zone,
                reserved_staging_zone: None,
                reserved_external_bay: None,
                reserved_station: res_station,
            });
            receipts.push(ReservationReceipt {
                tx_id,
                node_id: req.node_id,
                from_zone: req.from_zone,
                to_zone: req.to_zone,
                reserved_staging_bay: None,
                locks_in_canonical_order: locks,
            });
        }

        // Phase 2 Commit: swap validated copies in atomically!
        self.zones = zones_copy;
        self.stations = stations_copy;
        self.active_txs = active_txs_copy;
        self.next_tx_id = next_tx;
        Some(receipts)
    }

    /// Transactionally commits a `StagedSwap` plus any non-cycle requests in the same batch.
    fn try_commit_staged_swap(
        &mut self,
        involved_zones: &[ZoneId],
        cycle_reqs: &[MigrationRequest],
        non_cycle_reqs: &[MigrationRequest],
    ) -> Option<TransactionOutcome> {
        let first = cycle_reqs.first().copied()?;
        let mut zones_copy = self.zones.clone();
        let mut bays_copy = self.external_bays.clone();
        let mut stations_copy = self.stations.clone();
        let mut active_txs_copy = self.active_txs.clone();
        let mut next_tx = self.next_tx_id.max(1);

        // 1. Reserve ONE real staging bay (either zone-integrated staging_reserve or external bay).
        let (staging_bay_id, is_zone_staging) = {
            let mut found = None;
            for &zid in involved_zones {
                if let Some(z) = zones_copy.iter_mut().find(|z| z.zone_id == zid) {
                    if z.free_staging_slots() > 0 {
                        z.staging_occupants.push(first.node_id);
                        found = Some((zid, true));
                        break;
                    }
                }
            }
            if found.is_none() {
                for bay in &mut bays_copy {
                    if bay.free_slots() > 0 {
                        bay.occupants.push(first.node_id);
                        found = Some((bay.bay_id, false));
                        break;
                    }
                }
            }
            found?
        };

        let group_id = self.next_group_id.max(1);
        let next_group = group_id.wrapping_add(1).max(1);

        // 2. Verify & acquire real ZoneQuota reservations and real exclusive StationLocks for ALL cycle members!
        let mut receipts = Vec::with_capacity(cycle_reqs.len() + non_cycle_reqs.len());
        for (idx, r) in cycle_reqs.iter().enumerate() {
            let mut locks = alloc::vec![
                ResourceId::ZoneQuota(r.to_zone),
                ResourceId::StagingBay(staging_bay_id),
            ];
            let z = zones_copy.iter_mut().find(|z| z.zone_id == r.to_zone)?;
            z.reserved_incoming.push(r.node_id);
            if let Some(cid) = r.via_corridor {
                locks.push(ResourceId::CorridorEntry(cid));
            }
            let mut res_station = None;
            if let Some(sid) = r.station_id {
                if let Some(st) = stations_copy.iter_mut().find(|s| s.station_id == sid) {
                    if st.holder.is_some() && st.holder != Some(r.node_id) {
                        return None;
                    }
                    st.holder = Some(r.node_id);
                } else {
                    stations_copy.push(StationResourceState {
                        station_id: sid,
                        holder: Some(r.node_id),
                    });
                }
                res_station = Some(sid);
                locks.push(ResourceId::StationLock(sid));
            }
            locks.sort();
            locks.dedup();

            let tx_id = next_tx;
            next_tx = next_tx.wrapping_add(1).max(1);
            // Only the staging node (idx == 0) holds the physical staging bay slot.
            let (stg_z, stg_ext) = if idx == 0 {
                if is_zone_staging {
                    (Some(staging_bay_id), None)
                } else {
                    (None, Some(staging_bay_id))
                }
            } else {
                (None, None)
            };
            active_txs_copy.push(ActiveTxRecord {
                tx_id,
                group_id: Some(group_id),
                is_parallel_ring: false,
                staged_phase: 0,
                node_id: r.node_id,
                from_zone: Some(r.from_zone),
                to_zone: Some(r.to_zone),
                corridor_id: r.via_corridor,
                reserved_incoming_zone: Some(r.to_zone),
                reserved_staging_zone: stg_z,
                reserved_external_bay: stg_ext,
                reserved_station: res_station,
            });
            receipts.push(ReservationReceipt {
                tx_id,
                node_id: r.node_id,
                from_zone: r.from_zone,
                to_zone: r.to_zone,
                reserved_staging_bay: if idx == 0 { Some(staging_bay_id) } else { None },
                locks_in_canonical_order: locks,
            });
        }

        // 3. Also validate & commit any non-cycle requests present in the same batch atomically (B05)!
        for r in non_cycle_reqs {
            let mut locks = Vec::new();
            let mut res_in_zone = None;
            if r.to_zone != r.from_zone {
                let z = zones_copy.iter_mut().find(|z| z.zone_id == r.to_zone)?;
                if z.free_working_slots() == 0 {
                    return None;
                }
                z.reserved_incoming.push(r.node_id);
                res_in_zone = Some(r.to_zone);
                locks.push(ResourceId::ZoneQuota(r.to_zone));
            }
            if let Some(cid) = r.via_corridor {
                locks.push(ResourceId::CorridorEntry(cid));
            }
            let mut res_station = None;
            if let Some(sid) = r.station_id {
                if let Some(st) = stations_copy.iter_mut().find(|s| s.station_id == sid) {
                    if st.holder.is_some() && st.holder != Some(r.node_id) {
                        return None;
                    }
                    st.holder = Some(r.node_id);
                } else {
                    stations_copy.push(StationResourceState {
                        station_id: sid,
                        holder: Some(r.node_id),
                    });
                }
                res_station = Some(sid);
                locks.push(ResourceId::StationLock(sid));
            }
            locks.sort();
            locks.dedup();
            let tx_id = next_tx;
            next_tx = next_tx.wrapping_add(1).max(1);
            active_txs_copy.push(ActiveTxRecord {
                tx_id,
                group_id: None,
                is_parallel_ring: false,
                staged_phase: 0,
                node_id: r.node_id,
                from_zone: if r.from_zone != r.to_zone {
                    Some(r.from_zone)
                } else {
                    None
                },
                to_zone: if r.from_zone != r.to_zone {
                    Some(r.to_zone)
                } else {
                    None
                },
                corridor_id: r.via_corridor,
                reserved_incoming_zone: res_in_zone,
                reserved_staging_zone: None,
                reserved_external_bay: None,
                reserved_station: res_station,
            });
            receipts.push(ReservationReceipt {
                tx_id,
                node_id: r.node_id,
                from_zone: r.from_zone,
                to_zone: r.to_zone,
                reserved_staging_bay: None,
                locks_in_canonical_order: locks,
            });
        }

        // Build deterministic multi-phase swap steps (`phase: u16`) with topology-accurate corridors (R2-B04):
        // - If staging bay is in `first.from_zone`: Phase 1 is local (`None`), Phase 3 traverses `first.via_corridor`;
        // - If staging bay is in `first.to_zone`: Phase 1 traverses `first.via_corridor`, Phase 3 is local (`None`);
        // - If external staging bay: both Phase 1 and Phase 3 traverse `first.via_corridor`.
        let (phase1_corridor, phase3_corridor) =
            if is_zone_staging && staging_bay_id == first.from_zone {
                (None, first.via_corridor)
            } else if is_zone_staging && staging_bay_id == first.to_zone {
                (first.via_corridor, None)
            } else {
                (first.via_corridor, first.via_corridor)
            };

        let mut steps = Vec::with_capacity(cycle_reqs.len().saturating_add(1));
        steps.push(SwapPhaseStep {
            phase: 1,
            node_id: first.node_id,
            from_resource: ResourceId::ZoneQuota(first.from_zone),
            to_resource: ResourceId::StagingBay(staging_bay_id),
            via_corridor: phase1_corridor,
        });
        let mut phase_num: u16 = 2;
        for r in cycle_reqs.iter().skip(1).rev() {
            steps.push(SwapPhaseStep {
                phase: phase_num,
                node_id: r.node_id,
                from_resource: ResourceId::ZoneQuota(r.from_zone),
                to_resource: ResourceId::ZoneQuota(r.to_zone),
                via_corridor: r.via_corridor,
            });
            phase_num = phase_num.saturating_add(1);
        }
        steps.push(SwapPhaseStep {
            phase: phase_num,
            node_id: first.node_id,
            from_resource: ResourceId::StagingBay(staging_bay_id),
            to_resource: ResourceId::ZoneQuota(first.to_zone),
            via_corridor: phase3_corridor,
        });

        // Commit transactional state atomically!
        self.zones = zones_copy;
        self.external_bays = bays_copy;
        self.stations = stations_copy;
        self.active_txs = active_txs_copy;
        self.next_tx_id = next_tx;
        self.next_group_id = next_group;

        Some(TransactionOutcome::StagedSwap {
            staging_bay_id,
            steps,
            receipts,
        })
    }

    /// Transactionally commits a `ParallelRingCommit` plus any non-cycle requests in the batch.
    fn try_commit_parallel_ring(
        &mut self,
        cycle_reqs: &[MigrationRequest],
        non_cycle_reqs: &[MigrationRequest],
    ) -> Option<TransactionOutcome> {
        let mut zones_copy = self.zones.clone();
        let mut stations_copy = self.stations.clone();
        let mut active_txs_copy = self.active_txs.clone();
        let mut next_tx = self.next_tx_id.max(1);
        let group_id = self.next_group_id.max(1);
        let next_group = group_id.wrapping_add(1).max(1);
        let mut receipts = Vec::with_capacity(cycle_reqs.len() + non_cycle_reqs.len());
        let mut cycle_nodes = Vec::with_capacity(cycle_reqs.len());

        for r in cycle_reqs {
            cycle_nodes.push(r.node_id);
            let mut locks = alloc::vec![ResourceId::ZoneQuota(r.to_zone)];
            let z = zones_copy.iter_mut().find(|z| z.zone_id == r.to_zone)?;
            z.reserved_incoming.push(r.node_id);
            if let Some(cid) = r.via_corridor {
                locks.push(ResourceId::CorridorEntry(cid));
            }
            let mut res_station = None;
            if let Some(sid) = r.station_id {
                if let Some(st) = stations_copy.iter_mut().find(|s| s.station_id == sid) {
                    if st.holder.is_some() && st.holder != Some(r.node_id) {
                        return None;
                    }
                    st.holder = Some(r.node_id);
                } else {
                    stations_copy.push(StationResourceState {
                        station_id: sid,
                        holder: Some(r.node_id),
                    });
                }
                res_station = Some(sid);
                locks.push(ResourceId::StationLock(sid));
            }
            locks.sort();
            locks.dedup();
            let tx_id = next_tx;
            next_tx = next_tx.wrapping_add(1).max(1);
            active_txs_copy.push(ActiveTxRecord {
                tx_id,
                group_id: Some(group_id),
                is_parallel_ring: true,
                staged_phase: 0,
                node_id: r.node_id,
                from_zone: Some(r.from_zone),
                to_zone: Some(r.to_zone),
                corridor_id: r.via_corridor,
                reserved_incoming_zone: Some(r.to_zone),
                reserved_staging_zone: None,
                reserved_external_bay: None,
                reserved_station: res_station,
            });
            receipts.push(ReservationReceipt {
                tx_id,
                node_id: r.node_id,
                from_zone: r.from_zone,
                to_zone: r.to_zone,
                reserved_staging_bay: None,
                locks_in_canonical_order: locks,
            });
        }

        // Also validate & commit any non-cycle requests in the same batch atomically!
        for r in non_cycle_reqs {
            let mut locks = Vec::new();
            let mut res_in_zone = None;
            if r.to_zone != r.from_zone {
                let z = zones_copy.iter_mut().find(|z| z.zone_id == r.to_zone)?;
                if z.free_working_slots() == 0 {
                    return None;
                }
                z.reserved_incoming.push(r.node_id);
                res_in_zone = Some(r.to_zone);
                locks.push(ResourceId::ZoneQuota(r.to_zone));
            }
            if let Some(cid) = r.via_corridor {
                locks.push(ResourceId::CorridorEntry(cid));
            }
            let mut res_station = None;
            if let Some(sid) = r.station_id {
                if let Some(st) = stations_copy.iter_mut().find(|s| s.station_id == sid) {
                    if st.holder.is_some() && st.holder != Some(r.node_id) {
                        return None;
                    }
                    st.holder = Some(r.node_id);
                } else {
                    stations_copy.push(StationResourceState {
                        station_id: sid,
                        holder: Some(r.node_id),
                    });
                }
                res_station = Some(sid);
                locks.push(ResourceId::StationLock(sid));
            }
            locks.sort();
            locks.dedup();
            let tx_id = next_tx;
            next_tx = next_tx.wrapping_add(1).max(1);
            active_txs_copy.push(ActiveTxRecord {
                tx_id,
                group_id: None,
                is_parallel_ring: false,
                staged_phase: 0,
                node_id: r.node_id,
                from_zone: if r.from_zone != r.to_zone {
                    Some(r.from_zone)
                } else {
                    None
                },
                to_zone: if r.from_zone != r.to_zone {
                    Some(r.to_zone)
                } else {
                    None
                },
                corridor_id: r.via_corridor,
                reserved_incoming_zone: res_in_zone,
                reserved_staging_zone: None,
                reserved_external_bay: None,
                reserved_station: res_station,
            });
            receipts.push(ReservationReceipt {
                tx_id,
                node_id: r.node_id,
                from_zone: r.from_zone,
                to_zone: r.to_zone,
                reserved_staging_bay: None,
                locks_in_canonical_order: locks,
            });
        }

        self.zones = zones_copy;
        self.stations = stations_copy;
        self.active_txs = active_txs_copy;
        self.next_tx_id = next_tx;
        self.next_group_id = next_group;

        Some(TransactionOutcome::ParallelRingCommit {
            cycle_nodes,
            receipts,
        })
    }

    /// Builds the Wait-For Graph over `requests` (using verified zone occupancy & station holders)
    /// and runs `O(V + E)` 3-color DFS to find a cycle.
    fn detect_wait_for_cycle(&self, requests: &[MigrationRequest]) -> Option<Vec<usize>> {
        let v = requests.len();
        if v < 2 {
            return None;
        }
        let mut adj: Vec<Vec<usize>> = alloc::vec![Vec::new(); v];
        for i in 0..v {
            let ri = requests[i];
            let target_zone_full = self
                .zones
                .iter()
                .find(|z| z.zone_id == ri.to_zone)
                .map(|z| z.free_working_slots() == 0)
                .unwrap_or(false);
            let station_holder = ri.station_id.and_then(|sid| {
                self.stations
                    .iter()
                    .find(|s| s.station_id == sid)
                    .and_then(|s| s.holder)
            });

            for (j, &rj) in requests.iter().enumerate() {
                if i == j {
                    continue;
                }
                let mut waits_on_j = false;

                // Zone capacity wait: ONLY if rj.node_id ACTUALLY holds a slot in ri.to_zone (M01).
                if target_zone_full && ri.to_zone != ri.from_zone {
                    let j_holds_target = self
                        .zones
                        .iter()
                        .find(|z| z.zone_id == ri.to_zone)
                        .map(|z| {
                            z.occupants.contains(&rj.node_id)
                                || z.reserved_incoming.contains(&rj.node_id)
                        })
                        .unwrap_or(false);
                    if j_holds_target {
                        waits_on_j = true;
                    }
                }

                // Station lock wait: ri wants station currently held by rj.node_id.
                if station_holder == Some(rj.node_id) {
                    waits_on_j = true;
                }

                if waits_on_j && !adj[i].contains(&j) {
                    adj[i].push(j);
                }
            }
        }

        // Iterative 3-color DFS (`0 = White, 1 = Gray, 2 = Black`) in O(V + E).
        let mut color = alloc::vec![0_u8; v];
        let mut parent = alloc::vec![usize::MAX; v];
        let mut stack: Vec<(usize, usize)> = Vec::with_capacity(v);

        for start in 0..v {
            if color[start] != 0 {
                continue;
            }
            color[start] = 1;
            stack.push((start, 0));

            while let Some((u, next_edge_idx)) = stack.pop() {
                if next_edge_idx < adj[u].len() {
                    stack.push((u, next_edge_idx + 1));
                    let w = adj[u][next_edge_idx];
                    if color[w] == 0 {
                        color[w] = 1;
                        parent[w] = u;
                        stack.push((w, 0));
                    } else if color[w] == 1 {
                        let mut cycle = Vec::new();
                        let mut curr = u;
                        cycle.push(curr);
                        while curr != w && curr != usize::MAX {
                            curr = parent[curr];
                            if curr != usize::MAX {
                                cycle.push(curr);
                            }
                        }
                        cycle.reverse();
                        return Some(cycle);
                    }
                } else {
                    color[u] = 2;
                }
            }
        }
        None
    }

    fn peek_free_staging_bay(&self, involved_zones: &[ZoneId]) -> Option<StagingBayId> {
        for &zid in involved_zones {
            if let Some(z) = self.zones.iter().find(|z| z.zone_id == zid) {
                if z.free_staging_slots() > 0 {
                    return Some(zid);
                }
            }
        }
        for bay in &self.external_bays {
            if bay.free_slots() > 0 {
                return Some(bay.bay_id);
            }
        }
        None
    }

    /// Checks whether all requests in a cycle form a closed zone permutation over pairwise-distinct
    /// one-way non-blocked corridors.
    fn is_conflict_free_parallel_ring(&self, cycle_reqs: &[MigrationRequest]) -> bool {
        if cycle_reqs.len() < 2 {
            return false;
        }
        let mut seen_corridors: Vec<CorridorId> = Vec::with_capacity(cycle_reqs.len());
        let mut from_zones: Vec<ZoneId> = Vec::with_capacity(cycle_reqs.len());
        let mut to_zones: Vec<ZoneId> = Vec::with_capacity(cycle_reqs.len());

        for r in cycle_reqs {
            let Some(cid) = r.via_corridor else {
                return false;
            };
            if seen_corridors.contains(&cid) {
                return false;
            }
            if let Some(c) = self.corridors.iter().find(|c| c.corridor_id == cid) {
                if c.closed_by_obstacle || !c.is_one_way_only {
                    return false;
                }
            } else {
                return false;
            }
            seen_corridors.push(cid);
            from_zones.push(r.from_zone);
            to_zones.push(r.to_zone);
        }
        from_zones.sort();
        to_zones.sort();
        from_zones == to_zones
    }
}

fn remove_one(vec: &mut Vec<NodeId>, target: NodeId) {
    if let Some(pos) = vec.iter().position(|&id| id == target) {
        vec.remove(pos);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn setup_codex_counterexample(staging_reserve_b: u16) -> TransactionPlanner {
        let mut tp = TransactionPlanner::new();
        tp.upsert_zone(ZoneResourceState {
            zone_id: 1, // Zone A: 1 working slot, occupied by node 1
            max_capacity: 1,
            staging_reserve: 0,
            occupants: alloc::vec![1],
            reserved_incoming: Vec::new(),
            staging_occupants: Vec::new(),
        });
        tp.upsert_zone(ZoneResourceState {
            zone_id: 2, // Zone B: 1 working slot, occupied by node 2, optional staging_reserve
            max_capacity: 1 + staging_reserve_b,
            staging_reserve: staging_reserve_b,
            occupants: alloc::vec![2],
            reserved_incoming: Vec::new(),
            staging_occupants: Vec::new(),
        });
        tp.upsert_corridor(CorridorResourceState {
            corridor_id: 10,
            is_single_file: true,
            is_one_way_only: false,
            closed_by_obstacle: false,
        });
        tp
    }

    #[test]
    fn codex_saturated_bidirectional_counterexample_returns_infeasible_deadlock_with_zero_partial_hold(
    ) {
        let mut tp = setup_codex_counterexample(0);
        let reqs = [
            MigrationRequest {
                node_id: 1,
                from_zone: 1,
                to_zone: 2,
                via_corridor: Some(10),
                station_id: None,
            },
            MigrationRequest {
                node_id: 2,
                from_zone: 2,
                to_zone: 1,
                via_corridor: Some(10),
                station_id: None,
            },
        ];

        let res = tp.prepare_and_commit(&reqs);
        match res {
            Err(SwarmError::InfeasibleDeadlock {
                code,
                cycle_nodes,
                bottleneck_zones,
                bottleneck_corridors,
                ..
            }) => {
                assert_eq!(code, ERR_INFEASIBLE_DEADLOCK);
                assert_eq!(cycle_nodes.len(), 2);
                assert!(cycle_nodes.contains(&1) && cycle_nodes.contains(&2));
                assert!(bottleneck_zones.contains(&1) && bottleneck_zones.contains(&2));
                assert!(bottleneck_corridors.contains(&10));
            }
            other => panic!("expected E_INFEASIBLE_DEADLOCK, got {:?}", other),
        }

        // Verify ZERO partial hold after rollback!
        for z in tp.zones() {
            assert!(z.reserved_incoming.is_empty());
            assert!(z.staging_occupants.is_empty());
        }
        assert_eq!(tp.active_tx_count(), 0);
    }

    #[test]
    fn adding_staging_reserve_1_resolves_codex_counterexample_via_3_step_staged_swap_and_cleans_exact_bay(
    ) {
        let mut tp = setup_codex_counterexample(1);
        let reqs = [
            MigrationRequest {
                node_id: 1,
                from_zone: 1,
                to_zone: 2,
                via_corridor: Some(10),
                station_id: None,
            },
            MigrationRequest {
                node_id: 2,
                from_zone: 2,
                to_zone: 1,
                via_corridor: Some(10),
                station_id: None,
            },
        ];

        let res = tp.prepare_and_commit(&reqs);
        let (steps, receipts) = match res {
            Ok(TransactionOutcome::StagedSwap {
                staging_bay_id,
                steps,
                receipts,
            }) => {
                assert_eq!(staging_bay_id, 2); // Zone 2 holds the staging slot!
                assert_eq!(steps.len(), 3);
                assert_eq!(steps[0].to_resource, ResourceId::StagingBay(2));
                // R2-B04: Staging bay is in Zone 2 (`first.to_zone`), so Phase 1 traverses Corridor 10
                // and Phase 3 (StagingBay(2) -> Zone 2) is local (`None`)!
                assert_eq!(steps[0].via_corridor, Some(10));
                assert_eq!(steps[1].via_corridor, Some(10));
                assert_eq!(steps[2].via_corridor, None);
                assert_eq!(receipts.len(), 2);
                for r in &receipts {
                    assert!(r.tx_id > 0);
                    let mut sorted = r.locks_in_canonical_order.clone();
                    sorted.sort();
                    assert_eq!(r.locks_in_canonical_order, sorted);
                }
                (steps, receipts)
            }
            other => panic!("expected StagedSwap outcome, got {:?}", other),
        };
        assert_eq!(steps[0].phase, 1);

        // Out-of-order Phase 2 before Phase 1 MUST be refused (working_capacity invariant)!
        assert!(!tp.complete_migration(&receipts[1]));

        // Execute proper 3-phase sequence: Phase 1 -> Phase 2 -> Phase 3
        assert!(tp.advance_staged_swap_phase1(receipts[0].tx_id).is_ok());
        assert!(tp.zones()[0].occupants.is_empty());
        assert_eq!(tp.zones()[1].staging_occupants, alloc::vec![1]);
        assert!(tp.complete_migration(&receipts[1]));
        assert_eq!(tp.zones()[0].occupants, alloc::vec![2]);
        assert!(tp.zones()[1].occupants.is_empty());
        assert!(tp.complete_migration(&receipts[0]));
        // Idempotent second call returns false
        assert!(!tp.complete_migration(&receipts[0]));

        assert_eq!(tp.active_tx_count(), 0);
        for z in tp.zones() {
            assert!(z.reserved_incoming.is_empty());
            assert!(
                z.staging_occupants.is_empty(),
                "staging slot leaked in zone {}",
                z.zone_id
            );
            assert!(z.occupants.len() <= z.working_capacity() as usize);
        }
        assert_eq!(tp.zones()[0].occupants, alloc::vec![2]);
        assert_eq!(tp.zones()[1].occupants, alloc::vec![1]);
    }

    #[test]
    fn r2_b02_and_r2_b04_same_zone_spoof_rejected_and_phase3_rollback_never_exceeds_working_capacity(
    ) {
        // R2-B02: Node 1 (in Zone 1) spoofing `from_zone=2 -> to_zone=2` on full Zone 2 MUST fail!
        let mut tp = setup_codex_counterexample(1);
        assert!(matches!(
            tp.prepare_and_commit_single(MigrationRequest {
                node_id: 1,
                from_zone: 2,
                to_zone: 2,
                via_corridor: None,
                station_id: None,
            }),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // R2-B04: Phase 1 -> Phase 2 -> Phase 3 ROLLBACK must NEVER produce A:[1,2] over-capacity!
        let reqs = [
            MigrationRequest {
                node_id: 1,
                from_zone: 1,
                to_zone: 2,
                via_corridor: Some(10),
                station_id: None,
            },
            MigrationRequest {
                node_id: 2,
                from_zone: 2,
                to_zone: 1,
                via_corridor: Some(10),
                station_id: None,
            },
        ];
        let receipts = match tp.prepare_and_commit(&reqs) {
            Ok(TransactionOutcome::StagedSwap { receipts, .. }) => receipts,
            other => panic!("expected StagedSwap, got {:?}", other),
        };
        // Re-submitting batch while node 1/2 still have active transactions MUST be blocked!
        assert!(matches!(
            tp.prepare_and_commit(&reqs),
            Err(SwarmError::OperationBlocked { .. })
        ));

        assert!(tp.advance_staged_swap_phase1(receipts[0].tx_id).is_ok());
        assert!(tp.complete_migration(&receipts[1]));
        // Now abort Phase 3 (rollback receipts[0])
        assert!(tp.rollback_receipt(&receipts[0]));
        for z in tp.zones() {
            assert!(
                z.occupants.len() <= z.working_capacity() as usize,
                "zone {} exceeded working_capacity after Phase 3 rollback: {:?}",
                z.zone_id,
                z.occupants
            );
            assert!(z.reserved_incoming.is_empty());
        }
        // Node 1 stays safely parked in staging bay 2 until explicitly released
        assert_eq!(tp.zones()[0].occupants, alloc::vec![2]);
        assert_eq!(tp.zones()[1].staging_occupants, alloc::vec![1]);
        assert!(tp.release_staging_occupant(2, 1));
        assert!(tp.zones()[1].staging_occupants.is_empty());

        // R3-B04: Shrinking a zone below current physical occupants MUST fail even with 0 in-flight reservations!
        assert!(matches!(
            tp.reconcile_zones(alloc::vec![ZoneResourceState {
                zone_id: 1,
                max_capacity: 1,
                staging_reserve: 0,
                occupants: alloc::vec![1, 2], // 2 occupants > working_capacity 1!
                reserved_incoming: Vec::new(),
                staging_occupants: Vec::new(),
            }]),
            Err(SwarmError::OperationBlocked { .. })
        ));
    }

    #[test]
    fn incremental_submission_detects_wait_for_cycle() {
        let mut tp = setup_codex_counterexample(0);
        // Step 1: Node 1 asks to go A -> B (B is full, acyclic wait)
        let r1 = tp.prepare_and_commit_single(MigrationRequest {
            node_id: 1,
            from_zone: 1,
            to_zone: 2,
            via_corridor: Some(10),
            station_id: None,
        });
        assert!(matches!(r1, Err(SwarmError::OperationBlocked { .. })));

        // Step 2: Node 2 asks to go B -> A -> completes cycle -> E_INFEASIBLE_DEADLOCK!
        let r2 = tp.prepare_and_commit_single(MigrationRequest {
            node_id: 2,
            from_zone: 2,
            to_zone: 1,
            via_corridor: Some(10),
            station_id: None,
        });
        assert!(matches!(r2, Err(SwarmError::InfeasibleDeadlock { .. })));
    }

    #[test]
    fn b05_blocks_dual_station_claim_in_staged_swap_and_parallel_ring() {
        // Codex B05 counterexample: two full zones, two parallel one-way corridors, BOTH ask for Station 7!
        let mut tp = setup_codex_counterexample(1);
        tp.upsert_corridor(CorridorResourceState {
            corridor_id: 20,
            is_single_file: true,
            is_one_way_only: true,
            closed_by_obstacle: false,
        });
        tp.upsert_corridor(CorridorResourceState {
            corridor_id: 21,
            is_single_file: true,
            is_one_way_only: true,
            closed_by_obstacle: false,
        });
        let reqs = [
            MigrationRequest {
                node_id: 1,
                from_zone: 1,
                to_zone: 2,
                via_corridor: Some(20),
                station_id: Some(7),
            },
            MigrationRequest {
                node_id: 2,
                from_zone: 2,
                to_zone: 1,
                via_corridor: Some(21),
                station_id: Some(7),
            },
        ];
        assert!(matches!(
            tp.prepare_and_commit(&reqs),
            Err(SwarmError::OperationBlocked { .. })
        ));
        assert_eq!(tp.active_tx_count(), 0);
        assert!(tp.stations().is_empty());

        // Also test single-node incremental submission with staging_reserve=1 and shared Station 7:
        // Must NOT grant Station 7 to both or orphan node 1!
        let _ = tp.prepare_and_commit_single(reqs[0]);
        let r2 = tp.prepare_and_commit_single(reqs[1]);
        assert!(matches!(r2, Err(SwarmError::OperationBlocked { .. })));
        assert_eq!(tp.active_tx_count(), 0);
    }

    #[test]
    fn parallel_one_way_return_corridors_permit_conflict_free_ring_swap_with_real_locks() {
        let mut tp = setup_codex_counterexample(0);
        tp.upsert_corridor(CorridorResourceState {
            corridor_id: 20,
            is_single_file: true,
            is_one_way_only: true,
            closed_by_obstacle: false,
        });
        tp.upsert_corridor(CorridorResourceState {
            corridor_id: 21,
            is_single_file: true,
            is_one_way_only: true,
            closed_by_obstacle: false,
        });
        let reqs = [
            MigrationRequest {
                node_id: 1,
                from_zone: 1,
                to_zone: 2,
                via_corridor: Some(20),
                station_id: Some(7),
            },
            MigrationRequest {
                node_id: 2,
                from_zone: 2,
                to_zone: 1,
                via_corridor: Some(21),
                station_id: Some(8),
            },
        ];
        let res = tp.prepare_and_commit(&reqs);
        match res {
            Ok(TransactionOutcome::ParallelRingCommit { receipts, .. }) => {
                assert_eq!(receipts.len(), 2);
                assert_eq!(tp.active_tx_count(), 2);
                // Station 7 and Station 8 are actually held!
                assert!(tp
                    .stations()
                    .iter()
                    .any(|s| s.station_id == 7 && s.holder == Some(1)));
                assert!(tp
                    .stations()
                    .iter()
                    .any(|s| s.station_id == 8 && s.holder == Some(2)));
                for r in &receipts {
                    assert!(tp.complete_migration(r));
                }
                assert_eq!(tp.active_tx_count(), 0);
            }
            other => panic!("expected ParallelRingCommit, got {:?}", other),
        }
    }

    #[test]
    fn b06_reconcile_zones_preserves_inflight_reservations_and_purges_removed_idle_zones() {
        let mut tp = TransactionPlanner::new();
        tp.upsert_zone(ZoneResourceState {
            zone_id: 1,
            max_capacity: 2,
            staging_reserve: 0,
            occupants: alloc::vec![1, 2],
            reserved_incoming: Vec::new(),
            staging_occupants: Vec::new(),
        });
        tp.upsert_zone(ZoneResourceState {
            zone_id: 2,
            max_capacity: 1,
            staging_reserve: 0,
            occupants: Vec::new(),
            reserved_incoming: Vec::new(),
            staging_occupants: Vec::new(),
        });
        tp.upsert_zone(ZoneResourceState {
            zone_id: 3,
            max_capacity: 2,
            staging_reserve: 0,
            occupants: Vec::new(),
            reserved_incoming: Vec::new(),
            staging_occupants: Vec::new(),
        });

        // Node 1 reserves Zone 2 (fills its 1 working slot)
        assert!(tp
            .prepare_and_commit_single(MigrationRequest {
                node_id: 1,
                from_zone: 1,
                to_zone: 2,
                via_corridor: None,
                station_id: None,
            })
            .is_ok());

        // Reconcile with same Zone 1 & 2 (dropping idle Zone 3) -> MUST preserve Zone 2 reservation!
        assert!(tp
            .reconcile_zones(alloc::vec![
                ZoneResourceState {
                    zone_id: 1,
                    max_capacity: 2,
                    staging_reserve: 0,
                    occupants: alloc::vec![1, 2],
                    reserved_incoming: Vec::new(),
                    staging_occupants: Vec::new(),
                },
                ZoneResourceState {
                    zone_id: 2,
                    max_capacity: 1,
                    staging_reserve: 0,
                    occupants: Vec::new(),
                    reserved_incoming: Vec::new(),
                    staging_occupants: Vec::new(),
                },
            ])
            .is_ok());
        // Zone 3 purged (no ghost zone)
        assert!(!tp.zones().iter().any(|z| z.zone_id == 3));
        // Node 2 trying to double-book Zone 2 MUST be blocked!
        assert!(matches!(
            tp.prepare_and_commit_single(MigrationRequest {
                node_id: 2,
                from_zone: 1,
                to_zone: 2,
                via_corridor: None,
                station_id: None,
            }),
            Err(SwarmError::OperationBlocked { .. })
        ));
        // Removing Zone 2 while reservation is in flight MUST be rejected!
        assert!(matches!(
            tp.reconcile_zones(alloc::vec![ZoneResourceState {
                zone_id: 1,
                max_capacity: 2,
                staging_reserve: 0,
                occupants: alloc::vec![1, 2],
                reserved_incoming: Vec::new(),
                staging_occupants: Vec::new(),
            }]),
            Err(SwarmError::OperationBlocked { .. })
        ));
    }

    #[test]
    fn m02_reserve_station_enforces_exclusivity_and_tx_id_rollback() {
        let mut tp = TransactionPlanner::new();
        let r1 = tp.reserve_station(1, 7);
        assert!(r1.is_ok());
        // Second node requesting same Station 7 MUST fail
        assert!(matches!(
            tp.reserve_station(2, 7),
            Err(SwarmError::OperationBlocked { .. })
        ));
        if let Ok(rec) = r1 {
            assert!(tp.rollback_receipt(&rec));
            // Now node 2 succeeds!
            assert!(tp.reserve_station(2, 7).is_ok());
        }
    }

    #[test]
    fn three_node_saturated_cycle_detected_by_dfs() {
        let mut tp = TransactionPlanner::new();
        for (z, n) in [(1_u16, 1_u16), (2, 2), (3, 3)] {
            tp.upsert_zone(ZoneResourceState {
                zone_id: z,
                max_capacity: 1,
                staging_reserve: 0,
                occupants: alloc::vec![n],
                reserved_incoming: Vec::new(),
                staging_occupants: Vec::new(),
            });
        }
        tp.upsert_corridor(CorridorResourceState {
            corridor_id: 99,
            is_single_file: true,
            is_one_way_only: false,
            closed_by_obstacle: false,
        });
        let reqs = [
            MigrationRequest {
                node_id: 1,
                from_zone: 1,
                to_zone: 2,
                via_corridor: Some(99),
                station_id: None,
            },
            MigrationRequest {
                node_id: 2,
                from_zone: 2,
                to_zone: 3,
                via_corridor: Some(99),
                station_id: None,
            },
            MigrationRequest {
                node_id: 3,
                from_zone: 3,
                to_zone: 1,
                via_corridor: Some(99),
                station_id: None,
            },
        ];
        let res = tp.prepare_and_commit(&reqs);
        match res {
            Err(SwarmError::InfeasibleDeadlock {
                code, cycle_nodes, ..
            }) => {
                assert_eq!(code, ERR_INFEASIBLE_DEADLOCK);
                assert_eq!(cycle_nodes.len(), 3);
            }
            other => panic!("expected 3-node deadlock, got {:?}", other),
        }
    }
}
