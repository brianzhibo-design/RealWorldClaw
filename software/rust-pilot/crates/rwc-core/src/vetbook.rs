//! Fixed-capacity, allocation-free health incident ledger (`Vetbook`) for RWC-H1A.
//!
//! Inspired by real-time embedded robot health ledgers:
//! - The 200 Hz control loop records incidents and heartbeats into a fixed-size inline ring buffer
//!   and per-subsystem counter table with **zero heap allocations**.
//! - [`SharedVetbook`] uses non-blocking `try_lock()` merging so periodic persistence or JSON
//!   inspection never blocks the control thread.
//! - Atomic disk persistence writes via `temp -> sync_all -> rename` without `.unwrap()` or `unsafe`.
//!
//! Strictly `#![forbid(unsafe_code)]`.

use std::fs::{self, File};
use std::io::{self, Write};
use std::path::Path;
use std::sync::{Arc, Mutex};

use serde::{Deserialize, Serialize};

/// Inline fixed capacity of the recent-incident ring buffer (zero heap allocation in hot loop).
pub const VETBOOK_RING_CAPACITY: usize = 64;
/// Number of tracked robot subsystems.
pub const SUBSYSTEM_COUNT: usize = 9;

/// Tracked hardware/control subsystems.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SubsystemId {
    Base = 0,
    LeftArm = 1,
    RightArm = 2,
    Head = 3,
    LeftGripper = 4,
    RightGripper = 5,
    PowerRail = 6,
    SafetyGuard = 7,
    HostLink = 8,
}

impl SubsystemId {
    pub const ALL: [Self; SUBSYSTEM_COUNT] = [
        Self::Base,
        Self::LeftArm,
        Self::RightArm,
        Self::Head,
        Self::LeftGripper,
        Self::RightGripper,
        Self::PowerRail,
        Self::SafetyGuard,
        Self::HostLink,
    ];

    pub const fn idx(self) -> usize {
        self as usize
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Base => "base",
            Self::LeftArm => "left_arm",
            Self::RightArm => "right_arm",
            Self::Head => "head",
            Self::LeftGripper => "left_gripper",
            Self::RightGripper => "right_gripper",
            Self::PowerRail => "power_rail",
            Self::SafetyGuard => "safety_guard",
            Self::HostLink => "host_link",
        }
    }
}

/// Structured incident categories tracked in `Vetbook`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum IncidentKind {
    Overcurrent,
    BusTimeout,
    GuardLost,
    ThermalWarning,
    VoltageSag,
    Estop,
    Recovery,
    ServoSilent,
    SmoothDisarmTimeout,
}

/// Ordered incident severity tiers.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum IncidentSeverity {
    #[default]
    Info = 0,
    Warn = 1,
    Fault = 2,
    Critical = 3,
}

/// One fixed-size incident record stored inline in the ring buffer (`Copy`, zero heap allocation).
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct IncidentRecord {
    pub seq: u64,
    pub t_us: u64,
    pub subsystem: SubsystemId,
    pub kind: IncidentKind,
    pub severity: IncidentSeverity,
    /// Optional numeric context (e.g. current mA, temperature C, voltage V, elapsed ms).
    pub value: f32,
}

/// Per-subsystem cumulative health counters (`Copy`, zero heap allocation).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct SubsystemHealth {
    pub subsystem: SubsystemId,
    pub total_incidents: u64,
    pub overcurrent_count: u64,
    pub bus_timeout_count: u64,
    pub guard_lost_count: u64,
    pub thermal_warn_count: u64,
    pub voltage_sag_count: u64,
    pub estop_count: u64,
    pub recovery_count: u64,
    pub last_good_t_us: u64,
    pub last_incident_t_us: Option<u64>,
    pub worst_severity: IncidentSeverity,
}

impl SubsystemHealth {
    pub const fn new(subsystem: SubsystemId) -> Self {
        Self {
            subsystem,
            total_incidents: 0,
            overcurrent_count: 0,
            bus_timeout_count: 0,
            guard_lost_count: 0,
            thermal_warn_count: 0,
            voltage_sag_count: 0,
            estop_count: 0,
            recovery_count: 0,
            last_good_t_us: 0,
            last_incident_t_us: None,
            worst_severity: IncidentSeverity::Info,
        }
    }

    fn apply_incident(&mut self, kind: IncidentKind, severity: IncidentSeverity, t_us: u64) {
        self.total_incidents = self.total_incidents.saturating_add(1);
        match kind {
            IncidentKind::Overcurrent => {
                self.overcurrent_count = self.overcurrent_count.saturating_add(1);
            }
            IncidentKind::BusTimeout | IncidentKind::ServoSilent => {
                self.bus_timeout_count = self.bus_timeout_count.saturating_add(1);
            }
            IncidentKind::GuardLost => {
                self.guard_lost_count = self.guard_lost_count.saturating_add(1);
            }
            IncidentKind::ThermalWarning => {
                self.thermal_warn_count = self.thermal_warn_count.saturating_add(1);
            }
            IncidentKind::VoltageSag => {
                self.voltage_sag_count = self.voltage_sag_count.saturating_add(1);
            }
            IncidentKind::Estop => {
                self.estop_count = self.estop_count.saturating_add(1);
            }
            IncidentKind::Recovery => {
                self.recovery_count = self.recovery_count.saturating_add(1);
            }
            IncidentKind::SmoothDisarmTimeout => {}
        }
        self.last_incident_t_us = Some(t_us);
        if severity > self.worst_severity {
            self.worst_severity = severity;
        }
    }

    fn merge_from(&mut self, other: &Self) {
        self.total_incidents = self.total_incidents.saturating_add(other.total_incidents);
        self.overcurrent_count = self
            .overcurrent_count
            .saturating_add(other.overcurrent_count);
        self.bus_timeout_count = self
            .bus_timeout_count
            .saturating_add(other.bus_timeout_count);
        self.guard_lost_count = self.guard_lost_count.saturating_add(other.guard_lost_count);
        self.thermal_warn_count = self
            .thermal_warn_count
            .saturating_add(other.thermal_warn_count);
        self.voltage_sag_count = self
            .voltage_sag_count
            .saturating_add(other.voltage_sag_count);
        self.estop_count = self.estop_count.saturating_add(other.estop_count);
        self.recovery_count = self.recovery_count.saturating_add(other.recovery_count);
        if other.last_good_t_us > self.last_good_t_us {
            self.last_good_t_us = other.last_good_t_us;
        }
        if let Some(t) = other.last_incident_t_us {
            self.last_incident_t_us = Some(self.last_incident_t_us.map_or(t, |cur| cur.max(t)));
        }
        if other.worst_severity > self.worst_severity {
            self.worst_severity = other.worst_severity;
        }
    }
}

/// JSON-serializable health ledger snapshot exported for CLI / GUI / MCP diagnostics.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct VetbookSnapshot {
    pub schema_version: u32,
    pub ring_capacity: usize,
    pub total_events_recorded: u64,
    pub dropped_from_ring: u64,
    pub subsystems: Vec<SubsystemHealth>,
    pub recent_incidents: Vec<IncidentRecord>,
}

/// Allocation-free inline health ledger designed to run inside the 200 Hz control loop.
#[derive(Debug, Clone)]
pub struct Vetbook {
    subsystems: [SubsystemHealth; SUBSYSTEM_COUNT],
    ring: [Option<IncidentRecord>; VETBOOK_RING_CAPACITY],
    write_pos: usize,
    total_events: u64,
}

impl Default for Vetbook {
    fn default() -> Self {
        Self::new()
    }
}

impl Vetbook {
    pub const fn new() -> Self {
        Self {
            subsystems: [
                SubsystemHealth::new(SubsystemId::Base),
                SubsystemHealth::new(SubsystemId::LeftArm),
                SubsystemHealth::new(SubsystemId::RightArm),
                SubsystemHealth::new(SubsystemId::Head),
                SubsystemHealth::new(SubsystemId::LeftGripper),
                SubsystemHealth::new(SubsystemId::RightGripper),
                SubsystemHealth::new(SubsystemId::PowerRail),
                SubsystemHealth::new(SubsystemId::SafetyGuard),
                SubsystemHealth::new(SubsystemId::HostLink),
            ],
            ring: [None; VETBOOK_RING_CAPACITY],
            write_pos: 0,
            total_events: 0,
        }
    }

    /// Record an incident inline in O(1) with zero heap allocations.
    pub fn record_incident(
        &mut self,
        subsystem: SubsystemId,
        kind: IncidentKind,
        severity: IncidentSeverity,
        value: f32,
        t_us: u64,
    ) {
        let seq = self.total_events;
        self.total_events = self.total_events.saturating_add(1);
        self.subsystems[subsystem.idx()].apply_incident(kind, severity, t_us);
        self.ring[self.write_pos] = Some(IncidentRecord {
            seq,
            t_us,
            subsystem,
            kind,
            severity,
            value: if value.is_finite() { value } else { 0.0 },
        });
        self.write_pos = (self.write_pos + 1) % VETBOOK_RING_CAPACITY;
    }

    /// Update the subsystem's last-known-good heartbeat timestamp (O(1), allocation-free).
    pub fn mark_healthy(&mut self, subsystem: SubsystemId, t_us: u64) {
        let slot = &mut self.subsystems[subsystem.idx()];
        if t_us > slot.last_good_t_us {
            slot.last_good_t_us = t_us;
        }
    }

    /// Record a recovery event for `subsystem` (O(1), allocation-free).
    pub fn record_recovery(&mut self, subsystem: SubsystemId, t_us: u64) {
        self.mark_healthy(subsystem, t_us);
        self.record_incident(
            subsystem,
            IncidentKind::Recovery,
            IncidentSeverity::Info,
            0.0,
            t_us,
        );
    }

    pub const fn total_events(&self) -> u64 {
        self.total_events
    }

    pub const fn subsystem(&self, id: SubsystemId) -> &SubsystemHealth {
        &self.subsystems[id.idx()]
    }

    /// Merge a thread-local `Vetbook` delta into `self` and reset `delta` (allocation-free).
    pub fn merge_and_reset(&mut self, delta: &mut Self) {
        for i in 0..SUBSYSTEM_COUNT {
            self.subsystems[i].merge_from(&delta.subsystems[i]);
        }
        // Replay delta's ring entries in chronological order into `self`.
        let mut ordered = [None; VETBOOK_RING_CAPACITY];
        let mut count = 0usize;
        for step in 0..VETBOOK_RING_CAPACITY {
            let idx = (delta.write_pos + step) % VETBOOK_RING_CAPACITY;
            if let Some(rec) = delta.ring[idx] {
                ordered[count] = Some(rec);
                count += 1;
            }
        }
        for rec in ordered.into_iter().take(count).flatten() {
            let mut copy = rec;
            copy.seq = self.total_events;
            self.total_events = self.total_events.saturating_add(1);
            self.ring[self.write_pos] = Some(copy);
            self.write_pos = (self.write_pos + 1) % VETBOOK_RING_CAPACITY;
        }
        *delta = Self::new();
    }

    /// Export a structured JSON-ready snapshot ordered oldest-to-newest for recent incidents.
    pub fn vetbook_snapshot(&self) -> VetbookSnapshot {
        let mut recent = Vec::with_capacity(VETBOOK_RING_CAPACITY);
        for step in 0..VETBOOK_RING_CAPACITY {
            let idx = (self.write_pos + step) % VETBOOK_RING_CAPACITY;
            if let Some(rec) = self.ring[idx] {
                recent.push(rec);
            }
        }
        let dropped = self
            .total_events
            .saturating_sub(VETBOOK_RING_CAPACITY as u64);
        VetbookSnapshot {
            schema_version: 1,
            ring_capacity: VETBOOK_RING_CAPACITY,
            total_events_recorded: self.total_events,
            dropped_from_ring: dropped,
            subsystems: self.subsystems.to_vec(),
            recent_incidents: recent,
        }
    }

    /// Persist snapshot atomically to disk via `tmp -> sync_all -> rename`.
    pub fn save_atomic(&self, path: impl AsRef<Path>) -> io::Result<()> {
        let dest = path.as_ref();
        if let Some(parent) = dest.parent().filter(|p| !p.as_os_str().is_empty()) {
            fs::create_dir_all(parent)?;
        }
        let tmp_name = format!(
            ".{}.tmp.{}",
            dest.file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("vetbook"),
            std::process::id()
        );
        let tmp_path = dest.with_file_name(tmp_name);
        let mut payload =
            serde_json::to_vec_pretty(&self.vetbook_snapshot()).map_err(io::Error::other)?;
        payload.push(b'\n');
        {
            let mut file = File::create(&tmp_path)?;
            file.write_all(&payload)?;
            file.sync_all()?;
        }
        fs::rename(&tmp_path, dest)?;
        Ok(())
    }
}

/// Non-blocking shared ledger handle: the control loop calls [`Self::try_merge_delta`] so it never
/// blocks on a concurrent snapshot reader.
#[derive(Debug, Clone, Default)]
pub struct SharedVetbook {
    inner: Arc<Mutex<Vetbook>>,
}

impl SharedVetbook {
    pub fn new() -> Self {
        Self {
            inner: Arc::new(Mutex::new(Vetbook::new())),
        }
    }

    /// Attempt to merge `delta` without blocking. Returns `true` if merged, `false` if contended
    /// (caller keeps `delta` intact and retries on the next tick).
    pub fn try_merge_delta(&self, delta: &mut Vetbook) -> bool {
        if delta.total_events() == 0 {
            return true;
        }
        match self.inner.try_lock() {
            Ok(mut guard) => {
                guard.merge_and_reset(delta);
                true
            }
            Err(_) => false,
        }
    }

    /// Capture a consistent [`VetbookSnapshot`] (returns empty default only if lock is poisoned).
    pub fn snapshot(&self) -> VetbookSnapshot {
        match self.inner.lock() {
            Ok(guard) => guard.vetbook_snapshot(),
            Err(poisoned) => poisoned.into_inner().vetbook_snapshot(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn vetbook_ring_wraps_cleanly_and_tracks_all_counters() {
        let mut vb = Vetbook::new();
        vb.mark_healthy(SubsystemId::RightArm, 10_000);
        vb.record_incident(
            SubsystemId::PowerRail,
            IncidentKind::VoltageSag,
            IncidentSeverity::Warn,
            10.2,
            20_000,
        );
        vb.record_incident(
            SubsystemId::RightArm,
            IncidentKind::ThermalWarning,
            IncidentSeverity::Warn,
            61.5,
            30_000,
        );
        vb.record_incident(
            SubsystemId::SafetyGuard,
            IncidentKind::GuardLost,
            IncidentSeverity::Fault,
            1.0,
            40_000,
        );
        vb.record_incident(
            SubsystemId::SafetyGuard,
            IncidentKind::Estop,
            IncidentSeverity::Critical,
            0.0,
            50_000,
        );
        vb.record_recovery(SubsystemId::SafetyGuard, 90_000);

        // Overflow ring beyond 64 entries to prove wrap-around without allocation or panic.
        for i in 0..80u64 {
            vb.record_incident(
                SubsystemId::HostLink,
                IncidentKind::BusTimeout,
                IncidentSeverity::Warn,
                i as f32,
                100_000 + i * 1000,
            );
        }

        let snap = vb.vetbook_snapshot();
        assert_eq!(snap.total_events_recorded, 85);
        assert_eq!(snap.recent_incidents.len(), VETBOOK_RING_CAPACITY);
        assert_eq!(snap.dropped_from_ring, 21);
        assert_eq!(snap.recent_incidents[0].seq, 21);
        assert_eq!(snap.recent_incidents.last().unwrap().seq, 84);

        let guard_h = vb.subsystem(SubsystemId::SafetyGuard);
        assert_eq!(guard_h.guard_lost_count, 1);
        assert_eq!(guard_h.estop_count, 1);
        assert_eq!(guard_h.recovery_count, 1);
        assert_eq!(guard_h.worst_severity, IncidentSeverity::Critical);
        assert_eq!(guard_h.last_good_t_us, 90_000);
    }

    #[test]
    fn shared_vetbook_try_merge_never_blocks_and_saves_atomically() {
        let shared = SharedVetbook::new();
        let mut local = Vetbook::new();
        local.record_incident(
            SubsystemId::RightGripper,
            IncidentKind::Overcurrent,
            IncidentSeverity::Fault,
            950.0,
            5_000,
        );

        // Hold lock on another guard to prove try_merge_delta returns false immediately (non-blocking).
        {
            let _held = shared.inner.lock().unwrap();
            assert!(!shared.try_merge_delta(&mut local));
            assert_eq!(local.total_events(), 1);
        }

        // Once uncontended, merge succeeds and resets local delta.
        assert!(shared.try_merge_delta(&mut local));
        assert_eq!(local.total_events(), 0);
        let snap = shared.snapshot();
        assert_eq!(snap.total_events_recorded, 1);
        assert_eq!(snap.recent_incidents[0].kind, IncidentKind::Overcurrent);

        let path =
            std::env::temp_dir().join(format!("rwc-vetbook-test-{}.json", std::process::id()));
        let _ = fs::remove_file(&path);
        let guard = shared.inner.lock().unwrap();
        guard.save_atomic(&path).unwrap();
        drop(guard);
        let parsed: VetbookSnapshot =
            serde_json::from_str(&fs::read_to_string(&path).unwrap()).unwrap();
        assert_eq!(parsed.total_events_recorded, 1);
        let _ = fs::remove_file(&path);
    }
}
