/**
 * RealWorldClaw (RWC) 2.5D Isometric Character & AI-Derived Avatar Rig Module
 *
 * Zero-dependency browser UMD/IIFE + Node CommonJS/ESM-interop module exposing
 * `window.__RWC_ISO_CHARACTERS__` (and `module.exports` in CommonJS).
 *
 * Pure React-`h` (`react.createElement`) SVG render helpers — zero `innerHTML`,
 * zero external dependencies, deterministic 30-degree isometric geometry.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module && typeof module.exports === "object") {
    module.exports = api;
  }
  if (root) {
    root.__RWC_ISO_CHARACTERS__ = api;
  }
  if (typeof window !== "undefined" && window) {
    window.__RWC_ISO_CHARACTERS__ = api;
  }
  if (typeof globalThis !== "undefined" && globalThis) {
    globalThis.__RWC_ISO_CHARACTERS__ = api;
  }
})(
  typeof globalThis !== "undefined"
    ? globalThis
    : (typeof window !== "undefined" ? window : this),
  function () {
    "use strict";

    var VERSION = "1.0.0";
    var COS30 = 0.8660254;
    var SIN30 = 0.5;
    var MONO_FONT = "var(--ds-font-family-code, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace)";
    var SANS_FONT = "var(--dsw-font-family, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif)";

    var ISO_PALETTE = Object.freeze({
      obsidian: "#0E1114",
      obsidianMid: "#171C23",
      obsidianLight: "#252C36",
      titaniumTop: "#E2E0D8",
      titaniumLeft: "#B5BBC4",
      titaniumRight: "#7A8494",
      steelTop: "#94A3B8",
      steelLeft: "#64748B",
      steelRight: "#475569",
      ink: "#F4F1EA",
      inkMuted: "#8C95A3",
      orange: "#FF5416",
      orangeGlow: "#FF6B35",
      orangeSoft: "#FF9B71",
      orangeMid: "#D9440D",
      orangeDeep: "#9A3412",
      emerald: "#22C55E",
      emeraldBright: "#4ADE80",
      emeraldMid: "#16A34A",
      emeraldDeep: "#14532D",
      cyan: "#38BDF8",
      cyanBright: "#7DD3FC",
      cyanMid: "#0284C7",
      cyanDeep: "#0C4A6E",
      amber: "#F59E0B",
      amberBright: "#FCD34D",
      amberMid: "#D97706",
      amberDeep: "#92400E",
      red: "#EF4444",
      redBright: "#FCA5A5",
      redDeep: "#7F1D1D",
      gold: "#FBBF24",
    });

    // -------------------------------------------------------------------------
    // 1. Core 30-degree Isometric Geometry Helpers
    // -------------------------------------------------------------------------

    function createIsoProjector(ox, oy, scale) {
      var originX = Number(ox || 0);
      var originY = Number(oy || 0);
      var s = Number(scale || 24);
      var fn = function proj(x, y, z) {
        var zz = z == null ? 0 : z;
        return [
          +(originX + (x - y) * COS30 * s).toFixed(1),
          +(originY + (x + y) * SIN30 * s - zz * s).toFixed(1),
        ];
      };
      fn.origin = [originX, originY];
      fn.scale = s;
      return fn;
    }

    function detectProjScale(proj) {
      if (proj && typeof proj.scale === "number" && proj.scale > 0) {
        return proj.scale;
      }
      if (typeof proj === "function") {
        var p0 = proj(0, 0, 0);
        var p1 = proj(0, 0, 1);
        var dz = Math.abs(p0[1] - p1[1]);
        if (dz > 1) return dz;
      }
      return 24;
    }

    function isoPts(pts) {
      return pts
        .map(function (pt) {
          return pt[0] + "," + pt[1];
        })
        .join(" ");
    }

    function isoBoxFaces(proj, x, y, z, dx, dy, dz) {
      var p000 = proj(x, y, z);
      var p100 = proj(x + dx, y, z);
      var p110 = proj(x + dx, y + dy, z);
      var p010 = proj(x, y + dy, z);
      var p001 = proj(x, y, z + dz);
      var p101 = proj(x + dx, y, z + dz);
      var p111 = proj(x + dx, y + dy, z + dz);
      var p011 = proj(x, y + dy, z + dz);
      return {
        top: isoPts([p001, p101, p111, p011]),
        left: isoPts([p011, p111, p110, p010]),
        right: isoPts([p101, p111, p110, p100]),
        bottom: isoPts([p000, p100, p110, p010]),
        centerTop: proj(x + dx * 0.5, y + dy * 0.5, z + dz),
        centerBottom: proj(x + dx * 0.5, y + dy * 0.5, z),
        corners: {
          p000: p000,
          p100: p100,
          p110: p110,
          p010: p010,
          p001: p001,
          p101: p101,
          p111: p111,
          p011: p011,
        },
      };
    }

    function isoBoxScreenBounds(proj, x, y, z, dx, dy, dz) {
      var f = isoBoxFaces(proj, x, y, z, dx, dy, dz);
      var list = [
        f.corners.p000,
        f.corners.p100,
        f.corners.p110,
        f.corners.p010,
        f.corners.p001,
        f.corners.p101,
        f.corners.p111,
        f.corners.p011,
      ];
      var minX = Infinity;
      var minY = Infinity;
      var maxX = -Infinity;
      var maxY = -Infinity;
      for (var i = 0; i < list.length; i++) {
        if (list[i][0] < minX) minX = list[i][0];
        if (list[i][0] > maxX) maxX = list[i][0];
        if (list[i][1] < minY) minY = list[i][1];
        if (list[i][1] > maxY) maxY = list[i][1];
      }
      return {
        x1: +minX.toFixed(1),
        y1: +minY.toFixed(1),
        x2: +maxX.toFixed(1),
        y2: +maxY.toFixed(1),
      };
    }

    function renderIsoPrism(h, proj, opts) {
      var o = opts || {};
      var f = isoBoxFaces(proj, o.x || 0, o.y || 0, o.z || 0, o.dx || 1, o.dy || 1, o.dz || 1);
      var stroke = o.stroke != null ? o.stroke : "rgba(244,241,234,0.14)";
      var strokeWidth = o.strokeWidth != null ? o.strokeWidth : 0.75;
      var gProps = { opacity: o.opacity != null ? o.opacity : 1 };
      if (o.key != null) gProps.key = o.key;
      if (o.className) gProps.className = o.className;
      return h(
        "g",
        gProps,
        h("polygon", {
          points: f.left,
          fill: o.leftFill || "#1E242D",
          stroke: stroke,
          strokeWidth: strokeWidth,
          strokeLinejoin: "round",
        }),
        h("polygon", {
          points: f.right,
          fill: o.rightFill || "#14181F",
          stroke: stroke,
          strokeWidth: strokeWidth,
          strokeLinejoin: "round",
        }),
        h("polygon", {
          points: f.top,
          fill: o.topFill || "#2E3642",
          stroke: stroke,
          strokeWidth: strokeWidth,
          strokeLinejoin: "round",
        })
      );
    }

    // -------------------------------------------------------------------------
    // 2. Bilingual Roster & AI Evolution Stage Metadata
    // -------------------------------------------------------------------------

    var CHARACTER_ROSTER = Object.freeze([
      Object.freeze({
        id: "spark",
        nameZh: "焊点小匠 Spark",
        nameEn: "Spark (PCB & SMT)",
        roleZh: "电路焊锡小人",
        roleEn: "PCB & SMT Maker",
        islandId: "pcb_pcba",
        presetId: "route_pcb_smt",
        toolZh: "铜头恒温电烙铁 · 绿油 PCB 板",
        toolEn: "Copper Soldering Iron & Green PCB Tile",
        accent: ISO_PALETTE.emerald,
        defaultCarrying: "pcb",
        mottoZh: "每条总线焊牢，AI 才有神经脉络。",
        mottoEn: "Clean solder joints wire the neural core.",
      }),
      Object.freeze({
        id: "machinist",
        nameZh: "铣削小匠 Machinist",
        nameEn: "Machinist (CNC & 3DP)",
        roleZh: "铣削机械小人",
        roleEn: "CNC & Metalwork Maker",
        islandId: "mech_cnc",
        presetId: "route_cnc_alu",
        toolZh: "6061 铝合金毛坯 · 精密扳手",
        toolEn: "6061 Aluminum Billet & Torque Wrench",
        accent: ISO_PALETTE.cyan,
        defaultCarrying: "billet",
        mottoZh: "公差不过关就举牌熔断，绝不带病装配。",
        mottoEn: "Strict DFM gate: halt bad specs before milling.",
      }),
      Object.freeze({
        id: "printer_bot",
        nameZh: "拓竹小匠 Printer-Bot",
        nameEn: "Printer-Bot (Local Edge)",
        roleZh: "拓竹打印小人",
        roleEn: "Local Edge Printer Maker",
        islandId: "local_edge",
        presetId: "route_3dp_fdm",
        toolZh: "橙色耗材料盘 · PEI 铲刀",
        toolEn: "RWC-Orange Filament Spool & PEI Scraper",
        accent: ISO_PALETTE.orangeGlow,
        defaultCarrying: "spool",
        mottoZh: "本机 P2S 零加价直出，热床一冷就能上身。",
        mottoEn: "Zero-markup local P2S fabrication on demand.",
      }),
      Object.freeze({
        id: "courier_metro",
        nameZh: "集运卡尺小匠 Courier",
        nameEn: "Courier (Dispatch & Metrology)",
        roleZh: "集运与卡尺验收小人",
        roleEn: "Dispatch & Metrology Maker",
        islandId: "bom_hub",
        presetId: "route_parts_bom",
        toolZh: "集运零件箱 · 数显游标卡尺",
        toolEn: "Consolidation Crate & Digital Caliper",
        accent: ISO_PALETTE.amber,
        defaultCarrying: "crate",
        mottoZh: "每一件实测过卡尺，才会写入 M1/M2 账本。",
        mottoEn: "Every part passes caliper metrology before sign-off.",
      }),
    ]);

    var CHARACTER_BY_ID = Object.freeze({
      spark: CHARACTER_ROSTER[0],
      machinist: CHARACTER_ROSTER[1],
      printer_bot: CHARACTER_ROSTER[2],
      courier_metro: CHARACTER_ROSTER[3],
    });

    function getCharacterById(id) {
      return CHARACTER_BY_ID[id] || CHARACTER_ROSTER[0];
    }

    var AI_EVOLUTION_STAGES = Object.freeze([
      Object.freeze({
        stage: 0,
        code: "M0",
        nameZh: "M0 种子",
        nameEn: "M0 Seed",
        shortZh: "M0 种子",
        shortEn: "M0 Seed",
        descZh: "灵魂晶体与微型脚手架",
        descEn: "Crystalline seed core on scaffolding",
        accent: ISO_PALETTE.orangeGlow,
      }),
      Object.freeze({
        stage: 1,
        code: "M1",
        nameZh: "M1 电路接入",
        nameEn: "M1 Wired",
        shortZh: "M1 电路",
        shortEn: "M1 Wired",
        descZh: "绿油 PCB 胸板与像素眼面罩",
        descEn: "PCB chest plate & OLED visor online",
        accent: ISO_PALETTE.emerald,
      }),
      Object.freeze({
        stage: 2,
        code: "M2",
        nameZh: "M2 物理躯体",
        nameEn: "M2 Frame",
        shortZh: "M2 躯体",
        shortEn: "M2 Frame",
        descZh: "铝镁机身、橙色肩甲与首条机械臂",
        descEn: "Milled chassis, 3DP shoulders & first claw arm",
        accent: ISO_PALETTE.cyan,
      }),
      Object.freeze({
        stage: 3,
        code: "M3",
        nameZh: "RWC 完全体",
        nameEn: "RWC Claw-Bot",
        shortZh: "RWC 完全体",
        shortEn: "RWC Full",
        descZh: "双螯臂全启的 2.5D 具身机甲",
        descEn: "Embodied 2.5D Claw-Bot with dual pincers",
        accent: ISO_PALETTE.orange,
      }),
    ]);

    function getEvolutionStage(stage) {
      var idx = Math.max(0, Math.min(3, Math.round(Number(stage) || 0)));
      return AI_EVOLUTION_STAGES[idx];
    }

    // -------------------------------------------------------------------------
    // 3. Mathematically Guaranteed Zero-Overlap Diorama Layout Preset (820x400)
    //    Visual-first, ultra-minimal 1-line island tags (NO provider wall subtitles!)
    // -------------------------------------------------------------------------

    var ROUTER_DIORAMA_LAYOUT = Object.freeze({
      viewBox: "0 0 820 400",
      width: 820,
      height: 400,
      origin: Object.freeze([410, 206]),
      scale: 24,
      gridRange: Object.freeze([-6, 6]),
      core: Object.freeze({
        x: 0,
        y: 0,
        z: 0,
        pedestal: Object.freeze({ x: -1.15, y: -1.15, z: 0, dx: 2.3, dy: 2.3, dz: 0.36 }),
        titlePos: Object.freeze([410, 64]),
        badgePos: Object.freeze([410, 84]),
        radarCenter: Object.freeze([410, 206]),
      }),
      islands: Object.freeze([
        Object.freeze({
          id: "pcb_pcba",
          presetId: "route_pcb_smt",
          builderId: "spark",
          labelZh: "板厂 PCB",
          labelEn: "PCB",
          quadrant: "top-left",
          zOrder: "back",
          x: -10.0,
          y: 2.4,
          dx: 2.2,
          dy: 2.0,
          dz: 0.42,
          accent: ISO_PALETTE.emerald,
          builderPos: Object.freeze([-8.25, 3.85, 0.54]),
          builderFacing: "se",
          labelPos: Object.freeze([154, 178]),
          badgePos: Object.freeze([154, 22]),
          badgeStackDy: 22,
          walkway: Object.freeze({
            fromIso: Object.freeze([-7.6, 3.4]),
            toIso: Object.freeze([-1.5, 0.8]),
            builderId: "spark",
            carrying: "pcb",
            accent: ISO_PALETTE.emerald,
            animClass: "rwc-iso-courier-a",
          }),
        }),
        Object.freeze({
          id: "mech_cnc",
          presetId: "route_cnc_alu",
          builderId: "machinist",
          labelZh: "机加 CNC",
          labelEn: "CNC",
          quadrant: "top-right",
          zOrder: "back",
          x: 2.3,
          y: -9.9,
          dx: 2.2,
          dy: 2.0,
          dz: 0.42,
          accent: ISO_PALETTE.cyan,
          builderPos: Object.freeze([3.85, -8.35, 0.54]),
          builderFacing: "sw",
          labelPos: Object.freeze([666, 178]),
          badgePos: Object.freeze([666, 22]),
          badgeStackDy: 22,
          walkway: Object.freeze({
            fromIso: Object.freeze([3.3, -7.6]),
            toIso: Object.freeze([0.8, -1.5]),
            builderId: "machinist",
            carrying: "billet",
            accent: ISO_PALETTE.cyan,
            animClass: "rwc-iso-courier-b",
          }),
        }),
        Object.freeze({
          id: "local_edge",
          presetId: "route_3dp_fdm",
          builderId: "printer_bot",
          labelZh: "本机 P2S",
          labelEn: "P2S",
          quadrant: "bottom-left",
          zOrder: "front",
          x: -1.5,
          y: 9.6,
          dx: 2.2,
          dy: 2.0,
          dz: 0.42,
          accent: ISO_PALETTE.orangeGlow,
          builderPos: Object.freeze([0.15, 11.15, 0.54]),
          builderFacing: "se",
          labelPos: Object.freeze([181, 372]),
          badgePos: Object.freeze([181, 204]),
          badgeStackDy: 22,
          walkway: Object.freeze({
            fromIso: Object.freeze([-0.4, 9.1]),
            toIso: Object.freeze([-0.5, 1.8]),
            builderId: "printer_bot",
            carrying: "spool",
            accent: ISO_PALETTE.orangeGlow,
            animClass: "rwc-iso-courier-c",
          }),
        }),
        Object.freeze({
          id: "bom_hub",
          presetId: "route_parts_bom",
          builderId: "courier_metro",
          labelZh: "芯片集运",
          labelEn: "BOM",
          quadrant: "bottom-right",
          zOrder: "front",
          x: 9.5,
          y: -1.4,
          dx: 2.2,
          dy: 2.0,
          dz: 0.42,
          accent: ISO_PALETTE.amber,
          builderPos: Object.freeze([11.15, 0.15, 0.54]),
          builderFacing: "sw",
          labelPos: Object.freeze([639, 372]),
          badgePos: Object.freeze([639, 204]),
          badgeStackDy: 22,
          walkway: Object.freeze({
            fromIso: Object.freeze([9.0, -0.4]),
            toIso: Object.freeze([1.8, -0.5]),
            builderId: "courier_metro",
            carrying: "crate",
            accent: ISO_PALETTE.amber,
            animClass: "rwc-iso-courier-d",
          }),
        }),
      ]),
    });

    function getDioramaIslandLayout(islandId) {
      for (var i = 0; i < ROUTER_DIORAMA_LAYOUT.islands.length; i++) {
        if (ROUTER_DIORAMA_LAYOUT.islands[i].id === islandId) {
          return ROUTER_DIORAMA_LAYOUT.islands[i];
        }
      }
      return null;
    }

    function rectsOverlap(a, b, pad) {
      var p = pad || 0;
      return !(
        a.x2 + p <= b.x1 ||
        b.x2 + p <= a.x1 ||
        a.y2 + p <= b.y1 ||
        b.y2 + p <= a.y1
      );
    }

    /**
     * Computes exact screen bounding boxes for all elements in ROUTER_DIORAMA_LAYOUT
     * (including worst-case -12px winner lift + stacked winner/DFM badges) and checks
     * every pairwise combination plus viewBox containment.
     */
    function computeDioramaOverlapReport(layout) {
      var lay = layout || ROUTER_DIORAMA_LAYOUT;
      var proj = createIsoProjector(lay.origin[0], lay.origin[1], lay.scale);
      var boxes = [];

      // Core pedestal + Stage 3 avatar body (with -6px float & waving arms) + title/badge/subtitle boxes
      var ped = lay.core.pedestal;
      var pedGeo = isoBoxScreenBounds(proj, ped.x, ped.y, ped.z, ped.dx, ped.dy, ped.dz + 0.14);
      var bodyGeo = isoBoxScreenBounds(proj, -0.92, -0.56, 0.46, 1.84, 1.12, 3.05);
      boxes.push({
        id: "core:avatar",
        kind: "core",
        rect: {
          x1: Math.min(pedGeo.x1, bodyGeo.x1 - 16),
          y1: bodyGeo.y1 - 6, // includes worst-case -6px hover float
          x2: Math.max(pedGeo.x2, bodyGeo.x2 + 16),
          y2: pedGeo.y2,
        },
      });
      boxes.push({
        id: "core:title",
        kind: "label",
        rect: { x1: lay.core.titlePos[0] - 58, y1: lay.core.titlePos[1] - 11, x2: lay.core.titlePos[0] + 58, y2: lay.core.titlePos[1] + 5 },
      });
      boxes.push({
        id: "core:badge",
        kind: "badge",
        rect: { x1: lay.core.badgePos[0] - 54, y1: lay.core.badgePos[1] - 9, x2: lay.core.badgePos[0] + 54, y2: lay.core.badgePos[1] + 9 },
      });

      // Each island: platform+hardware+builder (with worst-case -12px lift), stacked badges, ultra-minimal 1-line caption
      for (var i = 0; i < lay.islands.length; i++) {
        var isl = lay.islands[i];
        var geo = isoBoxScreenBounds(proj, isl.x, isl.y, 0.12, isl.dx, isl.dy, 1.55);
        var bFoot = proj(isl.builderPos[0], isl.builderPos[1], isl.builderPos[2]);
        var combinedPlatform = {
          x1: Math.min(geo.x1, bFoot[0] - 16),
          y1: Math.min(geo.y1, bFoot[1] - 36) - 12, // includes worst-case -12px winner-float bob
          x2: Math.max(geo.x2, bFoot[0] + 16),
          y2: Math.max(geo.y2, bFoot[1] + 4),
        };
        boxes.push({ id: isl.id + ":platform", kind: "island", rect: combinedPlatform });

        // Stacked badge pair (winner #1 + failover SKIP)
        var bx = isl.badgePos[0];
        var by = isl.badgePos[1];
        var dy = isl.badgeStackDy || 22;
        boxes.push({
          id: isl.id + ":badges",
          kind: "badge",
          rect: { x1: bx - 78, y1: by - 11, x2: bx + 78, y2: by + dy + 9 },
        });

        // Ultra-minimal 1-line ground tag (e.g. "板厂 PCB" / "CNC")
        var lx = isl.labelPos[0];
        var ly = isl.labelPos[1];
        boxes.push({
          id: isl.id + ":caption",
          kind: "label",
          rect: { x1: lx - 54, y1: ly - 10, x2: lx + 54, y2: ly + 4 },
        });
      }

      var overlaps = [];
      for (var a = 0; a < boxes.length; a++) {
        for (var b = a + 1; b < boxes.length; b++) {
          if (rectsOverlap(boxes[a].rect, boxes[b].rect, 1)) {
            overlaps.push({ a: boxes[a].id, b: boxes[b].id, rectA: boxes[a].rect, rectB: boxes[b].rect });
          }
        }
      }

      var outOfBounds = [];
      for (var c = 0; c < boxes.length; c++) {
        var r = boxes[c].rect;
        if (r.x1 < 0 || r.y1 < 0 || r.x2 > lay.width || r.y2 > lay.height) {
          outOfBounds.push({ id: boxes[c].id, rect: r });
        }
      }

      return {
        ok: overlaps.length === 0 && outOfBounds.length === 0,
        boxCount: boxes.length,
        boxes: boxes,
        overlaps: overlaps,
        outOfBounds: outOfBounds,
      };
    }

    // -------------------------------------------------------------------------
    // 4. Shared Pixel-Eye & Emote Helpers
    // -------------------------------------------------------------------------

    function renderVisorEyes(h, opts) {
      var mood = opts.mood || "idle";
      var color = opts.color || ISO_PALETTE.emeraldBright;
      var cx = opts.cx || 0;
      var cy = opts.cy || 0;
      var spread = opts.spread != null ? opts.spread : 3.2;
      var size = opts.size != null ? opts.size : 1.5;

      if (mood === "happy" || mood === "celebrate") {
        // Joyful ^ ^ chevrons
        var dL = "M " + (cx - spread - size).toFixed(1) + " " + (cy + 0.8).toFixed(1) +
          " L " + (cx - spread).toFixed(1) + " " + (cy - size * 0.9).toFixed(1) +
          " L " + (cx - spread + size).toFixed(1) + " " + (cy + 0.8).toFixed(1);
        var dR = "M " + (cx + spread - size).toFixed(1) + " " + (cy + 0.8).toFixed(1) +
          " L " + (cx + spread).toFixed(1) + " " + (cy - size * 0.9).toFixed(1) +
          " L " + (cx + spread + size).toFixed(1) + " " + (cy + 0.8).toFixed(1);
        return h(
          "g",
          { stroke: color, strokeWidth: 1.4, strokeLinecap: "round", strokeLinejoin: "round", fill: "none" },
          h("path", { d: dL }),
          h("path", { d: dR })
        );
      }

      if (mood === "alert") {
        // Startled > < eyes in red/amber
        var aColor = ISO_PALETTE.redBright;
        var gL = "M " + (cx - spread - size).toFixed(1) + " " + (cy - size * 0.8).toFixed(1) +
          " L " + (cx - spread + size * 0.6).toFixed(1) + " " + cy.toFixed(1) +
          " L " + (cx - spread - size).toFixed(1) + " " + (cy + size * 0.8).toFixed(1);
        var gR = "M " + (cx + spread + size).toFixed(1) + " " + (cy - size * 0.8).toFixed(1) +
          " L " + (cx + spread - size * 0.6).toFixed(1) + " " + cy.toFixed(1) +
          " L " + (cx + spread + size).toFixed(1) + " " + (cy + size * 0.8).toFixed(1);
        return h(
          "g",
          { stroke: aColor, strokeWidth: 1.35, strokeLinecap: "round", strokeLinejoin: "round", fill: "none" },
          h("path", { d: gL }),
          h("path", { d: gR })
        );
      }

      if (mood === "working") {
        // Focused visor scan bar + dual telemetry ticks
        return h(
          "g",
          null,
          h("rect", {
            x: +(cx - spread - size * 1.1).toFixed(1),
            y: +(cy - 0.9).toFixed(1),
            width: +((spread + size * 1.1) * 2).toFixed(1),
            height: 1.8,
            rx: 0.9,
            fill: color,
            opacity: 0.35,
          }),
          h("line", {
            x1: +(cx - spread - size).toFixed(1),
            y1: +cy.toFixed(1),
            x2: +(cx + spread + size).toFixed(1),
            y2: +cy.toFixed(1),
            stroke: color,
            strokeWidth: 1.7,
            strokeDasharray: "4 5",
            strokeLinecap: "round",
            className: "rwc-iso-packet-fast",
          }),
          h("circle", { cx: +(cx - spread).toFixed(1), cy: +cy.toFixed(1), r: +(size * 0.68).toFixed(1), fill: "#FFFFFF", opacity: 0.9 }),
          h("circle", { cx: +(cx + spread).toFixed(1), cy: +cy.toFixed(1), r: +(size * 0.68).toFixed(1), fill: "#FFFFFF", opacity: 0.9 })
        );
      }

      // Default idle: crisp glowing pixel eyes with rwc-iso-blink
      return h(
        "g",
        { className: "rwc-iso-blink", style: { transformOrigin: cx + "px " + cy + "px" } },
        h("rect", {
          x: +(cx - spread - size * 0.72).toFixed(1),
          y: +(cy - size * 0.9).toFixed(1),
          width: +(size * 1.45).toFixed(1),
          height: +(size * 1.85).toFixed(1),
          rx: 0.75,
          fill: color,
        }),
        h("rect", {
          x: +(cx + spread - size * 0.72).toFixed(1),
          y: +(cy - size * 0.9).toFixed(1),
          width: +(size * 1.45).toFixed(1),
          height: +(size * 1.85).toFixed(1),
          rx: 0.75,
          fill: color,
        }),
        // Crisp specular pixel glint
        h("circle", { cx: +(cx - spread - 0.35).toFixed(1), cy: +(cy - size * 0.35).toFixed(1), r: 0.45, fill: "#FFFFFF", opacity: 0.85 }),
        h("circle", { cx: +(cx + spread - 0.35).toFixed(1), cy: +(cy - size * 0.35).toFixed(1), r: 0.45, fill: "#FFFFFF", opacity: 0.85 })
      );
    }

    function renderCarryingProp(h, localProj, carrying) {
      if (carrying === "pcb") {
        // Miniature emerald green PCB tile + dark QFN IC + gold edge pins
        return h(
          "g",
          { "data-rwc-prop": "pcb" },
          renderIsoPrism(h, localProj, {
            x: -0.45, y: -0.35, z: -0.05, dx: 0.92, dy: 0.72, dz: 0.14,
            topFill: "#16A34A", leftFill: "#15803D", rightFill: "#14532D",
            stroke: "#4ADE80", strokeWidth: 0.65,
          }),
          renderIsoPrism(h, localProj, {
            x: -0.15, y: -0.12, z: 0.09, dx: 0.34, dy: 0.3, dz: 0.14,
            topFill: "#1F2937", leftFill: "#111827", rightFill: "#090D14",
            stroke: "#FBBF24", strokeWidth: 0.6,
          }),
          h("circle", { cx: 2.2, cy: -1.4, r: 1.1, fill: "#FBBF24" })
        );
      }

      if (carrying === "billet") {
        // Glistening milled 6061 aluminum CNC block
        return h(
          "g",
          { "data-rwc-prop": "billet" },
          renderIsoPrism(h, localProj, {
            x: -0.42, y: -0.36, z: -0.08, dx: 0.86, dy: 0.72, dz: 0.42,
            topFill: "#E2E8F0", leftFill: "#94A3B8", rightFill: "#64748B",
            stroke: "#7DD3FC", strokeWidth: 0.65,
          }),
          renderIsoPrism(h, localProj, {
            x: -0.18, y: -0.16, z: 0.34, dx: 0.42, dy: 0.34, dz: 0.16,
            topFill: "#F8FAFC", leftFill: "#CBD5E1", rightFill: "#94A3B8",
            stroke: "#38BDF8", strokeWidth: 0.55,
          })
        );
      }

      if (carrying === "spool") {
        // Miniature RWC-orange filament spool
        return h(
          "g",
          { "data-rwc-prop": "spool" },
          h("ellipse", { cx: 0, cy: 1.2, rx: 5.2, ry: 3.1, fill: "#1E242D", stroke: "#475569", strokeWidth: 0.7 }),
          h("ellipse", { cx: 0, cy: -0.4, rx: 4.5, ry: 2.6, fill: ISO_PALETTE.orangeGlow, stroke: "#FED7AA", strokeWidth: 0.65 }),
          h("ellipse", { cx: 0, cy: -2.0, rx: 5.2, ry: 3.0, fill: "#2B3340", stroke: "#94A3B8", strokeWidth: 0.7 }),
          h("ellipse", { cx: 0, cy: -2.0, rx: 1.9, ry: 1.1, fill: "#0E1114", stroke: "#FF8A5B", strokeWidth: 0.55 })
        );
      }

      if (carrying === "caliper") {
        // Precision silver digital vernier caliper with dark LCD & emerald pass LED
        return h(
          "g",
          { "data-rwc-prop": "caliper", transform: "rotate(-18)" },
          h("rect", { x: -7.5, y: -1.4, width: 15.5, height: 2.6, rx: 0.8, fill: "#CBD5E1", stroke: "#475569", strokeWidth: 0.6 }),
          h("path", { d: "M -6.5 1.2 L -6.5 5.4 L -4.2 3.8 L -4.2 1.2 Z", fill: "#94A3B8", stroke: "#334155", strokeWidth: 0.55 }),
          h("path", { d: "M -1.2 1.2 L -1.2 5.4 L 1.1 3.8 L 1.1 1.2 Z", fill: "#E2E8F0", stroke: "#334155", strokeWidth: 0.55 }),
          h("rect", { x: -2.2, y: -3.2, width: 6.4, height: 3.4, rx: 0.8, fill: "#11161D", stroke: "#F59E0B", strokeWidth: 0.65 }),
          h("rect", { x: -1.0, y: -2.2, width: 2.8, height: 1.4, rx: 0.3, fill: "#4ADE80" }),
          h("circle", { cx: 2.9, cy: -1.5, r: 0.65, fill: "#FF6B35" })
        );
      }

      // Default "crate": 2.5D isometric amber logistics parcel crate
      return h(
        "g",
        { "data-rwc-prop": "crate" },
        renderIsoPrism(h, localProj, {
          x: -0.42, y: -0.42, z: -0.1, dx: 0.84, dy: 0.84, dz: 0.68,
          topFill: "#F59E0B", leftFill: "#D97706", rightFill: "#92400E",
          stroke: "#FDE68A", strokeWidth: 0.65,
        }),
        h("line", { x1: -3.6, y1: -5.4, x2: 3.6, y2: -1.2, stroke: "#FEF3C7", strokeWidth: 1.25, opacity: 0.85 }),
        h("circle", { cx: 2.2, cy: -0.6, r: 1.0, fill: "#4ADE80" })
      );
    }

    // -------------------------------------------------------------------------
    // 5. Articulated 2.5D Little Builder Character Rig (`renderBuilderCharacter`)
    // -------------------------------------------------------------------------

    var BUILDER_THEMES = Object.freeze({
      spark: {
        helmetTop: "#2A363B",
        helmetLeft: "#1C272B",
        helmetRight: "#121A1D",
        helmetTrim: ISO_PALETTE.emerald,
        torsoTop: "#33414B",
        torsoLeft: "#233039",
        torsoRight: "#172027",
        eyeColor: ISO_PALETTE.emeraldBright,
        accent: ISO_PALETTE.emerald,
        bootStripe: ISO_PALETTE.emerald,
        strap: "#4ADE80",
      },
      machinist: {
        helmetTop: "#364659",
        helmetLeft: "#243242",
        helmetRight: "#18222E",
        helmetTrim: ISO_PALETTE.cyan,
        torsoTop: "#475B70",
        torsoLeft: "#304154",
        torsoRight: "#202D3C",
        eyeColor: ISO_PALETTE.cyanBright,
        accent: ISO_PALETTE.cyan,
        bootStripe: ISO_PALETTE.cyan,
        strap: "#7DD3FC",
      },
      printer_bot: {
        helmetTop: "#F1EEE6",
        helmetLeft: "#D4CFC4",
        helmetRight: "#A7A297",
        helmetTrim: ISO_PALETTE.orangeGlow,
        torsoTop: "#EAE6DD",
        torsoLeft: "#C8C3B8",
        torsoRight: "#9A968D",
        eyeColor: ISO_PALETTE.orangeSoft,
        accent: ISO_PALETTE.orangeGlow,
        bootStripe: ISO_PALETTE.orange,
        strap: ISO_PALETTE.orangeGlow,
      },
      courier_metro: {
        helmetTop: "#F59E0B",
        helmetLeft: "#D97706",
        helmetRight: "#B45309",
        helmetTrim: "#FDE68A",
        torsoTop: "#2E3540",
        torsoLeft: "#1F252E",
        torsoRight: "#14181F",
        eyeColor: ISO_PALETTE.amberBright,
        accent: ISO_PALETTE.amber,
        bootStripe: ISO_PALETTE.amber,
        strap: "#FBBF24",
      },
    });

    function renderBuilderCharacter(h, proj, opts) {
      var o = opts || {};
      var id = BUILDER_THEMES[o.id] ? o.id : "spark";
      var theme = BUILDER_THEMES[id];
      var rosterInfo = getCharacterById(id);
      var projFn = typeof proj === "function" ? proj : createIsoProjector(0, 0, 24);
      var projScale = detectProjScale(projFn);
      var worldPos = projFn(o.x || 0, o.y || 0, o.z || 0);
      var visualScale = +((projScale / 24) * (o.scale != null ? o.scale : 1)).toFixed(3);
      var facing = o.facing || "se";
      var flipX = facing === "sw" || facing === "nw" ? -1 : 1;

      var celebrate = Boolean(o.celebrate || o.mode === "celebrate");
      var alertMode = Boolean(o.alertMode || o.mode === "alert");
      var isWalking = o.mode === "walking" || o.mode === "carrying";
      var isWorking = Boolean(o.active || o.mode === "working");
      var effectiveMode = alertMode
        ? "alert"
        : (celebrate ? "celebrate" : (o.mode || (isWorking ? "working" : "idle")));

      var carrying = o.carrying !== undefined ? o.carrying : (isWalking ? rosterInfo.defaultCarrying : null);
      var eyeMood = alertMode ? "alert" : (celebrate ? "celebrate" : (isWorking ? "working" : "idle"));

      // Local mini 30-deg isometric projector centered at foot (0, 0)
      var lp = createIsoProjector(0, 0, 11.2);

      var bodyBobClass = celebrate
        ? "rwc-iso-float-fast"
        : (isWalking ? "rwc-iso-step" : (isWorking ? "rwc-iso-float-fast" : ""));

      var leftArmClass = celebrate
        ? ""
        : (carrying ? "rwc-iso-arm-carry" : (isWorking ? "rwc-iso-arm-work" : ""));
      var rightArmClass = celebrate
        ? ""
        : (carrying ? "rwc-iso-arm-carry" : (isWorking || id === "spark" ? "rwc-iso-arm-work" : ""));

      // Exact 30-deg isometric anchor coordinates computed via lp(...)
      // Character faces +x (down-right on screen) before optional horizontal mirror for sw/nw
      var visorTL = lp(0.6, 0.42, 2.38);
      var visorTR = lp(0.6, -0.38, 2.38);
      var visorBR = lp(0.6, -0.38, 1.72);
      var visorBL = lp(0.6, 0.42, 1.72);
      var visorCenter = lp(0.6, 0.02, 2.05);

      var helmetTopCenter = lp(0.02, 0.02, 2.52);
      var helmetSideEar = lp(-0.04, 0.56, 2.02);
      var helmetBrimL = lp(0.55, 0.62, 2.42);
      var helmetBrimM = lp(0.76, 0.06, 2.42);
      var helmetBrimR = lp(0.66, -0.58, 2.42);

      var backpackLedPt = lp(-0.78, 0.28, 1.18);
      var antennaBase = lp(-0.62, -0.14, 1.48);
      var antennaTip = lp(-0.82, -0.22, 2.18);

      var rearLegHip = lp(0.04, -0.24, 0.62);
      var frontLegHip = lp(0.04, 0.26, 0.62);
      var rearShoulder = lp(0.18, -0.46, 1.38);
      var frontShoulder = lp(0.06, 0.48, 1.36);

      var strapStart = lp(0.48, 0.34, 1.44);
      var strapEnd = lp(0.48, -0.34, 0.78);
      var chestBadge = lp(0.48, 0.06, 1.14);
      var carryAnchor = lp(0.84, 0.04, 0.94);

      // Tool rendering for front (near viewer) hand and rear (far) hand
      var frontHandProp = null;
      var rearHandProp = null;
      var sharedCarryProp = null;

      if (carrying) {
        sharedCarryProp = h(
          "g",
          {
            transform: "translate(" + carryAnchor[0] + ", " + carryAnchor[1] + ") scale(0.86)",
            className: "rwc-iso-arm-carry",
            style: { transformOrigin: "0px 0px" },
          },
          renderCarryingProp(h, lp, carrying)
        );
      } else if (id === "spark") {
        // Soldering iron in front hand + glowing welding spark burst, mini PCB in rear hand
        frontHandProp = h(
          "g",
          { "data-rwc-tool": "soldering-iron" },
          h("line", { x1: 0.8, y1: 0.4, x2: 7.4, y2: 3.6, stroke: "#475569", strokeWidth: 2.1, strokeLinecap: "round" }),
          h("line", { x1: 6.2, y1: 3.0, x2: 10.2, y2: 5.0, stroke: "#D97706", strokeWidth: 1.45, strokeLinecap: "round" }),
          h("circle", { cx: 10.6, cy: 5.2, r: 1.45, fill: "#FEF08A" }),
          // Animated welding spark burst
          h(
            "g",
            {
              className: "rwc-iso-weld-spark",
              transform: "translate(10.8, 5.4)",
              style: { transformOrigin: "0px 0px" },
            },
            h("line", { x1: -2.6, y1: -3.4, x2: 2.8, y2: 2.4, stroke: "#FDE047", strokeWidth: 1.15, strokeLinecap: "round" }),
            h("line", { x1: 3.4, y1: -2.2, x2: -2.2, y2: 2.6, stroke: "#FF6B35", strokeWidth: 1.15, strokeLinecap: "round" }),
            h("line", { x1: 0, y1: -4.2, x2: 0.4, y2: 3.2, stroke: "#FFFFFF", strokeWidth: 0.9, strokeLinecap: "round" }),
            h("circle", { cx: 0, cy: 0, r: 2.5, fill: "rgba(255, 190, 60, 0.38)" })
          )
        );
        rearHandProp = h(
          "g",
          { transform: "translate(2.4, 2.2) scale(0.68)" },
          renderCarryingProp(h, lp, "pcb")
        );
      } else if (id === "machinist") {
        // Steel wrench in front hand + milled 6061 aluminum block in rear hand
        frontHandProp = h(
          "g",
          { "data-rwc-tool": "wrench" },
          h("line", { x1: 0.8, y1: 0.8, x2: 8.0, y2: -1.8, stroke: "#CBD5E1", strokeWidth: 2.1, strokeLinecap: "round" }),
          h("path", { d: "M 7.2 -3.4 A 2.4 2.4 0 1 1 9.6 -0.6 L 8.0 -1.6 Z", fill: "#E2E8F0", stroke: "#475569", strokeWidth: 0.6 })
        );
        rearHandProp = h(
          "g",
          { transform: "translate(2.4, 1.8) scale(0.68)" },
          renderCarryingProp(h, lp, "billet")
        );
      } else if (id === "printer_bot") {
        // PEI scraper spatula in front hand + orange filament spool in rear hand
        frontHandProp = h(
          "g",
          { "data-rwc-tool": "scraper" },
          h("line", { x1: 0.8, y1: 0.8, x2: 5.8, y2: -2.0, stroke: ISO_PALETTE.orangeGlow, strokeWidth: 2.1, strokeLinecap: "round" }),
          h("polygon", { points: "5.2,-3.0 9.6,-4.8 10.4,-2.2 6.0,-0.7", fill: "#CBD5E1", stroke: "#475569", strokeWidth: 0.6 })
        );
        rearHandProp = h(
          "g",
          { transform: "translate(2.2, 1.8) scale(0.66)" },
          renderCarryingProp(h, lp, "spool")
        );
      } else {
        // courier_metro default: digital caliper if not explicitly carrying crate
        frontHandProp = h(
          "g",
          { transform: "translate(4.6, 1.2) scale(0.82)" },
          renderCarryingProp(h, lp, "caliper")
        );
      }

      // Role headgear accent elements aligned to helmet top/side via lp(...)
      var headgearExtra = null;
      if (id === "spark") {
        var sparkTip = lp(-0.18, -0.18, 3.05);
        headgearExtra = h(
          "g",
          null,
          h("line", { x1: helmetTopCenter[0], y1: helmetTopCenter[1], x2: sparkTip[0], y2: sparkTip[1], stroke: "#D97706", strokeWidth: 1.25, strokeLinecap: "round" }),
          h("circle", { cx: sparkTip[0], cy: sparkTip[1], r: 1.6, fill: ISO_PALETTE.emeraldBright, className: "rwc-iso-dot-pulse" })
        );
      } else if (id === "machinist") {
        headgearExtra = h(
          "g",
          null,
          h("ellipse", { cx: helmetSideEar[0], cy: helmetSideEar[1], rx: 2.3, ry: 3.1, fill: "#1E293B", stroke: ISO_PALETTE.cyan, strokeWidth: 0.95 }),
          h("line", { x1: visorTL[0], y1: visorTL[1] - 1.2, x2: visorTR[0], y2: visorTR[1] - 1.2, stroke: ISO_PALETTE.cyanBright, strokeWidth: 1.35, strokeLinecap: "round" })
        );
      } else if (id === "printer_bot") {
        headgearExtra = h(
          "g",
          null,
          renderIsoPrism(h, lp, {
            x: -0.22, y: -0.22, z: 2.52, dx: 0.48, dy: 0.46, dz: 0.2,
            topFill: ISO_PALETTE.orangeGlow, leftFill: ISO_PALETTE.orangeMid, rightFill: ISO_PALETTE.orangeDeep,
            stroke: "#FED7AA", strokeWidth: 0.6,
          }),
          h("circle", { cx: helmetTopCenter[0], cy: helmetTopCenter[1] - 2.4, r: 1.15, fill: "#FEF3C7", className: isWorking || celebrate ? "rwc-iso-dot-pulse" : "" })
        );
      } else {
        // courier_metro: amber hard-hat brim + comms headset boom
        headgearExtra = h(
          "g",
          null,
          h("path", {
            d: "M " + helmetBrimL[0] + " " + helmetBrimL[1] + " Q " + helmetBrimM[0] + " " + (helmetBrimM[1] + 1.4) + " " + helmetBrimR[0] + " " + helmetBrimR[1],
            fill: "none", stroke: "#FDE68A", strokeWidth: 2.0, strokeLinecap: "round",
          }),
          h("circle", { cx: helmetSideEar[0], cy: helmetSideEar[1], r: 2.1, fill: "#1F2937", stroke: ISO_PALETTE.amber, strokeWidth: 0.85 }),
          h("path", {
            d: "M " + helmetSideEar[0] + " " + (helmetSideEar[1] + 1.2) + " Q " + (helmetSideEar[0] + 4.5) + " " + (helmetSideEar[1] + 4.0) + " " + (visorBL[0] + 2.4) + " " + (visorBL[1] + 1.0),
            fill: "none", stroke: "#94A3B8", strokeWidth: 0.95, strokeLinecap: "round",
          }),
          h("circle", { cx: +(visorBL[0] + 2.4).toFixed(1), cy: +(visorBL[1] + 1.0).toFixed(1), r: 1.0, fill: ISO_PALETTE.amberBright })
        );
      }

      // Un-mirrored floating emotes (alert DFM stop sign or celebrate sparkles)
      var emoteOverlay = null;
      if (alertMode) {
        emoteOverlay = h(
          "g",
          {
            "data-rwc-builder-alert": "true",
            transform: "translate(0, -40)",
            className: "rwc-iso-arc-break",
          },
          h("polygon", {
            points: "-4.5,-8.5 4.5,-8.5 8.5,-4.5 8.5,4.5 4.5,8.5 -4.5,8.5 -8.5,4.5 -8.5,-4.5",
            fill: "#7F1D1D",
            stroke: "#EF4444",
            strokeWidth: 1.4,
          }),
          h("line", { x1: -3.2, y1: -3.2, x2: 3.2, y2: 3.2, stroke: "#FEE2E2", strokeWidth: 1.9, strokeLinecap: "round" }),
          h("line", { x1: 3.2, y1: -3.2, x2: -3.2, y2: 3.2, stroke: "#FEE2E2", strokeWidth: 1.9, strokeLinecap: "round" }),
          h("circle", { cx: 9.8, cy: -6.2, r: 1.3, fill: ISO_PALETTE.amberBright })
        );
      } else if (celebrate) {
        emoteOverlay = h(
          "g",
          {
            "data-rwc-builder-celebrate": "true",
            transform: "translate(0, -39)",
            className: "rwc-iso-float-fast",
          },
          h("path", { d: "M -9 -2 L -7.6 -5.2 L -6.2 -2 L -3 -0.6 L -6.2 0.8 L -7.6 4 L -9 0.8 L -12.2 -0.6 Z", fill: ISO_PALETTE.emeraldBright }),
          h("path", { d: "M 7 -4 L 8.2 -6.8 L 9.4 -4 L 12.2 -2.8 L 9.4 -1.6 L 8.2 1.2 L 7 -1.6 L 4.2 -2.8 Z", fill: ISO_PALETTE.amberBright }),
          h("circle", { cx: 0, cy: -6.4, r: 1.5, fill: ISO_PALETTE.orangeSoft })
        );
      }

      var rootProps = {
        transform: "translate(" + worldPos[0] + ", " + worldPos[1] + ") scale(" + visualScale + ")",
        "data-rwc-builder-id": id,
        "data-rwc-builder-mode": effectiveMode,
        role: o.onClick ? "button" : undefined,
        "aria-label": o.label || (rosterInfo.roleZh + " / " + rosterInfo.roleEn),
        onClick: o.onClick || undefined,
        style: o.onClick ? { cursor: "pointer" } : undefined,
      };
      if (o.key != null) rootProps.key = o.key;
      if (o.dataAttrs && typeof o.dataAttrs === "object") {
        var keys = Object.keys(o.dataAttrs);
        for (var k = 0; k < keys.length; k++) {
          rootProps[keys[k]] = o.dataAttrs[keys[k]];
        }
      }

      return h(
        "g",
        rootProps,
        // 1. Grounded contact shadow + subtle active accent halo
        h("ellipse", { cx: 0, cy: 1.2, rx: 10.6, ry: 5.0, fill: "rgba(0, 0, 0, 0.56)" }),
        (o.active || celebrate) &&
          h("ellipse", {
            cx: 0,
            cy: 1.2,
            rx: 12.8,
            ry: 6.1,
            fill: "none",
            stroke: theme.accent,
            strokeWidth: 1.05,
            strokeOpacity: 0.65,
            className: "rwc-iso-dot-pulse",
          }),

        // 2. Character body (optionally mirrored horizontally for sw/nw facing)
        h(
          "g",
          { transform: flipX === -1 ? "scale(-1, 1)" : undefined },
          h(
            "g",
            { className: bodyBobClass },
            // 2a. Backpack power cell & side antenna (flush on x=-0.44 back face)
            renderIsoPrism(h, lp, {
              x: -0.78, y: -0.26, z: 0.72, dx: 0.34, dy: 0.56, dz: 0.72,
              topFill: "#475569", leftFill: "#2B3543", rightFill: "#1A212B",
              stroke: "rgba(244,241,234,0.22)", strokeWidth: 0.6,
            }),
            h("rect", { x: +(backpackLedPt[0] - 0.9).toFixed(1), y: +(backpackLedPt[1] - 2.0).toFixed(1), width: 1.8, height: 4.0, rx: 0.6, fill: theme.accent }),
            h("line", { x1: antennaBase[0], y1: antennaBase[1], x2: antennaTip[0], y2: antennaTip[1], stroke: "#94A3B8", strokeWidth: 1.05, strokeLinecap: "round" }),
            h("circle", { cx: antennaTip[0], cy: antennaTip[1], r: 1.3, fill: theme.accent }),

            // 2b. Stepping Legs & Boots (rear/left leg + front/right leg)
            h(
              "g",
              { transform: "translate(" + rearLegHip[0] + ", " + rearLegHip[1] + ")" },
              h(
                "g",
                { className: isWalking ? "rwc-iso-step" : "", style: { transformOrigin: "0px 0px" } },
                h("rect", { x: -1.9, y: 0, width: 3.9, height: 5.0, rx: 1.3, fill: "#1E2530", stroke: "rgba(244,241,234,0.16)", strokeWidth: 0.6 }),
                h("rect", { x: -1.9, y: 4.0, width: 5.0, height: 2.7, rx: 1.1, fill: "#11161C", stroke: theme.bootStripe, strokeWidth: 0.65 })
              )
            ),
            h(
              "g",
              { transform: "translate(" + frontLegHip[0] + ", " + frontLegHip[1] + ")" },
              h(
                "g",
                { className: isWalking ? "rwc-iso-step" : "", style: { transformOrigin: "0px 0px", animationDelay: "0.22s" } },
                h("rect", { x: -1.9, y: 0, width: 3.9, height: 5.0, rx: 1.3, fill: "#28313E", stroke: "rgba(244,241,234,0.18)", strokeWidth: 0.6 }),
                h("rect", { x: -1.7, y: 4.0, width: 5.0, height: 2.7, rx: 1.1, fill: "#141A22", stroke: theme.bootStripe, strokeWidth: 0.7 })
              )
            ),

            // 2c. Rear (Far) Articulated Arm (behind torso)
            h(
              "g",
              { transform: "translate(" + rearShoulder[0] + ", " + rearShoulder[1] + ")" },
              h(
                "g",
                {
                  className: leftArmClass,
                  transform: celebrate ? "rotate(-132)" : (carrying ? "rotate(-26)" : "rotate(-18)"),
                  style: { transformOrigin: "0px 0px" },
                },
                h("rect", { x: -1.5, y: -0.6, width: 3.2, height: 6.2, rx: 1.4, fill: theme.torsoRight, stroke: "rgba(244,241,234,0.18)", strokeWidth: 0.55 }),
                h("circle", { cx: 0.1, cy: 5.8, r: 1.6, fill: "#E2E0D8", stroke: "#475569", strokeWidth: 0.55 }),
                rearHandProp && h("g", { transform: "translate(0.4, 4.8)" }, rearHandProp)
              )
            ),

            // 2d. Chunky 2.5D Isometric Torso
            renderIsoPrism(h, lp, {
              x: -0.44, y: -0.4, z: 0.62, dx: 0.92, dy: 0.84, dz: 0.92,
              topFill: theme.torsoTop,
              leftFill: theme.torsoLeft,
              rightFill: theme.torsoRight,
              stroke: "rgba(244,241,234,0.22)",
              strokeWidth: 0.7,
            }),
            // Flush diagonal utility strap + RWC chest badge on front-right torso facet
            h("line", { x1: strapStart[0], y1: strapStart[1], x2: strapEnd[0], y2: strapEnd[1], stroke: theme.strap, strokeWidth: 1.3, strokeLinecap: "round", opacity: 0.9 }),
            h("rect", { x: +(chestBadge[0] - 1.6).toFixed(1), y: +(chestBadge[1] - 1.1).toFixed(1), width: 3.2, height: 2.2, rx: 0.6, fill: "#0E1114", stroke: theme.accent, strokeWidth: 0.6 }),
            h("circle", { cx: chestBadge[0], cy: chestBadge[1], r: 0.75, fill: theme.eyeColor }),

            // 2e. Chunky 2.5D Visor Helmet Head
            renderIsoPrism(h, lp, {
              x: -0.56, y: -0.52, z: 1.54, dx: 1.16, dy: 1.08, dz: 0.98,
              topFill: theme.helmetTop,
              leftFill: theme.helmetLeft,
              rightFill: theme.helmetRight,
              stroke: theme.helmetTrim,
              strokeWidth: 0.8,
            }),
            // Flush smoked OLED visor faceplate on front-right (+x) isometric face
            h("polygon", {
              points: isoPts([visorTL, visorTR, visorBR, visorBL]),
              fill: "#0B0F15",
              stroke: theme.helmetTrim,
              strokeWidth: 0.7,
              strokeLinejoin: "round",
            }),
            // Expressive glowing pixel eyes aligned to the -30-deg front-right face
            h(
              "g",
              { transform: "translate(" + visorCenter[0] + ", " + visorCenter[1] + ") skewY(-30) scale(0.76, 0.88)" },
              renderVisorEyes(h, { mood: eyeMood, color: theme.eyeColor, cx: 0, cy: 0, spread: 2.8, size: 1.45 })
            ),
            headgearExtra,

            // 2f. Shared Carried Module (held cleanly in front of chest when carrying)
            sharedCarryProp,

            // 2g. Front (Near) Articulated Arm + Primary Tool
            h(
              "g",
              { transform: "translate(" + frontShoulder[0] + ", " + frontShoulder[1] + ")" },
              h(
                "g",
                {
                  className: rightArmClass,
                  transform: celebrate ? "rotate(-134)" : (carrying ? "rotate(-44)" : "rotate(-34)"),
                  style: { transformOrigin: "0px 0px" },
                },
                h("rect", { x: -1.6, y: -0.6, width: 3.4, height: 6.8, rx: 1.5, fill: theme.torsoTop, stroke: "rgba(244,241,234,0.24)", strokeWidth: 0.6 }),
                h("circle", { cx: 0.1, cy: 6.4, r: 1.75, fill: "#F4F1EA", stroke: theme.accent, strokeWidth: 0.6 }),
                frontHandProp && h("g", { transform: "translate(0.5, 5.4)" }, frontHandProp)
              )
            )
          )
        ),

        // 3. Un-mirrored Floating Emotes (Alert / Celebrate)
        emoteOverlay
      );
    }

    // -------------------------------------------------------------------------
    // 6. Animated Walking Courier Helper (`renderWalkingCourier`)
    // -------------------------------------------------------------------------

    function renderWalkingCourier(h, opts) {
      var o = opts || {};
      var projFn = typeof o.proj === "function" ? o.proj : createIsoProjector(410, 206, 24);
      var startPt = o.from
        ? o.from
        : (o.fromIso ? projFn(o.fromIso[0], o.fromIso[1], o.z || 0.08) : [0, 0]);
      var endPt = o.to
        ? o.to
        : (o.toIso ? projFn(o.toIso[0], o.toIso[1], o.z || 0.08) : [40, 20]);

      var midX = +((startPt[0] + endPt[0]) * 0.5).toFixed(1);
      var midY = +((startPt[1] + endPt[1]) * 0.5).toFixed(1);
      var dx = +(endPt[0] - startPt[0]).toFixed(1);
      var dy = +(endPt[1] - startPt[1]).toFixed(1);
      // Sweep +/- 30% of the walkway around the safe midpoint so static/reduced-motion never overlaps islands or core
      var sweepX = +(dx * 0.32).toFixed(1);
      var sweepY = +(dy * 0.32).toFixed(1);

      var builderId = o.builderId || "courier_metro";
      var info = getCharacterById(builderId);
      var carrying = o.carrying || info.defaultCarrying || "crate";
      var accent = o.accent || info.accent;
      var facing = dx >= 0 ? "se" : "sw";
      var animClass = o.animClass || "rwc-iso-courier-a";
      var courierScale = o.scale != null ? o.scale : 0.76;

      // Local zero-origin projector so renderBuilderCharacter renders cleanly at (0,0) inside the moving wrapper
      var zeroProj = createIsoProjector(0, 0, detectProjScale(projFn));

      var style = {
        "--rwc-courier-dx": sweepX + "px",
        "--rwc-courier-dy": sweepY + "px",
      };
      if (o.durationSec != null) style.animationDuration = Number(o.durationSec) + "s";
      if (o.delaySec != null) style.animationDelay = Number(o.delaySec) + "s";

      var outerProps = {
        transform: "translate(" + midX + ", " + midY + ")",
        "data-rwc-courier-id": builderId,
        "data-rwc-courier-carrying": carrying,
        style: { pointerEvents: "none" },
      };
      if (o.key != null) outerProps.key = o.key;

      return h(
        "g",
        outerProps,
        h(
          "g",
          {
            className: animClass,
            style: style,
          },
          // Glowing energy payload aura trailing beneath the courier
          h("ellipse", {
            cx: 0,
            cy: 1.5,
            rx: 12.5 * courierScale,
            ry: 6.0 * courierScale,
            fill: accent,
            fillOpacity: o.active ? 0.24 : 0.14,
          }),
          renderBuilderCharacter(h, zeroProj, {
            id: builderId,
            x: 0,
            y: 0,
            z: 0,
            scale: courierScale,
            facing: facing,
            mode: "carrying",
            carrying: carrying,
            active: Boolean(o.active),
          })
        )
      );
    }

    // -------------------------------------------------------------------------
    // 7. 4-Stage Evolving 2.5D AI-Derived Core Avatar (`renderAiDerivedAvatar`)
    // -------------------------------------------------------------------------

    function renderMiniScaffolding(h, proj, cx, cy, zBase, height, rearOnly) {
      var posts = rearOnly
        ? [
            [cx - 0.92, cy - 0.92],
            [cx + 0.92, cy - 0.92],
          ]
        : [
            [cx - 0.92, cy - 0.92],
            [cx + 0.92, cy - 0.92],
            [cx - 0.92, cy + 0.92],
            [cx + 0.92, cy + 0.92],
          ];
      var children = [];
      for (var i = 0; i < posts.length; i++) {
        var b = proj(posts[i][0], posts[i][1], zBase);
        var t = proj(posts[i][0], posts[i][1], zBase + height);
        children.push(
          h("line", {
            key: "sc-post-" + i,
            x1: b[0], y1: b[1], x2: t[0], y2: t[1],
            stroke: "rgba(148, 163, 184, 0.58)",
            strokeWidth: 1.25,
            strokeLinecap: "round",
          }),
          h("circle", {
            key: "sc-cap-" + i,
            cx: t[0], cy: t[1], r: 1.7,
            fill: ISO_PALETTE.orangeGlow,
          })
        );
      }
      // Top cross-beams connecting the rear gantry frame
      var t0 = proj(cx - 0.92, cy - 0.92, zBase + height);
      var t1 = proj(cx + 0.92, cy - 0.92, zBase + height);
      children.push(
        h("line", {
          key: "sc-beam-back",
          x1: t0[0], y1: t0[1], x2: t1[0], y2: t1[1],
          stroke: "rgba(255, 107, 53, 0.55)",
          strokeWidth: 1.15,
          strokeDasharray: "3 2.5",
        })
      );
      if (!rearOnly) {
        var t2 = proj(cx - 0.92, cy + 0.92, zBase + height);
        var t3 = proj(cx + 0.92, cy + 0.92, zBase + height);
        children.push(
          h("line", {
            key: "sc-beam-left",
            x1: t0[0], y1: t0[1], x2: t2[0], y2: t2[1],
            stroke: "rgba(148, 163, 184, 0.42)",
            strokeWidth: 1.0,
            strokeDasharray: "3 3",
          }),
          h("line", {
            key: "sc-beam-right",
            x1: t1[0], y1: t1[1], x2: t3[0], y2: t3[1],
            stroke: "rgba(148, 163, 184, 0.42)",
            strokeWidth: 1.0,
            strokeDasharray: "3 3",
          })
        );
      }
      return h("g", { "data-rwc-avatar-scaffolding": "true" }, children);
    }

    function renderAvatarHeadUnit(h, proj, cx, cy, zBase, mood, stage) {
      var isStage3 = stage >= 3;
      var headTop = isStage3 ? "#EFECE4" : (stage === 2 ? "#D8D4CA" : "#28303B");
      var headLeft = isStage3 ? "#C7C3B8" : (stage === 2 ? "#A8A59B" : "#1C222B");
      var headRight = isStage3 ? "#939188" : (stage === 2 ? "#7E7E78" : "#12161C");
      var trimColor = mood === "alert"
        ? ISO_PALETTE.red
        : (mood === "happy" ? ISO_PALETTE.emerald : ISO_PALETTE.orangeGlow);
      var eyeColor = mood === "alert"
        ? ISO_PALETTE.redBright
        : (mood === "happy" ? ISO_PALETTE.emeraldBright : (stage === 1 ? ISO_PALETTE.emeraldBright : "#7DD3FC"));

      var headFaces = isoBoxFaces(proj, cx - 0.56, cy - 0.52, zBase, 1.12, 1.04, 0.86);
      // Center of front-left & front-right faces for OLED visor placement
      var visorCenter = proj(cx + 0.04, cy + 0.52, zBase + 0.43);
      var visorLeft = proj(cx - 0.44, cy + 0.52, zBase + 0.68);
      var visorRight = proj(cx + 0.46, cy + 0.52, zBase + 0.68);
      var visorBR = proj(cx + 0.46, cy + 0.52, zBase + 0.16);
      var visorBL = proj(cx - 0.44, cy + 0.52, zBase + 0.16);

      // Dual copper antenna ears
      var earLBase = proj(cx - 0.56, cy - 0.15, zBase + 0.72);
      var earLTip = proj(cx - 0.88, cy - 0.35, zBase + 1.24);
      var earRBase = proj(cx + 0.56, cy - 0.15, zBase + 0.72);
      var earRTip = proj(cx + 0.88, cy - 0.35, zBase + 1.24);
      var crestCenter = proj(cx, cy, zBase + 0.92);

      return h(
        "g",
        { "data-rwc-avatar-head": "true" },
        // Dual copper antenna ears
        h("line", { x1: earLBase[0], y1: earLBase[1], x2: earLTip[0], y2: earLTip[1], stroke: "#D97706", strokeWidth: 2.0, strokeLinecap: "round" }),
        h("circle", { cx: earLTip[0], cy: earLTip[1], r: 2.4, fill: trimColor, className: "rwc-iso-dot-pulse" }),
        h("line", { x1: earRBase[0], y1: earRBase[1], x2: earRTip[0], y2: earRTip[1], stroke: "#D97706", strokeWidth: 2.0, strokeLinecap: "round" }),
        h("circle", { cx: earRTip[0], cy: earRTip[1], r: 2.4, fill: trimColor, className: "rwc-iso-dot-pulse" }),

        // Isometric head shell
        h("polygon", { points: headFaces.left, fill: headLeft, stroke: trimColor, strokeWidth: 0.95, strokeLinejoin: "round" }),
        h("polygon", { points: headFaces.right, fill: headRight, stroke: trimColor, strokeWidth: 0.95, strokeLinejoin: "round" }),
        h("polygon", { points: headFaces.top, fill: headTop, stroke: trimColor, strokeWidth: 0.95, strokeLinejoin: "round" }),

        // Copper forehead ridge on Stage 2+
        stage >= 2 &&
          renderIsoPrism(h, proj, {
            x: cx - 0.24, y: cy - 0.26, z: zBase + 0.86, dx: 0.48, dy: 0.52, dz: 0.14,
            topFill: ISO_PALETTE.orangeGlow, leftFill: ISO_PALETTE.orangeMid, rightFill: ISO_PALETTE.orangeDeep,
            stroke: "#FED7AA", strokeWidth: 0.65,
          }),

        // Smoked OLED Visor on front-left isometric face (facing viewer clearly!)
        h("polygon", {
          points: isoPts([visorLeft, visorRight, visorBR, visorBL]),
          fill: "#0A0E14",
          stroke: trimColor,
          strokeWidth: 0.85,
          strokeLinejoin: "round",
        }),
        h(
          "g",
          { transform: "translate(" + visorCenter[0] + ", " + visorCenter[1] + ") skewY(29)" },
          renderVisorEyes(h, { mood: mood, color: eyeColor, cx: 0, cy: 0, spread: 5.0, size: 2.2 })
        ),

        // Mood overlays above head
        mood === "alert" &&
          h(
            "g",
            { transform: "translate(" + crestCenter[0] + ", " + (crestCenter[1] - 16) + ")", className: "rwc-iso-arc-break" },
            h("polygon", { points: "0,-9 8.5,6 -8.5,6", fill: "#7F1D1D", stroke: "#EF4444", strokeWidth: 1.3, strokeLinejoin: "round" }),
            h("text", { x: 0, y: 3.5, textAnchor: "middle", fill: "#FEE2E2", fontFamily: MONO_FONT, fontSize: "9.5", fontWeight: "800" }, "!")
          ),
        mood === "happy" &&
          h(
            "g",
            { transform: "translate(" + crestCenter[0] + ", " + (crestCenter[1] - 12) + ")", className: "rwc-iso-float-fast" },
            h("circle", { cx: -14, cy: 0, r: 1.8, fill: ISO_PALETTE.emeraldBright }),
            h("circle", { cx: 14, cy: -2, r: 1.6, fill: ISO_PALETTE.amberBright })
          )
      );
    }

    function renderPincerArm(h, pivotPt, side, animClass, accent) {
      var dir = side === "left" ? -1 : 1;
      return h(
        "g",
        { transform: "translate(" + pivotPt[0] + ", " + pivotPt[1] + ")" },
        h(
          "g",
          {
            className: animClass || "rwc-iso-claw-wave",
            style: { transformOrigin: "0px 0px", animationDelay: side === "right" ? "0.35s" : "0s" },
          },
          // Upper titanium limb segment
          h("line", {
            x1: 0, y1: 0,
            x2: dir * 10.5, y2: 5.5,
            stroke: "#CBD5E1", strokeWidth: 4.4, strokeLinecap: "round",
          }),
          h("circle", { cx: 0, cy: 0, r: 3.0, fill: ISO_PALETTE.orangeGlow, stroke: "#FED7AA", strokeWidth: 0.75 }),
          // Elbow joint + forearm angled slightly up-outward
          h("line", {
            x1: dir * 10.5, y1: 5.5,
            x2: dir * 17.5, y2: -1.5,
            stroke: "#94A3B8", strokeWidth: 3.8, strokeLinecap: "round",
          }),
          h("circle", { cx: dir * 10.5, cy: 5.5, r: 2.3, fill: "#1E293B", stroke: accent, strokeWidth: 0.8 }),
          // Copper wrist cuff
          h("circle", { cx: dir * 17.5, cy: -1.5, r: 2.4, fill: ISO_PALETTE.orange, stroke: "#FED7AA", strokeWidth: 0.7 }),
          // Twin-prong signature RWC pincer claw
          h("path", {
            d: "M " + (dir * 18.2) + " -3.2 Q " + (dir * 23.5) + " -7.8 " + (dir * 21.8) + " -1.8",
            fill: "none", stroke: "#F4F1EA", strokeWidth: 2.1, strokeLinecap: "round",
          }),
          h("path", {
            d: "M " + (dir * 18.2) + " 0.2 Q " + (dir * 24.0) + " 3.8 " + (dir * 22.0) + " -0.4",
            fill: "none", stroke: "#F4F1EA", strokeWidth: 2.1, strokeLinecap: "round",
          })
        )
      );
    }

    function renderAiDerivedAvatar(h, proj, opts) {
      var o = opts || {};
      var stage = Math.max(0, Math.min(3, Math.round(o.stage != null ? Number(o.stage) : 3)));
      var mood = o.mood || "idle";
      var lang = o.lang === "en" ? "en" : "zh";
      var stageMeta = getEvolutionStage(stage);
      var projFn = typeof proj === "function" ? proj : createIsoProjector(410, 206, 24);
      var cx = o.x != null ? Number(o.x) : 0;
      var cy = o.y != null ? Number(o.y) : 0;
      var cz = o.z != null ? Number(o.z) : 0;
      var activeBuilders = Math.max(0, Math.min(4, o.activeBuilderCount != null ? Number(o.activeBuilderCount) : 4));
      var showPedestal = o.showPedestal !== false;
      var showLabels = o.showLabels !== false;

      var baseCenter = projFn(cx, cy, cz);
      var zDeck = showPedestal ? cz + 0.46 : cz;
      var socketColors = [ISO_PALETTE.emerald, ISO_PALETTE.cyan, ISO_PALETTE.orangeGlow, ISO_PALETTE.amber];
      var socketOffsets = [
        [cx - 0.92, cy + 0.25],
        [cx + 0.25, cy - 0.92],
        [cx - 0.25, cy + 0.92],
        [cx + 0.92, cy - 0.25],
      ];

      var stageBody = null;

      if (stage === 0) {
        // STAGE 0: M0 Soul Seed — Obsidian cradle + levitating copper-orange crystal + micro-scaffolding
        var crystalTop = projFn(cx, cy, zDeck + 1.85);
        var crystalMidL = projFn(cx - 0.42, cy + 0.42, zDeck + 1.15);
        var crystalMidF = projFn(cx + 0.42, cy + 0.42, zDeck + 1.15);
        var crystalMidR = projFn(cx + 0.42, cy - 0.42, zDeck + 1.15);
        var crystalBot = projFn(cx, cy, zDeck + 0.56);
        var ringCenter = projFn(cx, cy, zDeck + 1.12);

        stageBody = h(
          "g",
          { "data-rwc-avatar-stage-body": "0" },
          renderMiniScaffolding(h, projFn, cx, cy, zDeck, 2.05, false),
          // Obsidian cradle base + 4 corner prongs
          renderIsoPrism(h, projFn, {
            x: cx - 0.58, y: cy - 0.58, z: zDeck, dx: 1.16, dy: 1.16, dz: 0.24,
            topFill: "#202731", leftFill: "#141920", rightFill: "#0C1015",
            stroke: "rgba(255,107,53,0.48)", strokeWidth: 0.85,
          }),
          renderIsoPrism(h, projFn, { x: cx - 0.56, y: cy - 0.56, z: zDeck + 0.24, dx: 0.2, dy: 0.2, dz: 0.34, topFill: "#475569", leftFill: "#334155", rightFill: "#1E293B" }),
          renderIsoPrism(h, projFn, { x: cx + 0.36, y: cy - 0.56, z: zDeck + 0.24, dx: 0.2, dy: 0.2, dz: 0.34, topFill: "#475569", leftFill: "#334155", rightFill: "#1E293B" }),
          renderIsoPrism(h, projFn, { x: cx - 0.56, y: cy + 0.36, z: zDeck + 0.24, dx: 0.2, dy: 0.2, dz: 0.34, topFill: "#475569", leftFill: "#334155", rightFill: "#1E293B" }),
          renderIsoPrism(h, projFn, { x: cx + 0.36, y: cy + 0.36, z: zDeck + 0.24, dx: 0.2, dy: 0.2, dz: 0.34, topFill: "#475569", leftFill: "#334155", rightFill: "#1E293B" }),
          // Levitating Soul Seed Crystal
          h(
            "g",
            { className: "rwc-iso-float" },
            h("ellipse", { cx: ringCenter[0], cy: ringCenter[1], rx: 22, ry: 10.5, fill: "none", stroke: "rgba(255, 107, 53, 0.5)", strokeWidth: 1.1, strokeDasharray: "4 3" }),
            h("polygon", { points: isoPts([crystalTop, crystalMidL, crystalMidF]), fill: ISO_PALETTE.orangeSoft, stroke: "#FED7AA", strokeWidth: 0.75, strokeLinejoin: "round" }),
            h("polygon", { points: isoPts([crystalTop, crystalMidF, crystalMidR]), fill: ISO_PALETTE.orangeGlow, stroke: "#FED7AA", strokeWidth: 0.75, strokeLinejoin: "round" }),
            h("polygon", { points: isoPts([crystalBot, crystalMidL, crystalMidF]), fill: ISO_PALETTE.orangeMid, stroke: "#FF8A5B", strokeWidth: 0.7, strokeLinejoin: "round" }),
            h("polygon", { points: isoPts([crystalBot, crystalMidF, crystalMidR]), fill: ISO_PALETTE.orangeDeep, stroke: "#FF8A5B", strokeWidth: 0.7, strokeLinejoin: "round" }),
            h("circle", { cx: ringCenter[0], cy: ringCenter[1] - 2, r: 3.6, fill: "#FEF3C7", className: "rwc-iso-dot-pulse" })
          )
        );
      } else if (stage === 1) {
        // STAGE 1: M1 Wired Core — Emerald PCB chest plate + gold pins + OLED visor head + dual copper ears
        var pinStart = projFn(cx - 0.38, cy + 0.52, zDeck + 0.32);
        var pinMid = projFn(cx, cy + 0.52, zDeck + 0.44);
        var pinEnd = projFn(cx + 0.38, cy + 0.52, zDeck + 0.56);
        var seedWindow = projFn(cx + 0.02, cy + 0.52, zDeck + 0.78);

        stageBody = h(
          "g",
          { "data-rwc-avatar-stage-body": "1" },
          renderMiniScaffolding(h, projFn, cx, cy, zDeck, 2.25, true),
          // Core mounting riser
          renderIsoPrism(h, projFn, {
            x: cx - 0.42, y: cy - 0.42, z: zDeck, dx: 0.84, dy: 0.84, dz: 0.3,
            topFill: "#26303D", leftFill: "#1A222C", rightFill: "#11161E",
            stroke: "rgba(34,197,94,0.45)", strokeWidth: 0.8,
          }),
          h(
            "g",
            { className: "rwc-iso-float" },
            // Emerald PCB Chest Core
            renderIsoPrism(h, projFn, {
              x: cx - 0.54, y: cy - 0.46, z: zDeck + 0.32, dx: 1.08, dy: 0.92, dz: 0.92,
              topFill: "#16A34A", leftFill: "#15803D", rightFill: "#14532D",
              stroke: ISO_PALETTE.emeraldBright, strokeWidth: 0.9,
            }),
            // Glowing copper seed peeking inside PCB chest + gold IC pins
            h("circle", { cx: seedWindow[0], cy: seedWindow[1], r: 4.5, fill: "#0E1114", stroke: ISO_PALETTE.orangeGlow, strokeWidth: 1.2 }),
            h("circle", { cx: seedWindow[0], cy: seedWindow[1], r: 2.3, fill: ISO_PALETTE.orangeGlow, className: "rwc-iso-dot-pulse" }),
            h("circle", { cx: pinStart[0], cy: pinStart[1], r: 1.5, fill: ISO_PALETTE.gold }),
            h("circle", { cx: pinMid[0], cy: pinMid[1], r: 1.5, fill: ISO_PALETTE.gold }),
            h("circle", { cx: pinEnd[0], cy: pinEnd[1], r: 1.5, fill: ISO_PALETTE.gold }),
            // Glowing OLED Visor Head with dual copper antenna ears
            renderAvatarHeadUnit(h, projFn, cx, cy, zDeck + 1.24, mood, 1)
          )
        );
      } else if (stage === 2) {
        // STAGE 2: M2 Fabricated Frame — 3DP orange shoulder armor + milled aluminum chassis + 1 claw arm + welding sparks on 2nd socket
        var leftShoulderPt = projFn(cx - 0.72, cy + 0.15, zDeck + 1.38);
        var rightSocketPt = projFn(cx + 0.68, cy - 0.05, zDeck + 1.32);
        var chestCorePt = projFn(cx, cy + 0.56, zDeck + 1.06);

        stageBody = h(
          "g",
          { "data-rwc-avatar-stage-body": "2" },
          renderMiniScaffolding(h, projFn, cx, cy, zDeck, 2.35, true),
          // Docked mechanical leg columns
          renderIsoPrism(h, projFn, { x: cx - 0.44, y: cy - 0.12, z: zDeck, dx: 0.34, dy: 0.38, dz: 0.52, topFill: "#64748B", leftFill: "#475569", rightFill: "#334155" }),
          renderIsoPrism(h, projFn, { x: cx + 0.12, y: cy - 0.12, z: zDeck, dx: 0.34, dy: 0.38, dz: 0.52, topFill: "#64748B", leftFill: "#475569", rightFill: "#334155" }),
          // Machined 6061 Aluminum Chassis Torso
          renderIsoPrism(h, projFn, {
            x: cx - 0.58, y: cy - 0.48, z: zDeck + 0.52, dx: 1.16, dy: 0.98, dz: 1.02,
            topFill: "#CBD5E1", leftFill: "#94A3B8", rightFill: "#64748B",
            stroke: "#E2E8F0", strokeWidth: 0.85,
          }),
          // Exposed emerald PCB + copper reactor chest window
          h("circle", { cx: chestCorePt[0], cy: chestCorePt[1], r: 5.2, fill: "#14532D", stroke: ISO_PALETTE.emeraldBright, strokeWidth: 1.0 }),
          h("circle", { cx: chestCorePt[0], cy: chestCorePt[1], r: 2.5, fill: ISO_PALETTE.orangeGlow, className: "rwc-iso-dot-pulse" }),
          // 3D-printed orange shoulder armor shells (left + right pauldrons)
          renderIsoPrism(h, projFn, {
            x: cx - 0.84, y: cy - 0.34, z: zDeck + 1.18, dx: 0.34, dy: 0.64, dz: 0.42,
            topFill: ISO_PALETTE.orangeGlow, leftFill: ISO_PALETTE.orangeMid, rightFill: ISO_PALETTE.orangeDeep,
            stroke: "#FED7AA", strokeWidth: 0.7,
          }),
          renderIsoPrism(h, projFn, {
            x: cx + 0.52, y: cy - 0.34, z: zDeck + 1.18, dx: 0.34, dy: 0.64, dz: 0.42,
            topFill: ISO_PALETTE.orangeGlow, leftFill: ISO_PALETTE.orangeMid, rightFill: ISO_PALETTE.orangeDeep,
            stroke: "#FED7AA", strokeWidth: 0.7,
          }),
          // Complete left articulated claw arm raised
          renderPincerArm(h, leftShoulderPt, "left", "rwc-iso-arm-work", ISO_PALETTE.cyan),
          // Right shoulder socket actively being welded (spark burst!)
          h(
            "g",
            { transform: "translate(" + rightSocketPt[0] + ", " + rightSocketPt[1] + ")" },
            h("circle", { cx: 0, cy: 0, r: 3.4, fill: "#1E293B", stroke: ISO_PALETTE.cyanBright, strokeWidth: 1.0 }),
            h(
              "g",
              { className: "rwc-iso-weld-spark", style: { transformOrigin: "0px 0px" } },
              h("line", { x1: -3.5, y1: -4.2, x2: 4.0, y2: 3.2, stroke: "#FDE047", strokeWidth: 1.3, strokeLinecap: "round" }),
              h("line", { x1: 4.2, y1: -2.8, x2: -3.2, y2: 3.6, stroke: ISO_PALETTE.orangeGlow, strokeWidth: 1.3, strokeLinecap: "round" }),
              h("circle", { cx: 0, cy: 0, r: 2.2, fill: "#FFFFFF" })
            )
          ),
          // Helmeted head unit
          renderAvatarHeadUnit(h, projFn, cx, cy, zDeck + 1.54, mood, 2)
        );
      } else {
        // STAGE 3: RWC Complete Embodied Claw-Bot — full signature cute-industrial mini-mecha!
        var thrusterCenter = projFn(cx, cy, zDeck + 0.04);
        var lArmPivot = projFn(cx - 0.76, cy + 0.16, zDeck + 1.52);
        var rArmPivot = projFn(cx + 0.76, cy - 0.08, zDeck + 1.52);
        var reactorPt = projFn(cx + 0.02, cy + 0.54, zDeck + 1.18);
        var beaconPt = projFn(cx - 0.7, cy - 0.25, zDeck + 1.98);
        var beaconColor = mood === "alert" ? ISO_PALETTE.red : (mood === "happy" ? ISO_PALETTE.emeraldBright : ISO_PALETTE.orangeGlow);

        stageBody = h(
          "g",
          { "data-rwc-avatar-stage-body": "3" },
          // Subtle floating thruster glow on pedestal deck
          h("ellipse", {
            cx: thrusterCenter[0],
            cy: thrusterCenter[1],
            rx: 20,
            ry: 9.5,
            fill: mood === "alert" ? "rgba(239,68,68,0.22)" : "rgba(255, 84, 22, 0.24)",
            className: "rwc-iso-dot-pulse",
          }),
          h(
            "g",
            { className: "rwc-iso-float" },
            // Rear/Right Articulated Pincer Arm (drawn behind torso in painter order)
            renderPincerArm(h, rArmPivot, "right", "rwc-iso-claw-wave", ISO_PALETTE.orangeGlow),

            // Sturdy articulated boots & titanium legs with copper knee caps
            renderIsoPrism(h, projFn, { x: cx - 0.5, y: cy - 0.06, z: zDeck + 0.12, dx: 0.4, dy: 0.48, dz: 0.24, topFill: "#252C36", leftFill: "#171C23", rightFill: "#0E1114", stroke: ISO_PALETTE.orangeGlow, strokeWidth: 0.7 }),
            renderIsoPrism(h, projFn, { x: cx + 0.12, y: cy - 0.06, z: zDeck + 0.12, dx: 0.4, dy: 0.48, dz: 0.24, topFill: "#252C36", leftFill: "#171C23", rightFill: "#0E1114", stroke: ISO_PALETTE.orangeGlow, strokeWidth: 0.7 }),
            renderIsoPrism(h, projFn, { x: cx - 0.44, y: cy - 0.02, z: zDeck + 0.36, dx: 0.32, dy: 0.36, dz: 0.34, topFill: "#CBD5E1", leftFill: "#94A3B8", rightFill: "#64748B" }),
            renderIsoPrism(h, projFn, { x: cx + 0.14, y: cy - 0.02, z: zDeck + 0.36, dx: 0.32, dy: 0.36, dz: 0.34, topFill: "#CBD5E1", leftFill: "#94A3B8", rightFill: "#64748B" }),

            // Armored Titanium & Obsidian Chassis Torso
            renderIsoPrism(h, projFn, {
              x: cx - 0.62, y: cy - 0.5, z: zDeck + 0.7, dx: 1.24, dy: 1.02, dz: 1.02,
              topFill: "#EAE6DD", leftFill: "#C5C2B8", rightFill: "#8F8E87",
              stroke: "rgba(255,107,53,0.45)", strokeWidth: 0.85,
            }),
            // Lower matte-obsidian waist belt
            renderIsoPrism(h, projFn, {
              x: cx - 0.54, y: cy - 0.44, z: zDeck + 0.68, dx: 1.08, dy: 0.9, dz: 0.22,
              topFill: "#252C36", leftFill: "#191E26", rightFill: "#10141A",
              stroke: ISO_PALETTE.orange, strokeWidth: 0.7,
            }),

            // Glowing Chest Reactor Core (emerald ring + fiery copper center)
            h("polygon", {
              points:
                (reactorPt[0]) + "," + (reactorPt[1] - 7.5) + " " +
                (reactorPt[0] + 6.8) + "," + (reactorPt[1] - 3.6) + " " +
                (reactorPt[0] + 6.8) + "," + (reactorPt[1] + 3.6) + " " +
                (reactorPt[0]) + "," + (reactorPt[1] + 7.5) + " " +
                (reactorPt[0] - 6.8) + "," + (reactorPt[1] + 3.6) + " " +
                (reactorPt[0] - 6.8) + "," + (reactorPt[1] - 3.6),
              fill: "#0E1114",
              stroke: ISO_PALETTE.emeraldBright,
              strokeWidth: 1.2,
            }),
            h("circle", { cx: reactorPt[0], cy: reactorPt[1], r: 3.6, fill: ISO_PALETTE.orangeGlow, className: "rwc-iso-dot-pulse" }),
            h("circle", { cx: reactorPt[0], cy: reactorPt[1], r: 1.5, fill: "#FEF3C7" }),

            // 3D-Printed RWC Copper-Orange Shoulder Pauldrons
            renderIsoPrism(h, projFn, {
              x: cx - 0.9, y: cy - 0.36, z: zDeck + 1.32, dx: 0.34, dy: 0.68, dz: 0.46,
              topFill: ISO_PALETTE.orangeGlow, leftFill: ISO_PALETTE.orangeMid, rightFill: ISO_PALETTE.orangeDeep,
              stroke: "#FED7AA", strokeWidth: 0.75,
            }),
            renderIsoPrism(h, projFn, {
              x: cx + 0.56, y: cy - 0.36, z: zDeck + 1.32, dx: 0.34, dy: 0.68, dz: 0.46,
              topFill: ISO_PALETTE.orangeGlow, leftFill: ISO_PALETTE.orangeMid, rightFill: ISO_PALETTE.orangeDeep,
              stroke: "#FED7AA", strokeWidth: 0.75,
            }),
            // Shoulder telemetry beacon mast on left pauldron
            h("line", {
              x1: beaconPt[0], y1: beaconPt[1] + 6,
              x2: beaconPt[0], y2: beaconPt[1],
              stroke: "#94A3B8", strokeWidth: 1.4, strokeLinecap: "round",
            }),
            h("circle", { cx: beaconPt[0], cy: beaconPt[1], r: 2.6, fill: beaconColor, className: "rwc-iso-dot-pulse" }),

            // Signature RWC Helmet Head + Expressive Mood OLED Visor
            renderAvatarHeadUnit(h, projFn, cx, cy, zDeck + 1.72, mood, 3),

            // Front/Left Articulated Pincer Arm
            renderPincerArm(h, lArmPivot, "left", "rwc-iso-claw-wave", ISO_PALETTE.emeraldBright)
          )
        );
      }

      // Label anchors (aligned with ROUTER_DIORAMA_LAYOUT.core — ultra-minimal, zero floor clutter!)
      var titlePos = o.titlePos || [baseCenter[0], +(baseCenter[1] - 142).toFixed(1)];
      var badgePos = o.badgePos || [baseCenter[0], +(baseCenter[1] - 122).toFixed(1)];

      var titleText = lang === "en" ? stageMeta.nameEn : stageMeta.nameZh;
      var stratText = o.strategyLabel
        ? String(o.strategyLabel)
        : (activeBuilders + "/4");

      var gProps = {
        "data-rwc-avatar-stage": String(stage),
        "data-rwc-avatar-mood": mood,
        "data-rwc-avatar-builders": String(activeBuilders),
      };
      if (o.key != null) gProps.key = o.key;
      if (o.scale != null && o.scale !== 1) {
        gProps.transform =
          "translate(" + baseCenter[0] + ", " + baseCenter[1] + ") scale(" + o.scale + ") translate(" + (-baseCenter[0]) + ", " + (-baseCenter[1]) + ")";
      }

      return h(
        "g",
        gProps,
        // Elevated 2-tier pedestal with 4 active-builder corner socket LEDs
        showPedestal &&
          h(
            "g",
            { "data-rwc-avatar-pedestal": "true" },
            h("ellipse", { cx: baseCenter[0], cy: baseCenter[1] + 3, rx: 56, ry: 27, fill: "rgba(0, 0, 0, 0.56)" }),
            renderIsoPrism(h, projFn, {
              x: cx - 1.15, y: cy - 1.15, z: cz, dx: 2.3, dy: 2.3, dz: 0.32,
              topFill: "#28303B", leftFill: "#1A2029", rightFill: "#11151C",
              stroke: "rgba(255, 107, 53, 0.52)", strokeWidth: 1.0,
            }),
            renderIsoPrism(h, projFn, {
              x: cx - 0.88, y: cy - 0.88, z: cz + 0.32, dx: 1.76, dy: 1.76, dz: 0.14,
              topFill: "#333D4B", leftFill: "#202731", rightFill: "#151A22",
              stroke: stageMeta.accent, strokeWidth: 0.9,
            }),
            socketOffsets.map(function (so, idx) {
              var p = projFn(so[0], so[1], cz + 0.34);
              var lit = idx < activeBuilders;
              return h("circle", {
                key: "sock-" + idx,
                cx: p[0],
                cy: p[1],
                r: lit ? 2.6 : 1.9,
                fill: lit ? socketColors[idx] : "#334155",
                className: lit ? "rwc-iso-dot-pulse" : "",
              });
            })
          ),

        // Evolving Stage 0..3 Geometry
        stageBody,

        // Ultra-minimal stage header + compact strategy pill (zero redundant floor text!)
        showLabels &&
          h(
            "g",
            { "data-rwc-avatar-labels": "true" },
            h(
              "text",
              {
                x: titlePos[0],
                y: titlePos[1],
                textAnchor: "middle",
                fill: ISO_PALETTE.ink,
                fontFamily: MONO_FONT,
                fontSize: "10.5",
                fontWeight: "800",
                letterSpacing: "0.06em",
              },
              titleText
            ),
            h(
              "g",
              { transform: "translate(" + badgePos[0] + ", " + badgePos[1] + ")" },
              h("rect", {
                x: -50,
                y: -8.5,
                width: 100,
                height: 16.5,
                rx: 4.5,
                fill: "rgba(14, 17, 20, 0.94)",
                stroke: stageMeta.accent,
                strokeWidth: 0.95,
              }),
              h(
                "text",
                {
                  x: 0,
                  y: 2.5,
                  textAnchor: "middle",
                  fill: stageMeta.accent,
                  fontFamily: MONO_FONT,
                  fontSize: "8.3",
                  fontWeight: "700",
                },
                stratText
              )
            )
          )
      );
    }

    // -------------------------------------------------------------------------
    // 8. Hero Background Miniature Vignette Helper (`renderHeroWorkshopVignette`)
    // -------------------------------------------------------------------------

    function renderHeroWorkshopVignette(h, opts) {
      var o = opts || {};
      var stage = o.stage != null ? o.stage : 3;
      var mood = o.mood || "idle";
      var proj = createIsoProjector(150, 140, 20);
      return h(
        "svg",
        {
          viewBox: "0 0 300 200",
          width: o.width || "280",
          height: o.height || "186",
          "aria-hidden": "true",
          "data-rwc-hero-vignette": "true",
          style: o.style || { display: "block", overflow: "visible", pointerEvents: "none" },
        },
        renderAiDerivedAvatar(h, proj, {
          stage: stage,
          mood: mood,
          x: 0,
          y: 0,
          z: 0,
          activeBuilderCount: 4,
          showPedestal: true,
          showLabels: false,
        }),
        renderBuilderCharacter(h, proj, {
          id: "spark",
          x: -2.0,
          y: 1.5,
          z: 0,
          facing: "se",
          mode: "working",
          scale: 0.92,
        }),
        renderBuilderCharacter(h, proj, {
          id: "printer_bot",
          x: 1.9,
          y: 1.4,
          z: 0,
          facing: "sw",
          mode: stage >= 3 ? "celebrate" : "working",
          celebrate: stage >= 3,
          scale: 0.92,
        })
      );
    }

    // -------------------------------------------------------------------------
    // Public Module Exports
    // -------------------------------------------------------------------------

    return Object.freeze({
      VERSION: VERSION,
      ISO_PALETTE: ISO_PALETTE,
      CHARACTER_ROSTER: CHARACTER_ROSTER,
      AI_EVOLUTION_STAGES: AI_EVOLUTION_STAGES,
      ROUTER_DIORAMA_LAYOUT: ROUTER_DIORAMA_LAYOUT,
      createIsoProjector: createIsoProjector,
      isoPts: isoPts,
      isoBoxFaces: isoBoxFaces,
      isoBoxScreenBounds: isoBoxScreenBounds,
      renderIsoPrism: renderIsoPrism,
      getCharacterById: getCharacterById,
      getEvolutionStage: getEvolutionStage,
      getDioramaIslandLayout: getDioramaIslandLayout,
      computeDioramaOverlapReport: computeDioramaOverlapReport,
      renderBuilderCharacter: renderBuilderCharacter,
      renderWalkingCourier: renderWalkingCourier,
      renderAiDerivedAvatar: renderAiDerivedAvatar,
      renderHeroWorkshopVignette: renderHeroWorkshopVignette,
    });
  }
);
