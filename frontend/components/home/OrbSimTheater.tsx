"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { Box, Layers, Move3d, Pause, Play, RotateCcw, Wrench } from "lucide-react";
import type { Locale } from "./home-copy";

type SimMode = "orb-fold" | "gcode" | "assembly";
type GcodePartKey = "orb_shell_petal" | "orb_base_hemisphere" | "so101_wrist_dock" | "gen2_can_claw_ridged";
type ClawVariant = "gen2" | "gen1";

interface Vec3 {
  x: number;
  y: number;
  z: number;
}

interface RawMesh {
  v: [number, number, number][];
  f: [number, number, number][];
  bbox_mm: [[number, number, number], [number, number, number]];
  vertices: number;
  triangles: number;
}

interface OrbFoldKeyframe {
  t: number;
  stage: string;
  shell_open_deg: number;
  joint_angles_deg: {
    yaw: number;
    shoulder: number;
    elbow_abs: number;
    wrist_abs: number;
  };
  p_shoulder_mm: [number, number, number];
  p_elbow_mm: [number, number, number];
  p_wrist_mm: [number, number, number];
  p_grip_mm: [number, number, number];
  reach_from_shoulder_mm: number;
  shoulder_torque_nm: number;
  contained_in_sphere: boolean;
  organ_claw_visible: boolean;
  payload_g: number;
}

interface OrbFoldStep {
  id: string;
  index: number;
  t_start: number;
  t_end: number;
  title: string;
  subtitle: string;
}

interface OrbFoldDataset {
  schema: string;
  status: string;
  constants: {
    sphere_diam_mm: number;
    desk_z_mm: number;
    foot_diam_mm: number;
    seam_gap_mm: number;
    petal_pivot_left_mm: [number, number, number];
    petal_pivot_right_mm: [number, number, number];
    shoulder_pivot_mm: [number, number, number];
    target_glass_xy_mm: [number, number];
  };
  proofs: {
    containment_3d: {
      max_folded_radius_mm: number;
      max_intersection_mm3: number;
      pack_radius_limit_mm: number;
      pairs_checked: number;
    };
    mechanics: {
      active_reach_from_shoulder_mm: number;
      shoulder_stall_utilization_pct: number;
      sts3215_stall_nm: number;
      tipping_sf: number;
      total_robot_mass_kg: number;
    };
  };
  meshes: Record<string, RawMesh>;
  steps: OrbFoldStep[];
  keyframes: OrbFoldKeyframe[];
}

interface GcodePath {
  type: "perimeter" | "infill";
  pts: [number, number][];
}

interface GcodeLayer {
  index: number;
  z_mm: number;
  paths: GcodePath[];
}

interface GcodePart {
  id: GcodePartKey;
  stl_file: string;
  bbox_mm: [number, number, number];
  filament_mass_g: number;
  print_time_min: number;
  support_blocks: number;
  support_mass_g: number;
  layer_count: number;
  layer_count_total: number;
  layers: GcodeLayer[];
}

interface GcodeDataset {
  schema: string;
  slicer: string;
  bed_mm: [number, number];
  print_settings: {
    material: string;
    nozzle_mm: number;
    layer_height_mm: number;
    perimeters: number;
    fill_density: string;
    fill_pattern: string;
    nozzle_temp_c: number;
    bed_temp_c: number;
  };
  parts: GcodePart[];
}

interface AssemblyKeyframe {
  t: number;
  stage: string;
  dock_z_mm: number;
  screw_z_mm: number;
  screw_rot_deg: number;
  screw_visible: boolean;
  organ_y_mm: number;
  organ_visible: boolean;
  latch_rot_z_deg: number;
  latch_deflection_mm: number;
  can_z_mm: number;
  can_visible: boolean;
}

interface AssemblyStep {
  id: string;
  index: number;
  t_start: number;
  t_end: number;
  title: string;
  subtitle: string;
  metric: string;
}

interface AssemblyDataset {
  schema: string;
  assembly_constants: {
    z_mate_mm: number;
    latch_pivot_mm: [number, number, number];
    datum_dot_local_mm: [number, number, number];
    datum_dot_diam_mm: number;
    m2_bcd16_xy_mm: [number, number][];
    target_can_xy_mm: [number, number];
  };
  mechanics: {
    gen1_10n_sf_xy: number;
    gen2_10n_sf_xy: number;
    gen2_10n_sf_z: number;
    latch_petg_xy: {
      deflection_mm: number;
      pull_out_force_n: number;
      push_in_force_n: number;
      sf_xy: number;
    };
  };
  meshes: Record<string, RawMesh>;
  steps: AssemblyStep[];
  keyframes: AssemblyKeyframe[];
}

interface CameraOrbit {
  yaw: number;
  pitch: number;
  distance: number;
  target: Vec3;
}

interface MaterialStyle {
  rgb: [number, number, number];
  spec: number;
  ambient: number;
  alpha?: number;
  doubleSided?: boolean;
}

interface ProjectedTri {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  depth: number;
  fill: string;
}

interface TheaterCopy {
  eyebrow: string;
  heading: string;
  honestyBadge: string;
  lead: string;
  dragHint: string;
  loadingLabel: string;
  fallbackLabel: string;
  playAria: string;
  pauseAria: string;
  resetViewLabel: string;
  speedLabel: string;
  timelineAria: string;
  tabs: { id: SimMode; label: string; shortMeta: string }[];
  orbSteps: { title: string; subtitle: string; metric?: string }[];
  assemblySteps: { title: string; subtitle: string; metric: string }[];
  gcodeParts: Record<GcodePartKey, { label: string; note: string }>;
  clawToggle: { gen2: string; gen1: string };
  hud: {
    shellAngle: string;
    reach: string;
    shoulderTorque: string;
    containment: string;
    layer: string;
    nozzleZ: string;
    filament: string;
    support: string;
    activeStep: string;
    m2Rotation: string;
    latchFlex: string;
    safetyFactor: string;
    gcodeFooter: string;
    assemblyFooter: string;
  };
}

const THEATER_COPY: Record<Locale, TheaterCopy> = {
  en: {
    eyebrow: "Interactive Browser 3D Engine · 0 External 3D Libraries · 60 FPS Canvas",
    heading: "Manufacturing, Assembly & Fold Simulation Theater",
    honestyBadge: "Real G-Code & Kinematic Simulation · Unprinted",
    lead: "Inspect the real watertight CAD meshes and live PrusaSlicer 2.9.4 G-code polylines exported straight from the repository. Drag to orbit, scrub any stage, or switch between sphere fold kinematics, layer-by-layer printing, and screw/click-lock assembly.",
    dragHint: "Drag canvas to orbit 3D view",
    loadingLabel: "Loading real CAD meshes & PrusaSlicer G-code datasets...",
    fallbackLabel: "Interactive 3D simulation renders live in the browser from staged /orb-s1/*.json and /organ-compiler/*.json datasets.",
    playAria: "Play simulation",
    pauseAria: "Pause simulation",
    resetViewLabel: "Reset view",
    speedLabel: "Speed",
    timelineAria: "Simulation timeline progress",
    tabs: [
      { id: "orb-fold", label: "RWC-ORB S1 Sphere Fold", shortMeta: "9 watertight meshes · 115° clamshell" },
      { id: "gcode", label: "PrusaSlicer 2.9.4 G-Code", shortMeta: "4 real STL slices · 0.00 g support" },
      { id: "assembly", label: "Screw & Click-Lock Assembly", shortMeta: "7 meshes · 39.8° dovetail + XY latch" },
    ],
    orbSteps: [
      { title: "01 · Closed Ø200 mm Sphere", subtitle: "All 5-DOF joints tucked inside R <= 86.8 mm (0.000 mm³ collision)" },
      { title: "02 · Clamshell Opens 115°", subtitle: "Twin matte hemispheres part on satin warm-titanium equatorial pivots" },
      { title: "03 · 5-DOF Arm Unfolds", subtitle: "Smooth capsule links L1=92 mm + L2=84 mm rise cleanly above equator" },
      { title: "04 · Target Engage", subtitle: "232.5 mm active reach · 23.1% STS3215 stall · SF_tip 2.52" },
    ],
    assemblySteps: [
      { title: "01 · Horn Seat", subtitle: "Capsule dock centers onto STS3215 25T warm-titanium horn", metric: "0 loose magnets · 16 CFR 1262 safe" },
      { title: "02 · 4× M2 Torque", subtitle: "Four ISO 4762 M2 screws spin 720° flush below dovetail floor", metric: "4× M2 @ Ø16.0 mm BCD" },
      { title: "03 · 39.8° Click-Lock", subtitle: "Gen 2 crescent slides in; XY cantilever flexes +1.60 mm & locks", metric: "Push 4.6 N · Pull 34.3 N" },
      { title: "04 · Ø66 mm Cradle", subtitle: "1.15 mm sinusoidal inner waves embrace target cylinder", metric: "Gen 2 @10 N: SF_XY 4.61" },
    ],
    gcodeParts: {
      orb_shell_petal: { label: "ORB Shell Petal", note: "175.31 g · 13h 11m · 475 layers" },
      orb_base_hemisphere: { label: "ORB Base Hemisphere", note: "239.28 g · 18h 22m · 423 layers" },
      so101_wrist_dock: { label: "SO-101 Wrist Dock", note: "6.03 g · 35.4 min · 50 layers" },
      gen2_can_claw_ridged: { label: "Gen 2 Crescent Claw", note: "9.40 g · 43.8 min · 59 layers" },
    },
    clawToggle: { gen2: "Gen 2 Scalloped (PASS)", gen1: "Gen 1 Smooth (FAIL @10 N)" },
    hud: {
      shellAngle: "Shell angle",
      reach: "Active reach",
      shoulderTorque: "Shoulder torque",
      containment: "3D containment",
      layer: "Real layer",
      nozzleZ: "Nozzle Z",
      filament: "PETG filament",
      support: "Auto-support",
      activeStep: "Assembly phase",
      m2Rotation: "4× M2 rotation",
      latchFlex: "XY latch flex",
      safetyFactor: "10 N FDM SF",
      gcodeFooter: "PrusaSlicer 2.9.4 Real G-Code · 0.4 mm nozzle · 20% gyroid · 220×220 mm PEI",
      assemblyFooter: "39.8° Dovetail · Push 4.6 N · Pull 34.3 N · 0.000 mm³",
    },
  },
  zh: {
    eyebrow: "浏览器原生 3D 渲染引擎 · 零新增依赖 · 60 FPS 画布",
    heading: "制造、装配与球体折叠 3D 实时仿真剧场",
    honestyBadge: "真实 G-Code 与运动学仿真 · 尚未实体打印",
    lead: "直接解析仓库导出的水密 CAD 三角网格与 PrusaSlicer 2.9.4 真实切片路径。拖动画面可自由旋转三维视角，拖拽进度条或一键切换球体展开、逐层打印与螺钉/燕尾卡扣装配仿真。",
    dragHint: "拖动画面旋转 3D 视角",
    loadingLabel: "正在加载真实 CAD 网格与 PrusaSlicer G-Code 数据...",
    fallbackLabel: "浏览器端将直接加载 /orb-s1/*.json 与 /organ-compiler/*.json 真实仿真数据渲染交互三维画面。",
    playAria: "播放仿真",
    pauseAria: "暂停仿真",
    resetViewLabel: "重置视角",
    speedLabel: "倍速",
    timelineAria: "仿真时间轴进度",
    tabs: [
      { id: "orb-fold", label: "RWC-ORB S1 球体展开", shortMeta: "9 组水密网格 · 115° 球瓣" },
      { id: "gcode", label: "PrusaSlicer 2.9.4 真实切片", shortMeta: "4 件零支撑实切 · 0.00 g 支撑" },
      { id: "assembly", label: "螺钉与燕尾快换装配", shortMeta: "7 组网格 · 39.8° 燕尾 + 卡扣" },
    ],
    orbSteps: [
      { title: "01 · 闭合 Ø200 mm 球体", subtitle: "5 自由度关节全收纳于 R <= 86.8 mm（0.000 mm³ 干涉）" },
      { title: "02 · 双半球瓣展开 115°", subtitle: "哑光火山炭黑球瓣沿缎面暖钛赤道轴对称打开" },
      { title: "03 · 五轴胶囊臂升起", subtitle: "顺滑连杆 L1=92 mm + L2=84 mm 越过赤道平稳展开" },
      { title: "04 · 末端夹爪抱合", subtitle: "232.5 mm 有效前伸 · 23.1% 舵机堵转 · 抗倾覆 2.52" },
    ],
    assemblySteps: [
      { title: "01 · 舵盘对位", subtitle: "胶囊快换腕座对准 STS3215 25T 暖钛金属舵盘", metric: "零松散磁铁 · 规避强磁风险" },
      { title: "02 · 4× M2 旋入", subtitle: "四颗 ISO 4762 M2 螺钉旋转 720° 平齐沉入底面", metric: "4× M2 @ Ø16.0 mm 孔圆" },
      { title: "03 · 39.8° 燕尾锁紧", subtitle: "Gen 2 新月爪滑入，XY 柔性卡扣挠曲 +1.60 mm 回弹锁止", metric: "推入 4.6 N · 拔出 34.3 N" },
      { title: "04 · Ø66 mm 抱合", subtitle: "1.15 mm 正弦防滑波纹贴合圆柱目标", metric: "Gen 2 @10 N：SF_XY 4.61" },
    ],
    gcodeParts: {
      orb_shell_petal: { label: "ORB 上球瓣", note: "175.31 g · 13h 11m · 475 层" },
      orb_base_hemisphere: { label: "ORB 下球壳", note: "239.28 g · 18h 22m · 423 层" },
      so101_wrist_dock: { label: "SO-101 胶囊腕座", note: "6.03 g · 35.4 分钟 · 50 层" },
      gen2_can_claw_ridged: { label: "Gen 2 新月夹爪", note: "9.40 g · 43.8 分钟 · 59 层" },
    },
    clawToggle: { gen2: "Gen 2 波浪新月（通过）", gen1: "Gen 1 平滑基线（10 N 不通过）" },
    hud: {
      shellAngle: "球瓣开角",
      reach: "有效前伸",
      shoulderTorque: "肩关节力矩",
      containment: "球内收容证明",
      layer: "真实层号",
      nozzleZ: "喷头高度 Z",
      filament: "PETG 耗材",
      support: "自动支撑",
      activeStep: "当前装配阶段",
      m2Rotation: "4× M2 旋角",
      latchFlex: "XY 卡扣挠度",
      safetyFactor: "10 N 强度系数",
      gcodeFooter: "PrusaSlicer 2.9.4 真实 G-Code · 0.4 mm 喷嘴 · 20% 螺旋填充 · 220×220 mm 热床",
      assemblyFooter: "39.8° 燕尾槽 · 推入 4.6 N · 拔出 34.3 N · 0.000 mm³",
    },
  },
};

const DEFAULT_ORBITS: Record<SimMode, CameraOrbit> = {
  "orb-fold": { yaw: -0.68, pitch: 0.34, distance: 470, target: { x: 0, y: -52, z: -26 } },
  gcode: { yaw: -0.62, pitch: 0.56, distance: 410, target: { x: 0, y: 0, z: 6 } },
  assembly: { yaw: 0.72, pitch: 0.44, distance: 124, target: { x: 2, y: -24, z: -4 } },
};

const MAT_CHARCOAL: MaterialStyle = { rgb: [54, 60, 70], spec: 0.3, ambient: 0.38 };
const MAT_CHARCOAL_INNER: MaterialStyle = { rgb: [36, 41, 49], spec: 0.18, ambient: 0.3 };
const MAT_GEN1_SLATE: MaterialStyle = { rgb: [96, 106, 120], spec: 0.28, ambient: 0.36 };
const MAT_WARM_TITANIUM: MaterialStyle = { rgb: [172, 164, 153], spec: 0.54, ambient: 0.38 };
const MAT_STAINLESS: MaterialStyle = { rgb: [198, 204, 212], spec: 0.64, ambient: 0.4 };
const MAT_SMOKED_GLASS: MaterialStyle = { rgb: [70, 84, 100], spec: 0.68, ambient: 0.32, alpha: 0.86 };
const MAT_GUNMETAL_CAN: MaterialStyle = { rgb: [64, 71, 82], spec: 0.5, ambient: 0.34 };
const MAT_CINNABAR: MaterialStyle = { rgb: [217, 56, 30], spec: 0.32, ambient: 0.68 };

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function lerp(a: number, b: number, u: number): number {
  return a + (b - a) * u;
}

function degToRad(deg: number): number {
  return (deg * Math.PI) / 180;
}

function makeBasis(orbit: CameraOrbit) {
  const cy = Math.cos(orbit.yaw);
  const sy = Math.sin(orbit.yaw);
  const cp = Math.cos(orbit.pitch);
  const sp = Math.sin(orbit.pitch);

  // Camera position in Z-up world coordinates looking toward orbit.target
  const camX = orbit.target.x + orbit.distance * cp * sy;
  const camY = orbit.target.y - orbit.distance * cp * cy;
  const camZ = orbit.target.z + orbit.distance * sp;

  // Forward unit vector (from camera toward target)
  const fx = orbit.target.x - camX;
  const fy = orbit.target.y - camY;
  const fz = orbit.target.z - camZ;
  const flen = Math.hypot(fx, fy, fz) || 1;
  const fwd = { x: fx / flen, y: fy / flen, z: fz / flen };

  // Right = normalize(fwd x worldUp(0,0,1))
  const rx = fwd.y;
  const ry = -fwd.x;
  const rlen = Math.hypot(rx, ry) || 1;
  const right = { x: rx / rlen, y: ry / rlen, z: 0 };

  // Up = right x fwd
  const up = {
    x: right.y * fwd.z - right.z * fwd.y,
    y: right.z * fwd.x - right.x * fwd.z,
    z: right.x * fwd.y - right.y * fwd.x,
  };

  return { cam: { x: camX, y: camY, z: camZ }, fwd, right, up };
}

function projectPoint(
  p: Vec3,
  basis: ReturnType<typeof makeBasis>,
  w: number,
  h: number,
  focal: number,
): { sx: number; sy: number; cz: number } | null {
  const dx = p.x - basis.cam.x;
  const dy = p.y - basis.cam.y;
  const dz = p.z - basis.cam.z;
  const cx = dx * basis.right.x + dy * basis.right.y + dz * basis.right.z;
  const cy = dx * basis.up.x + dy * basis.up.y + dz * basis.up.z;
  const cz = dx * basis.fwd.x + dy * basis.fwd.y + dz * basis.fwd.z;
  if (cz < 8) return null;
  const inv = focal / cz;
  return {
    sx: w * 0.5 + cx * inv,
    sy: h * 0.5 - cy * inv,
    cz,
  };
}

function appendMeshTriangles(
  out: ProjectedTri[],
  mesh: RawMesh | undefined,
  transform: (x: number, y: number, z: number) => Vec3,
  mat: MaterialStyle,
  basis: ReturnType<typeof makeBasis>,
  w: number,
  h: number,
  focal: number,
) {
  if (!mesh) return;
  const verts = mesh.v;
  const nVerts = verts.length;
  const worldX = new Float32Array(nVerts);
  const worldY = new Float32Array(nVerts);
  const worldZ = new Float32Array(nVerts);
  const projX = new Float32Array(nVerts);
  const projY = new Float32Array(nVerts);
  const projZ = new Float32Array(nVerts);

  const cam = basis.cam;
  const rx = basis.right.x;
  const ry = basis.right.y;
  const ux = basis.up.x;
  const uy = basis.up.y;
  const uz = basis.up.z;
  const fx = basis.fwd.x;
  const fy = basis.fwd.y;
  const fz = basis.fwd.z;
  const halfW = w * 0.5;
  const halfH = h * 0.5;

  for (let i = 0; i < nVerts; i++) {
    const v = verts[i];
    const tp = transform(v[0], v[1], v[2]);
    worldX[i] = tp.x;
    worldY[i] = tp.y;
    worldZ[i] = tp.z;

    const dx = tp.x - cam.x;
    const dy = tp.y - cam.y;
    const dz = tp.z - cam.z;
    const cz = dx * fx + dy * fy + dz * fz;
    projZ[i] = cz;
    if (cz > 8) {
      const inv = focal / cz;
      projX[i] = halfW + (dx * rx + dy * ry) * inv;
      projY[i] = halfH - (dx * ux + dy * uy + dz * uz) * inv;
    }
  }

  // Normalized key + fill + rim lights in world Z-up coordinates
  const k1x = -0.45;
  const k1y = -0.62;
  const k1z = 0.64;
  const k2x = 0.66;
  const k2y = 0.34;
  const k2z = 0.67;

  const faces = mesh.f;
  const [br, bg, bb] = mat.rgb;
  const alpha = mat.alpha ?? 1;

  for (let i = 0; i < faces.length; i++) {
    const tri = faces[i];
    const i0 = tri[0];
    const i1 = tri[1];
    const i2 = tri[2];
    const z0 = projZ[i0];
    const z1 = projZ[i1];
    const z2 = projZ[i2];
    if (z0 <= 8 || z1 <= 8 || z2 <= 8) continue;

    const sx0 = projX[i0];
    const sy0 = projY[i0];
    const sx1 = projX[i1];
    const sy1 = projY[i1];
    const sx2 = projX[i2];
    const sy2 = projY[i2];

    // Screen-space winding culling (in screen coords with Y-down, CCW front face has cross < 0)
    const cross2d = (sx1 - sx0) * (sy2 - sy0) - (sy1 - sy0) * (sx2 - sx0);
    if (!mat.doubleSided && cross2d >= 0) continue;

    // World-space face normal
    const e1x = worldX[i1] - worldX[i0];
    const e1y = worldY[i1] - worldY[i0];
    const e1z = worldZ[i1] - worldZ[i0];
    const e2x = worldX[i2] - worldX[i0];
    const e2y = worldY[i2] - worldY[i0];
    const e2z = worldZ[i2] - worldZ[i0];

    let nx = e1y * e2z - e1z * e2y;
    let ny = e1z * e2x - e1x * e2z;
    let nz = e1x * e2y - e1y * e2x;
    const nlen = Math.hypot(nx, ny, nz);
    if (nlen < 1e-6) continue;
    nx /= nlen;
    ny /= nlen;
    nz /= nlen;
    if (mat.doubleSided && cross2d > 0) {
      nx = -nx;
      ny = -ny;
      nz = -nz;
    }

    const diff1 = Math.max(0, nx * k1x + ny * k1y + nz * k1z);
    const diff2 = Math.max(0, nx * k2x + ny * k2y + nz * k2z);

    // View vector for subtle rim + Blinn-Phong specular
    const mx = (worldX[i0] + worldX[i1] + worldX[i2]) / 3;
    const my = (worldY[i0] + worldY[i1] + worldY[i2]) / 3;
    const mz = (worldZ[i0] + worldZ[i1] + worldZ[i2]) / 3;
    let vx = cam.x - mx;
    let vy = cam.y - my;
    let vz = cam.z - mz;
    const vlen = Math.hypot(vx, vy, vz) || 1;
    vx /= vlen;
    vy /= vlen;
    vz /= vlen;

    // Half-vector with key light
    let hx = k1x + vx;
    let hy = k1y + vy;
    let hz = k1z + vz;
    const hlen = Math.hypot(hx, hy, hz) || 1;
    hx /= hlen;
    hy /= hlen;
    hz /= hlen;
    const ndh = Math.max(0, nx * hx + ny * hy + nz * hz);
    const spec = mat.spec * Math.pow(ndh, 14);
    const rim = 0.14 * Math.pow(1 - clamp(Math.abs(nx * vx + ny * vy + nz * vz), 0, 1), 2.2);

    const lum = mat.ambient + diff1 * 0.78 + diff2 * 0.48 + rim;
    const r = clamp(Math.round(br * lum + spec * 248 + rim * 28), 0, 255);
    const g = clamp(Math.round(bg * lum + spec * 242 + rim * 25), 0, 255);
    const b = clamp(Math.round(bb * lum + spec * 234 + rim * 22), 0, 255);

    out.push({
      x0: sx0,
      y0: sy0,
      x1: sx1,
      y1: sy1,
      x2: sx2,
      y2: sy2,
      depth: (z0 + z1 + z2) / 3,
      fill: alpha < 0.99 ? `rgba(${r},${g},${b},${alpha})` : `rgb(${r},${g},${b})`,
    });
  }
}

function buildCylinderMesh(r: number, xLo: number, xHi: number, segs = 18): RawMesh {
  const v: [number, number, number][] = [];
  const f: [number, number, number][] = [];
  v.push([xLo, 0, 0]);
  v.push([xHi, 0, 0]);
  for (let i = 0; i < segs; i++) {
    const a = (i / segs) * Math.PI * 2;
    const cy = Math.cos(a) * r;
    const sz = Math.sin(a) * r;
    v.push([xLo, cy, sz]);
    v.push([xHi, cy, sz]);
  }
  for (let i = 0; i < segs; i++) {
    const n = (i + 1) % segs;
    const a0 = 2 + i * 2;
    const a1 = 3 + i * 2;
    const b0 = 2 + n * 2;
    const b1 = 3 + n * 2;
    // Outer cylinder wall (CCW outward)
    f.push([a0, b1, a1]);
    f.push([a0, b0, b1]);
    // End caps (xLo outward -X, xHi outward +X)
    f.push([0, a0, b0]);
    f.push([1, b1, a1]);
  }
  return {
    v,
    f,
    bbox_mm: [
      [xLo, -r, -r],
      [xHi, r, r],
    ],
    vertices: v.length,
    triangles: f.length,
  };
}

function buildDiscZMesh(r: number, z0: number, z1: number, segs = 14): RawMesh {
  const v: [number, number, number][] = [];
  const f: [number, number, number][] = [];
  v.push([0, 0, z0]);
  v.push([0, 0, z1]);
  for (let i = 0; i < segs; i++) {
    const a = (i / segs) * Math.PI * 2;
    const cx = Math.cos(a) * r;
    const sy = Math.sin(a) * r;
    v.push([cx, sy, z0]);
    v.push([cx, sy, z1]);
  }
  for (let i = 0; i < segs; i++) {
    const n = (i + 1) % segs;
    const a0 = 2 + i * 2;
    const a1 = 3 + i * 2;
    const b0 = 2 + n * 2;
    const b1 = 3 + n * 2;
    f.push([a0, b0, b1]);
    f.push([a0, b1, a1]);
    f.push([0, b0, a0]);
    f.push([1, a1, b1]);
  }
  return {
    v,
    f,
    bbox_mm: [
      [-r, -r, z0],
      [r, r, z1],
    ],
    vertices: v.length,
    triangles: f.length,
  };
}

function interpolateOrbKeyframe(kfs: OrbFoldKeyframe[], t: number) {
  if (kfs.length === 0) return null;
  if (t <= kfs[0].t) return kfs[0];
  const last = kfs[kfs.length - 1];
  if (t >= last.t) return last;

  for (let i = 0; i < kfs.length - 1; i++) {
    const a = kfs[i];
    const b = kfs[i + 1];
    if (t >= a.t && t <= b.t) {
      const span = b.t - a.t || 1;
      const u = clamp((t - a.t) / span, 0, 1);
      const smooth = u * u * (3 - 2 * u);
      const qSh = lerp(a.joint_angles_deg.shoulder, b.joint_angles_deg.shoulder, smooth);
      const qEl = lerp(a.joint_angles_deg.elbow_abs, b.joint_angles_deg.elbow_abs, smooth);
      const qWr = lerp(a.joint_angles_deg.wrist_abs, b.joint_angles_deg.wrist_abs, smooth);
      const a1 = degToRad(qSh);
      const a2 = degToRad(qEl);
      const a3 = degToRad(qWr);
      const sx = a.p_shoulder_mm[0];
      const sy = a.p_shoulder_mm[1];
      const sz = a.p_shoulder_mm[2];
      const pEl: [number, number, number] = [sx, sy - 92 * Math.sin(a1), sz + 92 * Math.cos(a1)];
      const pWr: [number, number, number] = [sx, pEl[1] - 84 * Math.sin(a2), pEl[2] + 84 * Math.cos(a2)];
      const pGr: [number, number, number] = [sx, pWr[1] - 76 * Math.sin(a3), pWr[2] + 76 * Math.cos(a3)];
      return {
        t,
        stage: u < 0.5 ? a.stage : b.stage,
        shell_open_deg: lerp(a.shell_open_deg, b.shell_open_deg, smooth),
        joint_angles_deg: { yaw: 0, shoulder: qSh, elbow_abs: qEl, wrist_abs: qWr },
        p_shoulder_mm: [sx, sy, sz] as [number, number, number],
        p_elbow_mm: pEl,
        p_wrist_mm: pWr,
        p_grip_mm: pGr,
        reach_from_shoulder_mm: sy - pGr[1],
        shoulder_torque_nm: lerp(a.shoulder_torque_nm, b.shoulder_torque_nm, smooth),
        contained_in_sphere: t < 0.04,
        organ_claw_visible: a.organ_claw_visible || (b.organ_claw_visible && u > 0.35),
        payload_g: lerp(a.payload_g, b.payload_g, smooth),
      };
    }
  }
  return last;
}

function interpolateAssemblyKeyframe(kfs: AssemblyKeyframe[], t: number): AssemblyKeyframe | null {
  if (kfs.length === 0) return null;
  if (t <= kfs[0].t) return kfs[0];
  const last = kfs[kfs.length - 1];
  if (t >= last.t) return last;

  for (let i = 0; i < kfs.length - 1; i++) {
    const a = kfs[i];
    const b = kfs[i + 1];
    if (t >= a.t && t <= b.t) {
      const span = b.t - a.t || 1;
      const u = clamp((t - a.t) / span, 0, 1);
      const smooth = u * u * (3 - 2 * u);
      return {
        t,
        stage: u < 0.5 ? a.stage : b.stage,
        dock_z_mm: lerp(a.dock_z_mm, b.dock_z_mm, smooth),
        screw_z_mm: lerp(a.screw_z_mm, b.screw_z_mm, smooth),
        screw_rot_deg: lerp(a.screw_rot_deg, b.screw_rot_deg, u),
        screw_visible: a.screw_visible || (b.screw_visible && u > 0.2),
        organ_y_mm: lerp(a.organ_y_mm, b.organ_y_mm, smooth),
        organ_visible: a.organ_visible || (b.organ_visible && u > 0.2),
        latch_rot_z_deg: lerp(a.latch_rot_z_deg, b.latch_rot_z_deg, smooth),
        latch_deflection_mm: lerp(a.latch_deflection_mm, b.latch_deflection_mm, smooth),
        can_z_mm: lerp(a.can_z_mm, b.can_z_mm, smooth),
        can_visible: a.can_visible || (b.can_visible && u > 0.15),
      };
    }
  }
  return last;
}

function drawGroundRings(
  ctx: CanvasRenderingContext2D,
  basis: ReturnType<typeof makeBasis>,
  w: number,
  h: number,
  focal: number,
  zPlane: number,
  radii: { r: number; stroke: string; dash?: number[] }[],
  centerY = 0,
) {
  for (const ring of radii) {
    ctx.save();
    ctx.strokeStyle = ring.stroke;
    ctx.lineWidth = 1;
    if (ring.dash) ctx.setLineDash(ring.dash);
    ctx.beginPath();
    const steps = 64;
    let started = false;
    for (let i = 0; i <= steps; i++) {
      const a = (i / steps) * Math.PI * 2;
      const pt = projectPoint(
        { x: Math.cos(a) * ring.r, y: centerY + Math.sin(a) * ring.r, z: zPlane },
        basis,
        w,
        h,
        focal,
      );
      if (!pt) continue;
      if (!started) {
        ctx.moveTo(pt.sx, pt.sy);
        started = true;
      } else {
        ctx.lineTo(pt.sx, pt.sy);
      }
    }
    ctx.stroke();
    ctx.restore();
  }
}

export function OrbSimTheater({ locale }: { locale: Locale }) {
  const copy = THEATER_COPY[locale];

  const [mode, setMode] = useState<SimMode>("orb-fold");
  const [gcodePartKey, setGcodePartKey] = useState<GcodePartKey>("orb_shell_petal");
  const [clawVariant, setClawVariant] = useState<ClawVariant>("gen2");
  const [isPlaying, setIsPlaying] = useState(true);
  const [speed, setSpeed] = useState<1 | 2 | 4>(1);
  const [progress, setProgress] = useState(0.55);

  const [orbFoldData, setOrbFoldData] = useState<OrbFoldDataset | null>(null);
  const [orbGcodeData, setOrbGcodeData] = useState<GcodeDataset | null>(null);
  const [organGcodeData, setOrganGcodeData] = useState<GcodeDataset | null>(null);
  const [assemblyData, setAssemblyData] = useState<AssemblyDataset | null>(null);
  const [loadState, setLoadState] = useState<"loading" | "ready" | "fallback">("loading");

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const orbitRef = useRef<CameraOrbit>({ ...DEFAULT_ORBITS["orb-fold"] });
  const dragRef = useRef<{ active: boolean; x: number; y: number }>({ active: false, x: 0, y: 0 });
  const progressRef = useRef(progress);
  const sizeRef = useRef<{ w: number; h: number }>({ w: 960, h: 480 });

  progressRef.current = progress;

  // Procedural warm-titanium & cinnabar accents matching hardware CAD constants
  const procMeshes = useMemo(() => {
    return {
      pivotCapL: buildCylinderMesh(27.5, -99.5, -94.5, 22),
      pivotCapR: buildCylinderMesh(27.5, 94.5, 99.5, 22),
      shoulderDrum: buildCylinderMesh(13.8, -15.5, 21.5, 18),
      elbowDrum: buildCylinderMesh(12.2, -20.5, 21.0, 18),
      wristCollar: buildCylinderMesh(10.2, -20.0, 11.0, 16),
      cinnabarDot: buildDiscZMesh(1.65, 0, 0.9, 14),
    };
  }, []);

  // Respect prefers-reduced-motion on initial client mount
  useEffect(() => {
    if (typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
      setIsPlaying(false);
    }
  }, []);

  // Fetch all 4 real browser simulation JSONs lazily on client (skip when Canvas2D is absent, e.g. jsdom tests)
  useEffect(() => {
    const canvas = canvasRef.current;
    let has2d = false;
    try {
      has2d = Boolean(canvas && canvas.getContext("2d"));
    } catch {
      has2d = false;
    }
    if (typeof window === "undefined" || typeof fetch !== "function" || !has2d) {
      setLoadState("fallback");
      return;
    }
    let cancelled = false;
    Promise.all([
      fetch("/orb-s1/orb_fold_sim_data.json").then((r) => (r.ok ? r.json() : null)),
      fetch("/orb-s1/orb_gcode_sim_data.json").then((r) => (r.ok ? r.json() : null)),
      fetch("/organ-compiler/gcode_sim_data.json").then((r) => (r.ok ? r.json() : null)),
      fetch("/organ-compiler/assembly_sim_data.json").then((r) => (r.ok ? r.json() : null)),
    ])
      .then(([fold, orbGc, orgGc, asm]) => {
        if (cancelled) return;
        if (fold && orbGc && orgGc && asm) {
          setOrbFoldData(fold as OrbFoldDataset);
          setOrbGcodeData(orbGc as GcodeDataset);
          setOrganGcodeData(orgGc as GcodeDataset);
          setAssemblyData(asm as AssemblyDataset);
          setLoadState("ready");
        } else {
          setLoadState("fallback");
        }
      })
      .catch(() => {
        if (!cancelled) setLoadState("fallback");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Reset camera cleanly when switching simulation modes
  const handleModeChange = useCallback((nextMode: SimMode) => {
    setMode(nextMode);
    orbitRef.current = { ...DEFAULT_ORBITS[nextMode], target: { ...DEFAULT_ORBITS[nextMode].target } };
    setProgress(nextMode === "orb-fold" ? 0.55 : nextMode === "gcode" ? 0.62 : 0.66);
  }, []);

  const handleResetView = useCallback(() => {
    orbitRef.current = { ...DEFAULT_ORBITS[mode], target: { ...DEFAULT_ORBITS[mode].target } };
  }, [mode]);

  const activeGcodePart: GcodePart | null = useMemo(() => {
    const allParts = [...(orbGcodeData?.parts ?? []), ...(organGcodeData?.parts ?? [])];
    return allParts.find((p) => p.id === gcodePartKey) ?? allParts[0] ?? null;
  }, [orbGcodeData, organGcodeData, gcodePartKey]);

  // Adjust G-code camera distance gently for large ORB shells vs compact organ-compiler parts
  useEffect(() => {
    if (mode !== "gcode") return;
    const compact = gcodePartKey === "so101_wrist_dock" || gcodePartKey === "gen2_can_claw_ridged";
    orbitRef.current = {
      yaw: -0.62,
      pitch: compact ? 0.64 : 0.56,
      distance: compact ? 195 : 410,
      target: { x: 0, y: 0, z: compact ? -6 : 6 },
    };
  }, [mode, gcodePartKey]);

  // Track responsive canvas viewport size via ResizeObserver
  useEffect(() => {
    const host = stageRef.current;
    if (!host) return;
    const updateSize = () => {
      const rect = host.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        sizeRef.current = { w: Math.round(rect.width), h: Math.round(rect.height) };
      }
    };
    updateSize();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(updateSize);
    ro.observe(host);
    return () => ro.disconnect();
  }, []);

  // Main 60 FPS animation + Canvas render loop
  useEffect(() => {
    if (loadState !== "ready") return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let rafId = 0;
    let lastTs = 0;
    let lastUiTs = 0;

    const renderFrame = (ts: number) => {
      if (lastTs === 0) lastTs = ts;
      const dt = Math.min(0.05, (ts - lastTs) / 1000);
      lastTs = ts;

      let curT = progressRef.current;
      if (isPlaying) {
        const cycleSec = mode === "gcode" ? 13 : mode === "orb-fold" ? 11 : 12;
        curT = (curT + (dt * speed) / cycleSec) % 1;
        progressRef.current = curT;
        if (ts - lastUiTs >= 66) {
          lastUiTs = ts;
          setProgress(curT);
        }
      }

      const dpr = typeof window !== "undefined" ? Math.min(window.devicePixelRatio || 1, 2) : 1;
      const w = sizeRef.current.w;
      const h = sizeRef.current.h;
      const pxW = Math.max(1, Math.round(w * dpr));
      const pxH = Math.max(1, Math.round(h * dpr));
      if (canvas.width !== pxW || canvas.height !== pxH) {
        canvas.width = pxW;
        canvas.height = pxH;
      }

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      // Calm Leica/Braun studio backdrop gradient
      const bgGrad = ctx.createRadialGradient(w * 0.5, h * 0.36, 20, w * 0.5, h * 0.52, Math.max(w, h) * 0.72);
      bgGrad.addColorStop(0, "#1d222b");
      bgGrad.addColorStop(0.58, "#12151b");
      bgGrad.addColorStop(1, "#0b0d11");
      ctx.fillStyle = bgGrad;
      ctx.fillRect(0, 0, w, h);

      const orbit = orbitRef.current;
      const basis = makeBasis(orbit);
      const focal = Math.min(w, h) * 1.15;

      if (mode === "orb-fold" && orbFoldData) {
        const kf = interpolateOrbKeyframe(orbFoldData.keyframes, curT);
        if (kf) {
          const deskZ = orbFoldData.constants.desk_z_mm;
          drawGroundRings(ctx, basis, w, h, focal, deskZ, [
            { r: orbFoldData.constants.foot_diam_mm * 0.5, stroke: "rgba(155,149,140,0.34)" },
            { r: 100, stroke: "rgba(155,149,140,0.16)", dash: [4, 5] },
            { r: 232.5, stroke: "rgba(212,138,59,0.14)", dash: [3, 7] },
          ]);

          const tris: ProjectedTri[] = [];
          const pL = orbFoldData.constants.petal_pivot_left_mm;
          const pR = orbFoldData.constants.petal_pivot_right_mm;
          const thL = degToRad(-kf.shell_open_deg);
          const thR = degToRad(kf.shell_open_deg);
          const cL = Math.cos(thL);
          const sL = Math.sin(thL);
          const cR = Math.cos(thR);
          const sR = Math.sin(thR);

          // Base & internal yaw turret
          appendMeshTriangles(tris, orbFoldData.meshes.base_hemisphere, (x, y, z) => ({ x, y, z }), MAT_CHARCOAL, basis, w, h, focal);
          appendMeshTriangles(tris, orbFoldData.meshes.yaw_turret, (x, y, z) => ({ x, y, z }), MAT_CHARCOAL_INNER, basis, w, h, focal);

          // Warm titanium side pivot medallions
          appendMeshTriangles(tris, procMeshes.pivotCapL, (x, y, z) => ({ x, y, z }), MAT_WARM_TITANIUM, basis, w, h, focal);
          appendMeshTriangles(tris, procMeshes.pivotCapR, (x, y, z) => ({ x, y, z }), MAT_WARM_TITANIUM, basis, w, h, focal);

          // Symmetric clamshell petals
          appendMeshTriangles(
            tris,
            orbFoldData.meshes.shell_petal_left,
            (x, y, z) => ({ x: pL[0] + x * cL + z * sL, y: pL[1] + y, z: pL[2] - x * sL + z * cL }),
            MAT_CHARCOAL,
            basis,
            w,
            h,
            focal,
          );
          appendMeshTriangles(
            tris,
            orbFoldData.meshes.shell_petal_right,
            (x, y, z) => ({ x: pR[0] + x * cR + z * sR, y: pR[1] + y, z: pR[2] - x * sR + z * cR }),
            MAT_CHARCOAL,
            basis,
            w,
            h,
            focal,
          );

          // 5-DOF Arm links + warm titanium rotary drums
          const q1 = degToRad(kf.joint_angles_deg.shoulder);
          const q2 = degToRad(kf.joint_angles_deg.elbow_abs);
          const q3 = degToRad(kf.joint_angles_deg.wrist_abs - 90);
          const c1 = Math.cos(q1);
          const s1 = Math.sin(q1);
          const c2 = Math.cos(q2);
          const s2 = Math.sin(q2);
          const c3 = Math.cos(q3);
          const s3 = Math.sin(q3);
          const pSh = kf.p_shoulder_mm;
          const pEl = kf.p_elbow_mm;
          const pWr = kf.p_wrist_mm;

          appendMeshTriangles(tris, procMeshes.shoulderDrum, (x, y, z) => ({ x: x + pSh[0], y: y + pSh[1], z: z + pSh[2] }), MAT_WARM_TITANIUM, basis, w, h, focal);
          appendMeshTriangles(tris, procMeshes.elbowDrum, (x, y, z) => ({ x: x + pEl[0], y: y + pEl[1], z: z + pEl[2] }), MAT_WARM_TITANIUM, basis, w, h, focal);
          appendMeshTriangles(tris, procMeshes.wristCollar, (x, y, z) => ({ x: x + pWr[0], y: y + pWr[1], z: z + pWr[2] }), MAT_WARM_TITANIUM, basis, w, h, focal);

          appendMeshTriangles(
            tris,
            orbFoldData.meshes.arm_link1,
            (x, y, z) => ({ x: pSh[0] + x, y: pSh[1] + y * c1 - z * s1, z: pSh[2] + y * s1 + z * c1 }),
            MAT_CHARCOAL,
            basis,
            w,
            h,
            focal,
          );
          appendMeshTriangles(
            tris,
            orbFoldData.meshes.arm_link2,
            (x, y, z) => ({ x: pEl[0] + x, y: pEl[1] + y * c2 - z * s2, z: pEl[2] + y * s2 + z * c2 }),
            MAT_CHARCOAL,
            basis,
            w,
            h,
            focal,
          );
          appendMeshTriangles(
            tris,
            orbFoldData.meshes.wrist_dock,
            (x, y, z) => ({ x: pWr[0] + x, y: pWr[1] + y * c3 - z * s3, z: pWr[2] + y * s3 + z * c3 }),
            MAT_CHARCOAL,
            basis,
            w,
            h,
            focal,
          );
          // Single restrained cinnabar datum dot on wrist dock
          appendMeshTriangles(
            tris,
            procMeshes.cinnabarDot,
            (x, y, z) => {
              const lx = x + 14.5;
              const ly = y - 11.5;
              const lz = z + 5.2;
              return { x: pWr[0] + lx, y: pWr[1] + ly * c3 - lz * s3, z: pWr[2] + ly * s3 + lz * c3 };
            },
            MAT_CINNABAR,
            basis,
            w,
            h,
            focal,
          );

          if (kf.organ_claw_visible) {
            appendMeshTriangles(
              tris,
              orbFoldData.meshes.organ_claw,
              (x, y, z) => ({ x: pWr[0] + x, y: pWr[1] + y * c3 - z * s3, z: pWr[2] + y * s3 + z * c3 }),
              MAT_CHARCOAL,
              basis,
              w,
              h,
              focal,
            );
          }

          const tg = orbFoldData.constants.target_glass_xy_mm;
          appendMeshTriangles(
            tris,
            orbFoldData.meshes.target_glass,
            (x, y, z) => ({ x: x + tg[0], y: y + tg[1], z: z + deskZ }),
            MAT_SMOKED_GLASS,
            basis,
            w,
            h,
            focal,
          );

          tris.sort((a, b) => b.depth - a.depth);
          ctx.lineWidth = 0.45;
          for (let i = 0; i < tris.length; i++) {
            const tr = tris[i];
            ctx.fillStyle = tr.fill;
            ctx.strokeStyle = tr.fill;
            ctx.beginPath();
            ctx.moveTo(tr.x0, tr.y0);
            ctx.lineTo(tr.x1, tr.y1);
            ctx.lineTo(tr.x2, tr.y2);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();
          }

          // Whisper-thin warm amber equatorial status hairline on front optical bezel
          ctx.save();
          ctx.strokeStyle = "#e89a3c";
          ctx.lineWidth = 2.2;
          ctx.shadowColor = "rgba(232,154,60,0.65)";
          ctx.shadowBlur = 7;
          ctx.beginPath();
          let started = false;
          for (let i = 0; i <= 18; i++) {
            const ang = -Math.PI * 0.5 + degToRad(-17 + (34 * i) / 18);
            const pt = projectPoint({ x: Math.cos(ang) * 99.6, y: Math.sin(ang) * 99.6, z: -4.8 }, basis, w, h, focal);
            if (!pt) continue;
            // Only draw when front-facing toward camera
            const dotCam = Math.cos(ang) * (basis.cam.x) + Math.sin(ang) * (basis.cam.y);
            if (dotCam < 0) continue;
            if (!started) {
              ctx.moveTo(pt.sx, pt.sy);
              started = true;
            } else {
              ctx.lineTo(pt.sx, pt.sy);
            }
          }
          ctx.stroke();
          ctx.restore();
        }
      } else if (mode === "gcode" && activeGcodePart) {
        // Draw dark 220x220 mm textured PEI heated build plate
        const halfBed = 110;
        const corners = [
          projectPoint({ x: -halfBed, y: -halfBed, z: 0 }, basis, w, h, focal),
          projectPoint({ x: halfBed, y: -halfBed, z: 0 }, basis, w, h, focal),
          projectPoint({ x: halfBed, y: halfBed, z: 0 }, basis, w, h, focal),
          projectPoint({ x: -halfBed, y: halfBed, z: 0 }, basis, w, h, focal),
        ];
        if (corners.every(Boolean)) {
          ctx.save();
          ctx.fillStyle = "rgba(20, 24, 31, 0.92)";
          ctx.strokeStyle = "rgba(155, 149, 140, 0.42)";
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(corners[0]!.sx, corners[0]!.sy);
          ctx.lineTo(corners[1]!.sx, corners[1]!.sy);
          ctx.lineTo(corners[2]!.sx, corners[2]!.sy);
          ctx.lineTo(corners[3]!.sx, corners[3]!.sy);
          ctx.closePath();
          ctx.fill();
          ctx.stroke();

          // 20 mm millimeter grid lines across the heated PEI bed
          ctx.strokeStyle = "rgba(155, 149, 140, 0.11)";
          ctx.lineWidth = 0.8;
          for (let g = -100; g <= 100; g += 20) {
            const a = projectPoint({ x: g, y: -halfBed, z: 0 }, basis, w, h, focal);
            const b = projectPoint({ x: g, y: halfBed, z: 0 }, basis, w, h, focal);
            if (a && b) {
              ctx.beginPath();
              ctx.moveTo(a.sx, a.sy);
              ctx.lineTo(b.sx, b.sy);
              ctx.stroke();
            }
            const c = projectPoint({ x: -halfBed, y: g, z: 0 }, basis, w, h, focal);
            const d = projectPoint({ x: halfBed, y: g, z: 0 }, basis, w, h, focal);
            if (c && d) {
              ctx.beginPath();
              ctx.moveTo(c.sx, c.sy);
              ctx.lineTo(d.sx, d.sy);
              ctx.stroke();
            }
          }
          ctx.restore();
        }

        const layers = activeGcodePart.layers;
        const nLayers = layers.length;
        const floatLayer = curT * Math.max(1, nLayers - 1);
        const activeLayerIdx = Math.min(nLayers - 1, Math.floor(floatLayer));
        const withinLayerFrac = activeLayerIdx === nLayers - 1 ? 1 : floatLayer - activeLayerIdx;

        // Draw completed lower layers back-to-top
        for (let li = 0; li < activeLayerIdx; li++) {
          const lay = layers[li];
          const z = lay.z_mm;
          const elev = li / Math.max(1, nLayers - 1);
          const perimAlpha = 0.24 + elev * 0.42;
          const infillAlpha = 0.08 + elev * 0.14;
          for (let pi = 0; pi < lay.paths.length; pi++) {
            const path = lay.paths[pi];
            if (path.pts.length < 2) continue;
            ctx.strokeStyle =
              path.type === "perimeter"
                ? `rgba(176, 184, 198, ${perimAlpha.toFixed(2)})`
                : `rgba(116, 128, 146, ${infillAlpha.toFixed(2)})`;
            ctx.lineWidth = path.type === "perimeter" ? 1.15 : 0.7;
            ctx.beginPath();
            let started = false;
            for (let k = 0; k < path.pts.length; k++) {
              const pt = projectPoint({ x: path.pts[k][0], y: path.pts[k][1], z }, basis, w, h, focal);
              if (!pt) continue;
              if (!started) {
                ctx.moveTo(pt.sx, pt.sy);
                started = true;
              } else {
                ctx.lineTo(pt.sx, pt.sy);
              }
            }
            ctx.stroke();
          }
        }

        // Draw active current layer up to nozzle tip
        const activeLayer = layers[activeLayerIdx];
        let nozzleWorld: Vec3 = { x: 0, y: 0, z: activeLayer?.z_mm ?? 0.35 };
        if (activeLayer) {
          const z = activeLayer.z_mm;
          let totalPts = 0;
          for (const p of activeLayer.paths) totalPts += Math.max(0, p.pts.length - 1);
          const targetSeg = Math.max(1, Math.floor(totalPts * clamp(withinLayerFrac, 0.04, 1)));
          let drawnSegs = 0;

          for (let pi = 0; pi < activeLayer.paths.length; pi++) {
            const path = activeLayer.paths[pi];
            if (path.pts.length < 2) continue;
            if (drawnSegs >= targetSeg) break;

            ctx.strokeStyle = path.type === "perimeter" ? "#e8e1d5" : "#e59a45";
            ctx.lineWidth = path.type === "perimeter" ? 1.85 : 1.15;
            ctx.beginPath();
            let started = false;
            for (let k = 0; k < path.pts.length; k++) {
              const pxy = path.pts[k];
              if (k > 0) {
                drawnSegs++;
                nozzleWorld = { x: pxy[0], y: pxy[1], z };
              }
              const pt = projectPoint({ x: pxy[0], y: pxy[1], z }, basis, w, h, focal);
              if (!pt) continue;
              if (!started) {
                ctx.moveTo(pt.sx, pt.sy);
                started = true;
              } else {
                ctx.lineTo(pt.sx, pt.sy);
              }
              if (drawnSegs >= targetSeg) break;
            }
            ctx.stroke();
          }

          // Animated 0.4 mm brass nozzle & dark extruder carriage at live toolpath bead
          const tip = projectPoint(nozzleWorld, basis, w, h, focal);
          const neck = projectPoint({ x: nozzleWorld.x, y: nozzleWorld.y, z: nozzleWorld.z + 10 }, basis, w, h, focal);
          const headTop = projectPoint({ x: nozzleWorld.x, y: nozzleWorld.y, z: nozzleWorld.z + 28 }, basis, w, h, focal);
          if (tip && neck && headTop) {
            ctx.save();
            // Warm molten bead glow
            ctx.fillStyle = "#ff9a3d";
            ctx.shadowColor = "rgba(255, 138, 45, 0.85)";
            ctx.shadowBlur = 10;
            ctx.beginPath();
            ctx.arc(tip.sx, tip.sy, 3.2, 0, Math.PI * 2);
            ctx.fill();
            ctx.shadowBlur = 0;

            // Brass tapered 0.4 mm nozzle cone
            ctx.fillStyle = "#d4a65a";
            ctx.strokeStyle = "#8a662b";
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(tip.sx, tip.sy);
            ctx.lineTo(neck.sx - 6, neck.sy);
            ctx.lineTo(neck.sx + 6, neck.sy);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();

            // Dark anodized toolhead heatsink block
            ctx.fillStyle = "#262b35";
            ctx.strokeStyle = "#9B958C";
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.rect(headTop.sx - 11, headTop.sy, 22, Math.max(10, neck.sy - headTop.sy));
            ctx.fill();
            ctx.stroke();
            ctx.restore();
          }
        }
      } else if (mode === "assembly" && assemblyData) {
        const kf = interpolateAssemblyKeyframe(assemblyData.keyframes, curT);
        if (kf) {
          drawGroundRings(ctx, basis, w, h, focal, -4.0, [
            { r: 22, stroke: "rgba(155,149,140,0.28)" },
            { r: 62, stroke: "rgba(155,149,140,0.12)", dash: [4, 5] },
          ], -24);

          const tris: ProjectedTri[] = [];
          const ac = assemblyData.assembly_constants;

          // 1. Warm titanium STS3215 25T CNC horn
          appendMeshTriangles(tris, assemblyData.meshes.horn, (x, y, z) => ({ x, y, z }), MAT_WARM_TITANIUM, basis, w, h, focal);

          // 2. Smooth capsule wrist dock body
          appendMeshTriangles(
            tris,
            assemblyData.meshes.so101_wrist_dock,
            (x, y, z) => ({ x, y, z: z + kf.dock_z_mm }),
            MAT_CHARCOAL,
            basis,
            w,
            h,
            focal,
          );

          // 3. Articulated XY cantilever latch pivoting around latch_pivot_mm + cinnabar datum dot
          const lp = ac.latch_pivot_mm;
          const lzRad = degToRad(kf.latch_rot_z_deg);
          const clz = Math.cos(lzRad);
          const slz = Math.sin(lzRad);
          appendMeshTriangles(
            tris,
            assemblyData.meshes.so101_wrist_dock_latch,
            (x, y, z) => ({
              x: lp[0] + x * clz - y * slz,
              y: lp[1] + x * slz + y * clz,
              z: lp[2] + z + kf.dock_z_mm,
            }),
            MAT_CHARCOAL,
            basis,
            w,
            h,
            focal,
          );
          const dotLocal = ac.datum_dot_local_mm;
          appendMeshTriangles(
            tris,
            procMeshes.cinnabarDot,
            (x, y, z) => {
              const lx = x + dotLocal[0];
              const ly = y + dotLocal[1];
              return {
                x: lp[0] + lx * clz - ly * slz,
                y: lp[1] + lx * slz + ly * clz,
                z: lp[2] + z + dotLocal[2] + kf.dock_z_mm + 0.15,
              };
            },
            MAT_CINNABAR,
            basis,
            w,
            h,
            focal,
          );

          // 4. Four ISO 4762 M2 stainless cap screws spinning 0 -> 720 deg into counterbores
          if (kf.screw_visible) {
            const sRad = degToRad(kf.screw_rot_deg);
            const cs = Math.cos(sRad);
            const ss = Math.sin(sRad);
            for (const [sx, sy] of ac.m2_bcd16_xy_mm) {
              appendMeshTriangles(
                tris,
                assemblyData.meshes.m2_screw,
                (x, y, z) => ({
                  x: sx + x * cs - y * ss,
                  y: sy + x * ss + y * cs,
                  z: z + kf.screw_z_mm,
                }),
                MAT_STAINLESS,
                basis,
                w,
                h,
                focal,
              );
            }
          }

          // 5. Sliding organ claw (Gen 2 scalloped crescent or Gen 1 smooth baseline)
          if (kf.organ_visible) {
            const clawMesh =
              clawVariant === "gen2"
                ? assemblyData.meshes.gen2_can_claw_ridged
                : assemblyData.meshes.gen1_can_claw_smooth;
            appendMeshTriangles(
              tris,
              clawMesh,
              (x, y, z) => ({ x, y: y + kf.organ_y_mm, z: z + ac.z_mate_mm }),
              clawVariant === "gen2" ? MAT_CHARCOAL : MAT_GEN1_SLATE,
              basis,
              w,
              h,
              focal,
            );
          }

          // 6. Target Ø66 mm cylinder
          if (kf.can_visible) {
            appendMeshTriangles(
              tris,
              assemblyData.meshes.target_can,
              (x, y, z) => ({ x: x + ac.target_can_xy_mm[0], y: y + ac.target_can_xy_mm[1], z: z + kf.can_z_mm }),
              MAT_GUNMETAL_CAN,
              basis,
              w,
              h,
              focal,
            );
          }

          tris.sort((a, b) => b.depth - a.depth);
          ctx.lineWidth = 0.45;
          for (let i = 0; i < tris.length; i++) {
            const tr = tris[i];
            ctx.fillStyle = tr.fill;
            ctx.strokeStyle = tr.fill;
            ctx.beginPath();
            ctx.moveTo(tr.x0, tr.y0);
            ctx.lineTo(tr.x1, tr.y1);
            ctx.lineTo(tr.x2, tr.y2);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();
          }
        }
      }

      rafId = requestAnimationFrame(renderFrame);
    };

    rafId = requestAnimationFrame(renderFrame);
    return () => cancelAnimationFrame(rafId);
  }, [loadState, mode, isPlaying, speed, orbFoldData, activeGcodePart, assemblyData, clawVariant, procMeshes]);

  // Pointer orbit handlers
  const handlePointerDown = (e: ReactPointerEvent<HTMLCanvasElement>) => {
    dragRef.current = { active: true, x: e.clientX, y: e.clientY };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };

  const handlePointerMove = (e: ReactPointerEvent<HTMLCanvasElement>) => {
    if (!dragRef.current.active) return;
    const dx = e.clientX - dragRef.current.x;
    const dy = e.clientY - dragRef.current.y;
    dragRef.current.x = e.clientX;
    dragRef.current.y = e.clientY;
    orbitRef.current.yaw += dx * 0.008;
    orbitRef.current.pitch = clamp(orbitRef.current.pitch + dy * 0.006, 0.06, 1.38);
  };

  const handlePointerUp = (e: ReactPointerEvent<HTMLCanvasElement>) => {
    dragRef.current.active = false;
    e.currentTarget.releasePointerCapture?.(e.pointerId);
  };

  // Live telemetry values for HUD
  const orbTelemetry = useMemo(() => {
    const kf = orbFoldData ? interpolateOrbKeyframe(orbFoldData.keyframes, progress) : null;
    const shellDeg = kf ? kf.shell_open_deg : progress * 115;
    const reachMm = kf ? kf.reach_from_shoulder_mm : 102.6 + progress * 129.9;
    const torqueNm = kf ? kf.shoulder_torque_nm : 0.08 + progress * 0.54;
    const stallPct = (torqueNm / 3.0) * 100;
    const activeIdx = progress < 0.08 ? 0 : progress < 0.3 ? 1 : progress < 0.7 ? 2 : 3;
    return { shellDeg, reachMm, torqueNm, stallPct, activeIdx };
  }, [orbFoldData, progress]);

  const gcodeTelemetry = useMemo(() => {
    const part = activeGcodePart;
    if (!part) {
      return {
        layerLabel: "1 / 475",
        zMm: 0.35,
        filamentG: 0.0,
        totalG: 175.31,
      };
    }
    const nLayers = part.layers.length;
    const idx = Math.min(nLayers - 1, Math.floor(progress * Math.max(1, nLayers - 1)));
    const lay = part.layers[idx];
    const realLayer = Math.min(part.layer_count_total, (lay?.index ?? 0) + 1);
    return {
      layerLabel: `${realLayer} / ${part.layer_count_total}`,
      zMm: lay?.z_mm ?? 0.35,
      filamentG: part.filament_mass_g * progress,
      totalG: part.filament_mass_g,
    };
  }, [activeGcodePart, progress]);

  const assemblyTelemetry = useMemo(() => {
    const kf = assemblyData ? interpolateAssemblyKeyframe(assemblyData.keyframes, progress) : null;
    const activeIdx = progress < 0.22 ? 0 : progress < 0.45 ? 1 : progress < 0.78 ? 2 : 3;
    return {
      activeIdx,
      screwDeg: kf ? kf.screw_rot_deg : 0,
      latchFlexMm: kf ? kf.latch_deflection_mm : 0,
      sfLabel:
        locale === "zh"
          ? clawVariant === "gen2"
            ? "4.61 XY / 2.05 Z（通过）"
            : "1.23 XY（不通过）"
          : clawVariant === "gen2"
            ? "4.61 XY / 2.05 Z (PASS)"
            : "1.23 XY (FAIL)",
    };
  }, [assemblyData, progress, clawVariant, locale]);

  const tabIcons: Record<SimMode, typeof Box> = {
    "orb-fold": Box,
    gcode: Layers,
    assembly: Wrench,
  };

  return (
    <section
      id="sim-theater"
      aria-label={copy.heading}
      className="mx-auto max-w-[1320px] scroll-mt-20 px-4 pt-12 pb-6 sm:px-8 lg:px-12 lg:pt-16"
    >
      <div className="overflow-hidden rounded-[4px] border border-[#242830] bg-[#0E1014] text-[#eef1f5] shadow-[0_18px_44px_rgba(14,16,20,0.16)]">
        {/* Top bar */}
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#232730] bg-[#161920] px-5 py-4 sm:px-6">
          <div className="min-w-0 max-w-[74ch]">
            <p className="font-mono text-[11.5px] font-medium tracking-[0.02em] text-[#9B958C]">{copy.eyebrow}</p>
            <h2 className="mt-1 font-display text-[1.55rem] font-semibold leading-[1.15] tracking-[-0.02em] text-[#f3f5f8] sm:text-[1.85rem]">
              {copy.heading}
            </h2>
            <p className="mt-2 text-[13.5px] leading-[1.58] text-[#aeb5c2]">{copy.lead}</p>
          </div>
          <span className="inline-flex shrink-0 items-center gap-2 rounded-[3px] border border-[#323846] bg-[#101319] px-3 py-1.5 font-mono text-[11.5px] font-medium text-[#e4ded4]">
            <span className="h-[6px] w-[6px] rounded-full bg-[#D9381E]" aria-hidden="true" />
            <span>{copy.honestyBadge}</span>
          </span>
        </div>

        {/* 3-Mode Selector Strip */}
        <div
          role="tablist"
          aria-label={copy.heading}
          className="grid grid-cols-1 border-b border-[#232730] bg-[#12151b] md:grid-cols-3"
        >
          {copy.tabs.map((tab, idx) => {
            const Icon = tabIcons[tab.id];
            const active = mode === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => handleModeChange(tab.id)}
                className={`relative flex items-start gap-3 px-5 py-3.5 text-left transition-colors ${
                  idx > 0 ? "border-t border-[#232730] md:border-t-0 md:border-l" : ""
                } ${active ? "bg-[#1a1f28] text-[#f5f7fa]" : "text-[#9ca3b0] hover:bg-[#161a22] hover:text-[#e3e7ef]"}`}
              >
                <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${active ? "text-[#D9381E]" : "text-[#9B958C]"}`} aria-hidden="true" />
                <div className="min-w-0">
                  <span className="block font-display text-[14px] font-semibold leading-[1.3]">{tab.label}</span>
                  <span className="mt-0.5 block font-mono text-[11px] text-[#8d95a3]">{tab.shortMeta}</span>
                </div>
                {active && <span className="absolute inset-x-0 bottom-0 h-[2px] bg-[#D9381E]" aria-hidden="true" />}
              </button>
            );
          })}
        </div>

        {/* Mode-specific sub-controls (G-code part switcher or Assembly Gen 2 / Gen 1 toggle) */}
        {mode === "gcode" && (
          <div className="space-y-2 border-b border-[#232730] bg-[#11141a] px-5 py-2.5">
            <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
              {(["orb_shell_petal", "orb_base_hemisphere", "so101_wrist_dock", "gen2_can_claw_ridged"] as GcodePartKey[]).map(
                (key) => {
                  const selected = gcodePartKey === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => {
                        setGcodePartKey(key);
                        setProgress(0.62);
                      }}
                      className={`rounded-[3px] border px-2.5 py-1.5 text-left transition-colors ${
                        selected
                          ? "border-[#9B958C] bg-[#1e232d] text-[#f3f5f8]"
                          : "border-[#272c37] bg-[#14171e] text-[#98a0ae] hover:border-[#495163] hover:text-[#e4e8ef]"
                      }`}
                    >
                      <span className="block truncate text-[12px] font-medium leading-[1.3]">
                        {copy.gcodeParts[key].label}
                      </span>
                      <span className="mt-0.5 block truncate font-mono text-[10.5px] text-[#8e96a5]">
                        {copy.gcodeParts[key].note}
                      </span>
                    </button>
                  );
                },
              )}
            </div>
            <p className="font-mono text-[11px] text-[#9B958C]">{copy.hud.gcodeFooter}</p>
          </div>
        )}

        {mode === "assembly" && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#232730] bg-[#11141a] px-5 py-2.5">
            <div className="inline-flex items-center gap-2">
              <button
                type="button"
                aria-pressed={clawVariant === "gen2"}
                onClick={() => setClawVariant("gen2")}
                className={`rounded-[3px] border px-2.5 py-1 font-mono text-[11.5px] font-medium transition-colors ${
                  clawVariant === "gen2"
                    ? "border-[#9B958C] bg-[#1e232d] text-[#f3f5f8]"
                    : "border-[#272c37] bg-[#14171e] text-[#98a0ae] hover:text-[#e4e8ef]"
                }`}
              >
                {copy.clawToggle.gen2}
              </button>
              <button
                type="button"
                aria-pressed={clawVariant === "gen1"}
                onClick={() => setClawVariant("gen1")}
                className={`rounded-[3px] border px-2.5 py-1 font-mono text-[11.5px] font-medium transition-colors ${
                  clawVariant === "gen1"
                    ? "border-[#D9381E] bg-[#24191a] text-[#f3f5f8]"
                    : "border-[#272c37] bg-[#14171e] text-[#98a0ae] hover:text-[#e4e8ef]"
                }`}
              >
                {copy.clawToggle.gen1}
              </button>
            </div>
            <span className="font-mono text-[11px] text-[#9B958C]">{copy.hud.assemblyFooter}</span>
          </div>
        )}

        {/* Interactive 3D Viewport + Live Telemetry Overlay */}
        <div ref={stageRef} className="relative h-[340px] w-full bg-[#0E1014] sm:h-[430px] lg:h-[480px]">
          <canvas
            ref={canvasRef}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
            onDoubleClick={handleResetView}
            className="block h-full w-full cursor-grab touch-none active:cursor-grabbing"
          />

          {loadState !== "ready" && (
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center px-6 text-center">
              <p className="max-w-[54ch] rounded-[3px] border border-[#282d38] bg-[#141820]/90 px-4 py-2.5 font-mono text-[12px] text-[#b4bcc9]">
                {loadState === "loading" ? copy.loadingLabel : copy.fallbackLabel}
              </p>
            </div>
          )}

          {/* Top-left orbit hint */}
          <div className="pointer-events-none absolute top-3.5 left-4 inline-flex items-center gap-1.5 rounded-[3px] border border-[#2a303c] bg-[#12161d]/85 px-2.5 py-1 font-mono text-[11px] text-[#a5adb9]">
            <Move3d className="h-3.5 w-3.5 text-[#9B958C]" aria-hidden="true" />
            <span>{copy.dragHint}</span>
          </div>

          {/* Live HUD Strip */}
          <dl className="pointer-events-none absolute inset-x-3 bottom-3 grid grid-cols-2 gap-2 rounded-[3px] border border-[#272c37] bg-[#12161d]/90 px-3.5 py-2.5 backdrop-blur-sm sm:inset-x-4 sm:bottom-4 sm:grid-cols-4 sm:gap-4">
            {mode === "orb-fold" && (
              <>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.shellAngle}</dt>
                  <dd className="mt-0.5 font-mono text-[13.5px] font-medium tabular-nums text-[#f3f5f8]">
                    {orbTelemetry.shellDeg.toFixed(1)}° / 115.0°
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.reach}</dt>
                  <dd className="mt-0.5 font-mono text-[13.5px] font-medium tabular-nums text-[#f3f5f8]">
                    {orbTelemetry.reachMm.toFixed(1)} mm
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.shoulderTorque}</dt>
                  <dd className="mt-0.5 font-mono text-[13.5px] font-medium tabular-nums text-[#e8d5bc]">
                    {orbTelemetry.stallPct.toFixed(1)}% ({orbTelemetry.torqueNm.toFixed(2)} N·m)
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.containment}</dt>
                  <dd className="mt-0.5 font-mono text-[13.5px] font-medium tabular-nums text-[#f3f5f8]">
                    0.000 mm³ · SF 2.52
                  </dd>
                </div>
              </>
            )}

            {mode === "gcode" && (
              <>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.layer}</dt>
                  <dd className="mt-0.5 font-mono text-[13.5px] font-medium tabular-nums text-[#f3f5f8]">
                    {gcodeTelemetry.layerLabel}
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.nozzleZ}</dt>
                  <dd className="mt-0.5 font-mono text-[13.5px] font-medium tabular-nums text-[#f3f5f8]">
                    {gcodeTelemetry.zMm.toFixed(2)} mm
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.filament}</dt>
                  <dd className="mt-0.5 font-mono text-[13.5px] font-medium tabular-nums text-[#e8d5bc]">
                    {gcodeTelemetry.filamentG.toFixed(1)} / {gcodeTelemetry.totalG.toFixed(2)} g
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.support}</dt>
                  <dd className="mt-0.5 font-mono text-[13.5px] font-medium tabular-nums text-[#f3f5f8]">
                    {locale === "zh" ? "0.00 g（0 支撑块）" : "0.00 g (0 blocks)"}
                  </dd>
                </div>
              </>
            )}

            {mode === "assembly" && (
              <>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.activeStep}</dt>
                  <dd className="mt-0.5 truncate font-mono text-[13px] font-medium text-[#f3f5f8]">
                    {copy.assemblySteps[assemblyTelemetry.activeIdx].title}
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.m2Rotation}</dt>
                  <dd className="mt-0.5 font-mono text-[13.5px] font-medium tabular-nums text-[#f3f5f8]">
                    {Math.round(assemblyTelemetry.screwDeg)}° / 720°
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.latchFlex}</dt>
                  <dd className="mt-0.5 font-mono text-[13.5px] font-medium tabular-nums text-[#e8d5bc]">
                    +{assemblyTelemetry.latchFlexMm.toFixed(2)} mm
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10.5px] text-[#8d95a4]">{copy.hud.safetyFactor}</dt>
                  <dd className="mt-0.5 font-mono text-[13px] font-medium tabular-nums text-[#f3f5f8]">
                    {assemblyTelemetry.sfLabel}
                  </dd>
                </div>
              </>
            )}
          </dl>
        </div>

        {/* Playback Transport & Scrubber Bar */}
        <div className="flex flex-wrap items-center gap-3 border-t border-[#232730] bg-[#161920] px-4 py-3 sm:px-5">
          <button
            type="button"
            onClick={() => setIsPlaying((p) => !p)}
            aria-label={isPlaying ? copy.pauseAria : copy.playAria}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[3px] border border-[#343b49] bg-[#1f242f] text-[#f3f5f8] transition-colors hover:border-[#9B958C]"
          >
            {isPlaying ? <Pause className="h-3.5 w-3.5" aria-hidden="true" /> : <Play className="h-3.5 w-3.5" aria-hidden="true" />}
          </button>

          <input
            type="range"
            min={0}
            max={1000}
            value={Math.round(progress * 1000)}
            aria-label={copy.timelineAria}
            onChange={(e) => {
              const next = Number(e.target.value) / 1000;
              progressRef.current = next;
              setProgress(next);
            }}
            className="h-1.5 min-w-[140px] flex-1 cursor-pointer accent-[#D9381E]"
          />

          <span className="w-11 text-right font-mono text-[12px] tabular-nums text-[#c9cfd9]">
            {Math.round(progress * 100)}%
          </span>

          <div className="inline-flex items-center rounded-[3px] border border-[#2d3340] bg-[#11141a] p-[2px]">
            <span className="sr-only">{copy.speedLabel}</span>
            {([1, 2, 4] as const).map((s) => (
              <button
                key={s}
                type="button"
                aria-pressed={speed === s}
                onClick={() => setSpeed(s)}
                className={`rounded-[2px] px-2 py-0.5 font-mono text-[11px] font-medium transition-colors ${
                  speed === s ? "bg-[#262c39] text-[#f5f7fa]" : "text-[#8e96a5] hover:text-[#dfe4ed]"
                }`}
              >
                {s}×
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={handleResetView}
            className="inline-flex items-center gap-1.5 rounded-[3px] border border-[#2d3340] bg-[#11141a] px-2.5 py-1 font-mono text-[11.5px] text-[#c7cdd8] transition-colors hover:border-[#9B958C] hover:text-[#f5f7fa]"
          >
            <RotateCcw className="h-3 w-3" aria-hidden="true" />
            <span>{copy.resetViewLabel}</span>
          </button>
        </div>

        {/* Clickable 4-stage quick jump strip for Orb Fold & Assembly */}
        {(mode === "orb-fold" || mode === "assembly") && (
          <div className="grid grid-cols-1 border-t border-[#232730] bg-[#11141a] sm:grid-cols-2 lg:grid-cols-4">
            {(mode === "orb-fold" ? copy.orbSteps : copy.assemblySteps).map((step, idx) => {
              const jumpTargets =
                mode === "orb-fold" ? [0.0, 0.25, 0.55, 1.0] : [0.1, 0.36, 0.66, 0.96];
              const active =
                mode === "orb-fold" ? orbTelemetry.activeIdx === idx : assemblyTelemetry.activeIdx === idx;
              return (
                <button
                  key={step.title}
                  type="button"
                  onClick={() => {
                    const target = jumpTargets[idx];
                    progressRef.current = target;
                    setProgress(target);
                    setIsPlaying(false);
                  }}
                  className={`flex flex-col justify-between px-4 py-3 text-left transition-colors ${
                    idx > 0 ? "border-t border-[#232730] sm:border-l" : ""
                  } ${idx === 2 ? "sm:border-l-0 lg:border-l" : ""} ${idx < 2 ? "sm:border-t-0" : "lg:border-t-0"} ${
                    active ? "bg-[#1a1f28]" : "hover:bg-[#151921]"
                  }`}
                >
                  <div>
                    <span className="inline-flex items-center gap-1.5 font-mono text-[11.5px] font-medium text-[#eef1f5]">
                      <span
                        className={`h-2 w-[3px] rounded-[1px] ${active ? "bg-[#D9381E]" : "bg-[#4a5263]"}`}
                        aria-hidden="true"
                      />
                      <span>{step.title}</span>
                    </span>
                    <p className="mt-1 text-[12px] leading-[1.45] text-[#98a0ae]">{step.subtitle}</p>
                  </div>
                  {step.metric && (
                    <span className="mt-1.5 font-mono text-[11px] text-[#9B958C]">{step.metric}</span>
                  )}
                </button>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
