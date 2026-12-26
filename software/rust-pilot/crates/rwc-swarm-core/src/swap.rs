//! Three-gate anti-livelock online pairwise target swap optimizer for anonymous pool nodes.
//!
//! Honest safety boundary: pairwise swap is strictly a path-cost optimizer for unticketed
//! anonymous-pool nodes. Runtime safety is enforced exclusively by `v_cap(tau_fb)`,
//! corridor 1D-CBF, local ORCA/PGS, and infeasible full-brake `HOLD`.
//!
//! All three gates must pass before committing a swap:
//! 1. **Hysteresis**: `Delta J > max(0.10 * J_old, (2 * eps_p)^2)`
//! 2. **Cooldown**: `now_ms - last_swap_ms >= max(500 ms, 2 * tau_fb)` for both nodes
//! 3. **Feasibility precheck**: neither node's swapped preferred velocity triggers an
//!    `InfeasibleHoldFallback` on the current step.

use alloc::vec::Vec;

#[cfg(feature = "serde")]
use serde::{Deserialize, Serialize};

use crate::avoidance::{AvoidanceConfig, AvoidanceWorkspace, DiffDriveParams, SolverStatus};
use crate::math::{ceil_f32, Vec3};
use crate::point::StaticObstacleLock;
use crate::types::{ExclusionZone, HumanHandState, NodeId, NodeState, SafetyParams};

/// Configuration parameters for the 3-gate online swap optimizer.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SwapConfig {
    /// Minimum relative squared-distance reduction (default `0.10` = 10%).
    pub hysteresis_rel_ratio: f32,
    /// Minimum cooldown duration between consecutive swaps of the same node (default `500 ms`).
    pub min_cooldown_ms: u32,
    /// Maximum number of swaps committed per control tick (prevents cascade thrashing).
    pub max_swaps_per_tick: usize,
}

impl Default for SwapConfig {
    fn default() -> Self {
        Self {
            hysteresis_rel_ratio: 0.10,
            min_cooldown_ms: 500,
            max_swaps_per_tick: 4,
        }
    }
}

/// Audit record of one committed anonymous-pool pairwise swap.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SwapRecord {
    pub node_a: NodeId,
    pub node_b: NodeId,
    pub old_cost_j: f32,
    pub new_cost_j: f32,
    pub delta_j: f32,
}

/// Computes the required cooldown window `T_cool = max(min_cooldown_ms, ceil(2 * tau_fb_s * 1000))`.
#[inline]
pub fn required_cooldown_ms(tau_fb_s: f32, swap_cfg: &SwapConfig) -> u32 {
    let tau_ms = if tau_fb_s > 0.0 && tau_fb_s.is_finite() {
        ceil_f32(2.0 * tau_fb_s * 1000.0) as u32
    } else {
        0
    };
    if tau_ms > swap_cfg.min_cooldown_ms {
        tau_ms
    } else {
        swap_cfg.min_cooldown_ms
    }
}

/// Evaluates anonymous-pool pairs and commits swaps that pass ALL THREE gates:
/// hysteresis, cooldown, and current-step ORCA/PGS feasibility precheck.
#[allow(clippy::too_many_arguments)]
pub fn evaluate_and_apply_online_swaps(
    nodes: &mut [NodeState],
    now_ms: u32,
    v_cap_m_s: f32,
    dt_s: f32,
    params: &SafetyParams,
    swap_cfg: &SwapConfig,
    avoid_cfg: &AvoidanceConfig,
    diff_drive_params: Option<&DiffDriveParams>,
    workspace: &AvoidanceWorkspace,
    locks: &[StaticObstacleLock],
    exclusions: &[ExclusionZone],
    hand: Option<&HumanHandState>,
) -> Vec<SwapRecord> {
    let mut committed = Vec::new();
    if nodes.len() < 2 || swap_cfg.max_swaps_per_tick == 0 || v_cap_m_s <= 1e-4 {
        return committed;
    }

    let min_abs_delta = (2.0 * params.eps_p_m) * (2.0 * params.eps_p_m);
    let mut swapped_this_tick = alloc::vec![false; nodes.len()];

    for i in 0..nodes.len() {
        if committed.len() >= swap_cfg.max_swaps_per_tick {
            break;
        }
        if swapped_this_tick[i] || !nodes[i].is_anonymous_pool_eligible() {
            continue;
        }
        let cool_i = required_cooldown_ms(nodes[i].last_tau_fb_s, swap_cfg);
        if nodes[i].last_swap_ms > 0 && now_ms.wrapping_sub(nodes[i].last_swap_ms) < cool_i {
            continue;
        }

        let mut best_j: Option<(usize, f32, f32, f32)> = None;
        for j in (i + 1)..nodes.len() {
            if swapped_this_tick[j] || !nodes[j].is_anonymous_pool_eligible() {
                continue;
            }
            // Only swap nodes on the same altitude layer (within 0.05 m) in 3D.
            if avoid_cfg.is_3d && crate::math::abs_f32(nodes[i].goal.z - nodes[j].goal.z) > 0.05 {
                continue;
            }
            // Gate 2: Cooldown check for j
            let cool_j = required_cooldown_ms(nodes[j].last_tau_fb_s, swap_cfg);
            if nodes[j].last_swap_ms > 0 && now_ms.wrapping_sub(nodes[j].last_swap_ms) < cool_j {
                continue;
            }

            // Gate 1: Hysteresis check
            let j_old = nodes[i].pos.dist_sq(nodes[i].goal) + nodes[j].pos.dist_sq(nodes[j].goal);
            let j_new = nodes[i].pos.dist_sq(nodes[j].goal) + nodes[j].pos.dist_sq(nodes[i].goal);
            let delta_j = j_old - j_new;
            let rel_thresh = swap_cfg.hysteresis_rel_ratio.max(0.0) * j_old;
            let threshold = if rel_thresh > min_abs_delta {
                rel_thresh
            } else {
                min_abs_delta
            };
            if delta_j <= threshold {
                continue;
            }

            if let Some((_, best_delta, _, _)) = best_j {
                if delta_j <= best_delta {
                    continue;
                }
            }

            // Gate 3: Feasibility precheck — neither node may enter InfeasibleHoldFallback after swap.
            let pref_i_new = desired_vel_to(nodes[i].pos, nodes[j].goal, v_cap_m_s);
            let pref_j_new = desired_vel_to(nodes[j].pos, nodes[i].goal, v_cap_m_s);

            let check_i = workspace.solve_node(
                nodes,
                i,
                pref_i_new,
                v_cap_m_s,
                dt_s,
                now_ms,
                params,
                avoid_cfg,
                diff_drive_params,
                locks,
                exclusions,
                hand,
            );
            if matches!(check_i.status, SolverStatus::InfeasibleHoldFallback { .. }) {
                continue;
            }

            let check_j = workspace.solve_node(
                nodes,
                j,
                pref_j_new,
                v_cap_m_s,
                dt_s,
                now_ms,
                params,
                avoid_cfg,
                diff_drive_params,
                locks,
                exclusions,
                hand,
            );
            if matches!(check_j.status, SolverStatus::InfeasibleHoldFallback { .. }) {
                continue;
            }

            best_j = Some((j, delta_j, j_old, j_new));
        }

        if let Some((j, delta_j, j_old, j_new)) = best_j {
            let goal_i = nodes[i].goal;
            let goal_j = nodes[j].goal;
            nodes[i].goal = goal_j;
            nodes[j].goal = goal_i;
            // Synchronize logical target_zone alongside goal (physical current_zone stays untouched).
            let tz_i = nodes[i].target_zone;
            let tz_j = nodes[j].target_zone;
            nodes[i].target_zone = tz_j;
            nodes[j].target_zone = tz_i;
            // Record non-zero timestamp (`now_ms.max(1)`) so cooldown gate activates reliably.
            let stamp = now_ms.max(1);
            nodes[i].last_swap_ms = stamp;
            nodes[j].last_swap_ms = stamp;
            swapped_this_tick[i] = true;
            swapped_this_tick[j] = true;
            committed.push(SwapRecord {
                node_a: nodes[i].node_id,
                node_b: nodes[j].node_id,
                old_cost_j: j_old,
                new_cost_j: j_new,
                delta_j,
            });
        }
    }

    committed
}

#[inline]
fn desired_vel_to(pos: Vec3, goal: Vec3, v_cap: f32) -> Vec3 {
    let diff = goal - pos;
    let d = diff.norm();
    if d < 1e-4 {
        Vec3::ZERO
    } else {
        diff.scale((d * 2.0).min(v_cap) / d)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::types::NodeMotionKind;

    #[test]
    fn three_gates_block_ticketed_nodes_enforce_hysteresis_and_enforce_cooldown() {
        let params = SafetyParams::default();
        let swap_cfg = SwapConfig::default();
        let avoid_cfg = AvoidanceConfig::default();

        // Crossing pair: large J reduction -> should swap once, then cooldown blocks immediate re-swap.
        let mut n0 = NodeState::new(
            0,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(0.0, 0.0, 0.0),
            &params,
        );
        n0.goal = Vec3::new(1.0, 0.0, 0.0);
        let mut n1 = NodeState::new(
            1,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(1.0, 0.0, 0.0),
            &params,
        );
        n1.goal = Vec3::new(0.0, 0.0, 0.0);

        // Ticketed node must NEVER be swapped
        let mut n2 = NodeState::new(
            2,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(0.0, 2.0, 0.0),
            &params,
        );
        n2.goal = Vec3::new(1.0, 2.0, 0.0);
        n2.active_ticket_id = Some(42);
        let mut n3 = NodeState::new(
            3,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(1.0, 2.0, 0.0),
            &params,
        );
        n3.goal = Vec3::new(0.0, 2.0, 0.0);

        let mut nodes = alloc::vec![n0, n1, n2, n3];
        let mut ws = AvoidanceWorkspace::new(4);
        ws.rebuild_grid(&nodes, 1.0, false);

        let swaps = evaluate_and_apply_online_swaps(
            &mut nodes,
            1_000,
            0.35,
            0.02,
            &params,
            &swap_cfg,
            &avoid_cfg,
            None,
            &ws,
            &[],
            &[],
            None,
        );
        assert_eq!(swaps.len(), 1);
        assert_eq!(swaps[0].node_a, 0);
        assert_eq!(swaps[0].node_b, 1);
        // Ticketed pair untouched
        assert_eq!(nodes[2].goal, Vec3::new(1.0, 2.0, 0.0));

        // Flip goals back and attempt swap within 500 ms cooldown -> MUST be rejected!
        nodes[0].goal = Vec3::new(1.0, 0.0, 0.0);
        nodes[1].goal = Vec3::new(0.0, 0.0, 0.0);
        let blocked = evaluate_and_apply_online_swaps(
            &mut nodes,
            1_300,
            0.35,
            0.02,
            &params,
            &swap_cfg,
            &avoid_cfg,
            None,
            &ws,
            &[],
            &[],
            None,
        );
        assert!(blocked.is_empty());

        // After >= 500 ms cooldown (and >= 2 * tau_fb), swap is allowed again!
        let allowed = evaluate_and_apply_online_swaps(
            &mut nodes,
            1_600,
            0.35,
            0.02,
            &params,
            &swap_cfg,
            &avoid_cfg,
            None,
            &ws,
            &[],
            &[],
            None,
        );
        assert_eq!(allowed.len(), 1);
    }

    #[test]
    fn hysteresis_blocks_tiny_gain_below_threshold() {
        let params = SafetyParams::default();
        let swap_cfg = SwapConfig::default();
        let avoid_cfg = AvoidanceConfig::default();

        // Tiny delta_j < (2 * eps_p)^2 = 0.0009
        let mut n0 = NodeState::new(
            0,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(0.0, 0.0, 0.0),
            &params,
        );
        n0.goal = Vec3::new(0.01, 0.0, 0.0);
        let mut n1 = NodeState::new(
            1,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(0.01, 0.0, 0.0),
            &params,
        );
        n1.goal = Vec3::new(0.0, 0.0, 0.0);
        let mut nodes = alloc::vec![n0, n1];
        let mut ws = AvoidanceWorkspace::new(2);
        ws.rebuild_grid(&nodes, 1.0, false);

        let swaps = evaluate_and_apply_online_swaps(
            &mut nodes,
            2_000,
            0.35,
            0.02,
            &params,
            &swap_cfg,
            &avoid_cfg,
            None,
            &ws,
            &[],
            &[],
            None,
        );
        assert!(swaps.is_empty());
    }
}
