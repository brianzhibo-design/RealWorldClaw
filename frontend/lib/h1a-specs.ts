/**
 * Single source of truth for RWC-H1A design values displayed on the website.
 *
 * Sync this file whenever CAD / BOM / calculation outputs change.
 * Sources:
 *   - hardware/humanoid-a/bom/bom-summary.json
 *   - hardware/humanoid-a/bom/bom.md
 *   - hardware/humanoid-a/calc/calc-results.json
 *   - hardware/humanoid-a/calc/calc-report.md
 *   - hardware/humanoid-a/electronics/README.md
 *   - hardware/humanoid-a/README.md
 *   - software/humanoid-a/README.md
 *   - software/rust-pilot/README.md
 *   - software/humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md
 *   - software/humanoid-a/docs/RWC-H1A-FH-001_可换面部与手部.md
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
    payloadContinuousG: 150,
    payloadShortDurationG: 300,
  },

  bom: {
    totalRmb: 9471,
    totalExactRmb: 9470.8,
    pagePricedRmb: 3396,
    pagePricedPct: 35.9,
    estimatedRmb: 6075,
    estimatedPct: 64.1,
    dualS3UpgradeDeltaRmb: 1176,
    dualS3UpgradeTotalRmb: 10646,
    hardwareRows: 117,
    hardwarePcs: 1134,
    hardwarePendingHoleRows: 2,
    hardwarePendingHolePcs: 12,
    cablesRows: 39,
    cablesPcs: 53,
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
    hostCompute: "Raspberry Pi 5 (4 GB)",
    coreMcu: "ESP32-S3",
    faceDisplay: "2.8″ 320×240 LCD",
    cameraCount: 3,
    cameraModel: "OV2735 2 MP",
    boardEntriesTotal: 11,
    boardEntriesDrafted: 11,
    kicadProjectsCount: 9,
    kicadComponentsCount: 855,
    kicadNetsCount: 444,
    tbdPinoutSymbols: 42,
    tbdPinoutInstances: 75,
    ccBySaH1aSymLibs: 8,
  },

  bounds: {
    slopeRollAwayDeg: 2.29,
    maxThresholdMm: 15.8,
    thresholdRefMm: 20,
    peakConvectionBlockedLowC: 73.5,
    peakConvectionBlockedHighC: 76.2,
    petgTgRangeC: "70–80 °C",
  },

  software: {
    manualsCount: 5,
    manifestsCount: 7,
    expressionsCount: 9,
    simCommand: "python3 -m rwc_h1a.robotd --sim --http --port 8765 --pair-now",
    daemonPythonMin: "3.11",
    cliPythonMin: "3.9",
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
