//! Unified L1+L2+L3 runtime facade (`SwarmWorld`) wiring `SwarmScheduler`, `SwarmSupervisor`,
//! `SimPhysicsAdapter`, `So101ExclusionAdapter`, and lock-free `GatewayEstopHandle`.
//!
//! Designed as the direct runtime backend for `rwc-swarm-mcp` (L0) and headless benchmarks.

use rwc_swarm_core::{
    AvoidanceConfig, CorridorSpec, ExclusionZone, GrantTicketResult, NodeId, NodeLifecycleState,
    NodeMotionKind, NodeSelector, StaticObstacleLock, SurfaceAllocation, SurfaceZone, SwapConfig,
    SwarmDiagnostics, SwarmScheduler, SwarmStepOutput, TicketRole, TicketTarget, TrafficLayer,
    Vec3,
};

use crate::adapter::{CapabilityEnvelope, EmbodimentAdapter, So101ExclusionAdapter, SwarmRunMode};
use crate::error::HalError;
use crate::mcap::{SwarmFrameSnapshot, SwarmPoseSample};
use crate::sim::{SimPhysicsAdapter, SimPhysicsConfig};
use crate::supervisor::{
    GatewayEstopHandle, ResetAuthorization, SupervisorMetrics, SwarmSupervisor,
};

/// Integrated L1 + L2 + L3 swarm runtime backed by [`SimPhysicsAdapter`].
#[derive(Debug, Clone)]
pub struct SwarmWorld {
    scheduler: SwarmScheduler,
    supervisor: SwarmSupervisor,
    sim: SimPhysicsAdapter,
    now_ms: u32,
    scenario_label: String,
}

impl SwarmWorld {
    /// Creates a new simulation-backed swarm world with matching L1 `SafetyParams`,
    /// L2 `SimPhysicsAdapter`, and L3 `SwarmSupervisor`.
    pub fn new_sim(
        caps: CapabilityEnvelope,
        sim_cfg: SimPhysicsConfig,
        avoid_cfg: AvoidanceConfig,
        swap_cfg: SwapConfig,
        run_mode: SwarmRunMode,
    ) -> Self {
        let params = caps.to_safety_params();
        let estop = GatewayEstopHandle::new();
        let geofence = avoid_cfg.geofence;
        let mut scheduler = SwarmScheduler::new(params, avoid_cfg, swap_cfg);
        scheduler.set_defer_command_recording(true);
        let mut supervisor = SwarmSupervisor::new(run_mode, estop);
        supervisor.set_geofence(geofence);
        let sim = SimPhysicsAdapter::new(caps, sim_cfg);
        Self {
            scheduler,
            supervisor,
            sim,
            now_ms: 0,
            scenario_label: "rwc_swarm".to_owned(),
        }
    }

    /// Creates a default 2D headless runtime pre-seeded with `node_count` nodes on a safe grid
    /// (ideal starting world for `rwc-swarm-mcp` stdio server).
    pub fn default_mcp_world(node_count: u16) -> Self {
        let caps = CapabilityEnvelope::sim_2d_diff_drive(node_count.max(16));
        let sim_cfg = SimPhysicsConfig::default();
        let avoid_cfg = AvoidanceConfig::default();
        let swap_cfg = SwapConfig::default();
        let mut world = Self::new_sim(caps, sim_cfg, avoid_cfg, swap_cfg, SwarmRunMode::SimOnly);
        let cols = (f32::from(node_count).sqrt().ceil() as u16).max(1);
        for i in 0..node_count {
            let r = i / cols;
            let c = i % cols;
            let x = (f32::from(c) - f32::from(cols) * 0.5) * 0.35;
            let y = -1.5 - f32::from(r) * 0.35;
            world.spawn_node(i + 1, Vec3::new(x, y, 0.0), 0.0);
        }
        world
    }

    pub fn set_scenario_label(&mut self, label: impl Into<String>) {
        self.scenario_label = label.into();
    }

    pub fn now_ms(&self) -> u32 {
        self.now_ms
    }

    pub fn estop_handle(&self) -> GatewayEstopHandle {
        self.supervisor.estop_handle()
    }

    pub fn scheduler(&self) -> &SwarmScheduler {
        &self.scheduler
    }

    pub fn scheduler_mut(&mut self) -> &mut SwarmScheduler {
        &mut self.scheduler
    }

    pub fn supervisor(&self) -> &SwarmSupervisor {
        &self.supervisor
    }

    pub fn supervisor_mut(&mut self) -> &mut SwarmSupervisor {
        &mut self.supervisor
    }

    pub fn sim(&self) -> &SimPhysicsAdapter {
        &self.sim
    }

    pub fn sim_mut(&mut self) -> &mut SimPhysicsAdapter {
        &mut self.sim
    }

    pub fn supervisor_metrics(&self) -> SupervisorMetrics {
        self.supervisor.metrics()
    }

    /// Spawns a node simultaneously into L1 `SwarmScheduler`, L2 `SimPhysicsAdapter`, and L3 `SwarmSupervisor`.
    pub fn spawn_node(&mut self, node_id: NodeId, pos: Vec3, yaw_rad: f32) {
        let kind = self.sim.capabilities().motion_kind;
        self.scheduler.register_node(node_id, kind, pos);
        self.sim.spawn_node(node_id, pos, yaw_rad);
        self.supervisor.register_node(node_id, self.now_ms);
    }

    /// Attaches the protected `SO-101` static workspace cylinder (`r=0.42m, z∈[0,0.50m]`).
    /// Hard-rejected while gateway E-STOP is latched (B02).
    pub fn attach_so101(&mut self, adapter: So101ExclusionAdapter) -> Result<(), HalError> {
        self.supervisor
            .attach_so101_adapter(adapter, &mut self.scheduler, self.now_ms)
    }

    /// Lock-free gateway E-STOP trigger (usable from MCP `stop_all`):
    /// immediately latches gateway + scheduler, dispatches an immediate E-STOP downlink
    /// broadcast frame without waiting for the next `tick()`, and cuts simulator actuation (M03).
    pub fn stop_all(&mut self, reason: &str) {
        self.supervisor.trigger_estop(reason, &mut self.scheduler);
        let bcast = self
            .supervisor
            .build_broadcast_frame(self.now_ms, &self.scheduler, 0.0, 0);
        let _ = self.sim.send_broadcast(&bcast);
        let _ = self.sim.emergency_stop(reason, self.now_ms);
    }

    /// Human-only E-STOP reset (`AiAgent` strictly rejected); restores gateway, scheduler,
    /// onboard watchdogs, AND simulator E-STOP latches atomically (M03).
    pub fn reset_estop(&mut self, auth: &ResetAuthorization) -> Result<(), HalError> {
        self.supervisor.reset_estop(auth, &mut self.scheduler)?;
        self.sim.clear_estop();
        Ok(())
    }

    /// Human-only physical clearance confirmation for a frozen `StaticObstacleLock`.
    pub fn confirm_physical_clearance(
        &mut self,
        lock_id: u32,
        auth: &ResetAuthorization,
    ) -> Result<Option<StaticObstacleLock>, HalError> {
        self.supervisor
            .confirm_physical_clearance(lock_id, auth, &mut self.scheduler)
    }

    /// L0 Surface Primitive passthrough with E-STOP guard.
    pub fn set_surface_quota(
        &mut self,
        layers: Vec<TrafficLayer>,
        zones: Vec<SurfaceZone>,
    ) -> Result<SurfaceAllocation, HalError> {
        if self.supervisor.sync_external_estop(&mut self.scheduler) {
            return Err(HalError::GatewayEstopLatched {
                reason: self.supervisor.estop_handle().reason(),
            });
        }
        Ok(self
            .scheduler
            .set_surface_quota(layers, zones, self.now_ms)?)
    }

    /// L0 Line Primitive passthrough with E-STOP guard.
    pub fn define_corridor(&mut self, spec: CorridorSpec) -> Result<(), HalError> {
        if self.supervisor.sync_external_estop(&mut self.scheduler) {
            return Err(HalError::GatewayEstopLatched {
                reason: self.supervisor.estop_handle().reason(),
            });
        }
        Ok(self.scheduler.define_corridor(spec)?)
    }

    /// L0 Point Primitive passthrough with E-STOP guard.
    pub fn grant_ticket(
        &mut self,
        selector: NodeSelector,
        priority: u8,
        role: TicketRole,
        target: TicketTarget,
        ttl_ms: u32,
    ) -> Result<GrantTicketResult, HalError> {
        if self.supervisor.sync_external_estop(&mut self.scheduler) {
            return Err(HalError::GatewayEstopLatched {
                reason: self.supervisor.estop_handle().reason(),
            });
        }
        Ok(self
            .scheduler
            .grant_ticket(selector, priority, role, target, self.now_ms, ttl_ms)?)
    }

    /// L0 Exclusion Zone passthrough with E-STOP and protected-zone guards (B02).
    pub fn set_exclusion_zone(&mut self, zone: ExclusionZone) -> Result<(), HalError> {
        if self.supervisor.sync_external_estop(&mut self.scheduler) {
            return Err(HalError::GatewayEstopLatched {
                reason: self.supervisor.estop_handle().reason(),
            });
        }
        Ok(self.scheduler.set_exclusion_zone(zone)?)
    }

    /// Read-only diagnostics snapshot for MCP `get_swarm_state`.
    pub fn diagnostics(&self) -> SwarmDiagnostics {
        self.scheduler.diagnostics(self.now_ms)
    }

    /// Runs one closed-loop control tick (`dt_s`, typically `0.02 s` @ 50 Hz):
    /// 1. Check run-mode/calibration/deadman gates;
    /// 2. Poll delayed noisy telemetry from `SimPhysicsAdapter`;
    /// 3. Supervise link timeouts (`>0.3s HOLD` / `>1.0s Isolated` -> `StaticObstacleLock`) & RTB;
    /// 4. Run L1 `SwarmScheduler::step`;
    /// 5. Filter all commands through L3 `LocalReflexGate` + `OnboardWatchdog`;
    /// 6. Dispatch 32 B downlink broadcast + per-node commands and advance physics by `dt_s`.
    pub fn tick(
        &mut self,
        dt_s: f32,
    ) -> Result<(SwarmStepOutput, Vec<StaticObstacleLock>), HalError> {
        let caps = self.sim.capabilities().clone();
        let node_count = self.scheduler.nodes().len();
        self.supervisor
            .check_run_mode_gate(&caps, node_count, self.now_ms, &mut self.scheduler)?;

        let telemetry = self.sim.poll_telemetry(self.now_ms)?;
        let newly_frozen = self.supervisor.ingest_telemetry_and_supervise(
            &telemetry,
            self.now_ms,
            &mut self.scheduler,
        );

        let step_out = self.scheduler.step(self.now_ms, dt_s);
        let safe_cmds =
            self.supervisor
                .filter_commands(&step_out.commands, &self.scheduler, self.now_ms, dt_s);

        let layer_mask = if caps.motion_kind == NodeMotionKind::Hover3D {
            0b0111
        } else {
            0b0001
        };
        let bcast = self.supervisor.build_broadcast_frame(
            self.now_ms,
            &self.scheduler,
            step_out.v_cap_head_on_m_s.max(step_out.v_cap_corridor_m_s),
            layer_mask,
        );
        self.sim.send_broadcast(&bcast)?;
        self.sim.send_commands(&safe_cmds, self.now_ms)?;

        // M06 + R2-M03-hal: Record ONLY actually delivered post-L3-reflex commands into
        // SmithPredictor AFTER `send_commands`, excluding disconnected (`is_comms_killed`)
        // and `Isolated` nodes whose commands were never received over the link!
        let delivered_cmds: Vec<(NodeId, Vec3)> = safe_cmds
            .iter()
            .filter(|c| {
                !self.sim.is_comms_killed(c.node_id)
                    && self
                        .scheduler
                        .nodes()
                        .iter()
                        .find(|n| n.node_id == c.node_id)
                        .map(|n| n.lifecycle != NodeLifecycleState::Isolated)
                        .unwrap_or(false)
            })
            .map(|c| (c.node_id, c.velocity))
            .collect();
        self.scheduler
            .record_executed_commands(&delivered_cmds, self.now_ms, dt_s);

        self.sim.step_world(dt_s)?;

        let dt_ms = (dt_s * 1000.0).round().max(1.0) as u32;
        self.now_ms = self.now_ms.wrapping_add(dt_ms);
        Ok((step_out, newly_frozen))
    }

    /// Captures a [`SwarmFrameSnapshot`] (using ground-truth positions) ready for MCAP recording.
    pub fn snapshot_for_mcap(&self) -> SwarmFrameSnapshot {
        let r_xy = self.sim.capabilities().r_xy_m;
        let nodes: Vec<SwarmPoseSample> = self
            .scheduler
            .nodes()
            .iter()
            .map(|n| {
                let (pos, yaw_rad) = self
                    .sim
                    .true_state(n.node_id)
                    .map(|(p, _, y)| (p, y))
                    .unwrap_or((n.pos, n.yaw_rad));
                SwarmPoseSample {
                    node_id: n.node_id,
                    pos,
                    yaw_rad,
                    radius_xy_m: r_xy,
                    lifecycle: n.lifecycle,
                    has_ticket: n.active_ticket_id.is_some(),
                }
            })
            .collect();
        let corridor_polylines = self
            .scheduler
            .lines()
            .corridors()
            .iter()
            .map(|c| (c.spec.corridor_id, c.polyline.points.clone()))
            .collect();
        SwarmFrameSnapshot {
            scenario_label: self.scenario_label.clone(),
            nodes,
            obstacle_locks: self.scheduler.points().obstacle_locks().to_vec(),
            exclusion_zones: self.scheduler.points().exclusion_zones().to_vec(),
            corridor_polylines,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::supervisor::WatchdogState;
    use rwc_swarm_core::{ExclusionBinding, ExclusionShape};

    #[test]
    fn b02_and_m03_estop_blocks_exclusion_mutation_broadcasts_immediately_and_human_reset_restores_all_layers(
    ) {
        let mut world = SwarmWorld::default_mcp_world(2);
        let arm = So101ExclusionAdapter::new("so101-main", 0.0, 0.0);
        world.attach_so101(arm).unwrap();

        // Untrusted shrink of protected SO-101 cylinder must fail even before E-STOP
        let shrink = ExclusionZone {
            zone_id: "so101-main".to_owned(),
            shape: ExclusionShape::Cylinder {
                center_x: 0.0,
                center_y: 0.0,
                z_min: 0.0,
                z_max: 0.50,
                radius_m: 0.01,
            },
            binding: ExclusionBinding::Static,
            created_at_ms: 0,
            ttl_ms: 1,
            protected: false,
        };
        assert!(world.set_exclusion_zone(shrink.clone()).is_err());

        // M03: stop_all MUST broadcast ESTOP downlink immediately without waiting for tick()!
        assert!(world.sim().last_broadcast().is_none());
        world.stop_all("emergency_button");
        let bcast = world
            .sim()
            .last_broadcast()
            .expect("stop_all must dispatch broadcast immediately");
        assert!(bcast.is_estop());
        assert!(world.sim().is_estop_latched());
        assert_eq!(
            world.supervisor().watchdog_state(1),
            Some(WatchdogState::EStopLocked)
        );

        // B02: E-STOP blocks ALL exclusion zone writes & attach_so101
        let new_zone = ExclusionZone {
            zone_id: "temp".to_owned(),
            shape: ExclusionShape::Cylinder {
                center_x: 2.0,
                center_y: 2.0,
                z_min: 0.0,
                z_max: 1.0,
                radius_m: 0.2,
            },
            binding: ExclusionBinding::Static,
            created_at_ms: 0,
            ttl_ms: 0,
            protected: false,
        };
        assert!(matches!(
            world.set_exclusion_zone(new_zone.clone()),
            Err(HalError::GatewayEstopLatched { .. })
        ));
        assert!(matches!(
            world.attach_so101(So101ExclusionAdapter::new("so101-2", 1.0, 1.0)),
            Err(HalError::GatewayEstopLatched { .. })
        ));

        // AI cannot reset E-STOP
        assert_eq!(
            world.reset_estop(&ResetAuthorization::AiAgent),
            Err(HalError::AiCannotResetEstop)
        );

        // Human reset restores gateway, scheduler, onboard watchdog, AND simulator E-STOP latch!
        world
            .reset_estop(&ResetAuthorization::HumanOperator {
                confirmation_token: "operator-clear-1".to_owned(),
            })
            .unwrap();
        assert!(!world.estop_handle().is_latched());
        assert!(!world.scheduler().is_estop_latched());
        assert!(!world.sim().is_estop_latched());
        assert_eq!(
            world.supervisor().watchdog_state(1),
            Some(WatchdogState::Nominal)
        );
        // After human reset, normal exclusion zone writes work again!
        assert!(world.set_exclusion_zone(new_zone).is_ok());
    }

    #[test]
    fn r2_m03_tick_records_only_delivered_commands_skipping_comms_killed_nodes() {
        let mut world = SwarmWorld::default_mcp_world(2);
        world.scheduler_mut().nodes_mut()[0].goal = Vec3::new(2.0, -1.5, 0.0);
        world.scheduler_mut().nodes_mut()[1].goal = Vec3::new(2.0, -1.5, 0.0);
        for _ in 0..5 {
            let _ = world.tick(0.02).unwrap();
        }
        // Kill node 1 comms: subsequent ticks must not falsely record delivered commands for node 1.
        assert!(world.sim_mut().kill_node_comms(1));
        assert!(world.sim().is_comms_killed(1));
        assert!(!world.sim().is_comms_killed(2));
        let count_killed_before = world.scheduler().predictor_command_count(1).unwrap();
        let count_active_before = world.scheduler().predictor_command_count(2).unwrap();
        for _ in 0..5 {
            let _ = world.tick(0.02).unwrap();
        }
        assert_eq!(
            world.scheduler().predictor_command_count(1),
            Some(count_killed_before),
            "comms-killed node must record zero ghost commands in SmithPredictor"
        );
        assert!(
            world.scheduler().predictor_command_count(2).unwrap() > count_active_before,
            "active node must continue recording delivered post-reflex commands"
        );
        assert_eq!(
            world.scheduler().nodes()[1].lifecycle,
            NodeLifecycleState::Active
        );
    }
}
