import { H1A_SPECS, formatInt, formatRmb } from "@/lib/h1a-specs";
import {
  AGENTS_MD_URL,
  AGENT_TASKS_URL,
  CONTRIBUTOR_SKILL_URL,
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
  H1A_PROTOCOL_URL,
  H1A_SENSE_URL,
  H1A_STAGE0_URL,
  H1A_STATUS_URL,
  H1A_TRADEOFF_URL,
  LICENSING_URL,
  MODULE_TEMPLATE_URL,
  RUST_PILOT_RELEASE_V010_URL,
  RUST_PILOT_URL,
} from "@/lib/site-links";

export type Locale = "en" | "zh";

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
    stack: string;
    status: string;
    github: string;
  };
  hero: {
    headlineLines: [string, string];
    lead: string;
    leadTail?: string;
    subline: string;
    sublineLang: string;
    ctaGithub: string;
    ctaExplore: string;
    ctaDiscussions: string;
    statusPill: string;
    statusNote: string;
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
    commandLabel: string;
    specs: { label: string; value: string }[];
    features: PilotFeature[];
    linkPreRelease: string;
    linkRepo: string;
    linkRelease: string;
    linkModels: string;
    ladderHeading: string;
    ladderQualifier: string;
    steps: EntryStep[];
    research: {
      tag: string;
      heading: string;
      body: string;
      linkPaper: string;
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
      links: { label: string; href: string }[];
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
      licensing: string;
      hardware: string;
      electronics: string;
      harness: string;
      safetyDocs: string;
      stage0: string;
      software: string;
      rustPilot: string;
      protocol: string;
      smellTaste: string;
      privacy: string;
      terms: string;
      docs: string;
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
      stack: "Stack",
      status: "Status",
      github: "GitHub",
    },
    hero: {
      headlineLines: ["Hardware", "derived by AI"],
      lead: "AI as the brain; desktop 3D printing and an open magnetic interface as skeleton and nerves — open modular hardware that evolves with intelligence rather than being frozen in factory molds. First full-form design:\u00A0RWC-H1A.",
      subline: "由 AI 自主衍生的物理形态 · 桌面 3D\u00A0打\u2060印与开放磁吸接口",
      sublineLang: "zh-CN",
      ctaGithub: "View on GitHub",
      ctaExplore: "Explore RWC-H1A",
      ctaDiscussions: "Discussions",
      statusPill: "Design stage · Dec 2026 · No physical prototype yet",
      statusNote: "Design snapshot — no physical prototype, no routed PCBs, no bench tests yet.",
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
      downloadElectronics: `Electronics (${S.electronics.schematicPdfCount} PDFs · ${S.electronics.starterPcbTemplatesCount} starter PCBs)`,
      downloadHarness: "Pin-to-pin harness (HARNESS-001)",
      downloadManifest: "Release manifest (MANIFEST.md)",
      specsHeading: "Key specifications",
      specsQualifier: "Estimated / calculated — zero hardware tested",
      specsFootnote:
        "All H1A structural parts specify desktop FDM printing in PETG and TPU 95A (the earlier v2 small-module interface targets PLA or PETG with a 0.4 mm nozzle). Figures come directly from bom-summary.json, calc-results.json, and TRADEOFF-001.",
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
          detail: `${S.electronics.coreMcu} core · ${S.electronics.batterySpec} (${S.electronics.batteryVoltageV} V, ${S.electronics.batteryEnergyWh} Wh nom.)`,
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
            "Removable lower drawer holds the 3S3P 18650 pack and DC5521 charge jack.",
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
      legacy: {
        heading: "Earlier v2 3-port core board (Draft A)",
        tag: "Distinct from H1A’s 4-port board",
        body: `KiCad 10 schematic (5 sheets), ERC report, BOM, and unrouted ${S.electronics.v2CoreBoardSizeMm} mm placement preview for the earlier ${S.electronics.v2InterfaceContacts}-contact v2 small-module interface (ports P1–P3). Not routed, no Gerber files, and distinct from RWC-H1A’s ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} custom board entries (${S.electronics.kicadProjectsCount}/${S.electronics.kicadProjectsCount} ERC-clean schematics + ${S.electronics.starterPcbTemplatesCount}/${S.electronics.starterPcbTemplatesCount} unrouted starter PCB templates).`,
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
      cardBadge: `${S.software.rustPilotReleaseTag} · Host sim & loopback only · Apache-2.0`,
      cardLead: `Pure-Rust deterministic control stack (#![forbid(unsafe_code)], 0 non-test .unwrap()/panic!(), ${S.software.rustPilotUnitTests} unit tests). Pre-built ${S.software.rustPilotReleaseTag} binaries for macOS arm64 (${S.software.rustPilotHeadlessMiB} MiB headless / ${S.software.rustPilotGuiMiB} MiB GUI), Linux x86_64, Linux aarch64 (Pi 5), and Windows x86_64 with SHA256SUMS. Untested on physical hardware.`,
      commandLabel: "30-second tabletop pick-and-place sandbox",
      specs: [
        { label: "Memory safety (0 unwrap)", value: "#![forbid(unsafe_code)]" },
        { label: "macOS arm64 binary", value: `${S.software.rustPilotHeadlessMiB} / ${S.software.rustPilotGuiMiB} MiB` },
        { label: "Test suite", value: `${S.software.rustPilotUnitTests} unit tests · 0 panic!()` },
        { label: "Pre-release", value: `${S.software.rustPilotReleaseTag} (${S.software.rustPilotReleasePlatforms} platforms)` },
      ],
      features: [
        {
          title: "200 Hz sandbox & safety hardening",
          detail:
            "Run --sim-demo-pick (8.0 N soft-tip cap) with ControlLease, SafetyRamp / DampedHold, manifest_digest TopologyLock, and live Rust × C++ core_host E2E CI.",
        },
        {
          title: "UDP/JSON bridge & .rwcrec inspector",
          detail:
            "Zero-dep UDP telemetry & control bridge (--bridge-udp) with dead-man timeout, binary .rwcrec replay/NDJSON inspector (--inspect-rwcrec), Vetbook, and DisarmSmoothly.",
        },
        {
          title: "OpenPI π0/π0.5 WS & tiered MCP",
          detail:
            "Native OpenPI WebSocket protocol (--policy-protocol openpi-ws), pure-Rust rustls cloud adapters (--allow-paid-api), plus stdio MCP (read-only / sim-only / hardware-armed), redacted JSONL audit, and --doctor.",
        },
        {
          title: "Zero-dep MCAP v0 & Foxglove WS",
          detail:
            "Native MCAP v0 recording and read-only Foxglove WebSocket visualization alongside async PolicyClient / ActionQueue chunk splicing with stall hold().",
        },
        {
          title: "LeRobot v3.0 / v2.0 exporter",
          detail:
            "Pure-Rust multi-episode dataset export (--export-lerobot) with optional JPEG frames and stdlib validation / Parquet conversion script.",
        },
        {
          title: "Feetech bus, DS28E07 & releases",
          detail:
            "Direct STS3215/STS3250 USB-TTL driver (--feetech-port), calibration & 1-Wire DS28E07 ID-blob toolkit, plus 4-platform pre-releases with SHA256SUMS.",
        },
      ],
      linkPreRelease: `Download ${S.software.rustPilotReleaseTag}`,
      linkRepo: "software/rust-pilot",
      linkRelease: "Release workflow",
      linkModels: "URDF & MuJoCo MJCF",
      ladderHeading: "Progressive entry ladder",
      ladderQualifier: "Design estimates · zero hardware built or bench-tested yet",
      steps: [
        {
          stage: "Level 0",
          budget: "¥0",
          title: "Rust Pilot sim + URDF / MJCF",
          meta: "0 custom PCBs · 0 h print",
          summary:
            "Run pre-built rust-pilot-v0.1.0 (--sim-demo-pick, tiered MCP, MCAP/OpenPI, LeRobot) and single-source URDF / MuJoCo MJCF in hardware/humanoid-a/description/.",
          linkLabel: "description/",
          href: H1A_DESCRIPTION_URL,
        },
        {
          stage: "Stage-0A",
          budget: `~${formatRmb(S.entryLadder.stage0aRmb)}`,
          title: "Zero-PCB bench & 04-505 jig",
          meta: "0 custom PCBs · ~4–5 h print",
          summary:
            "Single-joint drop & 12 V brake bench, 04-504 STS3215 slot gauge, and 04-505 arm zeroing jig (0.00 g support, 0.407° RSS) before scaling.",
          linkLabel: "bench-stage0/",
          href: H1A_STAGE0_URL,
        },
        {
          stage: "Stage-0B",
          budget: `~${formatRmb(S.entryLadder.stage0bRmb)}`,
          title: "SO-101 6-DOF teleop arm",
          meta: `0 custom PCBs · ~${formatRmb(S.entryLadder.stage0bSingleArmRmb)} single arm`,
          summary:
            "Off-the-shelf 6-DOF SO-101 arm kit over a standard USB-TTL servo board to verify real rwc-pilot MCP control and LeRobot data pipelines.",
          linkLabel: "Stage-0B notes",
          href: H1A_STAGE0_URL,
        },
        {
          stage: "Full H1A",
          budget: `${formatRmb(S.bom.totalRmb)}+`,
          title: "Full wheeled humanoid draft",
          meta: `${S.electronics.starterPcbTemplatesCount} starter PCBs (unrouted) · ~${S.printing.printHours} h`,
          summary:
            "4-quadrant bumper-ring/, 10/10 schematic PDFs, 11/11 unrouted starter PCB templates, and full exoskeleton. Commit only after Stage-0 passes.",
          linkLabel: "bumper-ring/",
          href: H1A_BUMPER_RING_URL,
        },
      ],
      research: {
        tag: "Parallel research · design & simulation only",
        heading: "Robot smell & taste",
        body: "Cross-disciplinary preprint draft v0.2, public-data checks, and modular taste/smell hardware drafts (P1 probe, C1 capsule, G1 smell head) — no hardware built or tested.",
        linkPaper: "docs/research/robot-smell-and-taste",
        linkModule: "hardware/taste-module",
      },
    },
    stack: {
      heading: "Open stack & interfaces",
      intro:
        "From CAD drawings, URDF/MJCF models, schematic PDFs, and unrouted starter PCB templates down to four host-tested firmware suites and pre-built Rust Pilot binaries.",
      diagramCaption:
        "RWC-H1A system topology (PR-001). Each H-interface carries 15 pogo pins (6 power, 9 signal, single-wire 1 Mbps half-duplex TTL servo bus), 4 magnet pairs, and a 304 stainless mechanical latch.",
      copyLabel: "Copy",
      copiedLabel: "Copied",
      inspectLabel: "Inspect",
      layers: [
        {
          name: "Mechanical, CAD & sim models",
          path: "hardware/humanoid-a/",
          license: "CERN-OHL-W-2.0",
          description: `${S.printing.drawingPdfCount} PDF drawings, itemized BOM (${formatInt(S.bom.cablesRows)} active cable kinds / ${formatInt(S.bom.cablesPcs)} pcs), JS-001 calculations, single-source URDF & MuJoCo MJCF (description/), Stage-0 bench kit (bench-stage0/), ${S.optionKits.k2Code} arm zeroing jig (0.00 g support, ${S.optionKits.k2RssDeg}° RSS), 4-quadrant bumper-ring/, and CONVENTIONS-001.`,
          href: H1A_HARDWARE_URL,
          secondaryLinks: [
            { label: "URDF / MJCF", href: H1A_DESCRIPTION_URL },
            { label: "CONVENTIONS-001", href: H1A_CONVENTIONS_URL },
          ],
        },
        {
          name: `Electronics (${S.electronics.schematicPdfCount} PDFs · ${S.electronics.starterPcbTemplatesCount} starter PCBs)`,
          path: "hardware/humanoid-a/electronics/",
          license: "CERN-OHL-W-2.0 / CC BY-SA 4.0",
          description: `All ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} custom boards across ${S.electronics.kicadProjectsCount} KiCad ${S.electronics.kicadVersion} ERC-clean projects (${formatInt(S.electronics.kicadComponentsCount)} components, ${formatInt(S.electronics.kicadNetsCount)} nets, 0 errors/warnings, 0 TBD-PINOUT) ship with ${S.electronics.schematicPdfCount}/${S.electronics.schematicPdfCount} clickable schematic PDFs, ${S.electronics.starterPcbTemplatesCount}/${S.electronics.starterPcbTemplatesCount} unrouted starter mechanical .kicad_pcb templates, DFM-READINESS-001, and HARNESS-001. Unrouted mechanical templates only — no routed tracks, Gerbers, or PnP yet.`,
          href: H1A_ELECTRONICS_URL,
          secondaryLinks: [
            { label: "HARNESS-001", href: H1A_HARNESS_URL },
            { label: "DFM-READINESS-001", href: H1A_DFM_READINESS_URL },
          ],
        },
        {
          name: "Safety, sensing & trade-offs",
          path: "RWC-H1A-SENSE-001 / TRADEOFF-001",
          license: "CC BY 4.0 / CERN-OHL-W-2.0",
          description:
            "3-layer obstacle / cliff / bumper perception architecture (guard-board RP2040, 12× VL53L5CX ring, 8× VL53L4CD cliff, 4× NC bumper switches) and dual-path hardware E-STOP, paired with first-principles arm-drop braking and payload trade-off calculators.",
          href: H1A_SENSE_URL,
          secondaryLinks: [{ label: "TRADEOFF-001", href: H1A_TRADEOFF_URL }],
        },
        {
          name: "4-port interface & protocol",
          path: "RWC-H1A-PR-001",
          license: "Apache-2.0 / CC BY 4.0",
          description: `${S.electronics.coreBoardPorts} load-bearing H-interface ports on Core Board H (neck, L/R shoulders, waist) plus ${S.electronics.wristSubPorts} parent-gated wrist sub-ports. ${S.electronics.hInterfaceContacts}-contact pogo array, single-wire 1 Mbps half-duplex TTL bus, 1-Wire DS28E07 ID, and debounce → ID → 5 V → 12 V sequencing.`,
          href: H1A_PROTOCOL_URL,
        },
        {
          name: `Firmware (${S.software.firmwareSuitesCount} host-tested suites)`,
          path: "software/humanoid-a/firmware/",
          license: "Apache-2.0",
          description: `C++17 reference firmware for h-core (ESP32-S3), head-display (${S.electronics.faceDisplay}, ${S.software.expressionsCount} expressions), hand-v1 (STM32G030 suction hand), and guard-board (RP2040 perception), plus live Rust × C++ core_host E2E CI. Host-compiled tests only; untested on real MCUs.`,
          href: H1A_FIRMWARE_URL,
        },
        {
          name: "Host, CLI & MCP (Python)",
          path: "software/humanoid-a/rwc_h1a/",
          license: "Apache-2.0",
          description: `Python stdlib-only runtime: rwc-robotd daemon (Python ${S.software.daemonPythonMin}+), CLI (rwc, rwc doctor, rwc base-test --wheels-lifted) & MCP bridge (rwc-mcp, Python ${S.software.cliPythonMin}+), built-in simulator, safety supervisor, LAN pairing, agent skill, and ${S.software.manualsCount} manuals.`,
          href: H1A_HOST_URL,
          showCommand: true,
        },
        {
          name: "Rust Pilot (rwc-pilot)",
          path: "software/rust-pilot/",
          license: "Apache-2.0",
          description: `Pure-Rust stack (#![forbid(unsafe_code)], 0 non-test .unwrap()/panic!(), ${S.software.rustPilotUnitTests} unit tests, ${S.software.rustPilotHeadlessMiB} / ${S.software.rustPilotGuiMiB} MiB macOS arm64): ${S.software.rustPilotReleaseTag} 4-platform pre-release, UDP/JSON bridge + .rwcrec inspector, OpenPI π0/π0.5 WS, zero-dep MCAP v0 + Foxglove WS, ControlLease + SafetyRamp + TopologyLock, tiered MCP, and LeRobot v3.0/v2.0. Host simulation only.`,
          href: RUST_PILOT_URL,
          secondaryLinks: [{ label: S.software.rustPilotReleaseTag, href: RUST_PILOT_RELEASE_V010_URL }],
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
      bannerTitle: "Design stage — no physical prototype, no routed PCBs, no bench tests yet",
      bannerBody: `Design snapshot (Dec 2026); active maintenance is paused. Everything here is a design draft: zero physical hardware has been printed, built, or bench-tested, zero PCBs have been routed or fabricated (the 11 .kicad_pcb files are unrouted mechanical templates only), and nothing is safety-certified (not CE, FCC, CCC, or ISO collaborative). Do not order parts or print the full ~${S.printing.printHours} h kit directly. Provided “AS IS”; use at your own risk.`,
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
          code: "CONVENTIONS-001",
          title: "Frames, signs & wire colors",
          summary: "Single-page canonical coordinate frames, joint signs, bus IDs, and harness color spec.",
          href: H1A_CONVENTIONS_URL,
        },
        {
          code: "DFM-READINESS-001",
          title: "Pre-fab DFM & BOM audit",
          summary: "Automated 10-board MPN, copper-weight, split-EP, and keying readiness checklist (no Gerbers yet).",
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
        `${S.electronics.kicadProjectsCount}/${S.electronics.kicadProjectsCount} KiCad ${S.electronics.kicadVersion} ERC-clean projects (${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} custom boards incl. guard-board, ${formatInt(S.electronics.kicadComponentsCount)} components, ${formatInt(S.electronics.kicadNetsCount)} nets, 0 errors/warnings, 0 TBD-PINOUT), ${S.electronics.schematicPdfCount}/${S.electronics.schematicPdfCount} clickable schematic PDFs, ${S.electronics.starterPcbTemplatesCount}/${S.electronics.starterPcbTemplatesCount} unrouted starter mechanical .kicad_pcb templates, DFM-READINESS-001, and HARNESS-001.`,
        `Pre-built 4-platform ${S.software.rustPilotReleaseTag} binaries (macOS arm64 ${S.software.rustPilotHeadlessMiB}/${S.software.rustPilotGuiMiB} MiB, Linux x86_64/aarch64 Pi 5, Windows x86_64 + SHA256SUMS), ${S.software.rustPilotUnitTests} unit tests, 0 non-test .unwrap()/panic!(), UDP/JSON bridge, OpenPI π0/π0.5 WS, zero-dep MCAP v0 + Foxglove WS, ControlLease + SafetyRamp + TopologyLock, and stdlib Python rwc_h1a.`,
        `${S.software.firmwareSuitesCount} host-tested C++17 firmware suites (h-core, head-display, hand-v1, guard-board) plus live Rust × C++ core_host E2E CI.`,
        `${S.printing.drawingPdfCount} PDF drawings, BOM (${formatInt(S.bom.cablesRows)} active cable kinds / ${formatInt(S.bom.cablesPcs)} pcs), JS-001, URDF & MuJoCo MJCF (description/), Stage-0 bench kit (bench-stage0/), ${S.optionKits.k2Code} arm zeroing jig (0.00 g support, ${S.optionKits.k2RssDeg}° RSS), 4-quadrant bumper-ring/, and CONVENTIONS-001.`,
        `STL/DXF files and generator scripts under ${S.releaseTag} (MANIFEST.md), plus SENSE-001, STATUS-001, TRADEOFF-001, BRINGUP-001, and ${S.contribute.openAgentTasksCount} scoped open tasks in AGENT_TASKS.json.`,
        "Swappable face shells (F0–F3), wrist modules (P1, V1, T1), 6 optional printable kits (G1, J1, K1, W-SHIM, M1, 04-505), and Smell & Taste research (docs/research/robot-smell-and-taste/, hardware/taste-module/).",
      ],
      missingHeading: "Not done yet / open physical risks",
      missing: [
        `Zero physical prototypes or bench tests — no part printed, assembled, weighed, or powered on; the ${S.electronics.starterPcbTemplatesCount}/${S.electronics.starterPcbTemplatesCount} .kicad_pcb files are unrouted mechanical starter templates only (0 routed copper tracks, 0 Gerbers, 0 PnP — do not manufacture or energize).`,
        `Unpowered arm drop (TRADEOFF-001): power-cut empty-hand drop calculates to ${S.bounds.armDropUnloadedN} N (${S.bounds.armDropLoadedN} N at 300 g, vs ${S.bounds.isoSkullLimitN} N ISO/TS 15066 skull limit) — requires Stage-0A single-servo 12 V brake bench test (B2) or fail-safe electromagnetic brake (B3).`,
        `Continuous arm payload (TRADEOFF-001): baseline all-posture ceiling calculates to ${S.bounds.baselineContArmCeilingG} g (hitting 1.5×/5 s auto-retract across 5/5 postures at 150 g) — adopt the A1+A2 upgrade (0.8 N·m shoulder spring + dual-elbow STS3250, ≤ ${S.bounds.a1a2MaxLoadRatio}×) or downgrade continuous rating to ≤ 40 g.`,
        `Chassis & thermal bounds: unpowered slope roll-away risk > ${S.bounds.slopeRollAwayDeg}° until ST3215 backdrive torque is measured; ${S.bounds.maxThresholdMm} mm max threshold (< ${S.bounds.thresholdRefMm} mm); half-blocked natural convection reaches ${S.bounds.peakConvectionBlockedLowC}–${S.bounds.peakConvectionBlockedHighC} °C (entering PETG Tg ${S.bounds.petgTgRangeC}).`,
        "All 4 firmware suites, Python host, and Rust Pilot (incl. rust-pilot-v0.1.0 binaries) have never run on real silicon or hardware (host simulation / loopback only); no measured torque, sensor, thermal, or runtime data.",
        `${S.bom.estimatedPct.toFixed(1)}% of the BOM is estimated (excl. NRE, MOQ, shipping, plus unpriced E-STOP button, 4 perception boards, bumper switches, and 3× USB hubs); ${S.bom.hardwarePendingHoleRows} fastener entries (${S.bom.hardwarePendingHolePcs} pcs) await STEP/physical check; no safety certification; all images are CAD renders (PDF drawings take precedence).`,
      ],
      contribute: {
        heading: "Contribute — humans & AI agents",
        tag: `${S.contribute.openAgentTasksCount} open tasks · zero-fabrication rules`,
        body: "Human engineers and coding agents share the same entry points: read the repository invariants, pick a verified open task, scaffold a new magnetic module from the template, or load the contributor skill.",
        links: [
          { label: "AGENTS.md", href: AGENTS_MD_URL },
          { label: `AGENT_TASKS.json (${S.contribute.openAgentTasksCount} tasks)`, href: AGENT_TASKS_URL },
          { label: "hardware/modules/_template/", href: MODULE_TEMPLATE_URL },
          { label: "skills/rwc-contributor/SKILL.md", href: CONTRIBUTOR_SKILL_URL },
        ],
      },
    },
    footer: {
      mission: "Hardware derived by AI. / 由 AI 自主衍生的物理形态。",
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
        agents: "AGENTS.md & Tasks",
        licensing: "LICENSING.md",
        hardware: "hardware/humanoid-a",
        electronics: `Electronics (${S.electronics.schematicPdfCount} PDFs / ${S.electronics.starterPcbTemplatesCount} PCBs)`,
        harness: "HARNESS-001",
        safetyDocs: "SENSE / STATUS / TRADEOFF",
        stage0: "bench-stage0 (Zero-PCB)",
        software: "software/humanoid-a",
        rustPilot: "software/rust-pilot",
        protocol: "PR-001 Protocol",
        smellTaste: "Smell & Taste research",
        privacy: "Privacy",
        terms: "Terms",
        docs: "Docs",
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
      stack: "开放架构",
      status: "当前状态",
      github: "GitHub",
    },
    hero: {
      headlineLines: ["由 AI 自主衍生的", "物理形态"],
      lead: "以 AI 为大脑，以桌面 3D\u00A0打\u2060印与开放磁吸接口为骨骼与神经，让机器人的形态不再被工厂模具写死，而是随智能持续演化。",
      leadTail: "首个整机衍生方案：RWC-H1A 轮式人形。",
      subline: "Hardware derived by AI. · Open modular hardware, 3D-printing first",
      sublineLang: "en",
      ctaGithub: "访问 GitHub 仓库",
      ctaExplore: "查看 RWC-H1A",
      ctaDiscussions: "参与讨论",
      statusPill: "设计阶段 · 2026 年 12 月 · 尚无实物样机",
      statusNote: "设计快照：尚无实物样机、尚无布线 PCB / Gerber、尚未开展台架实测。",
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
      downloadElectronics: `电路板（${S.electronics.schematicPdfCount} 份 PDF · ${S.electronics.starterPcbTemplatesCount} 份起手板框）`,
      downloadHarness: "针到针线束表（HARNESS-001）",
      downloadManifest: "发布清单（MANIFEST.md）",
      specsHeading: "核心规格",
      specsQualifier: "全部为估算 / 计算值 · 未经真机测试",
      specsFootnote:
        "H1A 整机结构件按桌面 FDM 打印 PETG 与 TPU 95A 设计（早期 v2 小接口标准面向 0.4 mm 喷嘴 PLA/PETG）。数值直接取自 bom-summary.json、calc-results.json 与 TRADEOFF-001。",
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
          detail: `${S.electronics.coreMcu} 核心板 · ${S.electronics.batterySpec}（标称 ${S.electronics.batteryVoltageV} V / ${S.electronics.batteryEnergyWh} Wh）`,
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
            "下方可抽拉电池舱容纳 3S3P 18650 电池组与 DC5521 充电座。",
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
      legacy: {
        heading: "早期 v2 三口核心板（A 版草案）",
        tag: "非 H1A 四口核心板",
        body: `对应早期 ${S.electronics.v2InterfaceContacts} 触点 v2 小模块标准的 KiCad 10 原理图（5 页）、ERC 报告、BOM 及 ${S.electronics.v2CoreBoardSizeMm} mm 未布线摆放预览（P1–P3 三口）。未布线、无 Gerber，且与 RWC-H1A 的 ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项自研电路板为不同设计（后者含 ${S.electronics.kicadProjectsCount}/${S.electronics.kicadProjectsCount} 个过 ERC 原理图及 ${S.electronics.starterPcbTemplatesCount}/${S.electronics.starterPcbTemplatesCount} 份未布线起手板框模板）。`,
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
        "直接下载 4 平台预编译包，或从源码 30 秒启动确定性 Rust 控制栈与物理仿真；再按风险从低到高逐级推进（¥0 仿真 → 单关节台架 → SO-101 → 整机）。",
      cardTitle: "Rust Pilot（rwc-pilot）",
      cardBadge: `${S.software.rustPilotReleaseTag} · 仅主机仿真与协议回环 · Apache-2.0`,
      cardLead: `纯 Rust 确定性控制栈（#![forbid(unsafe_code)]、0 非测试 .unwrap()/panic!()、${S.software.rustPilotUnitTests} 项单元测试）。现已提供 ${S.software.rustPilotReleaseTag} 4 平台预编译包：macOS arm64（无头 ${S.software.rustPilotHeadlessMiB} MiB / GUI ${S.software.rustPilotGuiMiB} MiB）、Linux x86_64、Linux aarch64（树莓派 5）与 Windows x86_64（附 SHA256SUMS）。未在真实硬件上测试。`,
      commandLabel: "30 秒桌面抓取物理沙箱（零硬件）",
      specs: [
        { label: "内存安全（0 unwrap）", value: "#![forbid(unsafe_code)]" },
        { label: "macOS arm64 体积", value: `${S.software.rustPilotHeadlessMiB} / ${S.software.rustPilotGuiMiB} MiB` },
        { label: "单元测试", value: `${S.software.rustPilotUnitTests} 项通过 · 0 panic!()` },
        { label: "预发布二进制", value: `${S.software.rustPilotReleaseTag}（${S.software.rustPilotReleasePlatforms} 平台）` },
      ],
      features: [
        {
          title: "200 Hz 物理沙箱与底层安全加固",
          detail:
            "执行 --sim-demo-pick（8.0 N 软指限力），集成 ControlLease 租约、SafetyRamp / DampedHold、manifest_digest TopologyLock 与实时 Rust × C++ core_host E2E CI。",
        },
        {
          title: "UDP/JSON 桥接与 .rwcrec 检视导出",
          detail:
            "零依赖 UDP 遥测控制桥（--bridge-udp，含失联停机）、二进制 .rwcrec 回放与 NDJSON 导出（--inspect-rwcrec）、Vetbook 与 DisarmSmoothly。",
        },
        {
          title: "OpenPI π0/π0.5 WS 与分级 MCP",
          detail:
            "原生 OpenPI WebSocket 协议（--policy-protocol openpi-ws）、纯 Rust rustls 云端适配器（需 --allow-paid-api），以及分级 stdio MCP（read-only / sim-only / hardware-armed）、脱敏审计与 --doctor。",
        },
        {
          title: "零依赖 MCAP v0 与 Foxglove WS",
          detail:
            "原生 MCAP v0 录制与只读 Foxglove WebSocket 可视化，配合带断连 hold() 兜底的异步 PolicyClient / ActionQueue 动作块拼接。",
        },
        {
          title: "LeRobot v3.0 / v2.0 数据导出",
          detail:
            "纯 Rust 多回合训练数据导出（--export-lerobot），支持可选 JPEG 画面帧与标准库校验 / Parquet 转换脚本。",
        },
        {
          title: "飞特总线、DS28E07 与 4 平台预发布",
          detail:
            "直连 STS3215/STS3250 USB-TTL 驱动（--feetech-port）、标定与 1-Wire DS28E07 身份生成，以及附带 SHA256SUMS 的 4 平台预编译发布包。",
        },
      ],
      linkPreRelease: `下载 ${S.software.rustPilotReleaseTag}`,
      linkRepo: "software/rust-pilot",
      linkRelease: "跨平台 Release 流水线",
      linkModels: "URDF 与 MuJoCo MJCF",
      ladderHeading: "四级渐进上手阶梯",
      ladderQualifier: "设计阶段参考估价 · 尚未打样或实物实测",
      steps: [
        {
          stage: "Level 0",
          budget: "¥0",
          title: "Rust Pilot 仿真 + URDF / MJCF",
          meta: "0 定制 PCB · 0 h 打印",
          summary:
            "直接运行预编译 rust-pilot-v0.1.0（--sim-demo-pick、分级 MCP、MCAP/OpenPI、LeRobot）与单源 URDF / MuJoCo MJCF（hardware/humanoid-a/description/）。",
          linkLabel: "description/",
          href: H1A_DESCRIPTION_URL,
        },
        {
          stage: "Stage-0A",
          budget: `约 ${formatRmb(S.entryLadder.stage0aRmb)}`,
          title: "零定制 PCB 台架与 04-505 夹具",
          meta: "0 定制 PCB · 约 4–5 h 打印",
          summary:
            "单关节断电跌落与 12 V 制动台架、04-504 STS3215 槽宽公差规及 04-505 手臂归零夹具（0.00 g 支撑、0.407° RSS），先实测再放大。",
          linkLabel: "bench-stage0/",
          href: H1A_STAGE0_URL,
        },
        {
          stage: "Stage-0B",
          budget: `约 ${formatRmb(S.entryLadder.stage0bRmb)}`,
          title: "SO-101 六轴遥操机械臂",
          meta: `0 定制 PCB · 单从臂约 ${formatRmb(S.entryLadder.stage0bSingleArmRmb)}`,
          summary:
            "用现成开源六轴 SO-101 与标准 USB-TTL 总线板，跑通 rwc-pilot 实机 MCP 控制与 LeRobot 真实采数闭环。",
          linkLabel: "Stage-0B 说明",
          href: H1A_STAGE0_URL,
        },
        {
          stage: "Full H1A",
          budget: `${formatRmb(S.bom.totalRmb)}+`,
          title: "完整轮式人形设计稿",
          meta: `${S.electronics.starterPcbTemplatesCount} 份未布线起手板框 · 约 ${S.printing.printHours} h`,
          summary:
            "四象限防撞圈（bumper-ring/）、10/10 原理图 PDF、11/11 未布线起手板框与完整骨架；仅在 Stage-0 与首对口板实测通过后再投入。",
          linkLabel: "bumper-ring/",
          href: H1A_BUMPER_RING_URL,
        },
      ],
      research: {
        tag: "交叉探索 · 仅设计与仿真",
        heading: "机器人嗅觉与味觉研究",
        body: "预印本草案 v0.2、公开数据检验与模块化嗅味觉硬件设计稿（P1 探头、C1 尝味胶囊、G1 气味滤头）——尚无实物打样，未经物理实测。",
        linkPaper: "docs/research/robot-smell-and-taste",
        linkModule: "hardware/taste-module",
      },
    },
    stack: {
      heading: "开放栈与接口",
      intro:
        "覆盖机械 CAD、URDF/MJCF 仿真模型、可点击原理图 PDF、未布线起手板框模板、4 套主机测通固件与 4 平台预编译 Rust Pilot。",
      diagramCaption:
        "RWC-H1A 系统拓扑（PR-001）。每个 H 型接口含 15 根弹簧顶针（电源 6、信号 9、单线 1 Mbps 半双工 TTL 舵机总线）、4 对磁铁与 304 不锈钢机械锁板。",
      copyLabel: "复制",
      copiedLabel: "已复制",
      inspectLabel: "查看",
      layers: [
        {
          name: "机械 CAD 与仿真模型",
          path: "hardware/humanoid-a/",
          license: "CERN-OHL-W-2.0",
          description: `${S.printing.drawingPdfCount} 张工程图 PDF、BOM（有效线束 ${formatInt(S.bom.cablesRows)} 种 / ${formatInt(S.bom.cablesPcs)} 根）、JS-001、单源 URDF / MuJoCo MJCF（description/）、Stage-0 台架（bench-stage0/）、${S.optionKits.k2Code} 手臂归零夹具（0.00 g 支撑、${S.optionKits.k2RssDeg}° RSS）、四象限 bumper-ring/ 与 CONVENTIONS-001。`,
          href: H1A_HARDWARE_URL,
          secondaryLinks: [
            { label: "URDF / MJCF", href: H1A_DESCRIPTION_URL },
            { label: "CONVENTIONS-001", href: H1A_CONVENTIONS_URL },
          ],
        },
        {
          name: `电路板（${S.electronics.schematicPdfCount} 份 PDF · ${S.electronics.starterPcbTemplatesCount} 份起手板框）`,
          path: "hardware/humanoid-a/electronics/",
          license: "CERN-OHL-W-2.0 / CC BY-SA 4.0",
          description: `全部 ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项自研电路板分属 ${S.electronics.kicadProjectsCount} 个 KiCad ${S.electronics.kicadVersion} 过 ERC 工程（${formatInt(S.electronics.kicadComponentsCount)} 器件、${formatInt(S.electronics.kicadNetsCount)} 网络，0 错 0 警、0 TBD-PINOUT），附 ${S.electronics.schematicPdfCount}/${S.electronics.schematicPdfCount} 份可点击原理图 PDF、${S.electronics.starterPcbTemplatesCount}/${S.electronics.starterPcbTemplatesCount} 份未布线起手机械板框 .kicad_pcb 模板、DFM-READINESS-001 与 HARNESS-001。仅限未布线机械模板，尚无走线、Gerber 或贴片坐标。`,
          href: H1A_ELECTRONICS_URL,
          secondaryLinks: [
            { label: "HARNESS-001", href: H1A_HARNESS_URL },
            { label: "DFM-READINESS-001", href: H1A_DFM_READINESS_URL },
          ],
        },
        {
          name: "避障感知、急停与物理取舍",
          path: "RWC-H1A-SENSE-001 / TRADEOFF-001",
          license: "CC BY 4.0 / CERN-OHL-W-2.0",
          description:
            "三层避障/跌落/防撞感知架构（guard-board RP2040、12× VL53L5CX 领圈、8× VL53L4CD 边沿、4× 常闭防撞微动）与双路硬件急停，配第一性原理断电掉臂制动与手臂载荷取舍计算器。",
          href: H1A_SENSE_URL,
          secondaryLinks: [{ label: "TRADEOFF-001", href: H1A_TRADEOFF_URL }],
        },
        {
          name: "四口接口与协议",
          path: "RWC-H1A-PR-001",
          license: "Apache-2.0 / CC BY 4.0",
          description: `核心板 H 版承载 ${S.electronics.coreBoardPorts} 个 H 型承力口（颈、左右肩、腰）及 ${S.electronics.wristSubPorts} 个腕部子口；${S.electronics.hInterfaceContacts} 触点顶针阵列、单线 1 Mbps 半双工 TTL 总线、1-Wire DS28E07 身份识别，按消抖 → 识别 → 5 V → 12 V 顺序上电。`,
          href: H1A_PROTOCOL_URL,
        },
        {
          name: `固件（${S.software.firmwareSuitesCount} 套主机测通套件）`,
          path: "software/humanoid-a/firmware/",
          license: "Apache-2.0",
          description: `C++17 参考固件覆盖 h-core（ESP32-S3）、head-display（${S.electronics.faceDisplay}，${S.software.expressionsCount} 种表情）、hand-v1（STM32G030 吸盘手）与 guard-board（RP2040 感知板），并接入实时 Rust × C++ core_host E2E CI。仅主机编译测通，未上真片。`,
          href: H1A_FIRMWARE_URL,
        },
        {
          name: "上位机、CLI 与 MCP（Python）",
          path: "software/humanoid-a/rwc_h1a/",
          license: "Apache-2.0",
          description: `纯 Python 标准库实现：守护进程 rwc-robotd（Python ${S.software.daemonPythonMin}+）、命令行（rwc、rwc doctor、rwc base-test --wheels-lifted）与 MCP 桥 rwc-mcp（Python ${S.software.cliPythonMin}+）、内置模拟器、安全监督层、局域网配对、agent 技能与 ${S.software.manualsCount} 份手册。`,
          href: H1A_HOST_URL,
          showCommand: true,
        },
        {
          name: "Rust Pilot（rwc-pilot）",
          path: "software/rust-pilot/",
          license: "Apache-2.0",
          description: `纯 Rust 控制栈（#![forbid(unsafe_code)]、0 非测试 .unwrap()/panic!()、${S.software.rustPilotUnitTests} 项单元测试、macOS arm64 ${S.software.rustPilotHeadlessMiB}/${S.software.rustPilotGuiMiB} MiB）：${S.software.rustPilotReleaseTag} 4 平台预发布、UDP/JSON 桥与 .rwcrec 检视、OpenPI π0/π0.5 WS、零依赖 MCAP v0 + Foxglove WS、ControlLease + SafetyRamp + TopologyLock、分级 MCP 与 LeRobot v3.0/v2.0。仅主机仿真。`,
          href: RUST_PILOT_URL,
          secondaryLinks: [{ label: S.software.rustPilotReleaseTag, href: RUST_PILOT_RELEASE_V010_URL }],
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
      bannerTitle: "设计阶段快照（2026 年 12 月）— 尚无实物样机、无布线 PCB、无台架实测",
      bannerBody: `本仓库现已暂停主动维护与开发。全部内容均为设计稿或草案：尚未 3D 打印、装配或台架实测任何实物硬件，无任何布线 PCB / Gerber（11 份 .kicad_pcb 仅为未布线起手机械模板），无安全认证（非 CE/FCC/CCC，非 ISO 协作机器人）。请勿直接照单采购或打印全套约 ${S.printing.printHours} 小时打印件。按“现状（AS IS）”提供，使用风险自担。`,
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
          code: "CONVENTIONS-001",
          title: "坐标系、正方向与线色规范",
          summary: "单页权威坐标系、关节正方向、总线 ID 与全机线色规范（含自动化一致性校验）。",
          href: H1A_CONVENTIONS_URL,
        },
        {
          code: "DFM-READINESS-001",
          title: "制板前 DFM 与 BOM 就绪审计",
          summary: "10 块板自动 MPN、2 oz 铜厚、分体散热焊盘与防呆就绪清单（尚无 Gerber）。",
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
        `全部 ${S.electronics.kicadProjectsCount}/${S.electronics.kicadProjectsCount} 个 KiCad ${S.electronics.kicadVersion} 工程通过实机 ERC（${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项自研板含 guard-board，${formatInt(S.electronics.kicadComponentsCount)} 器件、${formatInt(S.electronics.kicadNetsCount)} 网络，0 错 0 警、0 TBD-PINOUT），附 ${S.electronics.schematicPdfCount}/${S.electronics.schematicPdfCount} 份可点击原理图 PDF、${S.electronics.starterPcbTemplatesCount}/${S.electronics.starterPcbTemplatesCount} 份未布线起手机械 .kicad_pcb 模板、DFM-READINESS-001 与 HARNESS-001。`,
        `4 平台预编译 ${S.software.rustPilotReleaseTag} 二进制（macOS arm64 ${S.software.rustPilotHeadlessMiB}/${S.software.rustPilotGuiMiB} MiB、Linux x86_64/aarch64 树莓派 5、Windows x86_64 附 SHA256SUMS）、${S.software.rustPilotUnitTests} 项单元测试、0 非测试 .unwrap()/panic!()、UDP/JSON 桥、OpenPI π0/π0.5 WS、零依赖 MCAP v0 + Foxglove WS、ControlLease + SafetyRamp + TopologyLock 与纯标准库 Python rwc_h1a。`,
        `${S.software.firmwareSuitesCount} 套主机测通 C++17 参考固件（h-core、head-display、hand-v1、guard-board）与实时 Rust × C++ core_host E2E CI。`,
        `${S.printing.drawingPdfCount} 张工程图 PDF、BOM（有效线束 ${formatInt(S.bom.cablesRows)} 种 / ${formatInt(S.bom.cablesPcs)} 根）、JS-001、单源 URDF / MuJoCo MJCF（description/）、Stage-0 台架（bench-stage0/）、${S.optionKits.k2Code} 手臂归零夹具（0.00 g 支撑、${S.optionKits.k2RssDeg}° RSS）、四象限 bumper-ring/ 与 CONVENTIONS-001。`,
        `预发布版本 ${S.releaseTag} 中的 STL/DXF 与参数化脚本（MANIFEST.md），以及 SENSE-001、STATUS-001、TRADEOFF-001、BRINGUP-001 与 AGENT_TASKS.json 中 ${S.contribute.openAgentTasksCount} 项开放任务。`,
        "可换面部（F0–F3）、腕部末端（P1、V1、T1）、6 套选配打印套件（G1、J1、K1、W-SHIM、M1、04-505）及嗅味觉研究（docs/research/robot-smell-and-taste/、hardware/taste-module/）。",
      ],
      missingHeading: "尚未完成 / 待台架实测风险",
      missing: [
        `零实物样机与零台架实测——没有任何零件被打印、装配、称重或通电；${S.electronics.starterPcbTemplatesCount}/${S.electronics.starterPcbTemplatesCount} 份 .kicad_pcb 仅为未布线起手机械模板（0 走线、0 Gerber、0 贴片坐标——严禁制板或通电）。`,
        `断电掉臂风险（TRADEOFF-001）：急停断电空手掉臂计算峰值 ${S.bounds.armDropUnloadedN} N（持 300 g 达 ${S.bounds.armDropLoadedN} N，远超 ISO/TS 15066 头骨上限 ${S.bounds.isoSkullLimitN} N），须先跑 Stage-0A 单舵机 12 V 短接制动台架（B2）或改用失电电磁抱闸（B3）。`,
        `手臂持续载荷上限（TRADEOFF-001）：基线全姿态可持续上限仅 ${S.bounds.baselineContArmCeilingG} g（持 150 g 在 5/5 姿态均触发 1.5×/5 s 自动收臂），须采纳 A1+A2 升级（0.8 N·m 肩弹簧 + 双肘 STS3250，降至 ≤ ${S.bounds.a1a2MaxLoadRatio}×）或下调持续标称至 ≤ 40 g。`,
        `底盘与散热边界：未实测 ST3215 断电反拖阻尼前，坡度 > ${S.bounds.slopeRollAwayDeg}° 存在自溜风险；最大可越坎 ${S.bounds.maxThresholdMm} mm（< ${S.bounds.thresholdRefMm} mm）；通风半堵自然对流达 ${S.bounds.peakConvectionBlockedLowC}–${S.bounds.peakConvectionBlockedHighC} °C（进入 PETG Tg ${S.bounds.petgTgRangeC}）。`,
        "全部 4 套固件、Python 上位机与 Rust Pilot（含 rust-pilot-v0.1.0 二进制）从未在真片或真机上运行（仅主机仿真 / 协议回环）；缺少实测扭矩、传感器、温升与续航数据。",
        `BOM 中 ${S.bom.estimatedPct.toFixed(1)}% 为估价项（不含 NRE、MOQ、运费及尚未查价的急停按钮、4 种感知板、防撞微动与 3 颗 USB 集线器）；另有 ${S.bom.hardwarePendingHoleRows} 项紧固件（${S.bom.hardwarePendingHolePcs} 件）待 STEP/实物核对；无安全认证；全部画面为 CAD 渲染图（以工程图 PDF 为准）。`,
      ],
      contribute: {
        heading: "参与协作（人类工程师与 AI Agent）",
        tag: `${S.contribute.openAgentTasksCount} 项开放任务 · 严守零虚构规范`,
        body: "人类贡献者与编程 Agent 共用同一套开放入口：先读仓库工程约束，再从机器可读清单认领任务、按模块模板扩展磁吸硬件或加载协作技能。",
        links: [
          { label: "AGENTS.md", href: AGENTS_MD_URL },
          { label: `AGENT_TASKS.json（${S.contribute.openAgentTasksCount} 项任务）`, href: AGENT_TASKS_URL },
          { label: "hardware/modules/_template/", href: MODULE_TEMPLATE_URL },
          { label: "skills/rwc-contributor/SKILL.md", href: CONTRIBUTOR_SKILL_URL },
        ],
      },
    },
    footer: {
      mission: "由 AI 自主衍生的物理形态。 / Hardware derived by AI.",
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
        agents: "AGENTS.md 与任务清单",
        licensing: "LICENSING.md",
        hardware: "hardware/humanoid-a",
        electronics: `电路板（${S.electronics.schematicPdfCount} PDF / ${S.electronics.starterPcbTemplatesCount} 板框）`,
        harness: "HARNESS-001 线束表",
        safetyDocs: "SENSE / STATUS / TRADEOFF",
        stage0: "bench-stage0 零 PCB 台架",
        software: "software/humanoid-a",
        rustPilot: "software/rust-pilot",
        protocol: "PR-001 协议",
        smellTaste: "嗅觉与味觉研究",
        privacy: "隐私政策",
        terms: "服务条款",
        docs: "文档站点",
      },
    },
  },
};
