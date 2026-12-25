/**
 * Single source of truth for RWC-H1A design values displayed on the website.
 *
 * Sync this file whenever CAD / BOM / calculation outputs change.
 * Sources:
 *   - hardware/humanoid-a/bom/bom-summary.json
 *   - hardware/humanoid-a/bom/bom.md
 *   - hardware/humanoid-a/calc/calc-results.json
 *   - hardware/humanoid-a/calc/calc-report.md
 *   - hardware/humanoid-a/docs/RWC-H1A-CONVENTIONS-001_坐标系与正方向和线色规范.md
 *   - hardware/humanoid-a/docs/RWC-H1A-POWER-001_电池选型与整机功率预算.md
 *   - hardware/humanoid-a/docs/RWC-H1A-SENSE-001_避障与安全停机设计.md
 *   - hardware/humanoid-a/docs/RWC-H1A-STATUS-001_模块成熟度与待设计清单.md
 *   - hardware/humanoid-a/docs/RWC-H1A-TRADEOFF-001_手臂载荷与断电制动取舍.md
 *   - hardware/humanoid-a/bench-stage0/README.md
 *   - hardware/humanoid-a/bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md
 *   - hardware/humanoid-a/calib-jig/README.md
 *   - hardware/humanoid-a/electronics/README.md
 *   - hardware/humanoid-a/electronics/DFM-READINESS-001.md
 *   - hardware/humanoid-a/electronics/passive-id-board/README.md
 *   - hardware/humanoid-a/electronics/port-boards-ab/
 *   - hardware/humanoid-a/README.md
 *   - docs/design/RWC-ID-CMF-001.md
 *   - hardware/orb-s1/README.md
 *   - hardware/orb-s1/bom.csv
 *   - hardware/render-studio/README.md
 *   - hardware/humanoid-a/id-v2/README.md
 *   - hardware/modules/env-sense-1u/README.md
 *   - hardware/modules/tof-prox-1u/README.md
 *   - hardware/organ-compiler/README.md
 *   - hardware/taste-module/CAD_README.md
 *   - software/humanoid-a/README.md
 *   - software/organ-loop/README.md
 *   - software/rust-pilot/README.md
 *   - software/bridges/README.md
 *   - software/sim-envs/rwc_h1a_env/
 *   - software/humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md
 *   - software/humanoid-a/docs/RWC-H1A-FH-001_可换面部与手部.md
 *   - AGENT_TASKS.json
 *
 * Every figure below is a calculated, modeled, or estimated design value.
 * Zero physical hardware has been printed, built, weighed, or tested.
 */
export const H1A_SPECS = {
  model: "RWC-H1A",
  snapshotDate: "2026-12",
  releaseTag: "design-drafts-2026-12-h1a",

  dimensionsMm: {
    height: 846,
    width: 485,
    depth: 511,
    minGroundClearance: 18.8,
    wheelDiameter: 100,
    recommendedBedMm: 250,
  },

  mass: {
    totalG: 10042,
    totalKgRounded: 10.0,
    printedNetG: 5149,
    printedNetKg: 5.15,
  },

  stability: {
    fourPointRestDeg: 16.7,
    threePointRestDeg: 10.9,
    threePointMinHeroDeg: 10.6,
    criticalDecelThreePtRestMs2: 1.88,
    criticalDecelThreePtHeroMs2: 1.84,
    criticalDecelFourPtRestMs2: 2.95,
  },

  kinematics: {
    totalServos: 18,
    armDofPerSide: 5,
    armCount: 2,
    gripperServos: 2,
    neckDof: 2,
    omniWheels: 4,
    defaultShoulderPitchServo: "STS3250",
    defaultShoulderPitchCount: 2,
    defaultStandardServo: "ST3215",
    defaultStandardServoCount: 16,
    payloadBaselineContG: 44.7,
    payloadContinuousG: 150,
    payloadShortDurationG: 300,
  },

  bom: {
    totalRmb: 10282,
    totalExactRmb: 10282.5,
    pagePricedRmb: 3396,
    pagePricedPct: 33.0,
    estimatedRmb: 6887,
    estimatedPct: 67.0,
    dualS3UpgradeDeltaRmb: 1176,
    dualS3UpgradeTotalRmb: 11458,
    a1a2UpgradeDeltaRmb: 1236,
    hardwareRows: 117,
    hardwarePcs: 1134,
    hardwarePendingHoleRows: 2,
    hardwarePendingHolePcs: 12,
    cablesRows: 41,
    cablesPcs: 60,
  },

  printing: {
    petgKg: 5.37,
    tpuKg: 0.33,
    printHours: 507,
    totalPrintedPcs: 168, // 123 A-rev + 45 shared base/core
    totalPrintedKinds: 75, // 50 + 25
    nozzleMm: 0.4,
    drawingPdfCount: 21,
  },

  electronics: {
    coreBoardPorts: 4,
    wristSubPorts: 2,
    hInterfaceContacts: 15,
    hInterfacePowerPins: 6,
    hInterfaceSignalPins: 9,
    hInterfaceMagnetPairs: 4,
    v2InterfaceContacts: 8,
    v2CoreBoardPorts: 3,
    v2CoreBoardSizeMm: "70 × 56",
    batterySpec: "3S3P 18650",
    batteryVoltageV: 11.1,
    batteryCapacityAh: 7.5,
    batteryEnergyWh: 83.25,
    recommendedBatterySpec: "3S2P 21700",
    recommendedBatteryVoltageV: 10.8,
    recommendedBatteryCapacityAh: 10,
    recommendedBatteryEnergyWh: 108,
    runtimeIdleH: 3.51,
    runtimeCruiseH: 1.48,
    runtimeActiveH: 0.76,
    hostCompute: "Raspberry Pi 5 (4 GB)",
    coreMcu: "ESP32-S3",
    faceDisplay: "2.8″ 320×240 LCD",
    cameraCount: 3,
    cameraModel: "OV2735 2 MP",
    boardEntriesTotal: 12,
    boardEntriesDrafted: 12,
    kicadVersion: "10.0.9",
    kicadProjectsCount: 10,
    schematicPdfCount: 10,
    pcbFilesTotal: 11,
    routedPcbPocCount: 2,
    unroutedPcbTemplatesCount: 9,
    kicadComponentsCount: 1040,
    kicadNetsCount: 573,
    ccBySaH1aSymLibs: 9,
  },

  bounds: {
    slopeRollAwayDeg: 2.29,
    maxThresholdMm: 15.8,
    thresholdRefMm: 20,
    peakConvectionBlockedLowC: 73.5,
    peakConvectionBlockedHighC: 76.2,
    petgTgRangeC: "70–80 °C",
    armDropUnloadedN: 704,
    armDropLoadedN: 907.7,
    isoSkullLimitN: 130,
    baselineContArmCeilingG: 44.7,
    a1a2MaxLoadRatio: 1.25,
  },

  software: {
    manualsCount: 5,
    manifestsCount: 7,
    expressionsCount: 9,
    firmwareSuitesCount: 4,
    simCommand: "python3 -m rwc_h1a.robotd --sim --http --port 8765 --pair-now",
    rustPilotSimCommand: "cd software/rust-pilot && cargo run --release -p rwc-pilot -- --sim-demo-pick",
    rustPilotInstallCommand: "curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh",
    organEvolutionCommand: "python3 -B software/organ-loop/evolution_loop.py --synthetic-evolution-demo --json",
    rustPilotReleaseTag: "rust-pilot-v0.3.0",
    rustPilotReleasePlatforms: 4,
    rustPilotHeadlessMiB: 4.54,
    rustPilotGuiMiB: 8.59,
    rustPilotMainHeadlessSerialMiB: 4.75,
    rustPilotMainGuiSerialMiB: 8.78,
    rustPilotUnitTestsDefault: 137,
    rustPilotUnitTests: 139,
    rustPilotSo101McpTools: 8,
    daemonPythonMin: "3.11",
    cliPythonMin: "3.9",
  },

  orbS1: {
    model: "RWC-ORB S1",
    sphereDiamMm: 200,
    seamGapMm: 1.2,
    footDiamMm: 104.06,
    shellOpenDeg: 115,
    maxFoldedRadiusMm: 86.75,
    packRadiusLimitMm: 92.0,
    containmentPairs: 16,
    activeReachMm: 232.5,
    worstReachMm: 252.0,
    shoulderTorquePct: 23.1,
    shoulderTorqueWorstNm: 0.693,
    tippingSf: 2.52,
    ballastRingG: 1450,
    kinMassKg: 2.42,
    bomMassKg: 2.49,
    estBomUsd: 206,
    baseMassG: 239.28,
    petalMassG: 175.31,
    link1MassG: 15.48,
    link2MassG: 12.66,
  },

  organEvolution: {
    primitivesCount: 5,
    failureModesCount: 6,
    fitCouponMassG: 2.08,
    fitCouponMinutes: 14.4,
    wristDockMassG: 6.03,
    gen1ClawMassG: 7.32,
    gen2ClawMassG: 9.4,
    gen2PrintMin: 43.8,
    gen2WrapDeg: 112,
    glbSizeKb: 212,
    dovetailAngleDeg: 39.8,
    printMaxMassG: 35,
    printMaxMinutes: 60,
    magnetFluxIndexKg2Mm2: 625,
    cpscLimitKg2Mm2: 50,
  },

  modularRef: {
    envSenseCode: "RWC-MOD-ENV-1U",
    envSenseMassG: 3.08,
    envSenseBomRmb: 68,
    envSenseEepromBytes: 96,
    tofProxCode: "RWC-MOD-TOF-1U",
    tofProxMassG: 3.08,
    tofProxBomRmb: 44,
    tofProxEepromBytes: 96,
    tasteCode: "RWC-TM-01",
    tasteMassG: 33.96,
    tasteInterferenceMm3: "0.000",
  },

  entryLadder: {
    stage0aRmb: 450,
    stage0bRmb: 1350,
    stage0bSingleArmRmb: 740,
  },

  contribute: {
    openAgentTasksCount: 18,
    offlineTasksCount: 12,
    physicalTasksCount: 6,
  },

  optionKits: {
    f1Rmb: 13.3,
    f1Hours: 9.1,
    f2Rmb: 14.0,
    f2Hours: 10.3,
    f3Rmb: 7.9,
    f3Hours: 8.3,
    softFingertipsRmb: 0.8,
    v1Rmb: 137.5,
    v1Hours: 8.9,
    t1Rmb: 43.1,
    t1Hours: 6.4,
    g1Rmb: 39.4,
    g1Hours: 6.9,
    g1TcpMm: 50.0,
    g1PayloadContG: 150,
    g1PayloadShortG: 300,
    j1Rmb: 0.6,
    j1Hours: 1.2,
    j1MassG: 8.5,
    k1Rmb: 1.1,
    k1MassG: 15.3,
    k1Hours: 1.5,
    k2Code: "04-505",
    k2MassG: 39.2,
    k2Hours: 4.4,
    k2RssDeg: 0.407,
    wShimMinRmb: 0.4,
    wShimMaxRmb: 2.3,
    wShimSizesCount: 5,
    wShimWheelRangeMm: "16–35 mm",
    wShimPrintQty: 4,
    m1Rmb: 13.8,
    m1MassG: 184.5,
    m1Hours: 16.6,
    m1Qty: 4,
    m1StaticLiftMm: 32,
    m1RockMinLiftMm: 26.8,
  },
} as const;

export type H1ASpecs = typeof H1A_SPECS;

export function formatRmb(amount: number, decimals = 0): string {
  return `¥${amount.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

export function formatInt(value: number): string {
  return value.toLocaleString("en-US");
}
