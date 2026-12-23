//! Single-writer [`ControlLease`] preventing split-brain motion commands across
//! Human UI, MCP, Policy (`HttpPolicyClient` / `OpenPiClient`), and UDP Bridge.
//!
//! Inspired by Unitree's `MotionSwitcher` exclusive control-mode ownership:
//! - Only one [`ControlSource`] may hold motion write authority at any instant.
//! - [`ControlSource::HumanUi`] holds highest priority and may preempt any non-human lease.
//! - Non-owner motion commands are strictly rejected with [`LeaseError::LeaseDenied`].
//! - Emergency stop ([`ControlLease::estop_bypass_and_revoke`]) ALWAYS bypasses and revokes
//!   all active leases in O(1).
//!
//! Strictly `#![forbid(unsafe_code)]`, zero heap allocations on hot paths.

#![forbid(unsafe_code)]

use std::fmt;

use serde::{Deserialize, Serialize};

pub const DEFAULT_LEASE_TTL_MS: u64 = 1_000;
pub const MIN_LEASE_TTL_MS: u64 = 50;
pub const MAX_LEASE_TTL_MS: u64 = 30_000;

/// Control writer identity competing for exclusive motion authority.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ControlSource {
    #[default]
    None,
    Bridge,
    Policy,
    Mcp,
    HumanUi,
}

impl ControlSource {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::None => "none",
            Self::Bridge => "bridge",
            Self::Policy => "policy",
            Self::Mcp => "mcp",
            Self::HumanUi => "human_ui",
        }
    }

    /// Priority rank (`HumanUi` strictly outranks all automated writers).
    pub const fn priority(self) -> u8 {
        match self {
            Self::None => 0,
            Self::Bridge => 1,
            Self::Policy => 1,
            Self::Mcp => 2,
            Self::HumanUi => 10,
        }
    }

    pub const fn can_preempt_active(self) -> bool {
        matches!(self, Self::HumanUi)
    }
}

/// Receipt returned whenever a lease is granted, renewed, or preempted.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct LeaseToken {
    pub owner: ControlSource,
    pub generation: u64,
    pub acquired_ms: u64,
    pub expires_ms: u64,
}

/// Deterministic error returned when a lease operation or motion authorization is denied.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum LeaseError {
    InvalidOwner,
    InvalidTtl {
        ttl_ms: u64,
        min_ms: u64,
        max_ms: u64,
    },
    LeaseDenied {
        current_owner: ControlSource,
        expires_ms: u64,
    },
    NotOwner {
        current_owner: ControlSource,
    },
    LeaseExpired,
}

impl fmt::Display for LeaseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidOwner => f.write_str("ControlSource::None cannot acquire a motion lease"),
            Self::InvalidTtl {
                ttl_ms,
                min_ms,
                max_ms,
            } => write!(
                f,
                "invalid lease TTL {ttl_ms} ms (must be in {min_ms}..={max_ms} ms)"
            ),
            Self::LeaseDenied {
                current_owner,
                expires_ms,
            } => write!(
                f,
                "motion lease denied: currently owned by '{}' until {} ms",
                current_owner.as_str(),
                expires_ms
            ),
            Self::NotOwner { current_owner } => write!(
                f,
                "caller does not hold motion lease (current owner: '{}')",
                current_owner.as_str()
            ),
            Self::LeaseExpired => f.write_str("motion lease expired"),
        }
    }
}

impl std::error::Error for LeaseError {}

/// Single-writer exclusive motion control lease (`Copy`-friendly state, zero heap allocation).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct ControlLease {
    owner: ControlSource,
    generation: u64,
    acquired_ms: u64,
    expires_ms: u64,
    preemptions: u64,
    denials: u64,
    estop_revocations: u64,
}

impl Default for ControlLease {
    fn default() -> Self {
        Self::new()
    }
}

impl ControlLease {
    pub const fn new() -> Self {
        Self {
            owner: ControlSource::None,
            generation: 0,
            acquired_ms: 0,
            expires_ms: 0,
            preemptions: 0,
            denials: 0,
            estop_revocations: 0,
        }
    }

    pub const fn owner(&self) -> ControlSource {
        self.owner
    }

    pub const fn generation(&self) -> u64 {
        self.generation
    }

    pub const fn expires_ms(&self) -> u64 {
        self.expires_ms
    }

    pub const fn preemptions(&self) -> u64 {
        self.preemptions
    }

    pub const fn denials(&self) -> u64 {
        self.denials
    }

    pub const fn estop_revocations(&self) -> u64 {
        self.estop_revocations
    }

    pub const fn is_active(&self, now_ms: u64) -> bool {
        !matches!(self.owner, ControlSource::None) && now_ms < self.expires_ms
    }

    /// Expire the active lease if `now_ms >= expires_ms`. Returns `true` if a lease just expired.
    pub fn poll_expiry(&mut self, now_ms: u64) -> bool {
        if !matches!(self.owner, ControlSource::None) && now_ms >= self.expires_ms {
            self.owner = ControlSource::None;
            self.expires_ms = 0;
            return true;
        }
        false
    }

    fn validate_source_and_ttl(source: ControlSource, ttl_ms: u64) -> Result<(), LeaseError> {
        if matches!(source, ControlSource::None) {
            return Err(LeaseError::InvalidOwner);
        }
        if !(MIN_LEASE_TTL_MS..=MAX_LEASE_TTL_MS).contains(&ttl_ms) {
            return Err(LeaseError::InvalidTtl {
                ttl_ms,
                min_ms: MIN_LEASE_TTL_MS,
                max_ms: MAX_LEASE_TTL_MS,
            });
        }
        Ok(())
    }

    /// Acquire (or renew if already owner, or preempt if `HumanUi` or expired) exclusive motion
    /// control for `source` with validity `ttl_ms`.
    pub fn acquire(
        &mut self,
        source: ControlSource,
        now_ms: u64,
        ttl_ms: u64,
    ) -> Result<LeaseToken, LeaseError> {
        Self::validate_source_and_ttl(source, ttl_ms)?;
        self.poll_expiry(now_ms);

        if matches!(self.owner, ControlSource::None) || self.owner == source {
            if self.owner != source {
                self.generation = self.generation.saturating_add(1);
                self.acquired_ms = now_ms;
            }
            self.owner = source;
            self.expires_ms = now_ms.saturating_add(ttl_ms);
            return Ok(LeaseToken {
                owner: self.owner,
                generation: self.generation,
                acquired_ms: self.acquired_ms,
                expires_ms: self.expires_ms,
            });
        }

        if source.can_preempt_active() {
            self.preemptions = self.preemptions.saturating_add(1);
            self.generation = self.generation.saturating_add(1);
            self.owner = source;
            self.acquired_ms = now_ms;
            self.expires_ms = now_ms.saturating_add(ttl_ms);
            return Ok(LeaseToken {
                owner: self.owner,
                generation: self.generation,
                acquired_ms: self.acquired_ms,
                expires_ms: self.expires_ms,
            });
        }

        self.denials = self.denials.saturating_add(1);
        Err(LeaseError::LeaseDenied {
            current_owner: self.owner,
            expires_ms: self.expires_ms,
        })
    }

    /// Renew an unexpired lease strictly for its current owner.
    pub fn renew(
        &mut self,
        source: ControlSource,
        now_ms: u64,
        ttl_ms: u64,
    ) -> Result<LeaseToken, LeaseError> {
        Self::validate_source_and_ttl(source, ttl_ms)?;
        if self.poll_expiry(now_ms) {
            return Err(LeaseError::LeaseExpired);
        }
        if self.owner != source {
            self.denials = self.denials.saturating_add(1);
            return Err(LeaseError::NotOwner {
                current_owner: self.owner,
            });
        }
        self.expires_ms = now_ms.saturating_add(ttl_ms);
        Ok(LeaseToken {
            owner: self.owner,
            generation: self.generation,
            acquired_ms: self.acquired_ms,
            expires_ms: self.expires_ms,
        })
    }

    /// Explicitly preempt the active lease (only `HumanUi` may preempt an unexpired non-self lease;
    /// any valid source succeeds if the prior lease has expired or is unowned).
    pub fn preempt(
        &mut self,
        source: ControlSource,
        now_ms: u64,
        ttl_ms: u64,
    ) -> Result<LeaseToken, LeaseError> {
        self.acquire(source, now_ms, ttl_ms)
    }

    /// Voluntarily release the lease (allowed for the current owner or `HumanUi`).
    pub fn release(&mut self, source: ControlSource) -> Result<(), LeaseError> {
        if matches!(self.owner, ControlSource::None) {
            return Ok(());
        }
        if self.owner == source || matches!(source, ControlSource::HumanUi) {
            self.owner = ControlSource::None;
            self.expires_ms = 0;
            return Ok(());
        }
        self.denials = self.denials.saturating_add(1);
        Err(LeaseError::NotOwner {
            current_owner: self.owner,
        })
    }

    /// Check whether `source` is currently authorized to emit a motion command at `now_ms`.
    pub fn authorize_motion(
        &mut self,
        source: ControlSource,
        now_ms: u64,
    ) -> Result<(), LeaseError> {
        if matches!(source, ControlSource::None) {
            return Err(LeaseError::InvalidOwner);
        }
        self.poll_expiry(now_ms);
        if self.owner == source {
            Ok(())
        } else {
            self.denials = self.denials.saturating_add(1);
            Err(LeaseError::LeaseDenied {
                current_owner: self.owner,
                expires_ms: self.expires_ms,
            })
        }
    }

    /// Unconditional O(1) E-STOP bypass: ALWAYS succeeds and immediately revokes any active lease.
    pub fn estop_bypass_and_revoke(&mut self) {
        self.owner = ControlSource::None;
        self.expires_ms = 0;
        self.generation = self.generation.saturating_add(1);
        self.estop_revocations = self.estop_revocations.saturating_add(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn control_lease_blocks_split_brain_allows_human_preempt_and_estop_revokes_all() {
        let mut lease = ControlLease::new();
        assert_eq!(lease.owner(), ControlSource::None);
        assert!(lease.acquire(ControlSource::None, 0, 500).is_err());
        assert!(lease.acquire(ControlSource::Mcp, 0, 10).is_err());

        // MCP acquires lease at t=100 ms for 500 ms.
        let tok_mcp = lease.acquire(ControlSource::Mcp, 100, 500).unwrap();
        assert_eq!(tok_mcp.owner, ControlSource::Mcp);
        assert_eq!(tok_mcp.expires_ms, 600);
        assert!(lease.authorize_motion(ControlSource::Mcp, 200).is_ok());

        // Policy & Bridge are strictly denied while MCP owns the active lease.
        assert_eq!(
            lease.acquire(ControlSource::Policy, 200, 500),
            Err(LeaseError::LeaseDenied {
                current_owner: ControlSource::Mcp,
                expires_ms: 600,
            })
        );
        assert_eq!(
            lease.authorize_motion(ControlSource::Policy, 250),
            Err(LeaseError::LeaseDenied {
                current_owner: ControlSource::Mcp,
                expires_ms: 600,
            })
        );
        assert!(lease.release(ControlSource::Policy).is_err());

        // HumanUi preempts MCP immediately.
        let tok_human = lease.preempt(ControlSource::HumanUi, 300, 500).unwrap();
        assert_eq!(tok_human.owner, ControlSource::HumanUi);
        assert_eq!(lease.preemptions(), 1);
        assert!(lease.authorize_motion(ControlSource::HumanUi, 350).is_ok());
        assert!(lease.authorize_motion(ControlSource::Mcp, 350).is_err());

        // E-STOP unconditionally bypasses and revokes HumanUi lease!
        lease.estop_bypass_and_revoke();
        assert_eq!(lease.owner(), ControlSource::None);
        assert_eq!(lease.estop_revocations(), 1);
        assert!(lease.authorize_motion(ControlSource::HumanUi, 360).is_err());

        // After revocation, Policy can acquire; TTL expiry automatically releases it.
        let _ = lease.acquire(ControlSource::Policy, 400, 200).unwrap();
        assert!(lease.is_active(599));
        assert!(!lease.is_active(600));
        assert!(lease.poll_expiry(600));
        assert_eq!(lease.owner(), ControlSource::None);
        assert!(lease.acquire(ControlSource::Bridge, 600, 200).is_ok());
    }
}
