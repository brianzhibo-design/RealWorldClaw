import { H1A_SPECS, formatInt, formatRmb } from "@/lib/h1a-specs";
import {
  AGENTS_MD_URL,
  AGENT_PR_GATE_URL,
  AGENT_TASKS_URL,
  ANTIGRAVITY_PLUGIN_URL,
  CONTRIBUTOR_SKILL_URL,
  ENV_SENSE_1U_URL,
  H1A_BUMPER_RING_URL,
  H1A_CALIB_JIG_URL,
  H1A_CONVENTIONS_URL,
  H1A_DESCRIPTION_URL,
  H1A_DFM_READINESS_URL,
  H1A_ELECTRONICS_URL,
  H1A_FIRMWARE_URL,
  H1A_HARDWARE_URL,
  H1A_HARNESS_URL,
  H1A_HOST_URL,
  H1A_PASSIVE_ID_BOARD_URL,
  H1A_PORT_BOARD_A_URL,
  H1A_POWER_URL,
  H1A_PROTOCOL_URL,
  H1A_SENSE_URL,
  H1A_STAGE0A_PACK_URL,
  H1A_STAGE0_URL,
  H1A_STATUS_URL,
  H1A_TRADEOFF_URL,
  ID_CMF_SPEC_URL,
  LICENSING_URL,
  LLMS_FULL_TXT_PATH,
  LLMS_TXT_PATH,
  MODULE_TEMPLATE_URL,
  ORGAN_COMPILER_GLB_URL,
  ORGAN_COMPILER_URL,
  ORGAN_LOOP_URL,
  RUST_PILOT_RELEASE_V030_URL,
  RUST_PILOT_URL,
  SIM_ENVS_URL,
  SMELL_TASTE_RESEARCH_URL,
  SOFTWARE_BRIDGES_URL,
  TASTE_CAD_README_URL,
  TOF_PROX_1U_URL,
} from "@/lib/site-links";

export type Locale = "en" | "zh";

export interface HeroPlate {
  id: string;
  src: string;
  tabLabel: string;
  badge: string;
  label: string;
  note: string;
  alt: string;
  objectPosition?: string;
}

export interface ShowcaseView {
  id: string;
  src: string;
  label: string;
  title: string;
  alt: string;
  caption: string;
  notes: string[];
  objectPosition?: string;
}

export interface SpecRow {
  label: string;
  value: string;
  detail: string;
}

export interface ModuleItem {
  code: string;
  name: string;
  cost: string;
  summary: string;
}

export interface StackLayer {
  name: string;
  path: string;
  license: string;
  description: string;
  href: string;
  secondaryLinks?: { label: string; href: string }[];
  showCommand?: boolean;
}

export interface PilotFeature {
  title: string;
  detail: string;
}

export interface EntryStep {
  stage: string;
  budget: string;
  title: string;
  meta: string;
  summary: string;
  linkLabel: string;
  href: string;
}

export interface StatusDocLink {
  code: string;
  title: string;
  summary: string;
  href: string;
}

export interface HomeCopy {
  skipToContent: string;
  navAria: string;
  langAria: string;
  nav: {
    h1a: string;
    modules: string;
    pilot: string;
    executionApi: string;
    stack: string;
    status: string;
    github: string;
  };
  hero: {
    eyebrow: string;
    headlineLines: [string, string];
    lead: string;
    leadTail?: string;
    ctaGithub: string;
    ctaExplore: string;
    ctaDiscussions: string;
    statusPill: string;
    statusNote: string;
    plateSwitchAria: string;
    plates: HeroPlate[];
    plateLabel: string;
    plateNote: string;
    heroAlt: string;
    ledger: { label: string; value: string; note: string }[];
  };
  showcase: {
    heading: string;
    intro: string;
    tablistAria: string;
    prevAria: string;
    nextAria: string;
    renderDisclaimer: string;
    downloadHeading: string;
    downloadRelease: string;
    downloadDrawings: string;
    downloadElectronics: string;
    downloadHarness: string;
    downloadManifest: string;
    specsHeading: string;
    specsQualifier: string;
    specsFootnote: string;
    specs: SpecRow[];
    views: ShowcaseView[];
  };
  modules: {
    heading: string;
    intro: string;
    facesHeading: string;
    facesNote: string;
    facesCaption: string;
    facesAlt: string;
    faces: ModuleItem[];
    handsHeading: string;
    handsNote: string;
    handsCaption: string;
    handsAlt: string;
    hands: ModuleItem[];
    comboCaption: string;
    comboAlt: string;
    comboNote: string;
    kitsHeading: string;
    kitsQualifier: string;
    kits: {
      code: string;
      name: string;
      description: string;
      metrics: { label: string; value: string }[];
    }[];
    pluginHeading: string;
    pluginQualifier: string;
    plugins: {
      code: string;
      name: string;
      description: string;
      metrics: { label: string; value: string }[];
      links: { label: string; href: string }[];
    }[];
    legacy: {
      heading: string;
      tag: string;
      body: string;
      captureNote: string;
      imageAlt: string;
      imageCaption: string;
      linkBoard: string;
      linkStandard: string;
    };
  };
  pilot: {
    heading: string;
    intro: string;
    cardTitle: string;
    cardBadge: string;
    cardLead: string;
    consoleTag: string;
    commandLabel: string;
    specs: { label: string; value: string }[];
    features: PilotFeature[];
    linkPreRelease: string;
    linkRepo: string;
    linkBridges: string;
    linkSimEnvs: string;
    linkRelease: string;
    linkModels: string;
    organLoop: {
      title: string;
      badge: string;
      lead: string;
      renderBadge: string;
      renders: { src: string; alt: string; label: string; caption: string }[];
      commandLabel: string;
      stages: { step: string; title: string; detail: string }[];
      linkCompiler: string;
      linkLoop: string;
      linkPilot: string;
      linkGlb: string;
      linkCmf: string;
      linkStage0a: string;
    };
    ladderHeading: string;
    ladderQualifier: string;
    steps: EntryStep[];
    research: {
      tag: string;
      heading: string;
      body: string;
      linkPaper: string;
      linkCad: string;
      linkModule: string;
    };
  };
  stack: {
    heading: string;
    intro: string;
    diagramCaption: string;
    copyLabel: string;
    copiedLabel: string;
    inspectLabel: string;
    layers: StackLayer[];
    licenseFootnote: string;
  };
  status: {
    heading: string;
    bannerTitle: string;
    bannerBody: string;
    docsHeading: string;
    docs: StatusDocLink[];
    availableHeading: string;
    available: string[];
    missingHeading: string;
    missing: string[];
    contribute: {
      heading: string;
      tag: string;
      body: string;
      rampsHeading: string;
      ramps: { budget: string; title: string; detail: string; linkLabel: string; href: string }[];
      links: { label: string; href: string; internal?: boolean }[];
    };
  };
  footer: {
    mission: string;
    licenses: string;
    archiveNote: string;
    cols: {
      repo: string;
      h1a: string;
      site: string;
    };
    links: {
      repo: string;
      discussions: string;
      releases: string;
      pilotRelease: string;
      agents: string;
      plugin: string;
      licensing: string;
      hardware: string;
      electronics: string;
      harness: string;
      safetyDocs: string;
      stage0: string;
      software: string;
      rustPilot: string;
      organCompiler: string;
      organLoop: string;
      bridges: string;
      protocol: string;
      smellTaste: string;
      privacy: string;
      terms: string;
      docs: string;
      llms: string;
      llmsFull: string;
    };
  };
}

const S = H1A_SPECS;

export const HOME_COPY: Record<Locale, HomeCopy> = {
  en: {
    skipToContent: "Skip to content",
    navAria: "Primary navigation",
    langAria: "Language",
    nav: {
      h1a: "RWC-H1A",
      modules: "Modules",
      pilot: "Rust Pilot",
      executionApi: "Execution API",
      stack: "Stack",
      status: "Status",
      github: "GitHub",
    },
    hero: {
      eyebrow: "RWC · Precision Robotics Lab",
      headlineLines: ["Hardware", "derived by AI"],
      lead: "AI as the brain; desktop 3D printing and an open magnetic interface as skeleton and nerves — open modular hardware that evolves with intelligence rather than being frozen in factory molds. First full-form design:\u00A0RWC-H1A.",
      ctaGithub: "View on GitHub",
      ctaExplore: "Explore RWC-H1A",
      ctaDiscussions: "Discussions",
      statusPill: "Actively developed · Design stage · No physical prototype yet",
      statusNote: "Open hardware design — zero prototypes built yet; physical builders welcome.",
      plateSwitchAria: "Hero visual plate",
      plates: [
        {
          id: "workbench",
          src: "/images/rwc/rwc-hero-workbench.webp",
          tabLabel: "01 Workbench",
          badge: "Brand visual · Concept workbench",
          label: "RWC Workbench",
          note: "Modular joints · concept visual",
          alt: "RealWorldClaw woven-carbon fabrication workbench with knolled matte titanium-white 3D-printed modular joints, stainless vernier caliper, and anodized safety-orange alignment dowel pin",
          objectPosition: "object-center",
        },
        {
          id: "h1a",
          src: "/h1a/a_00_hero.jpg",
          tabLabel: "02 RWC-H1A CAD",
          badge: `${S.model} · CAD render`,
          label: S.model,
          note: "Wheeled humanoid · CAD render",
          alt: "RWC-H1A wheeled humanoid three-quarter CAD render on a dark gray studio backdrop",
          objectPosition: "object-[50%_52%]",
        },
      ],
      plateLabel: S.model,
      plateNote: "Wheeled humanoid · CAD render",
      heroAlt: "RWC-H1A wheeled humanoid three-quarter CAD render on a dark gray studio backdrop",
      ledger: [
        {
          label: "Height",
          value: `${S.dimensionsMm.height} mm`,
          note: `${S.dimensionsMm.width} × ${S.dimensionsMm.depth} mm footprint`,
        },
        {
          label: "Est. mass",
          value: `~${S.mass.totalKgRounded.toFixed(1)} kg`,
          note: `${formatInt(S.mass.totalG)} g calculated`,
        },
        {
          label: "Actuation",
          value: `${S.kinematics.totalServos} servos`,
          note: `${S.kinematics.armCount}×${S.kinematics.armDofPerSide}-DOF arms · ${S.kinematics.gripperServos} grippers · ${S.kinematics.neckDof} neck · ${S.kinematics.omniWheels} wheels`,
        },
        {
          label: "Est. marginal BOM",
          value: formatRmb(S.bom.totalRmb),
          note: "Excl. NRE, E-STOP & sensing PCBs",
        },
      ],
    },
    showcase: {
      heading: "RWC-H1A",
      intro:
        "A wheeled humanoid built from a 3D-printable bone exoskeleton over the shared H1 modular core. Six mechanically latched magnetic H-ports connect the head, arms, wrists, and omni-wheel base.",
      tablistAria: "RWC-H1A render views",
      prevAria: "Previous view",
      nextAria: "Next view",
      renderDisclaimer:
        "Full-body and base renders reflect the widened dual-6806-2RS wheel bay (+19 mm track radius); upper-body, head, face, and hand views show those sub-assemblies only. CAD renders, not photographs; PDF drawings take precedence.",
      downloadHeading: "Source files",
      downloadRelease: `STL/DXF & CAD scripts (${S.releaseTag})`,
      downloadDrawings: `Browse ${S.printing.drawingPdfCount} PDF drawings`,
      downloadElectronics: `Electronics (${S.electronics.schematicPdfCount} PDFs · ${S.electronics.routedPcbPocCount} PoCs · ${S.electronics.unroutedPcbTemplatesCount} PCBs)`,
      downloadHarness: "Pin-to-pin harness (HARNESS-001)",
      downloadManifest: "Release manifest (MANIFEST.md)",
      specsHeading: "Key specifications",
      specsQualifier: "Estimated / calculated — zero hardware tested",
      specsFootnote:
        "All H1A structural parts specify desktop FDM printing in PETG and TPU 95A (the earlier v2 small-module interface targets PLA or PETG with a 0.4 mm nozzle). Figures come directly from bom-summary.json, calc-results.json, TRADEOFF-001, and POWER-001.",
      specs: [
        {
          label: "Dimensions (H × W × D)",
          value: `${S.dimensionsMm.height} × ${S.dimensionsMm.width} × ${S.dimensionsMm.depth} mm`,
          detail: `${S.dimensionsMm.minGroundClearance} mm min. ground clearance`,
        },
        {
          label: "Estimated mass",
          value: `~${S.mass.totalKgRounded.toFixed(1)} kg (${formatInt(S.mass.totalG)} g)`,
          detail: `${S.mass.printedNetKg} kg printed net · calculated, unweighed`,
        },
        {
          label: "Kinematics & servos",
          value: `${S.kinematics.totalServos} bus servos`,
          detail: `${S.kinematics.armCount}×${S.kinematics.armDofPerSide}-DOF arms, ${S.kinematics.gripperServos} grippers, ${S.kinematics.neckDof}-DOF neck, ${S.kinematics.omniWheels} omni wheels`,
        },
        {
          label: "Default servos",
          value: `S1 ${S.kinematics.defaultShoulderPitchServo} · S3 ${S.kinematics.defaultStandardServo}`,
          detail: `${S.kinematics.defaultShoulderPitchCount} × ${S.kinematics.defaultShoulderPitchServo} + ${S.kinematics.defaultStandardServoCount} × ${S.kinematics.defaultStandardServo} (12 V bus)`,
        },
        {
          label: "Optional dual-S3 upgrade",
          value: `~${formatRmb(S.bom.dualS3UpgradeTotalRmb)}`,
          detail: `+${formatRmb(S.bom.dualS3UpgradeDeltaRmb)} est. for dual-elbow ${S.kinematics.defaultShoulderPitchServo} (+${formatRmb(S.bom.a1a2UpgradeDeltaRmb)} with A1 spring)`,
        },
        {
          label: "Est. marginal BOM",
          value: formatRmb(S.bom.totalRmb),
          detail: `${S.bom.pagePricedPct.toFixed(1)}% page-priced / ${S.bom.estimatedPct.toFixed(1)}% est. · excl. NRE, E-STOP & sensing PCBs`,
        },
        {
          label: "Arm payload (calc.)",
          value: `${S.kinematics.payloadBaselineContG} g base / ${S.kinematics.payloadContinuousG} g A1+A2`,
          detail: `Baseline exceeds 1.5×/5 s limit at ${S.kinematics.payloadContinuousG} g; ${S.kinematics.payloadShortDurationG} g short-term (TRADEOFF-001)`,
        },
        {
          label: "3D printing (sliced)",
          value: `${S.printing.totalPrintedPcs} pcs · ~${S.printing.printHours} h`,
          detail: `${S.printing.petgKg} kg PETG + ${S.printing.tpuKg} kg TPU 95A · ≥ ${S.dimensionsMm.recommendedBedMm} mm bed rec.`,
        },
        {
          label: "Compute & power",
          value: `${S.electronics.hostCompute}`,
          detail: `${S.electronics.coreMcu} core · POWER-001 rec. ${S.electronics.recommendedBatterySpec} (${S.electronics.recommendedBatteryVoltageV} V / ${S.electronics.recommendedBatteryCapacityAh} Ah / ${S.electronics.recommendedBatteryEnergyWh} Wh; est. ${S.electronics.runtimeIdleH} h idle / ${S.electronics.runtimeCruiseH} h cruise / ${S.electronics.runtimeActiveH} h active)`,
        },
        {
          label: "Static tip angle (calc.)",
          value: `${S.stability.fourPointRestDeg}° 4-pt / ${S.stability.threePointMinHeroDeg}° min`,
          detail: `Rest 4-pt ${S.stability.criticalDecelFourPtRestMs2} m/s² · 3-pt ${S.stability.threePointRestDeg}° (${S.stability.criticalDecelThreePtRestMs2}) · hero ${S.stability.criticalDecelThreePtHeroMs2} m/s²`,
        },
      ],
      views: [
        {
          id: "hero",
          src: "/h1a/a_00_hero.jpg",
          label: "Hero",
          title: "Full assembly — hero stance",
          alt: "RWC-H1A full assembly hero CAD render",
          caption: "Standard F0 visor, dual P1 parallel grippers, and 4-wheel X-omni chassis.",
          notes: [
            "Open bone-white PETG exoskeleton over dual 2020 aluminum torso rails.",
            "Teal sliding release latches mark quick-disconnect H-interface ports.",
            "Smoked 1.0 mm polycarbonate chest window covers the internal compute bay.",
          ],
        },
        {
          id: "front34",
          src: "/h1a/a_01_front34.jpg",
          label: "Front 3/4",
          title: "Front three-quarter view",
          alt: "RWC-H1A front three-quarter CAD render",
          caption: "Symmetric shoulder mounts allow left and right 5-DOF arms to swap cleanly.",
          notes: [
            "S1 shoulder pitch uses STS3250 (50 kg·cm peak); S2–S5 use ST3215 (30 kg·cm).",
            "Each wrist embeds an H-interface sub-port plus an OV2735 2 MP camera.",
            "Default P1 grippers ship with tool-free RWC-FT1 hard fingertip inserts.",
          ],
        },
        {
          id: "rear34",
          src: "/h1a/a_02_rear34.jpg",
          label: "Rear 3/4",
          title: "Rear spine, E-STOP & battery bay",
          alt: "RWC-H1A rear three-quarter CAD render showing red emergency stop button and battery drawer",
          caption: "Safety stop and battery access are grouped along the dorsal spine.",
          notes: [
            "Dual-NC locking 22 mm E-STOP switch at top of spine cuts 12 V via two independent paths.",
            `Removable lower drawer accepts the POWER-001 recommended ${S.electronics.recommendedBatterySpec} pack (${S.electronics.recommendedBatteryVoltageV} V / ${S.electronics.recommendedBatteryEnergyWh} Wh) and DC5521 charge jack.`,
            "Physical confirm button sits beside power switch for pairing and human sign-off.",
          ],
        },
        {
          id: "upper",
          src: "/h1a/a_08_upper34.jpg",
          label: "Upper body",
          title: "Torso exoskeleton & dual arms",
          alt: "RWC-H1A upper body close-up CAD render",
          caption: "Close view of the sternum frame, clavicle arch, and P1 wrist grippers.",
          notes: [
            "Chest frame houses the Raspberry Pi 5 (4 GB) and 4-port Core Board H.",
            "Shoulder, neck, and wrist H-ports rely on 304 steel latches—not magnets—for load.",
            "P1 grippers carry 0–56 mm parallel stroke with a 2 kg load cell per hand.",
          ],
        },
        {
          id: "base",
          src: "/h1a/a_05_base34.jpg",
          label: "Base",
          title: "X-omni wheeled base & spine column",
          alt: "RWC-H1A four-wheel omni base CAD render",
          caption:
            "Four Ø100 mm double-row omni wheels with compliant TPU 95A ring struts and the widened dual-6806-2RS wheel bay (+19 mm track radius). CAD render; PDF drawings take precedence.",
          notes: [
            "±2° rear rocker beam keeps wheel contact; TPU straight struts absorb twist.",
            "Single central waist H-port atop the ribbed 150 mm 2020 spine core.",
            "Four dedicated wheel-servo cables fan out in parallel from the base sub-board.",
          ],
        },
        {
          id: "head",
          src: "/h1a/a_10_head34.jpg",
          label: "Head",
          title: "2-DOF head & swappable front shell",
          alt: "RWC-H1A head close-up CAD render showing visor and neck mount",
          caption: "Shared rear shell, inner frame, display, audio, and camera across all four faces.",
          notes: [
            "2-DOF neck: ±90° yaw, ±35° pitch, mounted on core port 0.",
            "2.8″ ESP32-S3 LCD (320×240 logical landscape) behind a cold-bent 0.5 mm PC visor.",
            "Two bottom M3 screws swap the front face shell without disturbing electronics.",
          ],
        },
      ],
    },
    modules: {
      heading: "Swappable modules & kits",
      intro:
        "One shared modular platform accepts four interchangeable face shells, multiple wrist effectors, and low-cost printable accessories. Optional kits are excluded from the main BOM.",
      facesHeading: "Face shells (F0–F3)",
      facesNote: "Swap with two M3 screws, then run rwc face-type to update display safe-area layout.",
      facesCaption: "Left to right: F3 open, F2 privacy, F1 full-screen, F0 standard.",
      facesAlt: "Four RWC-H1A interchangeable face shells lined up: F3 open, F2 privacy, F1 full-screen, F0 standard",
      faces: [
        {
          code: "F0",
          name: "Standard",
          cost: "Included",
          summary: "0.5 mm smoked PC narrow visor strip; text-only safe area.",
        },
        {
          code: "F1",
          name: "Full-screen",
          cost: `est. ${formatRmb(S.optionKits.f1Rmb, 1)}`,
          summary: `Expanded central visor window; displays text & pairing QR (${S.optionKits.f1Hours} h print).`,
        },
        {
          code: "F2",
          name: "Privacy",
          cost: `est. ${formatRmb(S.optionKits.f2Rmb, 1)}`,
          summary: `F0 visor plus manual upper/lower eyelids over the camera (${S.optionKits.f2Hours} h print).`,
        },
        {
          code: "F3",
          name: "Open",
          cost: `est. ${formatRmb(S.optionKits.f3Rmb, 1)}`,
          summary: `No visor for development; full LCD + open lens (${S.optionKits.f3Hours} h print).`,
        },
      ],
      handsHeading: "Hands & wrist tools",
      handsNote: "Auto-identified via 1-Wire DS28E07 chip on the magnetic, mechanically latched wrist port.",
      handsCaption: "Left to right: P1 hard fingertips, P1 soft fin-ray fingertips, V1 suction hand, T1 stylus.",
      handsAlt: "Four RWC-H1A wrist effectors: P1 hard gripper, P1 soft gripper, V1 suction hand, and T1 stylus",
      hands: [
        {
          code: "P1",
          name: "Parallel gripper (hard)",
          cost: "Included ×2",
          summary: "0–56 mm stroke, 108.5 mm TCP, 20 N core cap; tool-free RWC-FT1 fingertips.",
        },
        {
          code: "P1-S",
          name: "Soft fin-ray fingertips",
          cost: `est. ${formatRmb(S.optionKits.softFingertipsRmb, 1)} / hand`,
          summary: "TPU 95A compliant pair, 120.0 mm TCP; firmware caps grasp force at 8 N.",
        },
        {
          code: "V1",
          name: "Suction hand",
          cost: `est. ${formatRmb(S.optionKits.v1Rmb, 1)}`,
          summary: `Smart I²C module (STM32G030 host-tested fw), −40 kPa target, Ø30 mm cup (${S.optionKits.v1Hours} h print).`,
        },
        {
          code: "T1",
          name: "Stylus",
          cost: `est. ${formatRmb(S.optionKits.t1Rmb, 1)}`,
          summary: `Passive spring-loaded capacitive tip, 6 mm stroke, 1–3 N force (${S.optionKits.t1Hours} h print).`,
        },
      ],
      comboCaption: "Mixed build: F1 full-screen face, right P1 gripper, left V1 suction hand.",
      comboAlt: "RWC-H1A fitted with F1 full-screen face, right P1 gripper, and left V1 suction hand",
      comboNote:
        "Both wrist ports are symmetric. Mix any two tools freely — swapping updates the agent’s active tool list automatically once re-seated and verified.",
      kitsHeading: "Optional printable kits",
      kitsQualifier: "Excluded from main BOM · unprinted drafts · est.",
      kits: [
        {
          code: "G1",
          name: "1/4″-20 universal wrist mount",
          description:
            "Passive camera and sensor plate (RWC-TOOL-G1) using a standard tripod screw with optional wrist USB 2.0 passthrough. External camera and cable not included.",
          metrics: [
            { label: "Est. cost", value: formatRmb(S.optionKits.g1Rmb, 1) },
            { label: "Payload (cont. / short)", value: `≤ ${S.optionKits.g1PayloadContG} g / ${S.optionKits.g1PayloadShortG} g` },
            { label: "Print / TCP", value: `${S.optionKits.g1Hours} h · ${S.optionKits.g1TcpMm.toFixed(1)} mm` },
          ],
        },
        {
          code: "J1",
          name: "P1 fingertip puller jig",
          description:
            "Single-piece printable jig for pulling RWC-FT1 hard fingertips cleanly off the P1 jaw without prying the snap arm. Support-free PETG, zero fasteners.",
          metrics: [
            { label: "Est. cost", value: formatRmb(S.optionKits.j1Rmb, 1) },
            { label: "Mass", value: `${S.optionKits.j1MassG} g PETG` },
            { label: "Print time", value: `${S.optionKits.j1Hours} h · 0 fasteners` },
          ],
        },
        {
          code: "K1",
          name: "Print calibration kit",
          description:
            "Three-piece first-print test set: 6806 bearing fit gauge, heat-set insert & pilot-hole coupon, and RWC-FT1 fingertip test socket. Zero fasteners or supports.",
          metrics: [
            { label: "Est. cost", value: formatRmb(S.optionKits.k1Rmb, 1) },
            { label: "Mass / Print", value: `${S.optionKits.k1MassG} g · ${S.optionKits.k1Hours} h` },
            { label: "Supports", value: "0 g" },
          ],
        },
        {
          code: "W-SHIM",
          name: "Omni-wheel width shims",
          description: `Five spacer thicknesses covering ${S.optionKits.wShimWheelRangeMm} wheels. Measure one real wheel first, then print only 1 matching size ×${S.optionKits.wShimPrintQty}.`,
          metrics: [
            { label: "Est. cost", value: `${formatRmb(S.optionKits.wShimMinRmb, 1)}–${formatRmb(S.optionKits.wShimMaxRmb, 1)}` },
            { label: "Range", value: `${S.optionKits.wShimWheelRangeMm} · ${S.optionKits.wShimSizesCount} sizes` },
            { label: "Print qty", value: `1 size ×${S.optionKits.wShimPrintQty}` },
          ],
        },
        {
          code: "M1",
          name: "Lift maintenance stands",
          description: `Set of ×${S.optionKits.m1Qty} support-free PETG risers for static bench bring-up (such as rwc base-test --wheels-lifted). Fits 2×2 on a 220 mm bed; zero fasteners.`,
          metrics: [
            { label: "Est. cost", value: formatRmb(S.optionKits.m1Rmb, 1) },
            { label: "Mass / Print", value: `${S.optionKits.m1MassG} g · ${S.optionKits.m1Hours} h` },
            { label: "Lift (0° / ±2°)", value: `${S.optionKits.m1StaticLiftMm} / ≥ ${S.optionKits.m1RockMinLiftMm} mm` },
          ],
        },
        {
          code: S.optionKits.k2Code,
          name: "Arm zeroing jig (K2)",
          description: `Single-piece PETG fixture locking shoulder (S1/S2) and elbow (S3) to 0.0° plus a +90.0° check shoulder via Φ4 mm pins — replaces ±5°–10° eyeball zeroing. Unprinted draft.`,
          metrics: [
            { label: "Supports", value: "0.00 g" },
            { label: "Mass / Print", value: `${S.optionKits.k2MassG} g · ${S.optionKits.k2Hours} h` },
            { label: "Calc. RSS", value: `${S.optionKits.k2RssDeg}° (< 0.5°)` },
          ],
        },
      ],
      pluginHeading: "Magnetic plug-in reference modules",
      pluginQualifier: `8-contact v2.0 draft · 14+ adult bench only (16 CFR Part 1262: ~${S.organEvolution.magnetFluxIndexKg2Mm2} vs ${S.organEvolution.cpscLimitKg2Mm2} kG²·mm² limit) · unbuilt`,
      plugins: [
        {
          code: S.modularRef.envSenseCode,
          name: "1U environmental sensor (env-sense-1u)",
          description:
            "First 1U magnetic module from _template/: Bosch BME688 (T/RH/P + gas), KiCad 10 ERC 0e/0w + 2L DRC 0e/0w/0u unfabricated PoC, 96 B DS28E07 EEPROM verified. Unbuilt draft.",
          metrics: [
            { label: "Shell (0 g supp.)", value: `${S.modularRef.envSenseMassG} g` },
            { label: "Est. BOM", value: formatRmb(S.modularRef.envSenseBomRmb) },
            { label: "EEPROM", value: `${S.modularRef.envSenseEepromBytes} B` },
          ],
          links: [
            { label: "env-sense-1u/", href: ENV_SENSE_1U_URL },
            { label: "_template/", href: MODULE_TEMPLATE_URL },
          ],
        },
        {
          code: S.modularRef.tofProxCode,
          name: "1U ToF proximity sensor (tof-prox-1u)",
          description:
            "Second 1U reference module: ST VL53L4CD short-range ToF (I2C 0x29, 41.5° clear optical flare), 96 B EEPROM (AUX1 IRQ), and 0.000 mm³ 3D clearance. Unbuilt draft.",
          metrics: [
            { label: "Shell (0 g supp.)", value: `${S.modularRef.tofProxMassG} g` },
            { label: "Est. BOM", value: formatRmb(S.modularRef.tofProxBomRmb) },
            { label: "EEPROM", value: `${S.modularRef.tofProxEepromBytes} B IRQ` },
          ],
          links: [
            { label: "tof-prox-1u/", href: TOF_PROX_1U_URL },
            { label: "_template/", href: MODULE_TEMPLATE_URL },
          ],
        },
        {
          code: S.modularRef.tasteCode,
          name: "3D-printable smell & taste enclosure",
          description:
            "Two-piece support-free PETG shell isolating dry 8-contact magnetic electronics, BME688 odor channel, and wet probe socket with 4.75 mL drip sump. Unprinted draft.",
          metrics: [
            { label: "PETG (0 g supp.)", value: `${S.modularRef.tasteMassG} g` },
            { label: "Interference", value: `${S.modularRef.tasteInterferenceMm3} mm³` },
            { label: "Bed", value: "220×220" },
          ],
          links: [
            { label: "CAD_README.md", href: TASTE_CAD_README_URL },
            { label: "Paper", href: SMELL_TASTE_RESEARCH_URL },
          ],
        },
      ],
      legacy: {
        heading: "Earlier v2 3-port core board (Draft A)",
        tag: "Distinct from H1A’s 4-port board",
        body: `KiCad 10 schematic (5 sheets), ERC report, BOM, and unrouted ${S.electronics.v2CoreBoardSizeMm} mm placement preview for the earlier ${S.electronics.v2InterfaceContacts}-contact v2 small-module interface (ports P1–P3). Not routed, no Gerber files, and distinct from RWC-H1A’s ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} custom board entries (${S.electronics.kicadProjectsCount}/${S.electronics.kicadProjectsCount} ERC-clean schematics, ${S.electronics.routedPcbPocCount}/${S.electronics.pcbFilesTotal} unfabricated routed PoCs + ${S.electronics.unroutedPcbTemplatesCount}/${S.electronics.pcbFilesTotal} unrouted starter PCB templates).`,
        captureNote:
          "The repository also retains the earlier single-arm capture-core software draft (rule-based checks during recording, LeRobot v3.0 export, simulation only).",
        imageAlt: "Earlier v2 3-port core board Draft A unrouted placement preview from KiCad",
        imageCaption: "Unrouted KiCad placement preview — USB-C, buttons, LEDs, and U3 show pads only.",
        linkBoard: "hardware/core-board",
        linkStandard: "v2 draft standard (ZH)",
      },
    },
    pilot: {
      heading: "Start with zero hardware",
      intro:
        "Download the pre-built 4-platform binary or boot the deterministic control stack from source in 30 seconds — then step up only as each physical gate is proven.",
      cardTitle: "Rust Pilot (rwc-pilot)",
      cardBadge: `${S.software.rustPilotReleaseTag} & main · Virtual bus & host sim only · Apache-2.0`,
      cardLead: `Pure-Rust deterministic control stack (#![forbid(unsafe_code)], 0 non-test .unwrap()/panic!(), ${S.software.rustPilotUnitTestsDefault} default / ${S.software.rustPilotUnitTests} serial unit tests; main ${S.software.rustPilotMainHeadlessSerialMiB} MiB headless / ${S.software.rustPilotMainGuiSerialMiB} MiB GUI with --features serial vs published ${S.software.rustPilotReleaseTag} ${S.software.rustPilotHeadlessMiB} / ${S.software.rustPilotGuiMiB} MiB compiled without --features serial). Main closes all 3 v0.3.0 audit defects (isolated ${S.software.rustPilotSo101McpTools}-tool --profile so101 MCP, rate-limited FeetechLiveController + rwc.organ_trial.v1, and 4-platform --features serial builds) — verified on virtual Feetech bus & PTY loopback only; physical desk servo field test is still pending.`,
      consoleTag: "RWC Control Sandbox",
      commandLabel: "30-second tabletop pick-and-place sandbox",
      specs: [
        { label: "Memory safety (0 unwrap)", value: "#![forbid(unsafe_code)]" },
        { label: "macOS arm64 (main w/ serial)", value: `${S.software.rustPilotMainHeadlessSerialMiB} / ${S.software.rustPilotMainGuiSerialMiB} MiB` },
        { label: "Test suite (default / serial)", value: `${S.software.rustPilotUnitTestsDefault} / ${S.software.rustPilotUnitTests} unit tests` },
        { label: "SO-101 MCP / release", value: `${S.software.rustPilotSo101McpTools} tools · ${S.software.rustPilotReleaseTag}` },
      ],
      features: [
        {
          title: "Isolated --profile so101 & FeetechLiveController",
          detail:
            "On main: strict 8-tool SO-101 MCP (0 H1A bleed; H1A calls rejected -32602), <= 16 deg/s slew cap, gripper 500/250 guard, rwc.organ_trial.v1 + 6-D LeRobot v3 export. Virtual bus & PTY loopback verified only (physical desk servo test pending).",
        },
        {
          title: "200 Hz sandbox & 15 A / 25 A guard",
          detail:
            "Run --sim-demo-pick (8.0 N cap) with POWER-001 bus current guard (15 A sustained thermal / 25 A peak Pi 5 UVLO), ControlLease, SafetyRamp, TopologyLock, and Rust × C++ core_host E2E CI.",
        },
        {
          title: "dora-rs & ROS 2 thin UDP bridges",
          detail:
            "Standalone zero-bloat adapters (software/bridges) over --bridge-udp (< 2 KiB UDP/JSON, dead-man timeout, unconditional E-STOP), plus .rwcrec inspector (--inspect-rwcrec) and bridge_echo.py.",
        },
        {
          title: "OpenPI π0/π0.5 WS & tiered MCP",
          detail:
            "Native OpenPI WebSocket (--policy-protocol openpi-ws), rustls cloud adapters (--allow-paid-api), stdio MCP (read-only / sim-only / hardware-armed), plugins/antigravity/, and --doctor.",
        },
        {
          title: "MCAP v0, Menagerie & Genesis v1.7",
          detail:
            "Zero-dep MCAP v0 + read-only Foxglove WS, LeRobot v3.0/v2.0 exporter, pure-robot MuJoCo Menagerie split (rwc_h1a.xml + scene.xml + scene_tabletop.xml), and sim-envs/rwc_h1a_env.",
        },
        {
          title: "One-line installers & 4-platform serial workflow",
          detail:
            "SHA256SUMS-verified install.sh (--pi5-systemd RT FIFO) & install.ps1 plus release.json. Published v0.3.0 archives omit --features serial; main enables --features serial across all 4 targets (ports stay locked without --mode hardware-armed).",
        },
      ],
      linkPreRelease: `Download ${S.software.rustPilotReleaseTag}`,
      linkRepo: "software/rust-pilot",
      linkBridges: "software/bridges",
      linkSimEnvs: "sim-envs/rwc_h1a_env",
      linkRelease: "Release workflow",
      linkModels: "URDF / Menagerie",
      organLoop: {
        title: "AI Physical-Organ Evolution Loop",
        badge: "Pure-3DP · Zero loose magnets · Offline-verified only",
        lead: `Closed-loop design pipeline: measure targets on an ISO A4 ArUco mat, compile a smooth sculptural zero-magnet SO-101 capsule wrist dock & ${S.organEvolution.primitivesCount} mechanical primitives (${S.organEvolution.dovetailAngleDeg}° dovetail + flush XY snap latch, eliminating 16 CFR Part 1262 magnet risk), slice & gate prints via pure-stdlib rwc-print MCP (mandatory human bed_cleared_confirmed, <= ${S.organEvolution.printMaxMassG} g / <= ${S.organEvolution.printMaxMinutes} min / 0.00 g support), log rwc.organ_trial.v1 telemetry from rwc-pilot --profile so101, and evolve Gen 1 -> Gen 2 across ${S.organEvolution.failureModesCount} failure modes. Verified offline via simulated printer, synthetic trials & PrusaSlicer only; zero physical prints or grasps yet.`,
        renderBadge: "CAD Render · Unprinted",
        renders: [
          {
            src: "/organ-compiler/organ_hero_mated.jpg",
            alt: "Smooth volcanic-charcoal SO-101 capsule wrist dock mated with Gen 2 scalloped crescent can claw — CAD Render · Unprinted",
            label: "Mated Capsule Dock + Gen 2",
            caption: `${S.organEvolution.wristDockMassG.toFixed(2)} g dock + ${S.organEvolution.gen2ClawMassG.toFixed(2)} g Gen 2 crescent (${S.organEvolution.gen2ClawMinutes} min · 0.00 g support)`,
          },
          {
            src: "/organ-compiler/organ_gen1_vs_gen2.jpg",
            alt: "Gen 1 smooth baseline claw versus Gen 2 tapered 112-degree scalloped crescent claw — CAD Render · Unprinted",
            label: "Gen 1 -> Gen 2 Evolution",
            caption: `Gen 1 (${S.organEvolution.gen1ClawMassG.toFixed(2)} g smooth) -> Gen 2 (${S.organEvolution.gen2ClawMassG.toFixed(2)} g · ${S.organEvolution.gen2WrapDeg}° sinusoidal wrap · 0.000000 mm³ clearance)`,
          },
          {
            src: "/organ-compiler/organ_exploded_cmf.jpg",
            alt: "Exploded CMF view of STS3215 warm-titanium horn, four M2 screws, capsule wrist dock, fit coupon, and Gen 2 claw — CAD Render · Unprinted",
            label: "Exploded 39.8° Dovetail & Fit Coupon",
            caption: `${S.organEvolution.fitCouponMassG.toFixed(2)} g fit coupon (${S.organEvolution.fitCouponMinutes} min) · 4× M2 · zero loose magnets · ${S.organEvolution.glbSizeKb} KB .glb`,
          },
        ],
        commandLabel: "Offline Gen 1 -> Gen 2 evolution & safe printer-gate demo (zero hardware)",
        stages: [
          {
            step: "01 · Compile",
            title: "hardware/organ-compiler/",
            detail: `Smooth zero-magnet STS3215 capsule wrist dock (${S.organEvolution.wristDockMassG.toFixed(2)} g), ${S.organEvolution.fitCouponMassG.toFixed(2)} g fit coupon (${S.organEvolution.fitCouponMinutes} min), ${S.organEvolution.primitivesCount} primitives, Gen 1 (${S.organEvolution.gen1ClawMassG.toFixed(2)} g) -> Gen 2 (${S.organEvolution.gen2ClawMassG.toFixed(2)} g / ${S.organEvolution.gen2ClawMinutes} min, ${S.organEvolution.gen2WrapDeg}° scalloped crescent) can claws (0.00 g support, 0.000000 mm³ interference, ${S.organEvolution.glbSizeKb} KB .glb), and A4 ArUco mat.`,
          },
          {
            step: "02 · Safe Print Gate",
            title: "software/organ-loop/ (rwc-print MCP)",
            detail: `Pure-stdlib CLI & stdio MCP over dry-run, Moonraker, OctoPrint & Bambu LAN dry-run builder. Unbypassable --mode printer-armed + boolean bed_cleared_confirmed + <= ${S.organEvolution.printMaxMassG} g / <= ${S.organEvolution.printMaxMinutes} min / watertight / 0-support gate.`,
          },
          {
            step: "03 · Trial & Evolve",
            title: "rwc.organ_trial.v1 -> Gen N+1",
            detail: `Live CI wire-tested from rwc-pilot --profile so101 --so101-trial-out into evolution_loop.py (${S.organEvolution.failureModesCount} failure modes, FDM XY/Z SF >= 2.0). Physical servo, print, and grasp trials are open to external builders.`,
          },
        ],
        linkCompiler: "hardware/organ-compiler",
        linkLoop: "software/organ-loop",
        linkPilot: "software/rust-pilot",
        linkGlb: `${S.organEvolution.glbSizeKb} KB .glb`,
        linkCmf: "RWC-ID-CMF-001",
        linkStage0a: "STAGE0A_SHOPPING_AND_TEST_PACK.md",
      },
      ladderHeading: "Progressive entry ladder",
      ladderQualifier: "Design estimates · zero hardware built yet · builders welcome",
      steps: [
        {
          stage: "Level 0",
          budget: "¥0",
          title: "Rust Pilot v0.3.0 & Menagerie sim",
          meta: "0 custom PCBs · 0 h print",
          summary:
            "Install rust-pilot-v0.3.0 via install.sh / install.ps1, run --sim-demo-pick & --profile so101 --sim-so101-bench, dora-rs / ROS 2 bridges, MuJoCo Menagerie, and Genesis v1.7 sim-envs.",
          linkLabel: "description/",
          href: H1A_DESCRIPTION_URL,
        },
        {
          stage: "Stage-0A",
          budget: `~${formatRmb(S.entryLadder.stage0aRmb)}`,
          title: "¥450 shopping & 10-min brake-test pack",
          meta: "0 custom PCBs · ~5.2–9.6 h print",
          summary:
            "Copy-paste ¥450 procurement sheet, 10-min BBM brake-test protocol, analyze_drop_test.py, 04-504 slot gauge, and 04-505 zeroing jig (0.00 g support, 0.407° RSS).",
          linkLabel: "Stage-0A test pack (.md)",
          href: H1A_STAGE0A_PACK_URL,
        },
        {
          stage: "Stage-0B",
          budget: `~${formatRmb(S.entryLadder.stage0bRmb)}`,
          title: "SO-101 6-DOF arm & organ-loop (virtual-bus verified)",
          meta: `0 custom PCBs · ~${formatRmb(S.entryLadder.stage0bSingleArmRmb)} single arm`,
          summary:
            "Published v0.3.0 archives omit --features serial; main enables --features serial + isolated 8-tool MCP + <= 16 deg/s FeetechLiveController + zero-magnet organ-compiler dock (verified on virtual bus & PTY loopback; physical desk servo field test still pending).",
          linkLabel: "hardware/organ-compiler",
          href: ORGAN_COMPILER_URL,
        },
        {
          stage: "Full H1A",
          budget: `${formatRmb(S.bom.totalRmb)}+`,
          title: "Full wheeled humanoid draft",
          meta: `${S.electronics.routedPcbPocCount} routed PoCs + ${S.electronics.unroutedPcbTemplatesCount} unrouted PCBs · ~${S.printing.printHours} h`,
          summary:
            "3S2P 21700 battery budget (POWER-001), 4-quadrant bumper-ring/, 10/10 schematic PDFs, 2/11 unfabricated routed PoCs + 9/11 unrouted starter PCBs. Commit only after Stage-0 passes.",
          linkLabel: "bumper-ring/",
          href: H1A_BUMPER_RING_URL,
        },
      ],
      research: {
        tag: "Parallel research · design & CAD only",
        heading: "Robot smell & taste",
        body: `Cross-disciplinary preprint draft v0.2, public-data checks, and 3D-printable 3-zone dry/wet modular enclosure (${S.modularRef.tasteMassG} g PETG, 0.00 g support, ${S.modularRef.tasteInterferenceMm3} mm³ interference; P1 probe, C1 capsule, G1 smell head) — no hardware built or tested.`,
        linkPaper: "docs/research/robot-smell-and-taste",
        linkCad: "CAD_README.md",
        linkModule: "hardware/taste-module",
      },
    },
    stack: {
      heading: "Open stack & interfaces",
      intro:
        "From CAD drawings, MuJoCo Menagerie models, schematic PDFs, 2/11 routed PCB PoCs + 9/11 starter templates, and power budgets down to host-tested firmware, thin Dora/ROS 2 bridges, and pre-built Rust Pilot v0.3.0 binaries.",
      diagramCaption:
        "RWC-H1A system topology (PR-001). Each H-interface carries 15 pogo pins (6 power, 9 signal, single-wire 1 Mbps half-duplex TTL servo bus), 4 magnet pairs, and a 304 stainless mechanical latch.",
      copyLabel: "Copy",
      copiedLabel: "Copied",
      inspectLabel: "Inspect",
      layers: [
        {
          name: "Mechanical, CAD & MuJoCo Menagerie",
          path: "hardware/humanoid-a/",
          license: "CERN-OHL-W-2.0",
          description: `${S.printing.drawingPdfCount} PDF drawings, itemized BOM (${formatInt(S.bom.cablesRows)} active cable kinds / ${formatInt(S.bom.cablesPcs)} pcs), JS-001, single-source URDF & MuJoCo Menagerie split (rwc_h1a.xml + scene.xml + scene_tabletop.xml), Stage-0A ¥450 shopping & 10-min brake-test pack (analyze_drop_test.py), ${S.optionKits.k2Code} arm zeroing jig (0.00 g support, ${S.optionKits.k2RssDeg}° RSS), 4-quadrant bumper-ring/, and CONVENTIONS-001.`,
          href: H1A_HARDWARE_URL,
          secondaryLinks: [
            { label: "URDF / Menagerie", href: H1A_DESCRIPTION_URL },
            { label: "Stage-0A pack", href: H1A_STAGE0A_PACK_URL },
            { label: "CONVENTIONS-001", href: H1A_CONVENTIONS_URL },
          ],
        },
        {
          name: `Electronics (${S.electronics.schematicPdfCount} PDFs · ${S.electronics.routedPcbPocCount} PoCs · ${S.electronics.unroutedPcbTemplatesCount} PCBs)`,
          path: "hardware/humanoid-a/electronics/",
          license: "CERN-OHL-W-2.0 / CC BY-SA 4.0",
          description: `All ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} custom boards across ${S.electronics.kicadProjectsCount} KiCad ${S.electronics.kicadVersion} ERC-clean projects (${formatInt(S.electronics.kicadComponentsCount)} components, ${formatInt(S.electronics.kicadNetsCount)} nets, 0 errors/warnings, 0 TBD-PINOUT) with ${S.electronics.schematicPdfCount}/${S.electronics.schematicPdfCount} clickable schematic PDFs, ${S.electronics.routedPcbPocCount}/${S.electronics.pcbFilesTotal} (passive-id-board + port-board-a) DRC=0e/0w/0u routed PoCs (UNFABRICATED PROTOTYPE — 0 Gerbers/PnP), ${S.electronics.unroutedPcbTemplatesCount}/${S.electronics.pcbFilesTotal} unrouted starter mechanical .kicad_pcb templates, DFM-READINESS-001, and HARNESS-001.`,
          href: H1A_ELECTRONICS_URL,
          secondaryLinks: [
            { label: "passive-id-board", href: H1A_PASSIVE_ID_BOARD_URL },
            { label: "port-board-a", href: H1A_PORT_BOARD_A_URL },
            { label: "DFM-READINESS-001", href: H1A_DFM_READINESS_URL },
          ],
        },
        {
          name: "Safety, power & trade-offs",
          path: "POWER-001 / SENSE-001 / TRADEOFF-001",
          license: "CC BY 4.0 / CERN-OHL-W-2.0",
          description: `RWC-H1A-POWER-001 (${S.electronics.recommendedBatterySpec} ${S.electronics.recommendedBatteryVoltageV} V / ${S.electronics.recommendedBatteryCapacityAh} Ah / ${S.electronics.recommendedBatteryEnergyWh} Wh; calc. ${S.electronics.runtimeIdleH} h idle / ${S.electronics.runtimeCruiseH} h cruise / ${S.electronics.runtimeActiveH} h dual-arm; 15 A / 25 A cap), 3-layer perception (guard-board RP2040, 12× VL53L5CX, 8× VL53L4CD, 4× NC bumper) + dual-path E-STOP, and arm-drop / payload calculators.`,
          href: H1A_POWER_URL,
          secondaryLinks: [
            { label: "SENSE-001", href: H1A_SENSE_URL },
            { label: "TRADEOFF-001", href: H1A_TRADEOFF_URL },
          ],
        },
        {
          name: "4-port interface, protocol & 1U modules",
          path: "RWC-H1A-PR-001 / modules/",
          license: "Apache-2.0 / CERN-OHL-W-2.0",
          description: `${S.electronics.coreBoardPorts} load-bearing H-interface ports on Core Board H plus ${S.electronics.wristSubPorts} wrist sub-ports (${S.electronics.hInterfaceContacts}-contact pogo, 1 Mbps TTL bus, DS28E07 ID, debounce → ID → 5 V → 12 V sequencing), alongside the v2 1U module template and two reference modules: env-sense-1u (${S.modularRef.envSenseCode}, ${S.modularRef.envSenseMassG} g, ${formatRmb(S.modularRef.envSenseBomRmb)}, KiCad 10 ERC/DRC PoC) and tof-prox-1u (${S.modularRef.tofProxCode}, VL53L4CD, ${S.modularRef.tofProxMassG} g, ${formatRmb(S.modularRef.tofProxBomRmb)}, ${S.modularRef.tofProxEepromBytes} B IRQ).`,
          href: H1A_PROTOCOL_URL,
          secondaryLinks: [
            { label: "env-sense-1u", href: ENV_SENSE_1U_URL },
            { label: "tof-prox-1u", href: TOF_PROX_1U_URL },
            { label: "taste-module CAD", href: TASTE_CAD_README_URL },
          ],
        },
        {
          name: `Firmware (${S.software.firmwareSuitesCount} host-tested suites)`,
          path: "software/humanoid-a/firmware/",
          license: "Apache-2.0",
          description: `C++17 reference firmware for h-core (ESP32-S3, incl. 15 A / 25 A POWER-001 current guard), head-display (${S.electronics.faceDisplay}, ${S.software.expressionsCount} expressions), hand-v1 (STM32G030 suction hand), and guard-board (RP2040 perception), plus live Rust × C++ core_host E2E CI. Host-compiled tests only; untested on real MCUs.`,
          href: H1A_FIRMWARE_URL,
        },
        {
          name: "Host, CLI, MCP, bridges & sim-envs (Python)",
          path: "software/{humanoid-a,bridges,sim-envs}/",
          license: "Apache-2.0",
          description: `Stdlib Python rwc-robotd (Python ${S.software.daemonPythonMin}+), CLI & rwc-mcp (Python ${S.software.cliPythonMin}+), ${S.software.manualsCount} manuals, standalone zero-bloat dora-rs + ROS 2 thin UDP bridges (software/bridges), and LeRobot / MuJoCo Menagerie / Genesis v1.7 sim-env adapter (software/sim-envs/rwc_h1a_env). Host sim / loopback only.`,
          href: H1A_HOST_URL,
          secondaryLinks: [
            { label: "software/bridges", href: SOFTWARE_BRIDGES_URL },
            { label: "sim-envs/rwc_h1a_env", href: SIM_ENVS_URL },
          ],
          showCommand: true,
        },
        {
          name: "Physical-Organ Compiler & Evolution Loop",
          path: "hardware/organ-compiler/ · software/organ-loop/",
          license: "CERN-OHL-W-2.0 / Apache-2.0",
          description: `Pure-3DP zero-magnet smooth sculptural SO-101/STS3215 capsule wrist dock (${S.organEvolution.wristDockMassG.toFixed(2)} g, ${S.organEvolution.dovetailAngleDeg}° dovetail + flush XY snap latch, eliminating 16 CFR Part 1262 magnet hazard), ${S.organEvolution.fitCouponMassG.toFixed(2)} g fit coupon, ${S.organEvolution.primitivesCount} smooth primitives, Gen 1 (${S.organEvolution.gen1ClawMassG.toFixed(2)} g) -> Gen 2 (${S.organEvolution.gen2ClawMassG.toFixed(2)} g / ${S.organEvolution.gen2ClawMinutes} min, ${S.organEvolution.gen2WrapDeg}° scalloped crescent) can claws (0.00 g support, 0.000000 mm³ interference, ${S.organEvolution.glbSizeKb} KB .glb), A4 ArUco mat, pure-stdlib rwc-print MCP (unbypassable bed_cleared_confirmed & <= ${S.organEvolution.printMaxMassG} g / <= ${S.organEvolution.printMaxMinutes} min gate), and ${S.organEvolution.failureModesCount}-mode failure-to-Gen2 evolution. Offline-verified only; zero physical prints or grasps yet.`,
          href: ORGAN_COMPILER_URL,
          secondaryLinks: [
            { label: "software/organ-loop", href: ORGAN_LOOP_URL },
            { label: "RWC-ID-CMF-001", href: ID_CMF_SPEC_URL },
            { label: `${S.organEvolution.glbSizeKb} KB .glb`, href: ORGAN_COMPILER_GLB_URL },
          ],
        },
        {
          name: "Rust Pilot (rwc-pilot)",
          path: "software/rust-pilot/",
          license: "Apache-2.0",
          description: `Pure-Rust stack (#![forbid(unsafe_code)], 0 non-test .unwrap()/panic!(), ${S.software.rustPilotUnitTestsDefault} default / ${S.software.rustPilotUnitTests} serial unit tests; main ${S.software.rustPilotMainHeadlessSerialMiB} / ${S.software.rustPilotMainGuiSerialMiB} MiB macOS arm64 w/ serial): published ${S.software.rustPilotReleaseTag} 4-platform archives were compiled without --features serial; main closes all 3 audit defects with isolated ${S.software.rustPilotSo101McpTools}-tool --profile so101 MCP, rate-limited FeetechLiveController (<= 16 deg/s) + rwc.organ_trial.v1, and 4-platform --features serial builds — verified on virtual Feetech bus & PTY loopback only (physical desk servo field test pending), alongside 15 A / 25 A guard, UDP/JSON bridge, OpenPI π0/π0.5 WS, MCAP v0 + Foxglove WS, ControlLease + SafetyRamp + TopologyLock, and LeRobot v3.0/v2.0.`,
          href: RUST_PILOT_URL,
          secondaryLinks: [
            { label: S.software.rustPilotReleaseTag, href: RUST_PILOT_RELEASE_V030_URL },
            { label: "plugins/antigravity", href: ANTIGRAVITY_PLUGIN_URL },
          ],
        },
        {
          name: "Multi-licensing",
          path: "LICENSING.md",
          license: "Open source",
          description: `Software: Apache-2.0. Hardware & CAD scripts (hardware/, incl. RWC_Passive_ID.kicad_sym): CERN-OHL-W-2.0. Specs (docs/specs/) & smell/taste paper text/figures: CC BY 4.0. Exceptions: ${S.electronics.ccBySaH1aSymLibs} H1A .kicad_sym libraries, RWC_Core.kicad_sym, and rwc-module-standard-v1.md are CC BY-SA 4.0; vendored site fonts are SIL OFL 1.1; earlier releases remain MIT.`,
          href: LICENSING_URL,
        },
      ],
      licenseFootnote: "Files carrying their own license notice follow that notice; third-party files keep their own licenses.",
    },
    status: {
      heading: "Engineering status",
      bannerTitle: "Actively developed (design stage) — no physical prototype or fabricated PCBs yet",
      bannerBody: `RealWorldClaw is actively developed in the open and welcomes external builders to print, prototype, and contribute the first real bench measurements. Everything here is still a design draft: zero physical hardware has been printed, built, or bench-tested, zero PCBs have been fabricated or energized (${S.electronics.routedPcbPocCount}/${S.electronics.pcbFilesTotal} passive-id-board + port-board-a are DRC-clean routed PoCs with 0 Gerbers/PnP; ${S.electronics.unroutedPcbTemplatesCount}/${S.electronics.pcbFilesTotal} .kicad_pcb files are unrouted mechanical starter templates only), and nothing is safety-certified (not CE, FCC, CCC, or ISO collaborative). Do not order the full ~${S.printing.printHours} h kit directly — start with the 3 low-cost prototyping ramps below. Provided “AS IS”; use at your own risk.`,
      docsHeading: "Key engineering ledgers",
      docs: [
        {
          code: "STATUS-001",
          title: "Module maturity & open work",
          summary: "13-subsystem maturity audit (all ≤ Level 2) and cross-document conflicts before routing.",
          href: H1A_STATUS_URL,
        },
        {
          code: "SENSE-001",
          title: "3-layer perception & E-STOP",
          summary: "Obstacle ring, cliff ToF, 4-quadrant bumper, and dual-path wire-break E-STOP design.",
          href: H1A_SENSE_URL,
        },
        {
          code: "TRADEOFF-001",
          title: "Arm drop & payload trade-offs",
          summary: `Calculated ${S.bounds.armDropUnloadedN} N arm-drop brake gate and ${S.bounds.baselineContArmCeilingG} g baseline → A1+A2 payload path.`,
          href: H1A_TRADEOFF_URL,
        },
        {
          code: "POWER-001",
          title: "3S2P 21700 battery & power budget",
          summary: `${S.electronics.recommendedBatteryVoltageV} V / ${S.electronics.recommendedBatteryCapacityAh} Ah / ${S.electronics.recommendedBatteryEnergyWh} Wh pack (${S.electronics.runtimeIdleH} h idle / ${S.electronics.runtimeCruiseH} h cruise / ${S.electronics.runtimeActiveH} h active; 15 A / 25 A cap).`,
          href: H1A_POWER_URL,
        },
        {
          code: "STAGE-0A PACK",
          title: "¥450 shopping & 10-min brake test",
          summary: "Copy-paste procurement pack, BBM brake-test protocol, and analyze_drop_test.py.",
          href: H1A_STAGE0A_PACK_URL,
        },
        {
          code: "CONVENTIONS-001",
          title: "Frames, signs & wire colors",
          summary: "Single-page canonical coordinate frames, joint signs, bus IDs, and harness color spec.",
          href: H1A_CONVENTIONS_URL,
        },
        {
          code: "DFM-READINESS-001",
          title: "Pre-fab DFM & 2/11 PoC audit",
          summary: "10-board MPN/copper/keying checklist + passive-id-board & port-board-a DRC=0 PoCs (0 Gerbers yet).",
          href: H1A_DFM_READINESS_URL,
        },
        {
          code: S.optionKits.k2Code,
          title: "Arm zeroing jig (K2)",
          summary: `Single-piece 0.00 g-support PETG jig (${S.optionKits.k2RssDeg}° RSS) for 0°/90° mechanical zeroing.`,
          href: H1A_CALIB_JIG_URL,
        },
      ],
      availableHeading: "Available in the repo now",
      available: [
        `${S.electronics.kicadProjectsCount}/${S.electronics.kicadProjectsCount} KiCad ${S.electronics.kicadVersion} ERC-clean projects (${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} custom boards incl. guard-board, ${formatInt(S.electronics.kicadComponentsCount)} components, ${formatInt(S.electronics.kicadNetsCount)} nets, 0 errors/warnings, 0 TBD-PINOUT), ${S.electronics.schematicPdfCount}/${S.electronics.schematicPdfCount} schematic PDFs, ${S.electronics.routedPcbPocCount}/${S.electronics.pcbFilesTotal} (passive-id-board + port-board-a) DRC=0e/0w/0u routed PoCs (unfabricated, 0 Gerbers/PnP), ${S.electronics.unroutedPcbTemplatesCount}/${S.electronics.pcbFilesTotal} unrouted starter mechanical .kicad_pcb templates, DFM-READINESS-001, and HARNESS-001.`,
        `Published 4-platform ${S.software.rustPilotReleaseTag} archives (${S.software.rustPilotHeadlessMiB} / ${S.software.rustPilotGuiMiB} MiB, compiled without --features serial) plus main closing all 3 audit defects (${S.software.rustPilotMainHeadlessSerialMiB} / ${S.software.rustPilotMainGuiSerialMiB} MiB w/ --features serial, isolated ${S.software.rustPilotSo101McpTools}-tool --profile so101 MCP, FeetechLiveController + rwc.organ_trial.v1, ${S.software.rustPilotUnitTestsDefault}/${S.software.rustPilotUnitTests} unit tests, 0 non-test .unwrap()/panic!(), 15 A / 25 A guard), plus hardware/organ-compiler (zero-magnet SO-101 dock, ${S.organEvolution.primitivesCount} primitives, Gen 1 -> Gen 2 claws, A4 ArUco mat), software/organ-loop (safe rwc-print MCP & ${S.organEvolution.failureModesCount}-mode evolution), software/bridges, software/sim-envs/rwc_h1a_env, and stdlib Python rwc_h1a.`,
        `${S.software.firmwareSuitesCount} host-tested C++17 firmware suites (h-core w/ 15 A / 25 A guard, head-display, hand-v1, guard-board) plus live Rust × C++ core_host E2E CI.`,
        `${S.printing.drawingPdfCount} PDF drawings, BOM (${formatInt(S.bom.cablesRows)} active cable kinds / ${formatInt(S.bom.cablesPcs)} pcs), JS-001, MuJoCo Menagerie split (rwc_h1a.xml + scene.xml + scene_tabletop.xml), Stage-0A ¥450 shopping & 10-min brake-test pack (STAGE0A_SHOPPING_AND_TEST_PACK.md + analyze_drop_test.py), RWC-H1A-POWER-001 (${S.electronics.recommendedBatterySpec} ${S.electronics.recommendedBatteryEnergyWh} Wh), ${S.optionKits.k2Code} zeroing jig (0.00 g support, ${S.optionKits.k2RssDeg}° RSS), bumper-ring/, and CONVENTIONS-001.`,
        `STL/DXF files and generator scripts under ${S.releaseTag} (MANIFEST.md), plus SENSE-001, STATUS-001, TRADEOFF-001, BRINGUP-001, one-command scripts/agent_pr_gate.py, plugins/antigravity/, /llms.txt + /llms-full.txt, and ${S.contribute.openAgentTasksCount} scoped open tasks (${S.contribute.offlineTasksCount} offline + ${S.contribute.physicalTasksCount} physical) in AGENT_TASKS.json.`,
        `Swappable face shells (F0–F3), wrist modules (P1, V1, T1), 6 optional printable kits (G1, J1, K1, W-SHIM, M1, 04-505), two 1U magnetic reference modules — env-sense-1u (${S.modularRef.envSenseCode}, ${S.modularRef.envSenseMassG} g, ${formatRmb(S.modularRef.envSenseBomRmb)}, KiCad 10 ERC/DRC PoC) & tof-prox-1u (${S.modularRef.tofProxCode}, VL53L4CD, ${S.modularRef.tofProxMassG} g, ${formatRmb(S.modularRef.tofProxBomRmb)}, ${S.modularRef.tofProxEepromBytes} B IRQ) — and 3D-printable taste-module enclosure (${S.modularRef.tasteMassG} g PETG, 0.00 g support, ${S.modularRef.tasteInterferenceMm3} mm³ interference).`,
      ],
      missingHeading: "Not done yet / open physical risks",
      missing: [
        `Zero physical prototypes or bench tests — no part printed, assembled, weighed, or powered on; passive-id-board & port-board-a (${S.electronics.routedPcbPocCount}/${S.electronics.pcbFilesTotal}) plus env-sense-1u are unfabricated DRC-clean PoCs (0 Gerbers, 0 PnP), and the remaining ${S.electronics.unroutedPcbTemplatesCount}/${S.electronics.pcbFilesTotal} H1A .kicad_pcb files are unrouted mechanical starter templates only (do not manufacture or energize).`,
        `Unpowered arm drop (TRADEOFF-001): power-cut empty-hand drop calculates to ${S.bounds.armDropUnloadedN} N (${S.bounds.armDropLoadedN} N at 300 g, vs ${S.bounds.isoSkullLimitN} N ISO/TS 15066 skull limit) — requires Stage-0A single-servo 12 V brake bench test (B2) or fail-safe electromagnetic brake (B3).`,
        `Continuous arm payload (TRADEOFF-001): baseline all-posture ceiling calculates to ${S.bounds.baselineContArmCeilingG} g (hitting 1.5×/5 s auto-retract across 5/5 postures at 150 g) — adopt the A1+A2 upgrade (0.8 N·m shoulder spring + dual-elbow STS3250, ≤ ${S.bounds.a1a2MaxLoadRatio}×) or downgrade continuous rating to ≤ 40 g.`,
        `Chassis & thermal bounds: unpowered slope roll-away risk > ${S.bounds.slopeRollAwayDeg}° until ST3215 backdrive torque is measured; ${S.bounds.maxThresholdMm} mm max threshold (< ${S.bounds.thresholdRefMm} mm); half-blocked natural convection reaches ${S.bounds.peakConvectionBlockedLowC}–${S.bounds.peakConvectionBlockedHighC} °C (entering PETG Tg ${S.bounds.petgTgRangeC}).`,
        `All 4 firmware suites, Python host, bridges, sim-envs, software/organ-loop, and Rust Pilot (published ${S.software.rustPilotReleaseTag} binaries omit --features serial; main enables --features serial, isolated ${S.software.rustPilotSo101McpTools}-tool SO-101 MCP, and FeetechLiveController) have been verified in host simulation, virtual Feetech bus, PTY loopback, or offline dry-run only — physical desk servo, physical 3D print, and physical arm grasp tests are still pending (hardware ports remain locked without --mode hardware-armed).`,
        `${S.bom.estimatedPct.toFixed(1)}% of the BOM is estimated (excl. NRE, MOQ, shipping, plus unpriced E-STOP button, 4 perception boards, bumper switches, and 3× USB hubs); ${S.bom.hardwarePendingHoleRows} fastener entries (${S.bom.hardwarePendingHolePcs} pcs) await STEP/physical check; no safety certification; all images are CAD renders (PDF drawings take precedence).`,
      ],
      contribute: {
        heading: "Build & contribute — hardware builders & AI agents",
        tag: `${S.contribute.openAgentTasksCount} open tasks · builders welcome`,
        body: "External hardware builders and AI coding agents are both welcome: start physical prototyping today via one of three low-cost entry ramps to contribute the project’s first real bench measurements, or pick an offline task and verify with the diff-aware PR gate.",
        rampsHeading: "3 low-cost physical prototyping ramps",
        ramps: [
          {
            budget: "~¥5–¥15 + 2–10 g PETG",
            title: "Pure-3DP zero-magnet SO-101 dock & claws",
            detail: `Print so101_fit_coupon.stl (${S.organEvolution.fitCouponMassG} g / ${S.organEvolution.fitCouponMinutes} min, 0.00 g support, zero magnets), wrist dock, Gen 1 / Gen 2 claws, and the A4 ArUco mat.`,
            linkLabel: "hardware/organ-compiler",
            href: ORGAN_COMPILER_URL,
          },
          {
            budget: "~¥44–¥68 + 3 g PETG",
            title: "1U magnetic modules (14+ adult bench only)",
            detail: "Print & prototype env-sense-1u (BME688) or tof-prox-1u (VL53L4CD), or derive a new 1U module from _template/ (16 CFR Part 1262 magnet notice).",
            linkLabel: "env-sense-1u / tof-prox-1u",
            href: TOF_PROX_1U_URL,
          },
          {
            budget: "~¥450 + 91 g PETG",
            title: "Stage-0A desk brake bench & fit jigs",
            detail: "Run the 10-min single-joint 12 V brake test (analyze_drop_test.py) plus 04-504/04-505 jigs to submit the first Level 2 -> 3 bench logs.",
            linkLabel: "Stage-0A test pack",
            href: H1A_STAGE0A_PACK_URL,
          },
        ],
        links: [
          { label: "AGENTS.md", href: AGENTS_MD_URL },
          { label: `AGENT_TASKS.json (${S.contribute.openAgentTasksCount} tasks)`, href: AGENT_TASKS_URL },
          { label: "scripts/agent_pr_gate.py", href: AGENT_PR_GATE_URL },
          { label: "hardware/modules/_template/", href: MODULE_TEMPLATE_URL },
          { label: "skills/rwc-contributor/SKILL.md", href: CONTRIBUTOR_SKILL_URL },
          { label: "plugins/antigravity/", href: ANTIGRAVITY_PLUGIN_URL },
          { label: "/llms.txt", href: LLMS_TXT_PATH, internal: true },
          { label: "/llms-full.txt", href: LLMS_FULL_TXT_PATH, internal: true },
        ],
      },
    },
    footer: {
      mission: "Hardware derived by AI.",
      licenses: `Software Apache-2.0 · Hardware CERN-OHL-W-2.0 (incl. RWC_Passive_ID.kicad_sym) · Specs CC BY 4.0 · ${S.electronics.ccBySaH1aSymLibs} H1A + RWC_Core.kicad_sym CC BY-SA 4.0 · Site fonts SIL OFL 1.1`,
      archiveNote:
        "An earlier direction of this project (an open manufacturing network) stays in the repository for the record. Accounts and community features are no longer hosted on this site.",
      cols: {
        repo: "Repository",
        h1a: "RWC-H1A",
        site: "Site",
      },
      links: {
        repo: "GitHub",
        discussions: "Discussions",
        releases: "Releases",
        pilotRelease: S.software.rustPilotReleaseTag,
        agents: "AGENTS.md & PR Gate",
        plugin: "plugins/antigravity",
        licensing: "LICENSING.md",
        hardware: "hardware/humanoid-a",
        electronics: `Electronics (${S.electronics.schematicPdfCount} PDFs · ${S.electronics.routedPcbPocCount} PoCs · ${S.electronics.unroutedPcbTemplatesCount} PCBs)`,
        harness: "HARNESS-001",
        safetyDocs: "POWER / SENSE / STATUS / TRADEOFF",
        stage0: "Stage-0A ¥450 Pack",
        software: "software/humanoid-a",
        rustPilot: "software/rust-pilot",
        organCompiler: "hardware/organ-compiler",
        organLoop: "software/organ-loop",
        bridges: "software/bridges (Dora / ROS 2)",
        protocol: "PR-001 Protocol",
        smellTaste: "1U Modules & Smell/Taste",
        privacy: "Privacy",
        terms: "Terms",
        docs: "Docs",
        llms: "/llms.txt",
        llmsFull: "/llms-full.txt",
      },
    },
  },

  zh: {
    skipToContent: "跳到正文",
    navAria: "主导航",
    langAria: "切换语言",
    nav: {
      h1a: "RWC-H1A",
      modules: "模块与套件",
      pilot: "零硬件上手",
      executionApi: "执行 API",
      stack: "开放架构",
      status: "当前状态",
      github: "GitHub",
    },
    hero: {
      eyebrow: "RWC · 精密开放硬件实验室",
      headlineLines: ["由 AI 自主衍生的", "物理形态"],
      lead: "以 AI 为大脑，以桌面 3D\u00A0打\u2060印与开放磁吸接口为骨骼与神经，让机器人的形态不再被工厂模具写死，而是随智能持续演化。",
      leadTail: "首个整机衍生方案：RWC-H1A 轮式人形。",
      ctaGithub: "访问 GitHub 仓库",
      ctaExplore: "查看 RWC-H1A",
      ctaDiscussions: "参与讨论",
      statusPill: "持续演进中 · 设计阶段 · 尚无实物样机",
      statusNote: "开放硬件设计稿：尚无实物样机与制板，欢迎外部硬件玩家打样实测。",
      plateSwitchAria: "首屏主视觉切换",
      plates: [
        {
          id: "workbench",
          src: "/images/rwc/rwc-hero-workbench.webp",
          tabLabel: "01 精密工作台",
          badge: "品牌视觉 · 概念工作台",
          label: "RWC 精密工作台",
          note: "模块化关节 · 概念视觉",
          alt: "RealWorldClaw 碳纤维纹理制造工作台概念视觉：排列整齐的哑光白 3D 打印模块关节、拉丝不锈钢游标卡尺与阳极氧化安全橙定位销",
          objectPosition: "object-center",
        },
        {
          id: "h1a",
          src: "/h1a/a_00_hero.jpg",
          tabLabel: "02 RWC-H1A 整机",
          badge: `${S.model} · CAD 渲染图`,
          label: S.model,
          note: "轮式人形 · CAD 渲染图",
          alt: "RWC-H1A 轮式人形机器人斜前视三维渲染图",
          objectPosition: "object-[50%_52%]",
        },
      ],
      plateLabel: S.model,
      plateNote: "轮式人形 · CAD 渲染图",
      heroAlt: "RWC-H1A 轮式人形机器人斜前视三维渲染图",
      ledger: [
        {
          label: "整机高度",
          value: `${S.dimensionsMm.height} mm`,
          note: `宽 × 深 ${S.dimensionsMm.width} × ${S.dimensionsMm.depth} mm`,
        },
        {
          label: "估算质量",
          value: `约 ${S.mass.totalKgRounded.toFixed(1)} kg`,
          note: `计算值 ${formatInt(S.mass.totalG)} g`,
        },
        {
          label: "执行器",
          value: `${S.kinematics.totalServos} 只舵机`,
          note: `双臂 ${S.kinematics.armCount}×${S.kinematics.armDofPerSide} · ${S.kinematics.gripperServos} 夹爪 · 颈 ${S.kinematics.neckDof} · ${S.kinematics.omniWheels} 轮`,
        },
        {
          label: "边际 BOM 估价",
          value: formatRmb(S.bom.totalRmb),
          note: "不含 NRE、急停与感知板",
        },
      ],
    },
    showcase: {
      heading: "RWC-H1A",
      intro:
        "基于共享 H1 模块核心打造的轮式人形 A 版设计，外覆可 3D 打印的骨架外壳。6 个带机械锁板的磁吸 H 型接口连接头部、双臂、腕部末端与四轮全向底盘。",
      tablistAria: "RWC-H1A 渲染视角切换",
      prevAria: "上一个视角",
      nextAria: "下一个视角",
      renderDisclaimer:
        "整机与底盘渲染图已更新为加宽后的双 6806-2RS 轮舱（轮心半径 +19 mm）；上半身、头部、面部与手部视图仅展示对应局部组件。均为 CAD 渲染图，非实物照片；以工程图 PDF 为准。",
      downloadHeading: "源文件",
      downloadRelease: `STL/DXF 与生成脚本（${S.releaseTag}）`,
      downloadDrawings: `查看 ${S.printing.drawingPdfCount} 张工程图 PDF`,
      downloadElectronics: `电路板（${S.electronics.schematicPdfCount} PDF · ${S.electronics.routedPcbPocCount} PoC · ${S.electronics.unroutedPcbTemplatesCount} 板框）`,
      downloadHarness: "针到针线束表（HARNESS-001）",
      downloadManifest: "发布清单（MANIFEST.md）",
      specsHeading: "核心规格",
      specsQualifier: "全部为估算 / 计算值 · 未经真机测试",
      specsFootnote:
        "H1A 整机结构件按桌面 FDM 打印 PETG 与 TPU 95A 设计（早期 v2 小接口标准面向 0.4 mm 喷嘴 PLA/PETG）。数值直接取自 bom-summary.json、calc-results.json、TRADEOFF-001 与 POWER-001。",
      specs: [
        {
          label: "外形尺寸（高×宽×深）",
          value: `${S.dimensionsMm.height} × ${S.dimensionsMm.width} × ${S.dimensionsMm.depth} mm`,
          detail: `最低离地间隙 ${S.dimensionsMm.minGroundClearance} mm`,
        },
        {
          label: "估算质量",
          value: `约 ${S.mass.totalKgRounded.toFixed(1)} kg（${formatInt(S.mass.totalG)} g）`,
          detail: `打印件净重 ${S.mass.printedNetKg} kg · 计算值，未称重`,
        },
        {
          label: "自由度与舵机",
          value: `${S.kinematics.totalServos} 只总线舵机`,
          detail: `双臂 ${S.kinematics.armCount}×${S.kinematics.armDofPerSide} 自由度、夹爪 ${S.kinematics.gripperServos}、颈部 ${S.kinematics.neckDof}、全向轮 ${S.kinematics.omniWheels}`,
        },
        {
          label: "默认舵机配置",
          value: `S1 ${S.kinematics.defaultShoulderPitchServo} · S3 ${S.kinematics.defaultStandardServo}`,
          detail: `${S.kinematics.defaultShoulderPitchServo} ×${S.kinematics.defaultShoulderPitchCount} + ${S.kinematics.defaultStandardServo} ×${S.kinematics.defaultStandardServoCount}（12 V 总线）`,
        },
        {
          label: "可选双 S3 升级",
          value: `约 ${formatRmb(S.bom.dualS3UpgradeTotalRmb)}`,
          detail: `双肘 S3 换 ${S.kinematics.defaultShoulderPitchServo} 约增 ${formatRmb(S.bom.dualS3UpgradeDeltaRmb)}（配 A1 弹簧约增 ${formatRmb(S.bom.a1a2UpgradeDeltaRmb)}）`,
        },
        {
          label: "单台边际 BOM 估价",
          value: formatRmb(S.bom.totalRmb),
          detail: `页价 ${S.bom.pagePricedPct.toFixed(1)}% / 估价 ${S.bom.estimatedPct.toFixed(1)}% · 不含 NRE、急停与感知板`,
        },
        {
          label: "单臂持续载荷（计算）",
          value: `基线 ${S.kinematics.payloadBaselineContG} g / A1+A2 ${S.kinematics.payloadContinuousG} g`,
          detail: `基线持 ${S.kinematics.payloadContinuousG} g 触发 1.5×/5 s 保护；短时 ${S.kinematics.payloadShortDurationG} g（TRADEOFF-001）`,
        },
        {
          label: "3D 打印量（切片估）",
          value: `${S.printing.totalPrintedPcs} 件 · 约 ${S.printing.printHours} h`,
          detail: `PETG ${S.printing.petgKg} kg + TPU 95A ${S.printing.tpuKg} kg · 建议 ≥ ${S.dimensionsMm.recommendedBedMm} mm 热床`,
        },
        {
          label: "计算与供电",
          value: `树莓派 5（4 GB）`,
          detail: `${S.electronics.coreMcu} 核心板 · POWER-001 推荐 ${S.electronics.recommendedBatterySpec}（${S.electronics.recommendedBatteryVoltageV} V / ${S.electronics.recommendedBatteryCapacityAh} Ah / ${S.electronics.recommendedBatteryEnergyWh} Wh；待机 ${S.electronics.runtimeIdleH} / 巡航 ${S.electronics.runtimeCruiseH} / 双臂 ${S.electronics.runtimeActiveH} h 估）`,
        },
        {
          label: "静态倾覆角（计算）",
          value: `四点 ${S.stability.fourPointRestDeg}° / 最小 ${S.stability.threePointMinHeroDeg}°`,
          detail: `待机四点 ${S.stability.criticalDecelFourPtRestMs2} · 三点 ${S.stability.threePointRestDeg}°（${S.stability.criticalDecelThreePtRestMs2}）· 展示 ${S.stability.criticalDecelThreePtHeroMs2} m/s²`,
        },
      ],
      views: [
        {
          id: "hero",
          src: "/h1a/a_00_hero.jpg",
          label: "总览",
          title: "整机装配 · 展示姿态",
          alt: "RWC-H1A 整机展示姿态渲染图",
          caption: "标配 F0 标准面罩、双 P1 平行夹爪与四轮 X 形全向底盘。",
          notes: [
            "骨白色 PETG 镂空骨架外壳，内挂两根 2020 黑色阳极氧化铝型材导轨。",
            "青绿色滑扣标记所有可快拆 H 型承力接口位置。",
            "前胸 1.0 mm 烟色 PC 窗保护内部计算与主控舱。",
          ],
        },
        {
          id: "front34",
          src: "/h1a/a_01_front34.jpg",
          label: "前斜 3/4",
          title: "前斜四分之三视角",
          alt: "RWC-H1A 前斜四分之三渲染图",
          caption: "双肩采用同一口位编码，左右五自由度机械臂可互换。",
          notes: [
            "肩俯仰 S1 默认 STS3250（峰值 50 kg·cm），S2–S5 使用 ST3215（30 kg·cm）。",
            "每只腕部内置 H 型子口及一颗 OV2735 2MP USB 摄像头。",
            "标配 P1 平行夹爪带 RWC-FT1 无工具快换硬指尖。",
          ],
        },
        {
          id: "rear34",
          src: "/h1a/a_02_rear34.jpg",
          label: "后斜 3/4",
          title: "背部脊条、急停与电池舱",
          alt: "RWC-H1A 后斜渲染图，可见红色急停按钮与背部电池抽屉",
          caption: "安全切断与能源维护入口集中布置在背部脊条。",
          notes: [
            "顶部双常闭 22 mm 自锁急停按钮，通过两条独立硬件路径切断整机 12 V 供电。",
            `下方可抽拉电池舱适配 POWER-001 推荐 ${S.electronics.recommendedBatterySpec} 电池组（${S.electronics.recommendedBatteryVoltageV} V / ${S.electronics.recommendedBatteryEnergyWh} Wh）与 DC5521 充电座。`,
            "电源键旁设有物理确认键，用于配对窗口开启与待办人工确认。",
          ],
        },
        {
          id: "upper",
          src: "/h1a/a_08_upper34.jpg",
          label: "上半身",
          title: "躯干外骨与双臂细节",
          alt: "RWC-H1A 上半身特写渲染图",
          caption: "展示胸框、锁骨拱梁与腕部 P1 夹爪结构。",
          notes: [
            "胸腔内置树莓派 5（4 GB）与四口核心板 H 版。",
            "颈、肩、腕 H 型接口由 304 不锈钢锁板承重，磁铁仅辅助对准。",
            "P1 夹爪开口 0–56 mm，每只内置 2 kg 称重传感器。",
          ],
        },
        {
          id: "base",
          src: "/h1a/a_05_base34.jpg",
          label: "底盘",
          title: "四轮全向底盘与腰椎柱",
          alt: "RWC-H1A 四轮全向底盘渲染图",
          caption:
            "四只 Φ100 mm 双排全向轮配合 TPU 95A 柔性侧环梁直杆，已体现加宽后的双 6806-2RS 轮舱（轮心半径 +19 mm）。CAD 渲染图；以工程图 PDF 为准。",
          notes: [
            "后摆梁可转 ±2° 保持接地，TPU 95A 直杆弯曲吸收形变。",
            "150 mm 2020 铝型材腰椎芯顶部集成中央腰口 H 型接口。",
            "底盘小板提供 4 路并联总线口，四只轮舵机各自独立引线。",
          ],
        },
        {
          id: "head",
          src: "/h1a/a_10_head34.jpg",
          label: "头部",
          title: "二自由度头部与可换前壳",
          alt: "RWC-H1A 头部特写渲染图",
          caption: "四种面部前壳共用同一套后壳、内框、屏幕、摄像头与声卡。",
          notes: [
            "颈部二自由度：偏航 ±90°、俯仰 ±35°，接核心板 0 号口。",
            "2.8 英寸 ESP32-S3 屏（逻辑 320×240 横屏），外覆冷弯 0.5 mm 烟色 PC 面罩。",
            "拧下下巴 2 颗 M3 螺钉即可换面，无需拆动内部电子件。",
          ],
        },
      ],
    },
    modules: {
      heading: "可换模块与选配套件",
      intro:
        "同一套开放核心兼容 4 种可换面部前壳、多种磁吸腕部末端与低成本打印附件。所有选配套件均不计入整机 BOM 合计。",
      facesHeading: "可换面部（F0–F3）",
      facesNote: "拆装 2 颗 M3 螺钉即可更换，换后执行 rwc face-type 切换屏幕安全区排版。",
      facesCaption: "从左至右：F3 开放面、F2 隐私面、F1 全屏面、F0 标准面。",
      facesAlt: "四种 RWC-H1A 可换面部前壳并排展示：从左至右为 F3、F2、F1、F0",
      faces: [
        {
          code: "F0",
          name: "标准面",
          cost: "整机标配",
          summary: "0.5 mm 烟色 PC 窄带面罩；屏幕仅支持文字安全区。",
        },
        {
          code: "F1",
          name: "全屏面",
          cost: `估 ${formatRmb(S.optionKits.f1Rmb, 1)}`,
          summary: `中央大窗面罩，支持文字与配对二维码（打印约 ${S.optionKits.f1Hours} h）。`,
        },
        {
          code: "F2",
          name: "隐私面",
          cost: `估 ${formatRmb(S.optionKits.f2Rmb, 1)}`,
          summary: `F0 面罩加摄像头前上下手动遮挡眼睑（打印约 ${S.optionKits.f2Hours} h）。`,
        },
        {
          code: "F3",
          name: "开放面",
          cost: `估 ${formatRmb(S.optionKits.f3Rmb, 1)}`,
          summary: `无面罩开发用壳体，屏幕与镜头全开放（打印约 ${S.optionKits.f3Hours} h）。`,
        },
      ],
      handsHeading: "可换手与腕部工具",
      handsNote: "插上磁吸机械锁腕口后，核心板读取 1-Wire DS28E07 芯片自动识别并校验上电。",
      handsCaption: "从左至右：P1 硬指尖、P1 软指尖、V1 吸盘手、T1 触控笔。",
      handsAlt: "四种 RWC-H1A 可换手部末端：P1 硬指、P1 软指、V1 吸盘手、T1 触控笔",
      hands: [
        {
          code: "P1",
          name: "平行夹爪（硬指）",
          cost: "整机标配 ×2",
          summary: "开口 0–56 mm，TCP 108.5 mm，核心上限 20 N；配 RWC-FT1 快换指尖口。",
        },
        {
          code: "P1-S",
          name: "软指尖套件",
          cost: `估 ${formatRmb(S.optionKits.softFingertipsRmb, 1)} / 只`,
          summary: "TPU 95A 柔性指尖，TCP 120.0 mm；固件与上位机封顶 8 N。",
        },
        {
          code: "V1",
          name: "吸盘手",
          cost: `估 ${formatRmb(S.optionKits.v1Rmb, 1)}`,
          summary: `智能 I²C 模块（含主机测通 STM32G030 参考固件），−40 kPa，Φ30 mm 吸盘（约 ${S.optionKits.v1Hours} h）。`,
        },
        {
          code: "T1",
          name: "触控笔",
          cost: `估 ${formatRmb(S.optionKits.t1Rmb, 1)}`,
          summary: `无源弹簧导电笔头，行程 6 mm，按压 1–3 N（打印约 ${S.optionKits.t1Hours} h）。`,
        },
      ],
      comboCaption: "混装示例：F1 全屏面 + 右手 P1 夹爪 + 左手 V1 吸盘手。",
      comboAlt: "RWC-H1A 混装配置渲染图：F1 全屏面、右手 P1 夹爪、左手 V1 吸盘手",
      comboNote: "左右腕口完全对称，可自由混装不同末端；插拔校验完成后，agent 可用工具列表会自动同步更新。",
      kitsHeading: "选配打印套件",
      kitsQualifier: "不计入整机 BOM · 尚未打样实测 · 估价",
      kits: [
        {
          code: "G1",
          name: "1/4″-20 通用腕座",
          description:
            "无源相机/传感器安装座（RWC-TOOL-G1），采用标准 1/4″-20 相机螺钉，支持可选腕口 USB 2.0 透传（不含外接相机与数据线）。",
          metrics: [
            { label: "估算成本", value: formatRmb(S.optionKits.g1Rmb, 1) },
            { label: "载荷（持续 / 短时）", value: `≤ ${S.optionKits.g1PayloadContG} g / ${S.optionKits.g1PayloadShortG} g` },
            { label: "打印 / TCP", value: `${S.optionKits.g1Hours} h · ${S.optionKits.g1TcpMm.toFixed(1)} mm` },
          ],
        },
        {
          code: "J1",
          name: "P1 拔指夹具",
          description:
            "一体打印的辅助拆指工具，用于平顺拔出 RWC-FT1 硬指尖、避免撬伤卡扣臂。PETG 零支撑打印，零紧固件。",
          metrics: [
            { label: "估算成本", value: formatRmb(S.optionKits.j1Rmb, 1) },
            { label: "单件重量", value: `${S.optionKits.j1MassG} g PETG` },
            { label: "打印时长", value: `${S.optionKits.j1Hours} h · 0 紧固件` },
          ],
        },
        {
          code: "K1",
          name: "打印校准套件",
          description: "3 件套首打测试件：6806 轴承配合规、热熔螺母与底孔试片、RWC-FT1 指尖口测试座。零紧固件、零支撑。",
          metrics: [
            { label: "估算成本", value: formatRmb(S.optionKits.k1Rmb, 1) },
            { label: "重量 / 时长", value: `${S.optionKits.k1MassG} g · ${S.optionKits.k1Hours} h` },
            { label: "支撑增量", value: "0 g" },
          ],
        },
        {
          code: "W-SHIM",
          name: "全向轮宽垫片组",
          description: `共 ${S.optionKits.wShimSizesCount} 种厚度，覆盖 ${S.optionKits.wShimWheelRangeMm} 全向轮。先购 1 只实物轮实测宽与孔距，仅打印匹配的单种 ×${S.optionKits.wShimPrintQty}。`,
          metrics: [
            { label: "估算成本", value: `${formatRmb(S.optionKits.wShimMinRmb, 1)}–${formatRmb(S.optionKits.wShimMaxRmb, 1)}` },
            { label: "适配范围", value: `${S.optionKits.wShimWheelRangeMm} · ${S.optionKits.wShimSizesCount} 种` },
            { label: "打印数量", value: `单选 1 种 ×${S.optionKits.wShimPrintQty}` },
          ],
        },
        {
          code: "M1",
          name: "抬升维护支架",
          description: `×${S.optionKits.m1Qty} 零支撑 PETG 支座，用于静态桌面调试（如 rwc base-test --wheels-lifted）。4 件可 2×2 排入 220 mm 热床，零紧固件。`,
          metrics: [
            { label: "估算成本", value: formatRmb(S.optionKits.m1Rmb, 1) },
            { label: "重量 / 时长", value: `${S.optionKits.m1MassG} g · ${S.optionKits.m1Hours} h` },
            { label: "抬高（0° / ±2°）", value: `${S.optionKits.m1StaticLiftMm} / ≥ ${S.optionKits.m1RockMinLiftMm} mm` },
          ],
        },
        {
          code: S.optionKits.k2Code,
          name: "手臂机械归零夹具（K2）",
          description: "一体零支撑 PETG 定位托架，配 Φ4 mm 圆柱销将肩（S1/S2）与肘（S3）硬锁至 0.0° 并提供 +90.0° 屈肘复核肩台，替代 ±5°–10° 肉眼对零。尚未打样。",
          metrics: [
            { label: "支撑增量", value: "0.00 g" },
            { label: "重量 / 时长", value: `${S.optionKits.k2MassG} g · ${S.optionKits.k2Hours} h` },
            { label: "计算 RSS 误差", value: `${S.optionKits.k2RssDeg}°（< 0.5°）` },
          ],
        },
      ],
      pluginHeading: "磁吸外挂参考模块",
      pluginQualifier: `8 触点 v2.0 草案 · 仅限 14+ 成人工程台架（16 CFR Part 1262：约 ${S.organEvolution.magnetFluxIndexKg2Mm2} vs ${S.organEvolution.cpscLimitKg2Mm2} kG²·mm² 限值）· 尚未打样`,
      plugins: [
        {
          code: S.modularRef.envSenseCode,
          name: "1U 环境与气体传感（env-sense-1u）",
          description:
            "首个按 _template/ 构建的 1U 磁吸模块：Bosch BME688（温湿压 + 气体）、KiCad 10 ERC 0e/0w + 2 层 DRC 0e/0w/0u 未制板 PoC、96 B EEPROM 校验通过。",
          metrics: [
            { label: "外壳（0 g 支撑）", value: `${S.modularRef.envSenseMassG} g` },
            { label: "估算 BOM", value: formatRmb(S.modularRef.envSenseBomRmb) },
            { label: "EEPROM", value: `${S.modularRef.envSenseEepromBytes} B` },
          ],
          links: [
            { label: "env-sense-1u/", href: ENV_SENSE_1U_URL },
            { label: "_template/", href: MODULE_TEMPLATE_URL },
          ],
        },
        {
          code: S.modularRef.tofProxCode,
          name: "1U ToF 近距传感（tof-prox-1u）",
          description:
            "第二款 1U 参考模块：ST VL53L4CD 短距 ToF（I2C 0x29、41.5° 无遮挡光学窗）、96 B EEPROM（AUX1 IRQ）与 0.000 mm³ 3D 干涉校验。尚未打样。",
          metrics: [
            { label: "外壳（0 g 支撑）", value: `${S.modularRef.tofProxMassG} g` },
            { label: "估算 BOM", value: formatRmb(S.modularRef.tofProxBomRmb) },
            { label: "EEPROM", value: `${S.modularRef.tofProxEepromBytes} B IRQ` },
          ],
          links: [
            { label: "tof-prox-1u/", href: TOF_PROX_1U_URL },
            { label: "_template/", href: MODULE_TEMPLATE_URL },
          ],
        },
        {
          code: S.modularRef.tasteCode,
          name: "可 3D 打印嗅味觉三舱外壳",
          description:
            "两件式零支撑 PETG 外壳，全高隔板分离 8 触点磁吸干燥电路舱、BME688 嗅觉气舱与 4.75 mL 湿区探头接液槽。尚未打印或防水实测。",
          metrics: [
            { label: "PETG（0 g 支撑）", value: `${S.modularRef.tasteMassG} g` },
            { label: "布尔干涉", value: `${S.modularRef.tasteInterferenceMm3} mm³` },
            { label: "热床", value: "220×220" },
          ],
          links: [
            { label: "CAD_README.md", href: TASTE_CAD_README_URL },
            { label: "论文草案", href: SMELL_TASTE_RESEARCH_URL },
          ],
        },
      ],
      legacy: {
        heading: "早期 v2 三口核心板（A 版草案）",
        tag: "非 H1A 四口核心板",
        body: `对应早期 ${S.electronics.v2InterfaceContacts} 触点 v2 小模块标准的 KiCad 10 原理图（5 页）、ERC 报告、BOM 及 ${S.electronics.v2CoreBoardSizeMm} mm 未布线摆放预览（P1–P3 三口）。未布线、无 Gerber，且与 RWC-H1A 的 ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项自研电路板为不同设计（后者含 ${S.electronics.kicadProjectsCount}/${S.electronics.kicadProjectsCount} 个过 ERC 原理图、${S.electronics.routedPcbPocCount}/${S.electronics.pcbFilesTotal} 份未制板布线 PoC 与 ${S.electronics.unroutedPcbTemplatesCount}/${S.electronics.pcbFilesTotal} 份未布线起手板框模板）。`,
        captureNote:
          "仓库同时保留早期单臂“采集核心”软件草案（采集期规则质检、导出 LeRobot v3.0 数据集，仅在仿真下自测）。",
        imageAlt: "早期 v2 三口核心板 A 版 KiCad 未布线摆放预览图",
        imageCaption: "KiCad 未布线摆放预览：USB-C、按键、LED 与 U3 仅显示焊盘。",
        linkBoard: "hardware/core-board",
        linkStandard: "v2 标准草案",
      },
    },
    pilot: {
      heading: "零硬件 30 秒上手",
      intro:
        "直接下载 4 平台预编译包，或从源码 30 秒启动确定性 Rust 控制栈与 AI 物理器官演化闭环；再按风险从低到高逐级推进（¥0 仿真 → 单关节台架 → SO-101 实体验证 → 整机）。",
      cardTitle: "Rust Pilot（rwc-pilot）",
      cardBadge: `${S.software.rustPilotReleaseTag} 与 main · 仅虚拟总线与主机仿真 · Apache-2.0`,
      cardLead: `纯 Rust 确定性控制栈（#![forbid(unsafe_code)]、0 非测试 .unwrap()/panic!()、${S.software.rustPilotUnitTestsDefault} 项默认 / ${S.software.rustPilotUnitTests} 项串口单元测试；main 主干启用 --features serial 后 Apple Silicon 无头 ${S.software.rustPilotMainHeadlessSerialMiB} MiB / GUI ${S.software.rustPilotMainGuiSerialMiB} MiB；已发布 ${S.software.rustPilotReleaseTag} 预编译包为 ${S.software.rustPilotHeadlessMiB} / ${S.software.rustPilotGuiMiB} MiB 且未启用 --features serial）。main 现已闭环修复全部 3 项 v0.3.0 审计缺陷（独立隔离 ${S.software.rustPilotSo101McpTools} 工具 --profile so101 MCP、限速 FeetechLiveController + rwc.organ_trial.v1、4 平台 --features serial 流水线），均在虚拟飞特总线与 PTY 回环下验通，实体桌面舵机实测待开展。`,
      consoleTag: "RWC 控制沙盒",
      commandLabel: "30 秒桌面抓取物理沙箱（零硬件）",
      specs: [
        { label: "内存安全（0 unwrap）", value: "#![forbid(unsafe_code)]" },
        { label: "macOS arm64（main 含串口）", value: `${S.software.rustPilotMainHeadlessSerialMiB} / ${S.software.rustPilotMainGuiSerialMiB} MiB` },
        { label: "单元测试（默认 / 串口）", value: `${S.software.rustPilotUnitTestsDefault} / ${S.software.rustPilotUnitTests} 项通过` },
        { label: "SO-101 MCP / 预发布", value: `${S.software.rustPilotSo101McpTools} 工具 · ${S.software.rustPilotReleaseTag}` },
      ],
      features: [
        {
          title: "独立隔离 --profile so101 与 FeetechLiveController",
          detail:
            "main 主干实现 8 工具 SO-101 MCP 严格隔离（零 H1A 工具泄漏、越权调用返回 -32602）、<= 16 deg/s 限速、夹爪 500/250 保护与 rwc.organ_trial.v1 / 6 维 LeRobot v3 导出；仅在虚拟总线与 PTY 回环验通，实体桌面舵机待测。",
        },
        {
          title: "200 Hz 物理沙箱与 15 A / 25 A 保护",
          detail:
            "执行 --sim-demo-pick（8.0 N 限力），集成 POWER-001 母线电流护栏（15 A 持续热告警 / 25 A 峰值防树莓派 5 掉电）、ControlLease、SafetyRamp、TopologyLock 与 Rust × C++ E2E CI。",
        },
        {
          title: "dora-rs 与 ROS 2 零膨胀 UDP 桥",
          detail:
            "独立轻量化适配层（software/bridges）直连 --bridge-udp（< 2 KiB UDP/JSON、失联停机、无条件急停），配 .rwcrec 检视导出（--inspect-rwcrec）与 bridge_echo.py。",
        },
        {
          title: "OpenPI π0/π0.5 WS 与分级 MCP",
          detail:
            "原生 OpenPI WebSocket（--policy-protocol openpi-ws）、rustls 云端适配器（需 --allow-paid-api）、分级 stdio MCP（read-only / sim-only / hardware-armed）、plugins/antigravity/ 与 --doctor。",
        },
        {
          title: "MCAP v0、Menagerie 与 Genesis v1.7",
          detail:
            "零依赖 MCAP v0 与只读 Foxglove WS、纯 Rust LeRobot v3.0/v2.0 导出、纯机器人 MuJoCo Menagerie 拆分（rwc_h1a.xml + scene.xml + scene_tabletop.xml）与 sim-envs/rwc_h1a_env。",
        },
        {
          title: "一行安装脚本与 4 平台串口流水线",
          detail:
            "经 SHA256SUMS 校验的 install.sh（含 --pi5-systemd 实时 FIFO 服务）与 install.ps1，配 release.json；已发布 v0.3.0 未启用 --features serial，main 流水线已为全部 4 平台启用 --features serial（未传 --mode hardware-armed 时硬件口锁定）。",
        },
      ],
      linkPreRelease: `下载 ${S.software.rustPilotReleaseTag}`,
      linkRepo: "software/rust-pilot",
      linkBridges: "software/bridges",
      linkSimEnvs: "sim-envs/rwc_h1a_env",
      linkRelease: "Release 流水线",
      linkModels: "URDF / Menagerie",
      organLoop: {
        title: "AI 物理器官演化闭环",
        badge: "纯 3D 打印 · 零松散磁铁 · 仅离线验通",
        lead: `闭环工具演化设计管线：通过 ISO A4 ArUco 标定垫量测目标物体，用纯 3D 打印零松散磁铁雕塑器官编译器（${S.organEvolution.dovetailAngleDeg}° 自支撑燕尾 + 齐平弧面 XY 柔性卡扣，彻底规避 16 CFR Part 1262 强磁风险）生成 SO-101 胶囊快换腕座与 ${S.organEvolution.primitivesCount} 类组合原语，经纯标准库 rwc-print 安全打印机 MCP（强制人工 bed_cleared_confirmed、<= ${S.organEvolution.printMaxMassG} g / <= ${S.organEvolution.printMaxMinutes} 分钟 / 0.00 g 支撑门禁）切片审查，对接 rwc-pilot --profile so101 的 rwc.organ_trial.v1 试抓遥测并按 ${S.organEvolution.failureModesCount} 种物理失效模式演化 Gen 1 -> Gen 2。目前仅在虚拟打印机、合成试抓与本地 PrusaSlicer 离线验通，尚未实体打印或实体抓取。`,
        renderBadge: "CAD 渲染 · 尚未实体打印",
        renders: [
          {
            src: "/organ-compiler/organ_hero_mated.jpg",
            alt: "哑光火山炭黑 SO-101 胶囊快换腕座与 Gen 2 波浪新月夹爪装配图（CAD 渲染 · 尚未实体打印）",
            label: "胶囊快换腕座 + Gen 2 新月爪",
            caption: `${S.organEvolution.wristDockMassG.toFixed(2)} g 胶囊腕座 + ${S.organEvolution.gen2ClawMassG.toFixed(2)} g Gen 2 新月爪（${S.organEvolution.gen2ClawMinutes} 分钟 · 0.00 g 支撑）`,
          },
          {
            src: "/organ-compiler/organ_gen1_vs_gen2.jpg",
            alt: "Gen 1 平滑基线夹爪与 Gen 2 渐缩波浪新月夹爪对比图（CAD 渲染 · 尚未实体打印）",
            label: "Gen 1 -> Gen 2 形态演化",
            caption: `Gen 1（${S.organEvolution.gen1ClawMassG.toFixed(2)} g 平滑）-> Gen 2（${S.organEvolution.gen2ClawMassG.toFixed(2)} g · ${S.organEvolution.gen2WrapDeg}° 正弦波纹包角 · 0.000000 mm³ 干涉）`,
          },
          {
            src: "/organ-compiler/organ_exploded_cmf.jpg",
            alt: "STS3215 暖钛舵盘、4 颗 M2 螺钉、胶囊腕座、试打片与 Gen 2 夹爪爆炸 CMF 图（CAD 渲染 · 尚未实体打印）",
            label: "39.8° 燕尾快换与试打片爆炸图",
            caption: `${S.organEvolution.fitCouponMassG.toFixed(2)} g 试打片（${S.organEvolution.fitCouponMinutes} 分钟）· 4× M2 · 零松散磁铁 · ${S.organEvolution.glbSizeKb} KB .glb`,
          },
        ],
        commandLabel: "离线 Gen 1 -> Gen 2 演化与安全打印门禁演示（零硬件）",
        stages: [
          {
            step: "01 · 参数化编译",
            title: "hardware/organ-compiler/",
            detail: `零磁铁 STS3215 雕塑胶囊腕座（${S.organEvolution.wristDockMassG.toFixed(2)} g）、${S.organEvolution.fitCouponMassG.toFixed(2)} g 试打测试片（${S.organEvolution.fitCouponMinutes} 分钟）、${S.organEvolution.primitivesCount} 类顺滑原语、Gen 1（${S.organEvolution.gen1ClawMassG.toFixed(2)} g）-> Gen 2（${S.organEvolution.gen2ClawMassG.toFixed(2)} g / ${S.organEvolution.gen2ClawMinutes} 分钟，${S.organEvolution.gen2WrapDeg}° 波浪新月）铝罐夹爪（0.00 g 支撑、0.000000 mm³ 干涉、${S.organEvolution.glbSizeKb} KB .glb）与 A4 标定垫。`,
          },
          {
            step: "02 · 安全打印门禁",
            title: "software/organ-loop/（rwc-print MCP）",
            detail: `纯标准库 CLI 与 stdio MCP，适配虚拟干跑、Moonraker、OctoPrint 与 Bambu LAN 干跑构建器；不可绕过 --mode printer-armed + 严格布尔 bed_cleared_confirmed + <= ${S.organEvolution.printMaxMassG} g / <= ${S.organEvolution.printMaxMinutes} 分钟 / 水密零支撑校验。`,
          },
          {
            step: "03 · 试抓与演化",
            title: "rwc.organ_trial.v1 -> Gen N+1",
            detail: `已通过 CI 联调 rwc-pilot --profile so101 --so101-trial-out 与 evolution_loop.py（覆盖 ${S.organEvolution.failureModesCount} 种失效模式与 FDM XY/Z SF >= 2.0）；首批实体舵机、3D 打印与实体抓取欢迎外部开发者参与实测。`,
          },
        ],
        linkCompiler: "hardware/organ-compiler",
        linkLoop: "software/organ-loop",
        linkPilot: "software/rust-pilot",
        linkGlb: `${S.organEvolution.glbSizeKb} KB .glb`,
        linkCmf: "RWC-ID-CMF-001",
        linkStage0a: "STAGE0A_SHOPPING_AND_TEST_PACK.md",
      },
      ladderHeading: "四级渐进上手阶梯",
      ladderQualifier: "设计阶段参考估价 · 尚无实物样机 · 欢迎外部打样实测",
      steps: [
        {
          stage: "Level 0",
          budget: "¥0",
          title: "Rust Pilot v0.3.0 与 Menagerie 仿真",
          meta: "0 定制 PCB · 0 h 打印",
          summary:
            "用 install.sh / install.ps1 一键安装 rust-pilot-v0.3.0，运行 --sim-demo-pick、--profile so101 --sim-so101-bench、dora-rs / ROS 2 桥与 Genesis v1.7 仿真环境。",
          linkLabel: "description/",
          href: H1A_DESCRIPTION_URL,
        },
        {
          stage: "Stage-0A",
          budget: `约 ${formatRmb(S.entryLadder.stage0aRmb)}`,
          title: "¥450 实物采购与 10 分钟刹车实测包",
          meta: "0 定制 PCB · 约 5.2–9.6 h 打印",
          summary:
            "一键复制 ¥450 采购清单、10 分钟 BBM 刹车实测规程、analyze_drop_test.py、04-504 槽规及 04-505 归零夹具（0.00 g 支撑、0.407° RSS）。",
          linkLabel: "Stage-0A 实测包 (.md)",
          href: H1A_STAGE0A_PACK_URL,
        },
        {
          stage: "Stage-0B",
          budget: `约 ${formatRmb(S.entryLadder.stage0bRmb)}`,
          title: "SO-101 六轴桌面臂与器官闭环（虚拟总线验通）",
          meta: `0 定制 PCB · 单从臂约 ${formatRmb(S.entryLadder.stage0bSingleArmRmb)}`,
          summary:
            "已发布 v0.3.0 未启用 --features serial；main 已启用四平台 --features serial、独立 8 工具 MCP、<= 16 deg/s 限速 FeetechLiveController 与零磁铁快换腕座（虚拟总线与 PTY 回环验通，实体桌面舵机实测待开展）。",
          linkLabel: "hardware/organ-compiler",
          href: ORGAN_COMPILER_URL,
        },
        {
          stage: "Full H1A",
          budget: `${formatRmb(S.bom.totalRmb)}+`,
          title: "完整轮式人形设计稿",
          meta: `${S.electronics.routedPcbPocCount} 份布线 PoC + ${S.electronics.unroutedPcbTemplatesCount} 份未布线板框 · 约 ${S.printing.printHours} h`,
          summary:
            "3S2P 21700 电池预算（POWER-001）、四象限防撞圈、10/10 原理图 PDF、2/11 未制板布线 PoC + 9/11 未布线起手板框；仅在 Stage-0 实测通过后再投入。",
          linkLabel: "bumper-ring/",
          href: H1A_BUMPER_RING_URL,
        },
      ],
      research: {
        tag: "交叉探索 · 仅设计与 CAD",
        heading: "机器人嗅觉与味觉研究",
        body: `预印本草案 v0.2、公开数据检验与可 3D 打印三舱干湿隔离外壳（${S.modularRef.tasteMassG} g PETG、0.00 g 支撑、${S.modularRef.tasteInterferenceMm3} mm³ 干涉；P1 探头、C1 胶囊、G1 气味滤头）——尚无实物打样，未经物理实测。`,
        linkPaper: "docs/research/robot-smell-and-taste",
        linkCad: "CAD_README.md",
        linkModule: "hardware/taste-module",
      },
    },
    stack: {
      heading: "开放栈与接口",
      intro:
        "覆盖机械 CAD、MuJoCo Menagerie 模型、原理图 PDF、2/11 布线 PoC + 9/11 起手板框、电源预算、4 套主机测通固件、Dora/ROS 2 桥与 4 平台预编译 Rust Pilot v0.3.0。",
      diagramCaption:
        "RWC-H1A 系统拓扑（PR-001）。每个 H 型接口含 15 根弹簧顶针（电源 6、信号 9、单线 1 Mbps 半双工 TTL 舵机总线）、4 对磁铁与 304 不锈钢机械锁板。",
      copyLabel: "复制",
      copiedLabel: "已复制",
      inspectLabel: "查看",
      layers: [
        {
          name: "机械 CAD 与 MuJoCo Menagerie",
          path: "hardware/humanoid-a/",
          license: "CERN-OHL-W-2.0",
          description: `${S.printing.drawingPdfCount} 张工程图 PDF、BOM（有效线束 ${formatInt(S.bom.cablesRows)} 种 / ${formatInt(S.bom.cablesPcs)} 根）、JS-001、单源 URDF 与 MuJoCo Menagerie 拆分（rwc_h1a.xml + scene.xml + scene_tabletop.xml）、Stage-0A ¥450 采购与 10 分钟刹车实测包（analyze_drop_test.py）、${S.optionKits.k2Code} 归零夹具（0.00 g 支撑、${S.optionKits.k2RssDeg}° RSS）、bumper-ring/ 与 CONVENTIONS-001。`,
          href: H1A_HARDWARE_URL,
          secondaryLinks: [
            { label: "URDF / Menagerie", href: H1A_DESCRIPTION_URL },
            { label: "Stage-0A 实测包", href: H1A_STAGE0A_PACK_URL },
            { label: "CONVENTIONS-001", href: H1A_CONVENTIONS_URL },
          ],
        },
        {
          name: `电路板（${S.electronics.schematicPdfCount} PDF · ${S.electronics.routedPcbPocCount} PoC · ${S.electronics.unroutedPcbTemplatesCount} 板框）`,
          path: "hardware/humanoid-a/electronics/",
          license: "CERN-OHL-W-2.0 / CC BY-SA 4.0",
          description: `全部 ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项自研电路板分属 ${S.electronics.kicadProjectsCount} 个 KiCad ${S.electronics.kicadVersion} 过 ERC 工程（${formatInt(S.electronics.kicadComponentsCount)} 器件、${formatInt(S.electronics.kicadNetsCount)} 网络，0 错 0 警、0 TBD-PINOUT），附 ${S.electronics.schematicPdfCount}/${S.electronics.schematicPdfCount} 份可点击原理图 PDF、${S.electronics.routedPcbPocCount}/${S.electronics.pcbFilesTotal}（passive-id-board 与 port-board-a）DRC=0e/0w/0u 布线 PoC（未制板样机、0 Gerber/PnP）、${S.electronics.unroutedPcbTemplatesCount}/${S.electronics.pcbFilesTotal} 份未布线起手机械板框 .kicad_pcb 模板、DFM-READINESS-001 与 HARNESS-001。`,
          href: H1A_ELECTRONICS_URL,
          secondaryLinks: [
            { label: "passive-id-board", href: H1A_PASSIVE_ID_BOARD_URL },
            { label: "port-board-a", href: H1A_PORT_BOARD_A_URL },
            { label: "DFM-READINESS-001", href: H1A_DFM_READINESS_URL },
          ],
        },
        {
          name: "避障感知、电源预算与取舍",
          path: "POWER-001 / SENSE-001 / TRADEOFF-001",
          license: "CC BY 4.0 / CERN-OHL-W-2.0",
          description: `RWC-H1A-POWER-001（${S.electronics.recommendedBatterySpec} ${S.electronics.recommendedBatteryVoltageV} V / ${S.electronics.recommendedBatteryCapacityAh} Ah / ${S.electronics.recommendedBatteryEnergyWh} Wh，计算待机 ${S.electronics.runtimeIdleH} / 巡航 ${S.electronics.runtimeCruiseH} / 双臂 ${S.electronics.runtimeActiveH} h，15 A / 25 A 软限流）、三层避障/跌落/防撞感知与双路硬件急停，配掉臂制动与载荷取舍计算器。`,
          href: H1A_POWER_URL,
          secondaryLinks: [
            { label: "SENSE-001", href: H1A_SENSE_URL },
            { label: "TRADEOFF-001", href: H1A_TRADEOFF_URL },
          ],
        },
        {
          name: "四口接口、协议与 1U 外挂模块",
          path: "RWC-H1A-PR-001 / modules/",
          license: "Apache-2.0 / CERN-OHL-W-2.0",
          description: `核心板 H 版承载 ${S.electronics.coreBoardPorts} 个 H 型承力口与 ${S.electronics.wristSubPorts} 个腕部子口（${S.electronics.hInterfaceContacts} 触点顶针、1 Mbps TTL 总线、DS28E07 识别、消抖 → 识别 → 5 V → 12 V 上电），并附 v2 1U 模块模板与两款参考模块：env-sense-1u（${S.modularRef.envSenseCode}，${S.modularRef.envSenseMassG} g、${formatRmb(S.modularRef.envSenseBomRmb)}、KiCad 10 ERC/DRC PoC）与 tof-prox-1u（${S.modularRef.tofProxCode}，VL53L4CD、${S.modularRef.tofProxMassG} g、${formatRmb(S.modularRef.tofProxBomRmb)}、${S.modularRef.tofProxEepromBytes} B IRQ）。`,
          href: H1A_PROTOCOL_URL,
          secondaryLinks: [
            { label: "env-sense-1u", href: ENV_SENSE_1U_URL },
            { label: "tof-prox-1u", href: TOF_PROX_1U_URL },
            { label: "taste-module CAD", href: TASTE_CAD_README_URL },
          ],
        },
        {
          name: `固件（${S.software.firmwareSuitesCount} 套主机测通套件）`,
          path: "software/humanoid-a/firmware/",
          license: "Apache-2.0",
          description: `C++17 参考固件覆盖 h-core（ESP32-S3，含 15 A / 25 A POWER-001 电流护栏）、head-display（${S.electronics.faceDisplay}，${S.software.expressionsCount} 种表情）、hand-v1（STM32G030 吸盘手）与 guard-board（RP2040 感知板），并接入实时 Rust × C++ core_host E2E CI。仅主机编译测通，未上真片。`,
          href: H1A_FIRMWARE_URL,
        },
        {
          name: "上位机、MCP、桥接与仿真环境（Python）",
          path: "software/{humanoid-a,bridges,sim-envs}/",
          license: "Apache-2.0",
          description: `纯标准库 rwc-robotd（Python ${S.software.daemonPythonMin}+）、CLI / rwc-mcp（Python ${S.software.cliPythonMin}+）与 ${S.software.manualsCount} 份手册，配合独立零膨胀 dora-rs + ROS 2 UDP 桥（software/bridges）与 LeRobot / MuJoCo Menagerie / Genesis v1.7 仿真环境适配（software/sim-envs/rwc_h1a_env）。仅主机仿真与回环。`,
          href: H1A_HOST_URL,
          secondaryLinks: [
            { label: "software/bridges", href: SOFTWARE_BRIDGES_URL },
            { label: "sim-envs/rwc_h1a_env", href: SIM_ENVS_URL },
          ],
          showCommand: true,
        },
        {
          name: "物理器官编译器与演化闭环",
          path: "hardware/organ-compiler/ · software/organ-loop/",
          license: "CERN-OHL-W-2.0 / Apache-2.0",
          description: `纯 3D 打印零松散磁铁雕塑 SO-101/STS3215 胶囊快换腕座（${S.organEvolution.wristDockMassG.toFixed(2)} g，${S.organEvolution.dovetailAngleDeg}° 燕尾 + 齐平 XY 卡扣，规避 16 CFR Part 1262 强磁风险）、${S.organEvolution.fitCouponMassG.toFixed(2)} g 试打片、${S.organEvolution.primitivesCount} 类顺滑原语、Gen 1（${S.organEvolution.gen1ClawMassG.toFixed(2)} g）-> Gen 2（${S.organEvolution.gen2ClawMassG.toFixed(2)} g / ${S.organEvolution.gen2ClawMinutes} 分钟，${S.organEvolution.gen2WrapDeg}° 波浪新月）铝罐夹爪（0.00 g 支撑、0.000000 mm³ 干涉、${S.organEvolution.glbSizeKb} KB .glb）、A4 ArUco 标定垫、纯标准库 rwc-print 安全打印机 MCP（不可绕过 bed_cleared_confirmed 与 <= ${S.organEvolution.printMaxMassG} g / <= ${S.organEvolution.printMaxMinutes} 分钟门禁）与 ${S.organEvolution.failureModesCount} 种失效模式演化引擎。仅离线验通，尚未实体打印或抓取。`,
          href: ORGAN_COMPILER_URL,
          secondaryLinks: [
            { label: "software/organ-loop", href: ORGAN_LOOP_URL },
            { label: "RWC-ID-CMF-001", href: ID_CMF_SPEC_URL },
            { label: `${S.organEvolution.glbSizeKb} KB .glb`, href: ORGAN_COMPILER_GLB_URL },
          ],
        },
        {
          name: "Rust Pilot（rwc-pilot）",
          path: "software/rust-pilot/",
          license: "Apache-2.0",
          description: `纯 Rust 控制栈（#![forbid(unsafe_code)]、0 非测试 .unwrap()/panic!()、${S.software.rustPilotUnitTestsDefault} 默认 / ${S.software.rustPilotUnitTests} 串口单元测试，main 含串口 macOS arm64 ${S.software.rustPilotMainHeadlessSerialMiB}/${S.software.rustPilotMainGuiSerialMiB} MiB）：已发布 ${S.software.rustPilotReleaseTag} 预编译包未启用 --features serial；main 现已闭环修复全部 3 项审计缺陷（独立 ${S.software.rustPilotSo101McpTools} 工具 --profile so101 MCP、限速 FeetechLiveController <= 16 deg/s + rwc.organ_trial.v1、4 平台 --features serial 流水线），仅在虚拟飞特总线与 PTY 回环下验通（实体桌面舵机待测）；内置 15 A / 25 A 电流保护、UDP/JSON 桥、OpenPI π0/π0.5 WS、MCAP v0 + Foxglove WS、ControlLease + SafetyRamp + TopologyLock 与 LeRobot v3.0/v2.0。`,
          href: RUST_PILOT_URL,
          secondaryLinks: [
            { label: S.software.rustPilotReleaseTag, href: RUST_PILOT_RELEASE_V030_URL },
            { label: "plugins/antigravity", href: ANTIGRAVITY_PLUGIN_URL },
          ],
        },
        {
          name: "多许可证授权",
          path: "LICENSING.md",
          license: "开源",
          description: `软件：Apache-2.0；硬件与 CAD 脚本（hardware/，含 RWC_Passive_ID.kicad_sym）：CERN-OHL-W-2.0；规范（docs/specs/）及嗅味觉论文图文：CC BY 4.0。例外：${S.electronics.ccBySaH1aSymLibs} 个 H1A .kicad_sym 符号库、RWC_Core.kicad_sym 与 rwc-module-standard-v1.md 为 CC BY-SA 4.0；站点内嵌字体为 SIL OFL 1.1；更早版本沿用 MIT。`,
          href: LICENSING_URL,
        },
      ],
      licenseFootnote: "自带许可证声明的文件与目录按各自声明执行；第三方文件保留原许可。",
    },
    status: {
      heading: "工程状态与公开风险",
      bannerTitle: "持续演进中（设计阶段）— 尚无实物样机与制板，欢迎外部打样实测",
      bannerBody: `RealWorldClaw 正在持续公开演进，欢迎外部硬件开发者基于当前设计稿打样、实测并贡献首批物理台架数据。当前全部内容仍属设计稿或草案：尚未 3D 打印、装配或台架实测任何实物硬件，无任何电路板制板或通电（仅 passive-id-board 与 port-board-a ${S.electronics.routedPcbPocCount}/${S.electronics.pcbFilesTotal} 份为过 DRC 的未制板布线 PoC 且零 Gerber/PnP，其余 ${S.electronics.unroutedPcbTemplatesCount}/${S.electronics.pcbFilesTotal} 份 .kicad_pcb 为未布线起手机械模板），无安全认证（非 CE/FCC/CCC，非 ISO 协作机器人）。请勿直接采购或打印全套约 ${S.printing.printHours} 小时整机——建议从下方 3 条低成本实物起手路径开始。按“现状（AS IS）”提供，使用风险自担。`,
      docsHeading: "核心工程账本",
      docs: [
        {
          code: "STATUS-001",
          title: "模块成熟度与待设计清单",
          summary: "13 项子系统成熟度审计（均 ≤ Level 2）及布板前须拍板的跨文档冲突。",
          href: H1A_STATUS_URL,
        },
        {
          code: "SENSE-001",
          title: "三层避障感知与双路急停",
          summary: "领圈测距、防跌落、四象限防撞圈与断线即停双路硬急停方案。",
          href: H1A_SENSE_URL,
        },
        {
          code: "TRADEOFF-001",
          title: "手臂载荷与断电制动取舍",
          summary: `实算 ${S.bounds.armDropUnloadedN} N 掉臂制动门禁与基线 ${S.bounds.baselineContArmCeilingG} g → A1+A2 升级路径。`,
          href: H1A_TRADEOFF_URL,
        },
        {
          code: "POWER-001",
          title: "3S2P 21700 电池与功率预算",
          summary: `${S.electronics.recommendedBatteryVoltageV} V / ${S.electronics.recommendedBatteryCapacityAh} Ah / ${S.electronics.recommendedBatteryEnergyWh} Wh（待机 ${S.electronics.runtimeIdleH} / 巡航 ${S.electronics.runtimeCruiseH} / 双臂 ${S.electronics.runtimeActiveH} h，15 A / 25 A 限流）。`,
          href: H1A_POWER_URL,
        },
        {
          code: "STAGE-0A PACK",
          title: "¥450 采购与 10 分钟刹车实测",
          summary: "一键复制电商采购清单、BBM 刹车规程与 analyze_drop_test.py 分析脚本。",
          href: H1A_STAGE0A_PACK_URL,
        },
        {
          code: "CONVENTIONS-001",
          title: "坐标系、正方向与线色规范",
          summary: "单页权威坐标系、关节正方向、总线 ID 与全机线色规范（含自动化一致性校验）。",
          href: H1A_CONVENTIONS_URL,
        },
        {
          code: "DFM-READINESS-001",
          title: "制板前 DFM 与 2/11 PoC 审计",
          summary: "10 块板 MPN/铜厚/防呆清单与 passive-id-board、port-board-a DRC=0 PoC（0 Gerber）。",
          href: H1A_DFM_READINESS_URL,
        },
        {
          code: S.optionKits.k2Code,
          title: "手臂机械归零夹具（K2）",
          summary: `一体零支撑 PETG 托架（${S.optionKits.k2RssDeg}° RSS），硬锁 0°/90° 替代肉眼对零。`,
          href: H1A_CALIB_JIG_URL,
        },
      ],
      availableHeading: "仓库内已有内容",
      available: [
        `全部 ${S.electronics.kicadProjectsCount}/${S.electronics.kicadProjectsCount} 个 KiCad ${S.electronics.kicadVersion} 工程通过实机 ERC（${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项自研板含 guard-board，${formatInt(S.electronics.kicadComponentsCount)} 器件、${formatInt(S.electronics.kicadNetsCount)} 网络，0 错 0 警、0 TBD-PINOUT），附 ${S.electronics.schematicPdfCount}/${S.electronics.schematicPdfCount} 份原理图 PDF、${S.electronics.routedPcbPocCount}/${S.electronics.pcbFilesTotal}（passive-id-board 与 port-board-a）DRC=0e/0w/0u 布线 PoC（未制板、0 Gerber/PnP）、${S.electronics.unroutedPcbTemplatesCount}/${S.electronics.pcbFilesTotal} 份未布线起手板框模板、DFM-READINESS-001 与 HARNESS-001。`,
        `已发布 4 平台 ${S.software.rustPilotReleaseTag} 预编译包（${S.software.rustPilotHeadlessMiB}/${S.software.rustPilotGuiMiB} MiB，未启用 --features serial）以及 main 主干全部 3 项审计缺陷闭环（${S.software.rustPilotMainHeadlessSerialMiB}/${S.software.rustPilotMainGuiSerialMiB} MiB 含 --features serial、独立 ${S.software.rustPilotSo101McpTools} 工具 --profile so101 MCP、FeetechLiveController + rwc.organ_trial.v1、${S.software.rustPilotUnitTestsDefault}/${S.software.rustPilotUnitTests} 项单元测试、0 非测试 .unwrap()/panic!()、15 A / 25 A 电流保护），配合 hardware/organ-compiler（零磁铁 SO-101 腕座、${S.organEvolution.primitivesCount} 类原语、Gen 1 -> Gen 2 夹爪、A4 标定垫）、software/organ-loop（安全 rwc-print MCP 与 ${S.organEvolution.failureModesCount} 模式演化）、software/bridges、software/sim-envs/rwc_h1a_env 与纯标准库 Python rwc_h1a。`,
        `${S.software.firmwareSuitesCount} 套主机测通 C++17 参考固件（h-core 含 15 A / 25 A 电流护栏、head-display、hand-v1、guard-board）与实时 Rust × C++ core_host E2E CI。`,
        `${S.printing.drawingPdfCount} 张工程图 PDF、BOM（有效线束 ${formatInt(S.bom.cablesRows)} 种 / ${formatInt(S.bom.cablesPcs)} 根）、JS-001、MuJoCo Menagerie 拆分（rwc_h1a.xml + scene.xml + scene_tabletop.xml）、Stage-0A ¥450 采购与 10 分钟刹车实测包（STAGE0A_SHOPPING_AND_TEST_PACK.md + analyze_drop_test.py）、RWC-H1A-POWER-001（${S.electronics.recommendedBatterySpec} ${S.electronics.recommendedBatteryEnergyWh} Wh）、${S.optionKits.k2Code} 归零夹具（0.00 g 支撑、${S.optionKits.k2RssDeg}° RSS）、bumper-ring/ 与 CONVENTIONS-001。`,
        `预发布版本 ${S.releaseTag} 中的 STL/DXF 与参数化脚本（MANIFEST.md），以及 SENSE-001、STATUS-001、TRADEOFF-001、BRINGUP-001、单命令差异门禁 scripts/agent_pr_gate.py、plugins/antigravity/、/llms.txt 与 /llms-full.txt 及 AGENT_TASKS.json 中 ${S.contribute.openAgentTasksCount} 项开放任务（${S.contribute.offlineTasksCount} 项离线 + ${S.contribute.physicalTasksCount} 项实物）。`,
        `可换面部（F0–F3）、腕部末端（P1、V1、T1）、6 套选配打印套件（G1、J1、K1、W-SHIM、M1、04-505）、两款 1U 磁吸参考模块——env-sense-1u（${S.modularRef.envSenseCode}，${S.modularRef.envSenseMassG} g、${formatRmb(S.modularRef.envSenseBomRmb)}、KiCad 10 ERC/DRC PoC）与 tof-prox-1u（${S.modularRef.tofProxCode}，VL53L4CD、${S.modularRef.tofProxMassG} g、${formatRmb(S.modularRef.tofProxBomRmb)}、${S.modularRef.tofProxEepromBytes} B IRQ）——及嗅味觉 3D 打印三舱外壳（${S.modularRef.tasteMassG} g PETG、0.00 g 支撑、${S.modularRef.tasteInterferenceMm3} mm³ 干涉）。`,
      ],
      missingHeading: "尚未完成 / 待台架实测风险",
      missing: [
        `零实物样机与零台架实测——没有任何零件被打印、装配、称重或通电；passive-id-board 与 port-board-a（${S.electronics.routedPcbPocCount}/${S.electronics.pcbFilesTotal}）及 env-sense-1u 为未制板过 DRC 布线 PoC（0 Gerber、0 贴片坐标），其余 ${S.electronics.unroutedPcbTemplatesCount}/${S.electronics.pcbFilesTotal} 份 H1A .kicad_pcb 仅为未布线起手机械模板（严禁制板或通电）。`,
        `断电掉臂风险（TRADEOFF-001）：急停断电空手掉臂计算峰值 ${S.bounds.armDropUnloadedN} N（持 300 g 达 ${S.bounds.armDropLoadedN} N，远超 ISO/TS 15066 头骨上限 ${S.bounds.isoSkullLimitN} N），须先跑 Stage-0A 单舵机 12 V 短接制动台架（B2）或改用失电电磁抱闸（B3）。`,
        `手臂持续载荷上限（TRADEOFF-001）：基线全姿态可持续上限仅 ${S.bounds.baselineContArmCeilingG} g（持 150 g 在 5/5 姿态均触发 1.5×/5 s 自动收臂），须采纳 A1+A2 升级（0.8 N·m 肩弹簧 + 双肘 STS3250，降至 ≤ ${S.bounds.a1a2MaxLoadRatio}×）或下调持续标称至 ≤ 40 g。`,
        `底盘与散热边界：未实测 ST3215 断电反拖阻尼前，坡度 > ${S.bounds.slopeRollAwayDeg}° 存在自溜风险；最大可越坎 ${S.bounds.maxThresholdMm} mm（< ${S.bounds.thresholdRefMm} mm）；通风半堵自然对流达 ${S.bounds.peakConvectionBlockedLowC}–${S.bounds.peakConvectionBlockedHighC} °C（进入 PETG Tg ${S.bounds.petgTgRangeC}）。`,
        `全部 4 套固件、Python 上位机、桥接层、仿真环境、software/organ-loop 与 Rust Pilot（已发布 ${S.software.rustPilotReleaseTag} 预编译包未启用 --features serial；main 已启用 --features serial、独立 ${S.software.rustPilotSo101McpTools} 工具 SO-101 MCP 与 FeetechLiveController）均仅在主机仿真、虚拟飞特总线、PTY 回环或离线干跑下验证——实体桌面舵机、实体 3D 打印与实体抓取均尚未开展（未传 --mode hardware-armed 时硬件口锁定）。`,
        `BOM 中 ${S.bom.estimatedPct.toFixed(1)}% 为估价项（不含 NRE、MOQ、运费及尚未查价的急停按钮、4 种感知板、防撞微动与 3 颗 USB 集线器）；另有 ${S.bom.hardwarePendingHoleRows} 项紧固件（${S.bom.hardwarePendingHolePcs} 件）待 STEP/实物核对；无安全认证；全部画面为 CAD 渲染图（以工程图 PDF 为准）。`,
      ],
      contribute: {
        heading: "打样实测与开源协作（硬件开发者与 AI Agent）",
        tag: `${S.contribute.openAgentTasksCount} 项开放任务 · 欢迎实物打样`,
        body: "欢迎外部硬件开发者与编程 Agent 共同参与：今天即可按以下 3 条低成本路径开始真实物理打样并提交首批台架测量数据，或认领离线任务并通过单命令差异感知 PR 门禁提交。",
        rampsHeading: "3 条低成本实物打样起手路径",
        ramps: [
          {
            budget: "约 ¥5–¥15 + 2–10 g PETG",
            title: "纯 3D 打印零松散磁铁 SO-101 腕座与夹爪",
            detail: `打印 so101_fit_coupon.stl（${S.organEvolution.fitCouponMassG} g / ${S.organEvolution.fitCouponMinutes} 分钟、0.00 g 支撑、零磁铁）、快换腕座、Gen 1 / Gen 2 夹爪与 A4 标定垫。`,
            linkLabel: "hardware/organ-compiler",
            href: ORGAN_COMPILER_URL,
          },
          {
            budget: "约 ¥44–¥68 + 3 g PETG",
            title: "1U 磁吸参考模块（14+ 成人工程专用）",
            detail: "打印并试制 env-sense-1u（BME688）或 tof-prox-1u（VL53L4CD），或基于 _template/ 衍生新 1U 模块（含 16 CFR Part 1262 强磁警示）。",
            linkLabel: "env-sense-1u / tof-prox-1u",
            href: TOF_PROX_1U_URL,
          },
          {
            budget: "约 ¥450 + 91 g PETG",
            title: "Stage-0A 单关节刹车台架与归零夹具",
            detail: "按 10 分钟规程完成单舵机 12 V 制动测试（analyze_drop_test.py）并验证 04-504/04-505 夹具，贡献首批 Level 2 -> 3 实测数据。",
            linkLabel: "Stage-0A 实测包",
            href: H1A_STAGE0A_PACK_URL,
          },
        ],
        links: [
          { label: "AGENTS.md", href: AGENTS_MD_URL },
          { label: `AGENT_TASKS.json（${S.contribute.openAgentTasksCount} 项任务）`, href: AGENT_TASKS_URL },
          { label: "scripts/agent_pr_gate.py", href: AGENT_PR_GATE_URL },
          { label: "hardware/modules/_template/", href: MODULE_TEMPLATE_URL },
          { label: "skills/rwc-contributor/SKILL.md", href: CONTRIBUTOR_SKILL_URL },
          { label: "plugins/antigravity/", href: ANTIGRAVITY_PLUGIN_URL },
          { label: "/llms.txt", href: LLMS_TXT_PATH, internal: true },
          { label: "/llms-full.txt", href: LLMS_FULL_TXT_PATH, internal: true },
        ],
      },
    },
    footer: {
      mission: "由 AI 自主衍生的物理形态。",
      licenses: `软件 Apache-2.0 · 硬件 CERN-OHL-W-2.0（含 RWC_Passive_ID.kicad_sym）· 规范 CC BY 4.0 · ${S.electronics.ccBySaH1aSymLibs} 个 H1A + RWC_Core.kicad_sym CC BY-SA 4.0 · 站点字体 SIL OFL 1.1`,
      archiveNote: "项目早期方向（开放制造网络）仍保留在仓库中供查阅；本站不再提供账号、登录或社区功能。",
      cols: {
        repo: "仓库",
        h1a: "RWC-H1A",
        site: "站点",
      },
      links: {
        repo: "GitHub",
        discussions: "Discussions 讨论",
        releases: "Releases 发布",
        pilotRelease: S.software.rustPilotReleaseTag,
        agents: "AGENTS.md 与 PR 门禁",
        plugin: "plugins/antigravity",
        licensing: "LICENSING.md",
        hardware: "hardware/humanoid-a",
        electronics: `电路板（${S.electronics.schematicPdfCount} PDF · ${S.electronics.routedPcbPocCount} PoC · ${S.electronics.unroutedPcbTemplatesCount} 板框）`,
        harness: "HARNESS-001 线束表",
        safetyDocs: "POWER / SENSE / STATUS / TRADEOFF",
        stage0: "Stage-0A ¥450 实测包",
        software: "software/humanoid-a",
        rustPilot: "software/rust-pilot",
        organCompiler: "hardware/organ-compiler",
        organLoop: "software/organ-loop",
        bridges: "software/bridges（Dora / ROS 2）",
        protocol: "PR-001 协议",
        smellTaste: "1U 模块与嗅味觉",
        privacy: "隐私政策",
        terms: "服务条款",
        docs: "文档站点",
        llms: "/llms.txt",
        llmsFull: "/llms-full.txt",
      },
    },
  },
};
