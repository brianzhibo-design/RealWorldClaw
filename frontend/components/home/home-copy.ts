import { H1A_SPECS, formatInt, formatRmb } from "@/lib/h1a-specs";
import {
  H1A_ELECTRONICS_URL,
  H1A_FIRMWARE_URL,
  H1A_HARDWARE_URL,
  H1A_HARNESS_URL,
  H1A_HOST_URL,
  H1A_PROTOCOL_URL,
  LICENSING_URL,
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
  secondaryLink?: { label: string; href: string };
  showCommand?: boolean;
}

export interface HomeCopy {
  skipToContent: string;
  navAria: string;
  langAria: string;
  nav: {
    h1a: string;
    modules: string;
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
    availableHeading: string;
    available: string[];
    missingHeading: string;
    missing: string[];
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
      licensing: string;
      hardware: string;
      electronics: string;
      harness: string;
      software: string;
      rustPilot: string;
      protocol: string;
      facesHands: string;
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
      stack: "Stack",
      status: "Status",
      github: "GitHub",
    },
    hero: {
      headlineLines: ["Give every", "AI a body"],
      lead: "Open modules, interfaces, and protocols — 3D-printing first, so the open-source community can build better bodies for AI agents. First full-body design:\u00A0RWC-H1A.",
      subline: "让每个 AI 拥有身体 · 3D\u00A0打\u2060印优先的开源模块、接口与协议",
      sublineLang: "zh-CN",
      ctaGithub: "View on GitHub",
      ctaExplore: "Explore RWC-H1A",
      ctaDiscussions: "Discussions",
      statusPill: "Design stage · Dec 2026 · No physical prototype yet",
      statusNote: "Maintenance paused snapshot · 3D CAD renders, not photographs.",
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
          note: "Excl. NRE, MOQ & shipping",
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
      downloadElectronics: `Electronics (${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} KiCad drafts)`,
      downloadHarness: "Pin-to-pin harness (HARNESS-001)",
      downloadManifest: "Release manifest (MANIFEST.md)",
      specsHeading: "Key specifications",
      specsQualifier: "Estimated / calculated — zero hardware tested",
      specsFootnote:
        "All H1A structural parts specify desktop FDM printing in PETG and TPU 95A (the earlier v2 small-module interface targets PLA or PETG with a 0.4 mm nozzle). Figures come directly from bom-summary.json and calc-results.json.",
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
          detail: `+${formatRmb(S.bom.dualS3UpgradeDeltaRmb)} est. to upgrade both elbows to ${S.kinematics.defaultShoulderPitchServo}`,
        },
        {
          label: "Est. marginal BOM",
          value: formatRmb(S.bom.totalRmb),
          detail: `${S.bom.pagePricedPct}% page-priced / ${S.bom.estimatedPct}% est. · excl. NRE, MOQ & shipping`,
        },
        {
          label: "Arm payload (est.)",
          value: `≤ ${S.kinematics.payloadContinuousG} g cont. / ${S.kinematics.payloadShortDurationG} g short`,
          detail: "Straight-arm S2 abduction limits apply; single-arm reach",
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
            "Locking 22 mm E-STOP switch at top of spine cuts the entire 12 V rail.",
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
        "One shared robot body accepts four interchangeable face shells, multiple wrist effectors, and low-cost printable accessories. Optional kits are excluded from the main BOM.",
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
          summary: `Smart I²C module, −40 kPa target vacuum, Ø30 mm bellows cup (${S.optionKits.v1Hours} h print).`,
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
      ],
      legacy: {
        heading: "Earlier v2 3-port core board (Draft A)",
        tag: "Distinct from H1A’s 4-port board",
        body: `KiCad 10 schematic (5 sheets), ERC report, BOM, and unrouted ${S.electronics.v2CoreBoardSizeMm} mm placement preview for the earlier ${S.electronics.v2InterfaceContacts}-contact v2 small-module interface (ports P1–P3). Not routed, no Gerber files, and distinct from RWC-H1A’s ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} custom board entries (which have separate un-ERC’d, unrouted KiCad 10+ schematic drafts across ${S.electronics.kicadProjectsCount} projects).`,
        captureNote:
          "The repository also retains the earlier single-arm capture-core software draft (rule-based checks during recording, LeRobot v3.0 export, simulation only).",
        imageAlt: "Earlier v2 3-port core board Draft A unrouted placement preview from KiCad",
        imageCaption: "Unrouted KiCad placement preview — USB-C, buttons, LEDs, and U3 show pads only.",
        linkBoard: "hardware/core-board",
        linkStandard: "v2 draft standard (ZH)",
      },
    },
    stack: {
      heading: "Open stack & interfaces",
      intro:
        "From CAD drawings and connector pinouts down to firmware and an agent-ready MCP bridge. You can boot the host stack and built-in simulator on any laptop without hardware.",
      diagramCaption:
        "RWC-H1A system topology (PR-001). Each H-interface carries 15 pogo pins (6 power, 9 signal, single-wire 1 Mbps half-duplex TTL servo bus), 4 magnet pairs, and a 304 stainless mechanical latch.",
      copyLabel: "Copy",
      copiedLabel: "Copied",
      inspectLabel: "Inspect",
      layers: [
        {
          name: "Mechanical & CAD",
          path: "hardware/humanoid-a/",
          license: "CERN-OHL-W-2.0",
          description: `${S.printing.drawingPdfCount} PDF engineering drawings (assemblies, exploded views, PC flat patterns, wrist tools, and calibration/bench kits), BOM (${formatInt(S.bom.cablesRows)} cable rows / ${formatInt(S.bom.cablesPcs)} pcs), calculation report (JS-001), plus STL/DXF and build123d scripts in pre-release ${S.releaseTag}.`,
          href: H1A_HARDWARE_URL,
        },
        {
          name: `Electronics (${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} drafts)`,
          path: "hardware/humanoid-a/electronics/",
          license: "CERN-OHL-W-2.0 / CC BY-SA 4.0",
          description: `All ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} custom board entries drafted across ${S.electronics.kicadProjectsCount} KiCad 10+ schematic projects (${formatInt(S.electronics.kicadComponentsCount)} components, ${formatInt(S.electronics.kicadNetsCount)} nets), automated verify_all.py, and pin-to-pin HARNESS-001. Un-ERC’d drafts (${S.electronics.tbdPinoutSymbols}/${S.electronics.tbdPinoutInstances} TBD-PINOUT); no PCB, Gerber, or PnP yet.`,
          href: H1A_ELECTRONICS_URL,
          secondaryLink: { label: "HARNESS-001", href: H1A_HARNESS_URL },
        },
        {
          name: "4-port interface & protocol",
          path: "RWC-H1A-PR-001",
          license: "Apache-2.0 / CC BY 4.0",
          description: `${S.electronics.coreBoardPorts} load-bearing H-interface ports on Core Board H (neck, L/R shoulders, waist) plus ${S.electronics.wristSubPorts} parent-gated wrist sub-ports. ${S.electronics.hInterfaceContacts}-contact pogo array, single-wire 1 Mbps half-duplex TTL bus, 1-Wire DS28E07 ID, and debounce → ID → 5 V → 12 V sequencing.`,
          href: H1A_PROTOCOL_URL,
        },
        {
          name: "Firmware (h-core & head-display)",
          path: "software/humanoid-a/firmware/",
          license: "Apache-2.0",
          description: `C++17 firmware for ${S.electronics.coreMcu}: manifest SHA-256 digest checks, per-port protection limits, safe-stop handling, and the ${S.electronics.faceDisplay} renderer (${S.software.expressionsCount} expressions + face safe areas). Verified via host-compiled test suites only.`,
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
          description:
            "Brain-agnostic deterministic Rust control stack (#![forbid(unsafe_code)] across 4 crates): 200 Hz default (50–1000 Hz) reflex loop, byte-exact h-core v2.1 codec, native stdio MCP, Skydive-ready egui desktop GUI (--features gui), local Ollama/vLLM/llama.cpp + opt-in gpt-6.1-terra / Gemini Live. 1.2 MiB headless / 5.4 MiB GUI on macOS arm64; host simulation only, untested on real hardware.",
          href: RUST_PILOT_URL,
        },
        {
          name: "Multi-licensing",
          path: "LICENSING.md",
          license: "Open source",
          description: `Software: Apache-2.0. Hardware & CAD generator scripts (hardware/, including RWC_Passive_ID.kicad_sym): CERN-OHL-W-2.0. Specifications (docs/specs/): CC BY 4.0. Exceptions: ${S.electronics.ccBySaH1aSymLibs} H1A .kicad_sym libraries, RWC_Core.kicad_sym, and rwc-module-standard-v1.md are CC BY-SA 4.0; earlier releases remain MIT.`,
          href: LICENSING_URL,
        },
      ],
      licenseFootnote: "Files carrying their own license notice follow that notice; third-party files keep their own licenses.",
    },
    status: {
      heading: "Engineering status",
      bannerTitle: "Design snapshot, on hold — December 2026",
      bannerBody:
        `Active maintenance and development are paused. Everything here is a design draft: zero physical hardware has been printed, built, or tested, and nothing is safety-certified (not CE, FCC, CCC, or ISO collaborative). Do not order parts or print the full ~${S.printing.printHours} h kit directly. Provided “AS IS”; use at your own risk.`,
      availableHeading: "Available in the repo now",
      available: [
        `${S.printing.drawingPdfCount} PDF engineering drawings, itemized BOM (${formatInt(S.bom.cablesRows)} cable rows / ${formatInt(S.bom.cablesPcs)} pcs), print plans, and JS-001 calculation report.`,
        `STL/DXF files and generator scripts under pre-release ${S.releaseTag} (indexed in MANIFEST.md).`,
        `All ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} custom board entries have KiCad 10+ schematic drafts across ${S.electronics.kicadProjectsCount} projects (${formatInt(S.electronics.kicadComponentsCount)} components, ${formatInt(S.electronics.kicadNetsCount)} nets), verify_all.py, and pin-to-pin HARNESS-001.`,
        "Swappable face shells (F0–F3), wrist modules (P1, V1, T1), and 5 optional printable kits (G1, J1, K1, W-SHIM, M1).",
        `Stdlib-only rwc_h1a Python host (rwc-robotd, --sim, rwc doctor, rwc base-test, MCP bridge, ${S.software.manifestsCount} manifests, ${S.software.manualsCount} manuals) plus Rust Pilot (rwc-pilot) control stack.`,
        "Host-compiled h-core and head-display C++17 firmware with desktop unit and protocol checks.",
        "Earlier v2 8-contact module standard draft and 3-port Core Board Draft A KiCad 10 schematic.",
      ],
      missingHeading: "Not done yet / open gaps",
      missing: [
        "Zero physical prototypes — no part has been printed, assembled, weighed, or powered on.",
        `All ${S.electronics.kicadProjectsCount} KiCad 10+ schematic projects are un-ERC’d drafts (${S.electronics.tbdPinoutSymbols}/${S.electronics.tbdPinoutInstances} TBD-PINOUT placeholders); zero routed PCB, Gerber, or PnP files exist — do not manufacture or energize.`,
        "Firmware, Python host, and Rust Pilot have never run on real hardware (host simulation / loopback only); no measured torque, thermal, or runtime data.",
        `${S.bom.estimatedPct}% of the BOM is estimated (excl. NRE, MOQ, shipping); power margins and un-priced items (e.g. 3× USB hubs) await schematic lock-in.`,
        `Calculated physical bounds: unpowered slope roll-away risk > ${S.bounds.slopeRollAwayDeg}° until ST3215 backdrive torque is measured; ${S.bounds.maxThresholdMm} mm max threshold (< ${S.bounds.thresholdRefMm} mm); peak half-blocked convection reaches ${S.bounds.peakConvectionBlockedLowC}–${S.bounds.peakConvectionBlockedHighC} °C (entering PETG Tg ${S.bounds.petgTgRangeC}).`,
        "No safety certification and no human or proximity sensors; full-body and base renders reflect the widened dual-6806-2RS wheel bay (+19 mm track radius), though all images are CAD renders (not photographs) and PDF drawings take precedence.",
        `${S.bom.hardwarePendingHoleRows} fastener entries (${S.bom.hardwarePendingHolePcs} pcs) remain pending physical/STEP hole verification; repository is paused from active maintenance.`,
      ],
    },
    footer: {
      mission: "Give every AI a body. / 让每个 AI 拥有身体。",
      licenses: `Software Apache-2.0 · Hardware CERN-OHL-W-2.0 (incl. RWC_Passive_ID.kicad_sym) · Specs CC BY 4.0 · ${S.electronics.ccBySaH1aSymLibs} H1A + RWC_Core.kicad_sym CC BY-SA 4.0`,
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
        licensing: "LICENSING.md",
        hardware: "hardware/humanoid-a",
        electronics: `Electronics (${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} drafts)`,
        harness: "HARNESS-001",
        software: "software/humanoid-a",
        rustPilot: "software/rust-pilot",
        protocol: "PR-001 Protocol",
        facesHands: "FH-001 Faces & Hands",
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
      stack: "开放架构",
      status: "当前状态",
      github: "GitHub",
    },
    hero: {
      headlineLines: ["让每个 AI", "拥有身体"],
      lead: "持续设计开放的模块、组件、接口与协议，优先考虑 3D\u00A0打\u2060印，让开源社区能不断为 AI\u00A0agent 做出更好的身体。",
      leadTail: "首个整机设计：RWC-H1A 轮式人形。",
      subline: "Give every AI a body · Open-source 3D-printable robotics draft",
      sublineLang: "en",
      ctaGithub: "访问 GitHub 仓库",
      ctaExplore: "查看 RWC-H1A",
      ctaDiscussions: "参与讨论",
      statusPill: "设计阶段 · 2026 年 12 月 · 尚无实物样机",
      statusNote: "暂停维护快照 · 全部画面为三维 CAD 渲染图，非实物照片。",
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
          note: "不含 NRE、MOQ 与运费",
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
      downloadElectronics: `电路板草案（${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项）`,
      downloadHarness: "针到针线束表（HARNESS-001）",
      downloadManifest: "发布清单（MANIFEST.md）",
      specsHeading: "核心规格",
      specsQualifier: "全部为估算 / 计算值 · 未经真机测试",
      specsFootnote:
        "H1A 整机结构件按桌面 FDM 打印 PETG 与 TPU 95A 设计（早期 v2 小接口标准面向 0.4 mm 喷嘴 PLA/PETG）。数值直接取自 bom-summary.json 与 calc-results.json。",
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
          detail: `双肘 S3 换用 ${S.kinematics.defaultShoulderPitchServo} 约增 ${formatRmb(S.bom.dualS3UpgradeDeltaRmb)}`,
        },
        {
          label: "单台边际 BOM 估价",
          value: formatRmb(S.bom.totalRmb),
          detail: `页价 ${S.bom.pagePricedPct}% / 估价 ${S.bom.estimatedPct}% · 不含 NRE、MOQ 与运费`,
        },
        {
          label: "单臂推荐负载（估）",
          value: `持续 ≤ ${S.kinematics.payloadContinuousG} g / 短时 ${S.kinematics.payloadShortDurationG} g`,
          detail: "直臂侧摆须遵守 S2 角度限值",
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
            "顶部 22 mm 自锁急停按钮，按下直接切断整机 12 V 供电。",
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
        "同一副机身兼容 4 种可换面部前壳、多种磁吸腕部末端与低成本打印附件。所有选配套件均不计入整机 BOM 合计。",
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
          summary: `智能 I²C 模块，目标真空 −40 kPa，Φ30 mm 风琴吸盘（打印约 ${S.optionKits.v1Hours} h）。`,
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
      ],
      legacy: {
        heading: "早期 v2 三口核心板（A 版草案）",
        tag: "非 H1A 四口核心板",
        body: `对应早期 ${S.electronics.v2InterfaceContacts} 触点 v2 小模块标准的 KiCad 10 原理图（5 页）、ERC 报告、BOM 及 ${S.electronics.v2CoreBoardSizeMm} mm 未布线摆放预览（P1–P3 三口）。未布线、无 Gerber，且与 RWC-H1A 的 ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项自研电路板为不同设计（后者另含 ${S.electronics.kicadProjectsCount} 个未跑 ERC、未布线的 KiCad 10+ 原理图工程）。`,
        captureNote:
          "仓库同时保留早期单臂“采集核心”软件草案（采集期规则质检、导出 LeRobot v3.0 数据集，仅在仿真下自测）。",
        imageAlt: "早期 v2 三口核心板 A 版 KiCad 未布线摆放预览图",
        imageCaption: "KiCad 未布线摆放预览：USB-C、按键、LED 与 U3 仅显示焊盘。",
        linkBoard: "hardware/core-board",
        linkStandard: "v2 标准草案",
      },
    },
    stack: {
      heading: "开放栈与接口",
      intro: "覆盖机械 CAD 图纸、接口协议、嵌入式固件与 agent MCP 桥。无需实体机器人，在普通电脑上即可启动内置模拟器体验上位机链路。",
      diagramCaption:
        "RWC-H1A 系统拓扑（PR-001）。每个 H 型接口含 15 根弹簧顶针（电源 6、信号 9、单线 1 Mbps 半双工 TTL 舵机总线）、4 对磁铁与 304 不锈钢机械锁板。",
      copyLabel: "复制",
      copiedLabel: "已复制",
      inspectLabel: "查看",
      layers: [
        {
          name: "机械 CAD 与工程图",
          path: "hardware/humanoid-a/",
          license: "CERN-OHL-W-2.0",
          description: `${S.printing.drawingPdfCount} 张工程图 PDF（总装、爆炸、连接、PC 展开、腕部末端及校准/维护套件）、BOM（线束 ${formatInt(S.bom.cablesRows)} 种 / ${formatInt(S.bom.cablesPcs)} 根）、计算书（JS-001）；STL/DXF 与 build123d 生成脚本发布在预发布版本 ${S.releaseTag}。`,
          href: H1A_HARDWARE_URL,
        },
        {
          name: `电路板草案（${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项）`,
          path: "hardware/humanoid-a/electronics/",
          license: "CERN-OHL-W-2.0 / CC BY-SA 4.0",
          description: `全部 ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项自研电路板均已有原理图草案，共 ${S.electronics.kicadProjectsCount} 个 KiCad 10+ 原理图工程（${formatInt(S.electronics.kicadComponentsCount)} 器件、${formatInt(S.electronics.kicadNetsCount)} 网络），配统一 verify_all.py 与针到针 HARNESS-001。均未跑 ERC（${S.electronics.tbdPinoutSymbols}/${S.electronics.tbdPinoutInstances} TBD-PINOUT），尚无 PCB、Gerber 或贴片坐标。`,
          href: H1A_ELECTRONICS_URL,
          secondaryLink: { label: "HARNESS-001", href: H1A_HARNESS_URL },
        },
        {
          name: "四口接口与协议",
          path: "RWC-H1A-PR-001",
          license: "Apache-2.0 / CC BY 4.0",
          description: `核心板 H 版承载 ${S.electronics.coreBoardPorts} 个 H 型承力口（颈、左右肩、腰）及 ${S.electronics.wristSubPorts} 个腕部子口；${S.electronics.hInterfaceContacts} 触点顶针阵列、单线 1 Mbps 半双工 TTL 总线、1-Wire DS28E07 身份识别，按消抖 → 识别 → 5 V → 12 V 顺序上电。`,
          href: H1A_PROTOCOL_URL,
        },
        {
          name: "固件（h-core / head-display）",
          path: "software/humanoid-a/firmware/",
          license: "Apache-2.0",
          description: `基于 ${S.electronics.coreMcu} 的 C++17 固件：清单 SHA-256 摘要核验、分口保护限值与 safe-stop，以及 ${S.electronics.faceDisplay} 面部屏渲染（${S.software.expressionsCount} 种表情与面型安全区）。仅在电脑端主机编译测通。`,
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
          description:
            "无厂商锁定的确定性 Rust 控制栈（4 个 crate 全启用 #![forbid(unsafe_code)]）：默认 200 Hz（50–1000 Hz）反射环、字节精确 h-core v2.1 编解码、原生 stdio MCP、支持 Skydive 的 egui 桌面界面（--features gui）、本地 Ollama/vLLM/llama.cpp 及可选 gpt-6.1-terra / Gemini Live。macOS arm64 无头版 1.2 MiB / GUI 版 5.4 MiB；仅主机仿真，未在真机测试。",
          href: RUST_PILOT_URL,
        },
        {
          name: "多许可证授权",
          path: "LICENSING.md",
          license: "开源",
          description: `软件：Apache-2.0；硬件与 CAD 生成脚本（hardware/，含 RWC_Passive_ID.kicad_sym）：CERN-OHL-W-2.0；规范文档（docs/specs/）：CC BY 4.0。例外：${S.electronics.ccBySaH1aSymLibs} 个 H1A .kicad_sym 符号库、RWC_Core.kicad_sym 与 rwc-module-standard-v1.md 为 CC BY-SA 4.0；更早发布版本沿用 MIT。`,
          href: LICENSING_URL,
        },
      ],
      licenseFootnote: "自带许可证声明的文件与目录按各自声明执行；第三方文件保留原许可。",
    },
    status: {
      heading: "工程状态",
      bannerTitle: "2026 年 12 月设计快照 · 暂停主动维护",
      bannerBody: `本仓库现已暂停主动维护与开发。全部内容均为设计稿或草案：尚未 3D 打印、装配或测试任何实物硬件，无任何安全认证（非 CE/FCC/CCC，非 ISO 协作机器人）。请勿直接照单采购或打印全套约 ${S.printing.printHours} 小时打印件。按“现状（AS IS）”提供，使用风险自担。`,
      availableHeading: "仓库内已有内容",
      available: [
        `${S.printing.drawingPdfCount} 张工程图 PDF、完整 BOM（线束 ${formatInt(S.bom.cablesRows)} 种 / ${formatInt(S.bom.cablesPcs)} 根）、打印计划与 JS-001 计算书。`,
        `预发布版本 ${S.releaseTag} 中的 STL/DXF 与参数化生成脚本（索引见 MANIFEST.md）。`,
        `全部 ${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal} 项自研电路板均已有 KiCad 10+ 原理图草案（${S.electronics.kicadProjectsCount} 个工程、${formatInt(S.electronics.kicadComponentsCount)} 器件、${formatInt(S.electronics.kicadNetsCount)} 网络），配 verify_all.py 与针到针 HARNESS-001。`,
        "可换面部（F0–F3）、腕部末端（P1、V1、T1）与 5 套选配打印套件（G1、J1、K1、W-SHIM、M1）。",
        `纯标准库 rwc_h1a Python 上位机（rwc-robotd、--sim、rwc doctor、rwc base-test、MCP 桥、${S.software.manifestsCount} 份清单、${S.software.manualsCount} 份手册）及 Rust Pilot（rwc-pilot）控制栈。`,
        "h-core 与 head-display 两套 C++17 固件及主机编译单元/协议对照测试。",
        "早期 v2 八触点模块标准草案与三口核心板 A 版 KiCad 10 原理图。",
      ],
      missingHeading: "尚未完成 / 已知缺口",
      missing: [
        "零实物样机——没有任何零件被打印、装配、称重或通电。",
        `全部 ${S.electronics.kicadProjectsCount} 个 KiCad 10+ 原理图工程均未跑 ERC（含 ${S.electronics.tbdPinoutSymbols}/${S.electronics.tbdPinoutInstances} TBD-PINOUT 占位符号）；尚无布线 PCB、Gerber 与贴片坐标文件——严禁制板或通电。`,
        "固件、Python 上位机与 Rust Pilot 从未在真机上运行（仅主机仿真 / 协议回环）；缺少实测扭矩、温升与续航数据。",
        `BOM 中 ${S.bom.estimatedPct}% 为估价项（不含 NRE、MOQ 与运费）；部分供电余量与未计价项（如 3 颗 USB 集线器）待原理图定型复核。`,
        `计算物理边界：未实测 ST3215 断电反拖阻尼前，坡度 > ${S.bounds.slopeRollAwayDeg}° 存在自溜风险；最大可越坎 ${S.bounds.maxThresholdMm} mm（< ${S.bounds.thresholdRefMm} mm 门槛）；通风半堵峰值自然对流达 ${S.bounds.peakConvectionBlockedLowC}–${S.bounds.peakConvectionBlockedHighC} °C（进入 PETG Tg ${S.bounds.petgTgRangeC}）。`,
        "无安全认证，不含人体或近距安全传感器；整机与底盘渲染图已反映双 6806-2RS 轮舱加宽（轮心半径 +19 mm），但全部画面仍为 CAD 渲染图（非实物照片），细节以工程图 PDF 为准。",
        `另有 ${S.bom.hardwarePendingHoleRows} 项紧固件（${S.bom.hardwarePendingHolePcs} 件）孔位待实物 / STEP 核对补全；仓库目前暂停主动维护。`,
      ],
    },
    footer: {
      mission: "让每个 AI 拥有身体。 / Give every AI a body.",
      licenses: `软件 Apache-2.0 · 硬件 CERN-OHL-W-2.0（含 RWC_Passive_ID.kicad_sym）· 规范 CC BY 4.0 · ${S.electronics.ccBySaH1aSymLibs} 个 H1A + RWC_Core.kicad_sym CC BY-SA 4.0`,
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
        licensing: "LICENSING.md",
        hardware: "hardware/humanoid-a",
        electronics: `电路板草案（${S.electronics.boardEntriesDrafted}/${S.electronics.boardEntriesTotal}）`,
        harness: "HARNESS-001 线束表",
        software: "software/humanoid-a",
        rustPilot: "software/rust-pilot",
        protocol: "PR-001 协议",
        facesHands: "FH-001 面部与手部",
        privacy: "隐私政策",
        terms: "服务条款",
        docs: "文档站点",
      },
    },
  },
};
