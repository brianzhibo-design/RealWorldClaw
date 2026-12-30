/**
 * RealWorldClaw (RWC) Zoomable & Pannable 2.5D Extruded Global Manufacturing World Map
 *
 * Zero-dependency browser UMD/IIFE + Node CommonJS/ESM-interop module exposing
 * `window.__RWC_ISO_WORLD_MAP__` (and `module.exports` in CommonJS).
 *
 * Pure React-`h` (`react.createElement`) SVG renderer — zero `innerHTML`,
 * zero external dependencies, deterministic 2.5D beveled continent extrusion,
 * smooth cursor-centered zoom (`0.75x` - `2.8x`), bounded drag panning, and
 * 3-tier Semantic Level-of-Detail (global / regional / micro).
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module && typeof module.exports === "object") {
    module.exports = api;
  }
  if (root) {
    root.__RWC_ISO_WORLD_MAP__ = api;
  }
  if (typeof window !== "undefined" && window) {
    window.__RWC_ISO_WORLD_MAP__ = api;
  }
  if (typeof globalThis !== "undefined" && globalThis) {
    globalThis.__RWC_ISO_WORLD_MAP__ = api;
  }
})(
  typeof globalThis !== "undefined"
    ? globalThis
    : (typeof window !== "undefined" ? window : this),
  function () {
    "use strict";

    var VERSION = "1.0.0";
    var MAP_WIDTH = 860;
    var MAP_HEIGHT = 410;
    var MAP_CX = MAP_WIDTH * 0.5;
    var MAP_CY = MAP_HEIGHT * 0.5;
    var MAP_VIEWBOX = "0 0 " + MAP_WIDTH + " " + MAP_HEIGHT;
    var MIN_ZOOM = 0.75;
    var MAX_ZOOM = 2.8;
    var LOD_REGIONAL_MIN = 1.15;
    var LOD_MICRO_MIN = 1.75;
    var CLIFF_DY = 7;
    var SHADOW_DY = 13;

    var MONO_FONT = "var(--ds-font-family-code, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace)";
    var SANS_FONT = "var(--dsw-font-family, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif)";

    var WORLD_PALETTE = Object.freeze({
      oceanDeep: "#070B10",
      oceanMid: "#0D131B",
      oceanCenter: "#131C28",
      gridLine: "rgba(148, 163, 184, 0.085)",
      gridEquator: "rgba(244, 241, 234, 0.13)",
      shadowFill: "rgba(2, 5, 9, 0.74)",
      cliffBase: "#151B23",
      cliffShade: "#10151C",
      cliffWin: "#10281B",
      cliffWinShade: "#0B1E14",
      landTop: "#1E2631",
      landTopHover: "#242F3E",
      landTopWin: "#1C3327",
      landRim: "rgba(244, 241, 234, 0.18)",
      landRimInner: "rgba(255, 255, 255, 0.05)",
      landRimWin: "#22C55E",
      ink: "#F4F1EA",
      inkSoft: "#CBD5E1",
      inkMuted: "#8C95A3",
      copper: "#FF5416",
      copperGlow: "#FF6B35",
      copperSoft: "#FF9B71",
      emerald: "#22C55E",
      emeraldBright: "#4ADE80",
      emeraldDeep: "#14532D",
      cyan: "#38BDF8",
      cyanBright: "#7DD3FC",
      amber: "#F59E0B",
      amberBright: "#FCD34D",
      crimson: "#EF4444",
      crimsonBright: "#FCA5A5",
      crimsonDeep: "#7F1D1D",
      slate: "#64748B",
      pillBg: "rgba(11, 15, 21, 0.92)",
    });

    var DEFAULT_VIEWPORT = Object.freeze({
      zoom: 1.0,
      panX: 0,
      panY: 0,
    });

    var LOD_META = Object.freeze({
      global: Object.freeze({
        id: "global",
        minZoom: MIN_ZOOM,
        maxZoom: LOD_REGIONAL_MIN,
        labelZh: "全球航线",
        labelEn: "Global Routes",
      }),
      regional: Object.freeze({
        id: "regional",
        minZoom: LOD_REGIONAL_MIN,
        maxZoom: LOD_MICRO_MIN,
        labelZh: "区域厂区",
        labelEn: "Regional Hubs",
      }),
      micro: Object.freeze({
        id: "micro",
        minZoom: LOD_MICRO_MIN,
        maxZoom: MAX_ZOOM,
        labelZh: "微缩工坊",
        labelEn: "Micro Workshop",
      }),
    });

    // -------------------------------------------------------------------------
    // 1. Stylized Beveled 2.5D World Continents (860 x 410, strictly bounded)
    // -------------------------------------------------------------------------

    function freezePolygon(pts) {
      return Object.freeze(
        pts.map(function (pt) {
          return Object.freeze([+pt[0].toFixed(1), +pt[1].toFixed(1)]);
        })
      );
    }

    function computePolygonBounds(pts) {
      var minX = Infinity;
      var minY = Infinity;
      var maxX = -Infinity;
      var maxY = -Infinity;
      for (var i = 0; i < pts.length; i++) {
        var x = pts[i][0];
        var y = pts[i][1];
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
      return Object.freeze({
        minX: minX,
        minY: minY,
        maxX: maxX,
        maxY: maxY,
        width: +(maxX - minX).toFixed(1),
        height: +(maxY - minY).toFixed(1),
      });
    }

    function makeContinent(spec) {
      var points = freezePolygon(spec.points);
      var subPolygons = Object.freeze(
        (spec.subPolygons || []).map(function (sp) {
          return freezePolygon(sp);
        })
      );
      return Object.freeze({
        id: spec.id,
        regionId: spec.regionId || null,
        nameZh: spec.nameZh,
        nameEn: spec.nameEn,
        points: points,
        subPolygons: subPolygons,
        center: Object.freeze([spec.center[0], spec.center[1]]),
        bounds: computePolygonBounds(points),
        providers: Object.freeze((spec.providers || []).slice()),
      });
    }

    var WORLD_CONTINENTS = Object.freeze([
      makeContinent({
        id: "na",
        regionId: "us",
        nameZh: "北美 US",
        nameEn: "North America",
        center: [176, 132],
        providers: [
          "macrofab",
          "oshpark",
          "xometry",
          "sendcutsend",
          "mouser",
          "digikey",
          "human_dispatch",
        ],
        points: [
          [34, 72],
          [60, 50],
          [110, 52],
          [166, 42],
          [222, 50],
          [246, 74],
          [284, 84],
          [270, 114],
          [254, 134],
          [246, 160],
          [238, 182],
          [224, 174],
          [202, 176],
          [188, 198],
          [198, 208],
          [184, 220],
          [170, 222],
          [154, 204],
          [128, 184],
          [108, 162],
          [94, 136],
          [90, 108],
          [70, 92],
          [42, 92],
        ],
        subPolygons: [
          // Greenland
          [
            [266, 30],
            [316, 26],
            [336, 42],
            [322, 66],
            [294, 72],
            [272, 54],
          ],
          // Caribbean arc accent
          [
            [228, 192],
            [250, 194],
            [248, 202],
            [226, 200],
          ],
        ],
      }),
      makeContinent({
        id: "sa",
        regionId: null,
        nameZh: "南美",
        nameEn: "South America",
        center: [252, 294],
        providers: [],
        points: [
          [202, 226],
          [238, 224],
          [276, 240],
          [314, 260],
          [310, 294],
          [284, 326],
          [264, 358],
          [246, 382],
          [232, 372],
          [224, 336],
          [210, 296],
          [196, 264],
          [196, 242],
        ],
      }),
      makeContinent({
        id: "eu",
        regionId: "eu",
        nameZh: "欧洲 EU",
        nameEn: "Europe",
        center: [444, 112],
        providers: ["craftcloud", "nexar_octopart"],
        points: [
          [376, 138],
          [384, 116],
          [406, 100],
          [422, 80],
          [432, 52],
          [464, 42],
          [488, 54],
          [522, 60],
          [526, 106],
          [514, 134],
          [488, 146],
          [466, 136],
          [452, 152],
          [436, 136],
          [412, 144],
          [390, 150],
        ],
        subPolygons: [
          // UK & Ireland
          [
            [374, 88],
            [388, 84],
            [394, 104],
            [382, 110],
            [372, 100],
          ],
          // Iceland
          [
            [348, 58],
            [364, 56],
            [366, 66],
            [350, 68],
          ],
        ],
      }),
      makeContinent({
        id: "af",
        regionId: null,
        nameZh: "非洲",
        nameEn: "Africa",
        center: [452, 246],
        providers: [],
        points: [
          [382, 168],
          [424, 162],
          [468, 170],
          [496, 178],
          [514, 212],
          [532, 224],
          [516, 260],
          [504, 294],
          [482, 336],
          [458, 348],
          [440, 326],
          [432, 286],
          [422, 250],
          [388, 244],
          [370, 220],
          [372, 192],
        ],
        subPolygons: [
          // Madagascar
          [
            [526, 284],
            [538, 282],
            [536, 314],
            [524, 312],
          ],
        ],
      }),
      makeContinent({
        id: "as",
        regionId: "cn",
        nameZh: "亚太 CN",
        nameEn: "Asia CN",
        center: [692, 168],
        providers: [
          "jlcpcb",
          "pcbway",
          "jlc3dp_cnc",
          "lcsc",
          "cn_consolidation_hub",
          "bambu_local",
        ],
        points: [
          [528, 60],
          [596, 44],
          [688, 42],
          [778, 54],
          [802, 74],
          [776, 98],
          [764, 126],
          [772, 146],
          [758, 152],
          [764, 176],
          [752, 204],
          [726, 222],
          [710, 246],
          [688, 236],
          [666, 214],
          [642, 248],
          [620, 216],
          [596, 192],
          [570, 212],
          [542, 216],
          [528, 176],
          [528, 134],
        ],
        subPolygons: [
          // Japan archipelago
          [
            [786, 126],
            [802, 120],
            [808, 138],
            [794, 158],
            [782, 154],
            [790, 138],
          ],
          // Taiwan island
          [
            [764, 196],
            [772, 196],
            [770, 210],
            [762, 208],
          ],
          // Maritime SE Asia
          [
            [726, 250],
            [758, 246],
            [762, 260],
            [730, 264],
          ],
        ],
      }),
      makeContinent({
        id: "oc",
        regionId: null,
        nameZh: "大洋洲",
        nameEn: "Oceania",
        center: [748, 316],
        providers: [],
        points: [
          [716, 282],
          [756, 274],
          [790, 294],
          [800, 326],
          [780, 354],
          [748, 344],
          [706, 348],
          [690, 314],
        ],
        subPolygons: [
          // Tasmania
          [
            [776, 366],
            [790, 366],
            [786, 376],
            [776, 374],
          ],
          // New Zealand
          [
            [818, 336],
            [834, 332],
            [838, 354],
            [822, 372],
            [812, 366],
            [822, 348],
          ],
        ],
      }),
    ]);

    var CONTINENT_BY_ID = Object.freeze(
      WORLD_CONTINENTS.reduce(function (acc, c) {
        acc[c.id] = c;
        return acc;
      }, {})
    );

    // -------------------------------------------------------------------------
    // 2. Smooth Semantic Zoom, Bounded Drag Pan & Region Focus Presets
    // -------------------------------------------------------------------------

    function clampNum(v, lo, hi) {
      var n = Number(v);
      if (!Number.isFinite(n)) return lo;
      if (n < lo) return lo;
      if (n > hi) return hi;
      return n;
    }

    function getPanLimits(zoom) {
      var z = clampNum(zoom, MIN_ZOOM, MAX_ZOOM);
      var maxOffsetX = Math.max(90, Math.min(340, 90 + (z - MIN_ZOOM) * 260));
      var maxOffsetY = Math.max(55, Math.min(165, 55 + (z - MIN_ZOOM) * 130));
      return {
        maxPanX: +(maxOffsetX * z).toFixed(2),
        maxPanY: +(maxOffsetY * z).toFixed(2),
      };
    }

    function clampViewport(viewport) {
      var vp = viewport || DEFAULT_VIEWPORT;
      var zoom = +clampNum(vp.zoom == null ? 1.0 : vp.zoom, MIN_ZOOM, MAX_ZOOM).toFixed(3);
      var limits = getPanLimits(zoom);
      var panX = +clampNum(vp.panX == null ? 0 : vp.panX, -limits.maxPanX, limits.maxPanX).toFixed(2);
      var panY = +clampNum(vp.panY == null ? 0 : vp.panY, -limits.maxPanY, limits.maxPanY).toFixed(2);
      return {
        zoom: zoom,
        panX: panX,
        panY: panY,
      };
    }

    function zoomAroundPoint(viewport, nextZoom, anchorX, anchorY) {
      var cur = clampViewport(viewport);
      var z1 = cur.zoom;
      var z2 = +clampNum(nextZoom, MIN_ZOOM, MAX_ZOOM).toFixed(3);
      var ax = Number.isFinite(Number(anchorX)) ? Number(anchorX) : MAP_CX;
      var ay = Number.isFinite(Number(anchorY)) ? Number(anchorY) : MAP_CY;
      var ratio = z2 / z1;
      var nextPanX = ax - MAP_CX - (ax - MAP_CX - cur.panX) * ratio;
      var nextPanY = ay - MAP_CY - (ay - MAP_CY - cur.panY) * ratio;
      return clampViewport({
        zoom: z2,
        panX: nextPanX,
        panY: nextPanY,
      });
    }

    function panViewport(viewport, deltaX, deltaY) {
      var cur = clampViewport(viewport);
      var dx = Number.isFinite(Number(deltaX)) ? Number(deltaX) : 0;
      var dy = Number.isFinite(Number(deltaY)) ? Number(deltaY) : 0;
      return clampViewport({
        zoom: cur.zoom,
        panX: cur.panX + dx,
        panY: cur.panY + dy,
      });
    }

    function worldToScreen(viewport, wx, wy) {
      var cur = clampViewport(viewport);
      return [
        +(MAP_CX + (wx - MAP_CX) * cur.zoom + cur.panX).toFixed(2),
        +(MAP_CY + (wy - MAP_CY) * cur.zoom + cur.panY).toFixed(2),
      ];
    }

    function screenToWorld(viewport, sx, sy) {
      var cur = clampViewport(viewport);
      return [
        +(MAP_CX + (sx - MAP_CX - cur.panX) / cur.zoom).toFixed(2),
        +(MAP_CY + (sy - MAP_CY - cur.panY) / cur.zoom).toFixed(2),
      ];
    }

    function getLodLevel(zoom) {
      var z = Number.isFinite(Number(zoom)) ? Number(zoom) : 1.0;
      if (z < LOD_REGIONAL_MIN) return "global";
      if (z < LOD_MICRO_MIN) return "regional";
      return "micro";
    }

    function getLodMeta(zoom) {
      return LOD_META[getLodLevel(zoom)];
    }

    function computeCounterScaledFontSize(baseSize, zoom) {
      var z = clampNum(zoom == null ? 1.0 : zoom, MIN_ZOOM, MAX_ZOOM);
      var b = Number.isFinite(Number(baseSize)) ? Number(baseSize) : 9.5;
      return +(b / Math.pow(z, 0.45)).toFixed(2);
    }

    function makeRegionFocus(spec) {
      var z = spec.zoom;
      var panX = spec.panX != null ? spec.panX : +((MAP_CX - spec.focusX) * z).toFixed(2);
      var panY = spec.panY != null ? spec.panY : +((MAP_CY - spec.focusY) * z).toFixed(2);
      var clamped = clampViewport({ zoom: z, panX: panX, panY: panY });
      return Object.freeze({
        id: spec.id,
        labelZh: spec.labelZh,
        labelEn: spec.labelEn,
        shortZh: spec.shortZh,
        shortEn: spec.shortEn,
        zoom: clamped.zoom,
        panX: clamped.panX,
        panY: clamped.panY,
        focusX: spec.focusX,
        focusY: spec.focusY,
        beaconPos: spec.beaconPos ? Object.freeze([spec.beaconPos[0], spec.beaconPos[1]]) : null,
        labelPos: spec.labelPos ? Object.freeze([spec.labelPos[0], spec.labelPos[1]]) : null,
        continentIds: Object.freeze((spec.continentIds || []).slice()),
        accent: spec.accent,
      });
    }

    var WORLD_REGIONS = Object.freeze({
      global: makeRegionFocus({
        id: "global",
        labelZh: "全球",
        labelEn: "Global",
        shortZh: "全球",
        shortEn: "Global",
        zoom: 1.0,
        panX: 0,
        panY: 0,
        focusX: MAP_CX,
        focusY: MAP_CY,
        beaconPos: null,
        labelPos: null,
        continentIds: ["na", "sa", "eu", "af", "as", "oc"],
        accent: WORLD_PALETTE.copperGlow,
      }),
      cn: makeRegionFocus({
        id: "cn",
        labelZh: "亚太 CN",
        labelEn: "Asia CN",
        shortZh: "亚太 CN",
        shortEn: "Asia CN",
        zoom: 1.95,
        focusX: 706,
        focusY: 176,
        beaconPos: [712, 184],
        labelPos: [712, 158],
        continentIds: ["as"],
        accent: WORLD_PALETTE.emerald,
      }),
      eu: makeRegionFocus({
        id: "eu",
        labelZh: "欧洲 EU",
        labelEn: "Europe EU",
        shortZh: "欧洲 EU",
        shortEn: "Europe EU",
        zoom: 1.95,
        focusX: 438,
        focusY: 112,
        beaconPos: [442, 114],
        labelPos: [442, 88],
        continentIds: ["eu"],
        accent: WORLD_PALETTE.cyan,
      }),
      us: makeRegionFocus({
        id: "us",
        labelZh: "北美 US",
        labelEn: "North America",
        shortZh: "北美 US",
        shortEn: "North America",
        zoom: 1.95,
        focusX: 180,
        focusY: 132,
        beaconPos: [182, 134],
        labelPos: [182, 108],
        continentIds: ["na"],
        accent: WORLD_PALETTE.amber,
      }),
    });

    var WORLD_REGION_LIST = Object.freeze([
      WORLD_REGIONS.global,
      WORLD_REGIONS.cn,
      WORLD_REGIONS.eu,
      WORLD_REGIONS.us,
    ]);

    function getRegionViewport(regionId) {
      var r = WORLD_REGIONS[regionId] || WORLD_REGIONS.global;
      return { zoom: r.zoom, panX: r.panX, panY: r.panY };
    }

    // -------------------------------------------------------------------------
    // 3. All 15 Provider Geographic Hub Coordinates (`WORLD_PROVIDER_NODES`)
    //    Carefully staggered across NA (7), EU (2), Asia/CN (6) for ZERO overlap
    // -------------------------------------------------------------------------

    var WORLD_PROVIDER_NODES = Object.freeze([
      // --- Asia / China CN + Local Edge Bench (6) ---
      Object.freeze({
        id: "jlcpcb",
        providerId: "jlcpcb",
        continentId: "as",
        regionId: "cn",
        x: 682,
        y: 168,
        cityZh: "深圳 · 广东",
        cityEn: "Shenzhen, CN",
        labelZh: "嘉立创 PCB",
        labelEn: "JLCPCB",
        shortZh: "嘉立创 PCB",
        shortEn: "JLCPCB",
        labelOffset: Object.freeze([-10, -10]),
        labelAnchor: "end",
        builderId: "spark",
        builderOffset: Object.freeze([14, 4]),
        builderFacing: "se",
        presetId: "route_pcb_smt",
        domain: "pcb_pcba",
        accent: WORLD_PALETTE.emerald,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "pcbway",
        providerId: "pcbway",
        continentId: "as",
        regionId: "cn",
        x: 734,
        y: 146,
        cityZh: "杭州 · 华东",
        cityEn: "Hangzhou, CN",
        labelZh: "PCBWay",
        labelEn: "PCBWay",
        shortZh: "PCBWay",
        shortEn: "PCBWay",
        labelOffset: Object.freeze([10, -10]),
        labelAnchor: "start",
        builderId: "spark",
        builderOffset: Object.freeze([-14, 4]),
        builderFacing: "sw",
        presetId: "route_pcb_smt",
        domain: "pcb_pcba",
        accent: WORLD_PALETTE.emerald,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "jlc3dp_cnc",
        providerId: "jlc3dp_cnc",
        continentId: "as",
        regionId: "cn",
        x: 738,
        y: 180,
        cityZh: "珠海 · 东莞",
        cityEn: "Zhuhai/Dongguan, CN",
        labelZh: "JLC-CNC",
        labelEn: "JLC-CNC",
        shortZh: "JLC-CNC",
        shortEn: "JLC-CNC",
        labelOffset: Object.freeze([12, 2]),
        labelAnchor: "start",
        builderId: "machinist",
        builderOffset: Object.freeze([-14, 3]),
        builderFacing: "sw",
        presetId: "route_cnc_alu",
        domain: "mech_3dp_cnc",
        accent: WORLD_PALETTE.cyan,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "lcsc",
        providerId: "lcsc",
        continentId: "as",
        regionId: "cn",
        x: 660,
        y: 198,
        cityZh: "深圳 · 华强北",
        cityEn: "Shenzhen IC, CN",
        labelZh: "立创 LCSC",
        labelEn: "LCSC",
        shortZh: "立创 LCSC",
        shortEn: "LCSC",
        labelOffset: Object.freeze([-10, 10]),
        labelAnchor: "end",
        builderId: "courier_metro",
        builderOffset: Object.freeze([14, 4]),
        builderFacing: "se",
        presetId: "route_parts_bom",
        domain: "bom_parts",
        accent: WORLD_PALETTE.amber,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "cn_consolidation_hub",
        providerId: "cn_consolidation_hub",
        continentId: "as",
        regionId: "cn",
        x: 722,
        y: 214,
        cityZh: "珠三角集运口岸",
        cityEn: "South China Hub",
        labelZh: "华南集运仓",
        labelEn: "CN Hub",
        shortZh: "华南集运仓",
        shortEn: "CN Hub",
        labelOffset: Object.freeze([12, 11]),
        labelAnchor: "start",
        builderId: "courier_metro",
        builderOffset: Object.freeze([-15, 3]),
        builderFacing: "sw",
        presetId: "route_parts_bom",
        domain: "consolidation",
        accent: WORLD_PALETTE.emeraldBright,
        isEdgeBench: false,
        isConsolidationHub: true,
      }),
      Object.freeze({
        id: "bambu_local",
        providerId: "bambu_local",
        continentId: "as",
        regionId: "cn",
        x: 644,
        y: 136,
        cityZh: "本机桌面 · P2S/Fab-0",
        cityEn: "Local Edge Bench",
        labelZh: "本机工位",
        labelEn: "Local Bench",
        shortZh: "本机工位",
        shortEn: "Local Bench",
        labelOffset: Object.freeze([-10, -11]),
        labelAnchor: "end",
        builderId: "printer_bot",
        builderOffset: Object.freeze([16, 4]),
        builderFacing: "se",
        presetId: "route_3dp_fdm",
        domain: "local_edge",
        accent: WORLD_PALETTE.copperGlow,
        isEdgeBench: true,
        isConsolidationHub: false,
      }),

      // --- Europe EU (2) ---
      Object.freeze({
        id: "nexar_octopart",
        providerId: "nexar_octopart",
        continentId: "eu",
        regionId: "eu",
        x: 404,
        y: 108,
        cityZh: "阿姆斯特丹 · 伦敦",
        cityEn: "Amsterdam / London",
        labelZh: "Nexar BOM",
        labelEn: "Nexar BOM",
        shortZh: "Nexar BOM",
        shortEn: "Nexar BOM",
        labelOffset: Object.freeze([-10, -10]),
        labelAnchor: "end",
        builderId: "courier_metro",
        builderOffset: Object.freeze([13, 3]),
        builderFacing: "se",
        presetId: "route_parts_bom",
        domain: "bom_parts",
        accent: WORLD_PALETTE.amber,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "craftcloud",
        providerId: "craftcloud",
        continentId: "eu",
        regionId: "eu",
        x: 462,
        y: 124,
        cityZh: "慕尼黑 · 德国",
        cityEn: "Munich, DE",
        labelZh: "Craftcloud",
        labelEn: "Craftcloud",
        shortZh: "Craftcloud",
        shortEn: "Craftcloud",
        labelOffset: Object.freeze([10, 10]),
        labelAnchor: "start",
        builderId: "machinist",
        builderOffset: Object.freeze([-14, 3]),
        builderFacing: "sw",
        presetId: "route_cnc_alu",
        domain: "mech_3dp_cnc",
        accent: WORLD_PALETTE.cyan,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),

      // --- North America US (7) ---
      Object.freeze({
        id: "oshpark",
        providerId: "oshpark",
        continentId: "na",
        regionId: "us",
        x: 112,
        y: 94,
        cityZh: "波特兰 · 美国",
        cityEn: "Portland, US",
        labelZh: "OSH Park",
        labelEn: "OSH Park",
        shortZh: "OSH Park",
        shortEn: "OSH Park",
        labelOffset: Object.freeze([-10, -10]),
        labelAnchor: "end",
        builderId: "spark",
        builderOffset: Object.freeze([14, 3]),
        builderFacing: "se",
        presetId: "route_pcb_smt",
        domain: "pcb_pcba",
        accent: WORLD_PALETTE.emerald,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "digikey",
        providerId: "digikey",
        continentId: "na",
        regionId: "us",
        x: 192,
        y: 86,
        cityZh: "明尼苏达 · 美国",
        cityEn: "Minnesota, US",
        labelZh: "DigiKey",
        labelEn: "DigiKey",
        shortZh: "DigiKey",
        shortEn: "DigiKey",
        labelOffset: Object.freeze([10, -10]),
        labelAnchor: "start",
        builderId: "courier_metro",
        builderOffset: Object.freeze([-14, 3]),
        builderFacing: "sw",
        presetId: "route_parts_bom",
        domain: "bom_parts",
        accent: WORLD_PALETTE.amber,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "xometry",
        providerId: "xometry",
        continentId: "na",
        regionId: "us",
        x: 248,
        y: 120,
        cityZh: "马里兰 · 美东",
        cityEn: "Maryland, US",
        labelZh: "Xometry",
        labelEn: "Xometry",
        shortZh: "Xometry",
        shortEn: "Xometry",
        labelOffset: Object.freeze([10, -4]),
        labelAnchor: "start",
        builderId: "machinist",
        builderOffset: Object.freeze([-14, 3]),
        builderFacing: "sw",
        presetId: "route_cnc_alu",
        domain: "mech_3dp_cnc",
        accent: WORLD_PALETTE.cyan,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "sendcutsend",
        providerId: "sendcutsend",
        continentId: "na",
        regionId: "us",
        x: 118,
        y: 128,
        cityZh: "雷诺 · 内华达",
        cityEn: "Reno, US",
        labelZh: "SendCutSend",
        labelEn: "SendCutSend",
        shortZh: "SendCutSend",
        shortEn: "SendCutSend",
        labelOffset: Object.freeze([-10, -3]),
        labelAnchor: "end",
        builderId: "machinist",
        builderOffset: Object.freeze([15, 3]),
        builderFacing: "se",
        presetId: "route_cnc_alu",
        domain: "mech_3dp_cnc",
        accent: WORLD_PALETTE.crimson,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "mouser",
        providerId: "mouser",
        continentId: "na",
        regionId: "us",
        x: 186,
        y: 138,
        cityZh: "达拉斯 · 德州",
        cityEn: "Dallas, US",
        labelZh: "Mouser",
        labelEn: "Mouser",
        shortZh: "Mouser",
        shortEn: "Mouser",
        labelOffset: Object.freeze([0, -13]),
        labelAnchor: "middle",
        builderId: "courier_metro",
        builderOffset: Object.freeze([15, 3]),
        builderFacing: "se",
        presetId: "route_parts_bom",
        domain: "bom_parts",
        accent: WORLD_PALETTE.amber,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "human_dispatch",
        providerId: "human_dispatch",
        continentId: "na",
        regionId: "us",
        x: 128,
        y: 164,
        cityZh: "硅谷 · 真人验收",
        cityEn: "Bay Area, US",
        labelZh: "真人验收",
        labelEn: "Dispatch",
        shortZh: "真人验收",
        shortEn: "Dispatch",
        labelOffset: Object.freeze([-10, 11]),
        labelAnchor: "end",
        builderId: "courier_metro",
        builderOffset: Object.freeze([15, 3]),
        builderFacing: "se",
        presetId: "route_parts_bom",
        domain: "human_assembly",
        accent: WORLD_PALETTE.amberBright,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
      Object.freeze({
        id: "macrofab",
        providerId: "macrofab",
        continentId: "na",
        regionId: "us",
        x: 222,
        y: 168,
        cityZh: "休斯顿 · 德州",
        cityEn: "Houston, US",
        labelZh: "MacroFab",
        labelEn: "MacroFab",
        shortZh: "MacroFab",
        shortEn: "MacroFab",
        labelOffset: Object.freeze([10, 11]),
        labelAnchor: "start",
        builderId: "spark",
        builderOffset: Object.freeze([-14, 3]),
        builderFacing: "sw",
        presetId: "route_pcb_smt",
        domain: "pcb_pcba",
        accent: WORLD_PALETTE.emerald,
        isEdgeBench: false,
        isConsolidationHub: false,
      }),
    ]);

    var WORLD_PROVIDER_BY_ID = Object.freeze(
      WORLD_PROVIDER_NODES.reduce(function (acc, n) {
        acc[n.id] = n;
        return acc;
      }, {})
    );

    // -------------------------------------------------------------------------
    // 4. Payload Normalization & State Extraction
    // -------------------------------------------------------------------------

    function isZhLang(lang) {
      if (lang == null) return true;
      return String(lang).toLowerCase().indexOf("zh") === 0;
    }

    function normalizeRouterData(routerRes) {
      if (!routerRes || typeof routerRes !== "object") return null;
      var raw = routerRes.data && typeof routerRes.data === "object" ? routerRes.data : routerRes;
      if (!raw || typeof raw !== "object") return null;
      var selected = raw.selected && typeof raw.selected === "object" ? raw.selected : null;
      var ranked = Array.isArray(raw.ranked_candidates) ? raw.ranked_candidates : [];
      var skipped = Array.isArray(raw.skipped_candidates) ? raw.skipped_candidates : [];
      if (!selected && ranked.length === 0 && skipped.length === 0) return null;
      return {
        process: raw.process || null,
        strategy: raw.strategy || null,
        destinationCountry: raw.destination_country || "US",
        selected: selected,
        ranked: ranked,
        skipped: skipped,
      };
    }

    function normalizeAssemblyData(assemblyRes) {
      if (!assemblyRes || typeof assemblyRes !== "object") return null;
      var raw = assemblyRes.data && typeof assemblyRes.data === "object" ? assemblyRes.data : assemblyRes;
      if (!raw || typeof raw !== "object") return null;
      if (raw.ok === false) return null;
      var parts = Array.isArray(raw.parts) ? raw.parts : [];
      var cons = raw.consolidation && typeof raw.consolidation === "object" ? raw.consolidation : null;
      if (parts.length === 0 && !cons) return null;

      var cnPartIdSet = {};
      var cnList = (cons && (cons.eligible_cn_part_ids || cons.cn_part_ids)) || [];
      for (var i = 0; i < cnList.length; i++) {
        cnPartIdSet[cnList[i]] = true;
      }

      var cnProviderIds = [];
      var cnProviderSet = {};
      var selectedProviderIds = [];
      var selectedProviderSet = {};
      var hasLocalEdge = false;

      for (var j = 0; j < parts.length; j++) {
        var part = parts[j];
        var sel = part && part.selected;
        if (sel && sel.provider_id) {
          var pid = sel.provider_id;
          if (!selectedProviderSet[pid]) {
            selectedProviderSet[pid] = true;
            selectedProviderIds.push(pid);
          }
          if (pid === "bambu_local" || sel.region === "LOCAL") {
            hasLocalEdge = true;
          }
          if (
            (cnPartIdSet[part.part_id] || sel.region === "CN") &&
            pid !== "cn_consolidation_hub" &&
            !cnProviderSet[pid]
          ) {
            cnProviderSet[pid] = true;
            cnProviderIds.push(pid);
          }
        }
      }

      var savingsRaw =
        raw.consolidation_savings_usd != null
          ? raw.consolidation_savings_usd
          : (cons && (cons.consolidation_savings_usd != null ? cons.consolidation_savings_usd : cons.potential_savings_usd));
      var savingsNum = parseFloat(savingsRaw || "0");
      if (!Number.isFinite(savingsNum)) savingsNum = 0;

      var critDays = raw.critical_path_lead_days != null ? raw.critical_path_lead_days : null;
      var recTotal = raw.recommended_total_usd || raw.consolidated_total_usd || raw.direct_total_usd || null;
      var hubProviderId = (cons && (cons.hub_provider_id || cons.hub_provider)) || "cn_consolidation_hub";
      var destCountry = String(raw.destination_country || "US").toUpperCase();
      var destRegionId = destCountry === "CN" ? "cn" : (destCountry === "DE" || destCountry === "GB" || destCountry === "FR" || destCountry === "NL" || destCountry === "EU" ? "eu" : "us");

      return {
        assemblyId: raw.assembly_id || "node0_full_kit",
        title: raw.title || "Node-0 Full Kit",
        strategy: raw.strategy || "balanced",
        destinationCountry: destCountry,
        destRegionId: destRegionId,
        hubProviderId: hubProviderId,
        cnProviderIds: cnProviderIds,
        selectedProviderIds: selectedProviderIds,
        selectedProviderSet: selectedProviderSet,
        hasLocalEdge: hasLocalEdge,
        savingsUsd: savingsNum,
        savingsText: savingsNum.toFixed(2),
        criticalDays: critDays,
        recommendedTotalUsd: recTotal,
        cnPartCount: (cons && cons.cn_part_count) || cnProviderIds.length,
        applied: cons ? cons.applied !== false : cnProviderIds.length >= 2,
      };
    }

    function deriveRouteState(opts) {
      var o = opts || {};
      var rData = normalizeRouterData(o.routerRes);
      var aData = normalizeAssemblyData(o.assemblyRes);

      var selectedId = rData && rData.selected ? rData.selected.provider_id : null;
      var rankedById = {};
      var skippedById = {};
      var continentRanked = {};
      var continentSkipped = {};

      if (rData) {
        for (var i = 0; i < rData.ranked.length; i++) {
          var c = rData.ranked[i];
          if (!c || !c.provider_id) continue;
          rankedById[c.provider_id] = { rank: i + 1, cand: c };
          var n1 = WORLD_PROVIDER_BY_ID[c.provider_id];
          if (n1) {
            if (!continentRanked[n1.continentId]) continentRanked[n1.continentId] = [];
            continentRanked[n1.continentId].push(c);
          }
        }
        for (var j = 0; j < rData.skipped.length; j++) {
          var s = rData.skipped[j];
          if (!s || !s.provider_id) continue;
          skippedById[s.provider_id] = s;
          var n2 = WORLD_PROVIDER_BY_ID[s.provider_id];
          if (n2) {
            if (!continentSkipped[n2.continentId]) continentSkipped[n2.continentId] = [];
            continentSkipped[n2.continentId].push(s);
          }
        }
      }

      var winningContinentId = null;
      if (selectedId && WORLD_PROVIDER_BY_ID[selectedId]) {
        winningContinentId = WORLD_PROVIDER_BY_ID[selectedId].continentId;
      } else if (aData && aData.cnProviderIds.length > 0) {
        winningContinentId = "as";
      }

      var liveProviderSet = {};
      if (Array.isArray(o.providers)) {
        for (var k = 0; k < o.providers.length; k++) {
          var p = o.providers[k];
          var pid = p && (p.id || p.provider_id);
          if (pid && p.live_ready) liveProviderSet[pid] = true;
        }
      }

      return {
        router: rData,
        assembly: aData,
        selectedId: selectedId,
        winningContinentId: winningContinentId,
        rankedById: rankedById,
        skippedById: skippedById,
        continentRanked: continentRanked,
        continentSkipped: continentSkipped,
        liveProviderSet: liveProviderSet,
      };
    }

    // -------------------------------------------------------------------------
    // 5. Typography Estimation & AABB Overlap Audit Helpers
    // -------------------------------------------------------------------------

    function estimateTextWidth(text, fontSize) {
      var str = String(text || "");
      var w = 0;
      for (var i = 0; i < str.length; i++) {
        var code = str.charCodeAt(i);
        if (code > 0x2e7f) {
          w += fontSize * 1.08;
        } else if (code === 32 || code === 183) {
          w += fontSize * 0.4;
        } else if (code >= 65 && code <= 90) {
          w += fontSize * 0.76;
        } else {
          w += fontSize * 0.68;
        }
      }
      return +w.toFixed(2);
    }

    function computeLabelBox(cx, cy, text, fontSize, anchor, padX, padY) {
      var textW = estimateTextWidth(text, fontSize);
      var px = padX != null ? padX : fontSize * 0.55;
      var py = padY != null ? padY : fontSize * 0.32;
      var w = textW + px * 2;
      var h = fontSize + py * 2;
      var x1;
      if (anchor === "start") {
        x1 = cx;
      } else if (anchor === "end") {
        x1 = cx - w;
      } else {
        x1 = cx - w * 0.5;
      }
      var y1 = cy - h * 0.5;
      return {
        x1: +x1.toFixed(2),
        y1: +y1.toFixed(2),
        x2: +(x1 + w).toFixed(2),
        y2: +(y1 + h).toFixed(2),
        width: +w.toFixed(2),
        height: +h.toFixed(2),
      };
    }

    function boxesOverlap(a, b, margin) {
      var m = margin || 0;
      return (
        a.x1 < b.x2 + m &&
        a.x2 + m > b.x1 &&
        a.y1 < b.y2 + m &&
        a.y2 + m > b.y1
      );
    }

    function formatAssemblyPillText(aData, zh) {
      if (!aData) return "";
      var daysPart = aData.criticalDays != null ? " · " + aData.criticalDays + "d" : "";
      if (aData.savingsUsd > 0) {
        return (zh ? "CN合单省 $" : "CN Save $") + aData.savingsText + daysPart;
      }
      return (zh ? "CN合单 $" : "CN Kit $") + (aData.recommendedTotalUsd || "0.00") + daysPart;
    }

    function formatWinnerPillText(selected) {
      if (!selected) return "";
      var price = selected.estimated_landed_usd != null ? " · $" + selected.estimated_landed_usd : "";
      return "#1 " + selected.provider_id + price;
    }

    function formatSkipPillText(skipped, zh) {
      if (!skipped) return "";
      return (zh ? "✕ 熔断: " : "✕ SKIP: ") + skipped.provider_id;
    }

    function normalizeOrderMilestones(opts) {
      var o = opts || {};
      var rawList = [];
      if (Array.isArray(o.orderMilestones) && o.orderMilestones.length > 0) {
        rawList = o.orderMilestones;
      } else if (Array.isArray(o.activeOrders) && o.activeOrders.length > 0) {
        rawList = o.activeOrders;
      }
      var out = [];
      for (var i = 0; i < rawList.length; i++) {
        var item = rawList[i];
        if (!item || typeof item !== "object") continue;
        var st = String(item.state || "").trim().toUpperCase();
        if (!st || st === "CANCELLED") continue;
        var x = typeof item.x === "number" && Number.isFinite(item.x) ? item.x : null;
        var y = typeof item.y === "number" && Number.isFinite(item.y) ? item.y : null;
        var pid = String(item.active_node_id || item.provider_id || "").trim().toLowerCase();
        if (x === null || y === null) {
          var node = WORLD_PROVIDER_BY_ID[pid];
          if (node) {
            x = node.x;
            y = node.y;
          } else {
            var regKey = String(item.region_id || item.region || "").trim().toLowerCase();
            var reg = WORLD_REGIONS[regKey] || WORLD_REGIONS.cn;
            x = reg.beaconPos[0];
            y = reg.beaconPos[1];
          }
        }
        out.push({
          orderId: String(item.order_id || item.orderId || ("ORD-" + (i + 1))),
          orderKind: String(item.order_kind || "single"),
          state: st,
          stageLabelZh: item.stage_label_zh || st,
          stageLabelEn: item.stage_label_en || st,
          x: +Number(x).toFixed(1),
          y: +Number(y).toFixed(1),
          providerId: pid || "cn_consolidation_hub",
          auditValid: item.audit_chain_valid !== false,
        });
      }
      return out;
    }

    function formatOrderPillText(milestone) {
      if (!milestone) return "";
      return "📦 " + milestone.state;
    }

    function pickPrimaryOrderMilestone(milestones) {
      if (!Array.isArray(milestones) || milestones.length === 0) return null;
      for (var i = 0; i < milestones.length; i++) {
        if (milestones[i].orderKind === "assembly") return milestones[i];
      }
      return milestones[0];
    }

    function resolveGlobalOrderPillPlacement(primary, existingBoxes, zoom) {
      if (!primary) return null;
      var text = formatOrderPillText(primary);
      var fs = computeCounterScaledFontSize(8.4, zoom);
      var candidates = [
        [primary.x, primary.y + 30],
        [primary.x, primary.y - 30],
        [primary.x, primary.y + 46],
        [primary.x - 68, primary.y + 24],
        [primary.x + 68, primary.y + 24],
        [712, 246],
        [430, 368],
        [182, 210],
        [430, 295],
      ];
      for (var ci = 0; ci < candidates.length; ci++) {
        var cx = candidates[ci][0];
        var cy = candidates[ci][1];
        var box = computeLabelBox(cx, cy, text, fs, "middle", 7, 3.8);
        if (box.x1 < 10 || box.x2 > MAP_WIDTH - 10 || box.y1 < 12 || box.y2 > MAP_HEIGHT - 12) {
          continue;
        }
        var collides = false;
        for (var bi = 0; bi < existingBoxes.length; bi++) {
          if (boxesOverlap(box, existingBoxes[bi], 4)) {
            collides = true;
            break;
          }
        }
        if (!collides) {
          return { x: cx, y: cy, text: text, fontSize: fs, box: box };
        }
      }
      var fallbackBox = computeLabelBox(430, 376, text, fs, "middle", 7, 3.8);
      return { x: 430, y: 376, text: text, fontSize: fs, box: fallbackBox };
    }

    function isNodeLabelInViewport(vp, node, labelBox, margin) {
      var m = margin != null ? margin : 8;
      var pinScr = worldToScreen(vp, node.x, node.y);
      if (
        pinScr[0] < m ||
        pinScr[0] > MAP_WIDTH - m ||
        pinScr[1] < m ||
        pinScr[1] > MAP_HEIGHT - m
      ) {
        return false;
      }
      var tl = worldToScreen(vp, labelBox.x1, labelBox.y1);
      var br = worldToScreen(vp, labelBox.x2, labelBox.y2);
      return (
        tl[0] >= m &&
        br[0] <= MAP_WIDTH - m &&
        tl[1] >= m &&
        br[1] <= MAP_HEIGHT - m
      );
    }

    function getVisibleLabelBoxes(opts) {
      var o = opts || {};
      var vp = clampViewport(o.viewport);
      var lod = getLodLevel(vp.zoom);
      var zh = isZhLang(o.lang);
      var state = deriveRouteState(o);
      var items = [];

      if (lod === "global") {
        var regionIds = ["us", "eu", "cn"];
        var fsGlobal = computeCounterScaledFontSize(9.5, vp.zoom);
        for (var i = 0; i < regionIds.length; i++) {
          var reg = WORLD_REGIONS[regionIds[i]];
          var text = zh ? reg.shortZh : reg.shortEn;
          var box = computeLabelBox(reg.labelPos[0], reg.labelPos[1], text, fsGlobal, "middle", 7, 4);
          items.push({
            id: "region:" + reg.id,
            kind: "region",
            text: text,
            x1: box.x1,
            y1: box.y1,
            x2: box.x2,
            y2: box.y2,
          });
        }

        if (state.assembly) {
          var asmText = formatAssemblyPillText(state.assembly, zh);
          var asmFs = computeCounterScaledFontSize(9.0, vp.zoom);
          var asmBox = computeLabelBox(448, 28, asmText, asmFs, "middle", 9, 4.5);
          items.push({
            id: "pill:assembly",
            kind: "pill",
            text: asmText,
            x1: asmBox.x1,
            y1: asmBox.y1,
            x2: asmBox.x2,
            y2: asmBox.y2,
          });
        }

        if (state.router && state.router.selected && state.winningContinentId) {
          var winNode = WORLD_PROVIDER_BY_ID[state.router.selected.provider_id];
          var winReg = winNode ? WORLD_REGIONS[winNode.regionId] : WORLD_REGIONS.cn;
          if (winReg && winReg.beaconPos) {
            var winText = formatWinnerPillText(state.router.selected);
            var winFs = computeCounterScaledFontSize(8.6, vp.zoom);
            var winBox = computeLabelBox(winReg.labelPos[0], winReg.labelPos[1] - 25, winText, winFs, "middle", 7, 4);
            items.push({
              id: "pill:winner",
              kind: "pill",
              text: winText,
              x1: winBox.x1,
              y1: winBox.y1,
              x2: winBox.x2,
              y2: winBox.y2,
            });
          }
        }

        var skipContIds = Object.keys(state.continentSkipped);
        for (var j = 0; j < skipContIds.length; j++) {
          var cid = skipContIds[j];
          var cont = CONTINENT_BY_ID[cid];
          var sReg = cont && cont.regionId ? WORLD_REGIONS[cont.regionId] : null;
          var firstSkip = state.continentSkipped[cid][0];
          if (sReg && sReg.beaconPos && firstSkip) {
            var skipText = formatSkipPillText(firstSkip, zh);
            var skipFs = computeCounterScaledFontSize(8.3, vp.zoom);
            var skipBox = computeLabelBox(sReg.beaconPos[0], sReg.beaconPos[1] + 28, skipText, skipFs, "middle", 7, 3.8);
            items.push({
              id: "pill:skip:" + firstSkip.provider_id,
              kind: "pill",
              text: skipText,
              x1: skipBox.x1,
              y1: skipBox.y1,
              x2: skipBox.x2,
              y2: skipBox.y2,
            });
          }
        }

        var orderMilestonesGlobal = normalizeOrderMilestones(o);
        var primaryOrderGlobal = pickPrimaryOrderMilestone(orderMilestonesGlobal);
        if (primaryOrderGlobal) {
          var placedOrder = resolveGlobalOrderPillPlacement(primaryOrderGlobal, items, vp.zoom);
          if (placedOrder) {
            items.push({
              id: "pill:order:" + primaryOrderGlobal.orderId,
              kind: "pill",
              text: placedOrder.text,
              x1: placedOrder.box.x1,
              y1: placedOrder.box.y1,
              x2: placedOrder.box.x2,
              y2: placedOrder.box.y2,
            });
          }
        }
      } else {
        // Regional & Micro LOD: counter-scaled individual factory node labels
        // Guard against labels straddling the SVG viewport boundary in screen space
        var fsNode = computeCounterScaledFontSize(8.4, vp.zoom);
        var padX = +(5.6 / Math.pow(vp.zoom, 0.45)).toFixed(2);
        var padY = +(2.5 / Math.pow(vp.zoom, 0.45)).toFixed(2);
        for (var n = 0; n < WORLD_PROVIDER_NODES.length; n++) {
          var node = WORLD_PROVIDER_NODES[n];
          var lbl = zh ? node.labelZh : node.labelEn;
          var lx = node.x + node.labelOffset[0];
          var ly = node.y + node.labelOffset[1];
          var nBox = computeLabelBox(lx, ly, lbl, fsNode, node.labelAnchor, padX, padY);
          if (!o.includeOffscreen && !isNodeLabelInViewport(vp, node, nBox, 8)) {
            continue;
          }
          var scrTl = worldToScreen(vp, nBox.x1, nBox.y1);
          var scrBr = worldToScreen(vp, nBox.x2, nBox.y2);
          items.push({
            id: "node:" + node.id,
            kind: "node",
            text: lbl,
            x1: nBox.x1,
            y1: nBox.y1,
            x2: nBox.x2,
            y2: nBox.y2,
            screenX1: scrTl[0],
            screenY1: scrTl[1],
            screenX2: scrBr[0],
            screenY2: scrBr[1],
          });
        }
      }

      return items;
    }

    function computeLabelOverlapReport(opts) {
      var o = opts || {};
      var vp = clampViewport(o.viewport);
      var lod = getLodLevel(vp.zoom);
      var boxes = getVisibleLabelBoxes(o);
      var overlaps = [];
      for (var i = 0; i < boxes.length; i++) {
        for (var j = i + 1; j < boxes.length; j++) {
          if (boxesOverlap(boxes[i], boxes[j], 0)) {
            overlaps.push({
              a: boxes[i].id,
              b: boxes[j].id,
              aBox: boxes[i],
              bBox: boxes[j],
            });
          }
        }
      }
      return {
        lod: lod,
        zoom: vp.zoom,
        count: boxes.length,
        boxes: boxes,
        overlaps: overlaps,
      };
    }

    // -------------------------------------------------------------------------
    // 6. Pure SVG Geometry & Extrusion Helpers
    // -------------------------------------------------------------------------

    function ptsToStr(pts, dx, dy) {
      var ox = dx || 0;
      var oy = dy || 0;
      var out = [];
      for (var i = 0; i < pts.length; i++) {
        out.push(+(pts[i][0] + ox).toFixed(1) + "," + +(pts[i][1] + oy).toFixed(1));
      }
      return out.join(" ");
    }

    function renderExtrudedPolygonGroup(h, pts, opts) {
      var o = opts || {};
      var cliffDy = o.cliffDy != null ? o.cliffDy : CLIFF_DY;
      var shadowDy = o.shadowDy != null ? o.shadowDy : SHADOW_DY;
      var wallQuads = [];

      // Watertight vertical cliff facets connecting top outline to extruded bottom edge
      for (var i = 0; i < pts.length; i++) {
        var a = pts[i];
        var b = pts[(i + 1) % pts.length];
        var dx = b[0] - a[0];
        var dy = b[1] - a[1];
        // Emphasize south/front-facing bevels with directional slate shading
        var isRightSlope = dx >= 0;
        var quadPts =
          a[0] + "," + a[1] + " " +
          b[0] + "," + b[1] + " " +
          b[0] + "," + +(b[1] + cliffDy).toFixed(1) + " " +
          a[0] + "," + +(a[1] + cliffDy).toFixed(1);
        wallQuads.push(
          h("polygon", {
            key: "w-" + i,
            points: quadPts,
            fill: isRightSlope ? o.cliffShade : o.cliffFill,
            stroke: isRightSlope ? o.cliffShade : o.cliffFill,
            strokeWidth: 0.4,
            strokeLinejoin: "round",
            opacity: dy === 0 && dx === 0 ? 0 : 1,
          })
        );
      }

      return h(
        "g",
        { key: o.key },
        // Layer 1: Deep cast ocean shadow (+0, +13)
        h("polygon", {
          "data-rwc-extrude": "shadow",
          points: ptsToStr(pts, 0, shadowDy),
          fill: WORLD_PALETTE.shadowFill,
        }),
        // Layer 2: Beveled dark coastal cliff wall (+0, +7 + vertical skirt)
        h(
          "g",
          { "data-rwc-extrude": "cliff" },
          h("polygon", {
            points: ptsToStr(pts, 0, cliffDy),
            fill: o.cliffFill,
            stroke: "#090D13",
            strokeWidth: 0.9,
            strokeLinejoin: "round",
          }),
          wallQuads
        ),
        // Layer 3: Crisp top landmass plate (+0, +0)
        h("polygon", {
          "data-rwc-extrude": "top",
          points: ptsToStr(pts, 0, 0),
          fill: o.topFill,
          stroke: o.rimStroke,
          strokeWidth: o.rimWidth || 1.05,
          strokeLinejoin: "round",
        })
      );
    }

    function makeParabolicArc(x1, y1, x2, y2, lift) {
      var mx = +((x1 + x2) * 0.5).toFixed(1);
      var my = +(Math.min(y1, y2) - lift).toFixed(1);
      var midX = +(0.25 * x1 + 0.5 * mx + 0.25 * x2).toFixed(1);
      var midY = +(0.25 * y1 + 0.5 * my + 0.25 * y2).toFixed(1);
      var shadowLift = Math.max(4, lift * 0.18);
      var sMy = +(Math.min(y1, y2) - shadowLift + 10).toFixed(1);
      return {
        d: "M " + x1 + " " + y1 + " Q " + mx + " " + my + " " + x2 + " " + y2,
        shadowD: "M " + x1 + " " + (y1 + 5) + " Q " + mx + " " + sMy + " " + x2 + " " + (y2 + 5),
        mid: [midX, midY],
      };
    }

    function makeMapPointProjector(px, py) {
      var fn = function (x, y, z) {
        var zz = z == null ? 0 : z;
        return [
          +(px + ((x || 0) - (y || 0)) * 0.8660254 * 24).toFixed(1),
          +(py + ((x || 0) + (y || 0)) * 0.5 * 24 - zz * 24).toFixed(1),
        ];
      };
      fn.origin = [px, py];
      fn.scale = 24;
      return fn;
    }

    // -------------------------------------------------------------------------
    // 7. Micro-LOD Builder Rendering (isoChars integration + graceful fallback)
    // -------------------------------------------------------------------------

    var BUILDER_ACCENT_BY_ID = Object.freeze({
      spark: WORLD_PALETTE.emerald,
      machinist: WORLD_PALETTE.cyan,
      printer_bot: WORLD_PALETTE.copperGlow,
      courier_metro: WORLD_PALETTE.amber,
    });

    function renderFallbackMiniBuilder(h, opts) {
      var o = opts || {};
      var id = o.id || "spark";
      var accent = BUILDER_ACCENT_BY_ID[id] || WORLD_PALETTE.copperGlow;
      var s = o.scale != null ? o.scale : 0.5;
      var alertMode = Boolean(o.alertMode || o.mode === "alert");
      var celebrate = Boolean(o.celebrate || o.mode === "celebrate");
      var flipX = o.facing === "sw" || o.facing === "nw" ? -1 : 1;

      return h(
        "g",
        {
          key: o.key,
          transform: "translate(" + o.x + ", " + o.y + ") scale(" + s + ")",
          "data-rwc-builder-id": id,
          "data-rwc-builder-fallback": "true",
          "data-rwc-builder-mode": alertMode ? "alert" : (celebrate ? "celebrate" : (o.mode || "working")),
          style: { cursor: o.onClick ? "pointer" : "default" },
          onClick: o.onClick,
        },
        h("ellipse", { cx: 0, cy: 1.5, rx: 8.5, ry: 4.2, fill: "rgba(0,0,0,0.48)" }),
        h(
          "g",
          {
            transform: "scale(" + flipX + ", 1)",
            className: celebrate ? "rwc-iso-float-fast" : "rwc-iso-step",
          },
          // Legs
          h("rect", { x: -4.2, y: -8, width: 3.4, height: 8, rx: 1.2, fill: "#1F2937" }),
          h("rect", { x: 0.8, y: -8, width: 3.4, height: 8, rx: 1.2, fill: "#111827" }),
          // Torso cube
          h("rect", { x: -6.2, y: -19, width: 12.4, height: 11.5, rx: 2.4, fill: "#28323F", stroke: accent, strokeWidth: 1.1 }),
          h("rect", { x: -2.5, y: -15.5, width: 5, height: 3.2, rx: 1, fill: accent }),
          // Helmet + visor
          h("rect", { x: -6.8, y: -30.5, width: 13.6, height: 11.2, rx: 3.2, fill: id === "printer_bot" ? "#EAE6DD" : "#1E293B", stroke: accent, strokeWidth: 1.2 }),
          h("rect", { x: -3.8, y: -27, width: 8.6, height: 4.5, rx: 1.5, fill: "#090D13" }),
          h("circle", { cx: -1.1, cy: -24.8, r: 1.2, fill: alertMode ? WORLD_PALETTE.crimsonBright : accent, className: "rwc-iso-blink" }),
          h("circle", { cx: 2.6, cy: -24.8, r: 1.2, fill: alertMode ? WORLD_PALETTE.crimsonBright : accent, className: "rwc-iso-blink" })
        ),
        alertMode &&
          h(
            "g",
            {
              transform: "translate(0, -39)",
              "data-rwc-builder-alert": "true",
              className: "rwc-iso-arc-break",
            },
            h("circle", { cx: 0, cy: 0, r: 7.2, fill: WORLD_PALETTE.crimsonDeep, stroke: WORLD_PALETTE.crimson, strokeWidth: 1.3 }),
            h("line", { x1: -3.2, y1: -3.2, x2: 3.2, y2: 3.2, stroke: "#FEE2E2", strokeWidth: 1.7, strokeLinecap: "round" }),
            h("line", { x1: 3.2, y1: -3.2, x2: -3.2, y2: 3.2, stroke: "#FEE2E2", strokeWidth: 1.7, strokeLinecap: "round" })
          ),
        celebrate &&
          !alertMode &&
          h(
            "g",
            {
              transform: "translate(0, -38)",
              "data-rwc-builder-celebrate": "true",
              className: "rwc-iso-float-fast",
            },
            h("circle", { cx: 0, cy: 0, r: 3.2, fill: WORLD_PALETTE.emeraldBright }),
            h("circle", { cx: -7, cy: 2, r: 1.6, fill: WORLD_PALETTE.amberBright }),
            h("circle", { cx: 7, cy: 2, r: 1.6, fill: WORLD_PALETTE.copperSoft })
          )
      );
    }

    function renderMicroHardwareProp(h, node, scale) {
      var s = scale || 1;
      if (node.isEdgeBench) {
        // Miniature Local Edge Bench (P2S / Fab-0 / Filament-0)
        return h(
          "g",
          {
            key: "micro-bench-" + node.id,
            transform: "translate(" + (node.x - 1) + ", " + (node.y + 4) + ") scale(" + s + ")",
            "data-rwc-micro-bench": "local_edge",
          },
          h("polygon", { points: "-11,0 0,-6 11,0 0,6", fill: "#1B2430", stroke: WORLD_PALETTE.copperGlow, strokeWidth: 0.75 }),
          h("polygon", { points: "-7,-2 0,-6 7,-2 0,2", fill: "#334155", stroke: WORLD_PALETTE.emeraldBright, strokeWidth: 0.65 }),
          h("polygon", { points: "-7,-2 0,2 0,8 -7,4", fill: "#1E293B" }),
          h("polygon", { points: "7,-2 0,2 0,8 7,4", fill: "#0F172A" }),
          h("rect", { x: -3.5, y: -3.5, width: 7, height: 3.2, rx: 0.6, fill: WORLD_PALETTE.copperGlow }),
          h("circle", { cx: 5.2, cy: -1.6, r: 1.35, fill: WORLD_PALETTE.emeraldBright, className: "rwc-iso-dot-pulse" })
        );
      }
      if (node.isConsolidationHub) {
        // Miniature 2.5D consolidation crates stack
        return h(
          "g",
          {
            key: "micro-crates-" + node.id,
            transform: "translate(" + (node.x + 1) + ", " + (node.y + 4) + ") scale(" + s + ")",
            "data-rwc-micro-hub": "cn_consolidation_hub",
          },
          h("polygon", { points: "-8,1 -2,-2 4,1 -2,4", fill: "#F59E0B", stroke: "#FDE68A", strokeWidth: 0.55 }),
          h("polygon", { points: "-8,1 -2,4 -2,8 -8,5", fill: "#D97706" }),
          h("polygon", { points: "4,1 -2,4 -2,8 4,5", fill: "#92400E" }),
          h("polygon", { points: "1,2 6,-0.5 11,2 6,4.5", fill: "#38BDF8", stroke: "#BAE6FD", strokeWidth: 0.5 }),
          h("polygon", { points: "1,2 6,4.5 6,8 1,5.5", fill: "#0284C7" })
        );
      }
      if (node.id === "jlcpcb") {
        // Miniature green PCB tile
        return h(
          "g",
          {
            key: "micro-pcb-" + node.id,
            transform: "translate(" + node.x + ", " + (node.y + 4) + ") scale(" + s + ")",
          },
          h("polygon", { points: "-7,0 0,-3.5 7,0 0,3.5", fill: "#15803D", stroke: "#4ADE80", strokeWidth: 0.6 }),
          h("rect", { x: -2.2, y: -1.4, width: 4.4, height: 2.8, fill: "#1E293B", stroke: "#FBBF24", strokeWidth: 0.45 })
        );
      }
      if (node.id === "jlc3dp_cnc" || node.id === "craftcloud") {
        // Miniature 6061 aluminum billet
        return h(
          "g",
          {
            key: "micro-cnc-" + node.id,
            transform: "translate(" + node.x + ", " + (node.y + 4) + ") scale(" + s + ")",
          },
          h("polygon", { points: "-6,0 0,-3 6,0 0,3", fill: "#CBD5E1", stroke: "#F8FAFC", strokeWidth: 0.55 }),
          h("polygon", { points: "-6,0 0,3 0,6.5 -6,3.5", fill: "#64748B" }),
          h("polygon", { points: "6,0 0,3 0,6.5 6,3.5", fill: "#475569" })
        );
      }
      return null;
    }

    function selectMicroBuilders(state) {
      // Curated micro-workshop cast placed directly on active regional manufacturing hubs
      var list = [
        {
          providerId: "jlcpcb",
          builderId: "spark",
          carrying: null,
          mode: state.selectedId === "jlcpcb" || (state.assembly && state.assembly.selectedProviderSet.jlcpcb) ? "celebrate" : "working",
          alertMode: Boolean(state.skippedById.jlcpcb),
        },
        {
          providerId: "jlc3dp_cnc",
          builderId: "machinist",
          carrying: null,
          mode: state.selectedId === "jlc3dp_cnc" || (state.assembly && state.assembly.selectedProviderSet.jlc3dp_cnc) ? "celebrate" : "working",
          alertMode: Boolean(state.skippedById.jlc3dp_cnc),
        },
        {
          providerId: "bambu_local",
          builderId: "printer_bot",
          carrying: null,
          mode: state.selectedId === "bambu_local" || (state.assembly && state.assembly.hasLocalEdge) ? "celebrate" : "working",
          alertMode: Boolean(state.skippedById.bambu_local),
        },
        {
          providerId: "cn_consolidation_hub",
          builderId: "courier_metro",
          carrying: "crate",
          mode: state.assembly && state.assembly.cnProviderIds.length > 0 ? "carrying" : "working",
          alertMode: Boolean(state.skippedById.cn_consolidation_hub),
        },
        {
          providerId: "craftcloud",
          builderId: "machinist",
          carrying: null,
          mode: state.selectedId === "craftcloud" ? "celebrate" : "working",
          alertMode: Boolean(state.skippedById.craftcloud),
        },
        {
          providerId: "human_dispatch",
          builderId: "courier_metro",
          carrying: state.assembly ? "crate" : "caliper",
          mode: state.assembly ? "carrying" : "working",
          alertMode: Boolean(state.skippedById.human_dispatch),
        },
      ];

      // US Machinist: show flashing red X alert right on sendcutsend when DFM tripped,
      // otherwise active machinist on xometry
      if (state.skippedById.sendcutsend) {
        list.push({
          providerId: "sendcutsend",
          builderId: "machinist",
          carrying: null,
          mode: "alert",
          alertMode: true,
        });
      } else {
        list.push({
          providerId: "xometry",
          builderId: "machinist",
          carrying: null,
          mode: state.selectedId === "xometry" ? "celebrate" : "working",
          alertMode: Boolean(state.skippedById.xometry),
        });
      }

      return list;
    }

    // -------------------------------------------------------------------------
    // 8. Main SVG Renderer (`renderWorldMapSvg(h, opts)`)
    // -------------------------------------------------------------------------

    function renderFloatingPill(h, opts) {
      var o = opts || {};
      var box = computeLabelBox(o.x, o.y, o.text, o.fontSize, o.anchor || "middle", o.padX, o.padY);
      var textX = o.anchor === "start"
        ? +(box.x1 + (o.padX || o.fontSize * 0.55)).toFixed(2)
        : (o.anchor === "end"
          ? +(box.x2 - (o.padX || o.fontSize * 0.55)).toFixed(2)
          : +((box.x1 + box.x2) * 0.5).toFixed(2));
      var gProps = {
        key: o.key,
        className: o.className || "",
        style: o.onClick ? { cursor: "pointer" } : { pointerEvents: "none" },
      };
      if (o.onClick) gProps.onClick = o.onClick;
      if (o.dataAttrs) {
        var dKeys = Object.keys(o.dataAttrs);
        for (var i = 0; i < dKeys.length; i++) {
          gProps[dKeys[i]] = o.dataAttrs[dKeys[i]];
        }
      }

      return h(
        "g",
        gProps,
        h("rect", {
          x: box.x1,
          y: box.y1,
          width: box.width,
          height: box.height,
          rx: o.rx != null ? o.rx : +(box.height * 0.32).toFixed(2),
          fill: o.bg || WORLD_PALETTE.pillBg,
          stroke: o.border || WORLD_PALETTE.landRim,
          strokeWidth: o.strokeWidth != null ? o.strokeWidth : 0.95,
        }),
        h(
          "text",
          {
            x: textX,
            y: +(o.y + o.fontSize * 0.34).toFixed(2),
            textAnchor: o.anchor || "middle",
            fill: o.color || WORLD_PALETTE.ink,
            fontFamily: o.fontFamily || MONO_FONT,
            fontSize: o.fontSize,
            fontWeight: o.fontWeight || "700",
            letterSpacing: o.letterSpacing || "0.02em",
          },
          o.text
        )
      );
    }

    function renderWorldMapSvg(h, opts) {
      var o = opts || {};
      var vp = clampViewport(o.viewport);
      var lod = getLodLevel(vp.zoom);
      var zh = isZhLang(o.lang);
      var state = deriveRouteState(o);
      var hoveredProviderId = o.hoveredProviderId || null;
      var hoveredNode = hoveredProviderId ? WORLD_PROVIDER_BY_ID[hoveredProviderId] : null;
      var isoChars = o.isoChars || null;
      var onSelectPreset = typeof o.onSelectPreset === "function" ? o.onSelectPreset : null;
      var onSelectHub = typeof o.onSelectHub === "function" ? o.onSelectHub : null;
      var onFocusRegion = typeof o.onFocusRegion === "function" ? o.onFocusRegion : null;
      var onHoverProvider = typeof o.onHoverProvider === "function" ? o.onHoverProvider : null;

      var worldTransform =
        "translate(" +
        +(MAP_CX + vp.panX).toFixed(2) +
        ", " +
        +(MAP_CY + vp.panY).toFixed(2) +
        ") scale(" +
        vp.zoom +
        ") translate(" +
        -MAP_CX +
        ", " +
        -MAP_CY +
        ")";

      // Latitude & longitude graticule lines
      var latLines = [70, 138, 205, 272, 340];
      var lonLines = [110, 215, 320, 430, 540, 645, 750];

      // -----------------------------------------------------------------------
      // Layer A: Beveled 2.5D Extruded Continents
      // -----------------------------------------------------------------------
      var continentEls = WORLD_CONTINENTS.map(function (cont) {
        var isWinner = state.winningContinentId === cont.id;
        var hasRanked = Boolean(state.continentRanked[cont.id] && state.continentRanked[cont.id].length > 0);
        var hasSkipped = Boolean(state.continentSkipped[cont.id] && state.continentSkipped[cont.id].length > 0);
        var isHovered = Boolean(hoveredNode && hoveredNode.continentId === cont.id);

        var topFill = isWinner
          ? "url(#rwc-wm-land-win)"
          : (isHovered || hasRanked ? "url(#rwc-wm-land-active)" : "url(#rwc-wm-land-base)");
        var cliffFill = isWinner ? WORLD_PALETTE.cliffWin : WORLD_PALETTE.cliffBase;
        var cliffShade = isWinner ? WORLD_PALETTE.cliffWinShade : WORLD_PALETTE.cliffShade;
        var rimStroke = isWinner
          ? WORLD_PALETTE.landRimWin
          : (hasSkipped && !hasRanked
            ? "rgba(239, 68, 68, 0.55)"
            : (isHovered ? "rgba(255, 107, 53, 0.55)" : WORLD_PALETTE.landRim));

        var subEls = cont.subPolygons.map(function (sp, idx) {
          return renderExtrudedPolygonGroup(h, sp, {
            key: cont.id + "-sub-" + idx,
            topFill: topFill,
            cliffFill: cliffFill,
            cliffShade: cliffShade,
            rimStroke: rimStroke,
            rimWidth: 0.85,
            cliffDy: 5,
            shadowDy: 10,
          });
        });

        var handleContinentClick = function () {
          if (cont.regionId && onFocusRegion) {
            onFocusRegion(cont.regionId);
          }
        };

        return h(
          "g",
          {
            key: "cont-" + cont.id,
            "data-rwc-continent": cont.id,
            "data-rwc-continent-winner": isWinner ? "true" : "false",
            onClick: cont.regionId && onFocusRegion && lod === "global" ? handleContinentClick : undefined,
            style: cont.regionId && onFocusRegion && lod === "global" ? { cursor: "pointer" } : undefined,
          },
          renderExtrudedPolygonGroup(h, cont.points, {
            key: cont.id + "-main",
            topFill: topFill,
            cliffFill: cliffFill,
            cliffShade: cliffShade,
            rimStroke: rimStroke,
            rimWidth: isWinner ? 1.35 : 1.0,
            cliffDy: CLIFF_DY,
            shadowDy: SHADOW_DY,
          }),
          subEls
        );
      });

      // -----------------------------------------------------------------------
      // Layer B: Subtle Continental Feeder Conduits (visible at regional/micro)
      // -----------------------------------------------------------------------
      var feederLines = [];
      if (lod !== "global") {
        var cnHub = WORLD_PROVIDER_BY_ID.cn_consolidation_hub;
        var cnFeeders = ["jlcpcb", "pcbway", "jlc3dp_cnc", "lcsc"];
        for (var fi = 0; fi < cnFeeders.length; fi++) {
          var src = WORLD_PROVIDER_BY_ID[cnFeeders[fi]];
          if (!src || !cnHub) continue;
          var isAsmFeed = Boolean(state.assembly && state.assembly.selectedProviderSet[src.id]);
          feederLines.push(
            h("line", {
              key: "cn-feed-" + src.id,
              x1: src.x,
              y1: src.y,
              x2: cnHub.x,
              y2: cnHub.y,
              stroke: isAsmFeed ? WORLD_PALETTE.emeraldBright : "rgba(148, 163, 184, 0.22)",
              strokeWidth: +(isAsmFeed ? 1.45 / Math.pow(vp.zoom, 0.35) : 0.75 / Math.pow(vp.zoom, 0.35)).toFixed(2),
              strokeDasharray: isAsmFeed ? "4 3" : "2 3",
              className: isAsmFeed ? "rwc-iso-packet-fast" : "",
              style: { pointerEvents: "none" },
            })
          );
        }
      }

      // -----------------------------------------------------------------------
      // Layer C: High-Altitude 2.5D Parabolic Shipping & Routing Arcs
      // -----------------------------------------------------------------------
      var arcEls = [];
      var invStroke = +(1 / Math.pow(vp.zoom, 0.4)).toFixed(2);

      // Default subtle global baseline corridors when neither routerRes nor assemblyRes is active
      if (!state.assembly && !state.router) {
        var basePairs = [
          { id: "base-cn-us", a: WORLD_REGIONS.cn.beaconPos, b: WORLD_REGIONS.us.beaconPos, lift: 105, color: "rgba(56, 189, 248, 0.24)" },
          { id: "base-cn-eu", a: WORLD_REGIONS.cn.beaconPos, b: WORLD_REGIONS.eu.beaconPos, lift: 54, color: "rgba(34, 197, 94, 0.22)" },
          { id: "base-eu-us", a: WORLD_REGIONS.eu.beaconPos, b: WORLD_REGIONS.us.beaconPos, lift: 44, color: "rgba(255, 107, 53, 0.22)" },
        ];
        for (var bi = 0; bi < basePairs.length; bi++) {
          var bp = basePairs[bi];
          var bArc = makeParabolicArc(bp.a[0], bp.a[1], bp.b[0], bp.b[1], bp.lift);
          arcEls.push(
            h(
              "g",
              { key: bp.id, "data-rwc-map-arc": "baseline", style: { pointerEvents: "none" } },
              h("path", {
                d: bArc.d,
                fill: "none",
                stroke: bp.color,
                strokeWidth: +(1.25 * invStroke).toFixed(2),
                strokeDasharray: "4 6",
                className: "rwc-iso-packet-slow",
              })
            )
          );
        }
      }

      // Single-part routerRes active arcs
      if (state.router) {
        var destReg = WORLD_REGIONS.us;
        var destPt = destReg.beaconPos;
        var evaluatedRegions = {};

        for (var ri = 0; ri < state.router.ranked.length; ri++) {
          var cand = state.router.ranked[ri];
          var cNode = WORLD_PROVIDER_BY_ID[cand.provider_id];
          if (!cNode) continue;
          var isWin = state.selectedId === cand.provider_id;
          var fromPt = lod === "global" ? WORLD_REGIONS[cNode.regionId].beaconPos : [cNode.x, cNode.y];
          var targetPt = lod === "global" ? destPt : [WORLD_PROVIDER_BY_ID.human_dispatch.x, WORLD_PROVIDER_BY_ID.human_dispatch.y];

          if (lod === "global") {
            if (evaluatedRegions[cNode.regionId] && !isWin) continue;
            evaluatedRegions[cNode.regionId] = true;
          }

          var samePoint = Math.hypot(fromPt[0] - targetPt[0], fromPt[1] - targetPt[1]) < 14;
          if (samePoint) {
            arcEls.push(
              h("circle", {
                key: "route-ring-" + cand.provider_id,
                cx: fromPt[0],
                cy: fromPt[1],
                r: isWin ? 17 : 12,
                fill: "none",
                stroke: isWin ? WORLD_PALETTE.emerald : WORLD_PALETTE.amber,
                strokeWidth: +(1.5 * invStroke).toFixed(2),
                strokeDasharray: isWin ? "" : "3 3",
                className: isWin ? "rwc-iso-radar-ring" : "",
                style: { pointerEvents: "none" },
              })
            );
          } else {
            var span = Math.abs(fromPt[0] - targetPt[0]);
            var rArc = makeParabolicArc(fromPt[0], fromPt[1], targetPt[0], targetPt[1], Math.max(36, span * 0.28));
            var strokeClr = isWin ? WORLD_PALETTE.emerald : WORLD_PALETTE.amber;
            arcEls.push(
              h(
                "g",
                {
                  key: "route-arc-" + cand.provider_id,
                  "data-rwc-map-arc": isWin ? "winner" : "ranked",
                  "data-rwc-map-arc-provider": cand.provider_id,
                  style: { pointerEvents: "none" },
                },
                h("path", {
                  d: rArc.shadowD,
                  fill: "none",
                  stroke: lod === "global" ? "rgba(0, 0, 0, 0.24)" : "rgba(0, 0, 0, 0.10)",
                  strokeWidth: +(1.8 * invStroke).toFixed(2),
                }),
                h("path", {
                  d: rArc.d,
                  fill: "none",
                  stroke: strokeClr,
                  strokeWidth: +((isWin ? 3.2 : 1.8) * invStroke).toFixed(2),
                  strokeOpacity: isWin ? 0.28 : 0.2,
                }),
                h("path", {
                  d: rArc.d,
                  fill: "none",
                  stroke: strokeClr,
                  strokeWidth: +((isWin ? 2.1 : 1.35) * invStroke).toFixed(2),
                  strokeDasharray: isWin ? "7 5" : "4 6",
                  strokeLinecap: "round",
                  className: isWin ? "rwc-iso-packet-fast" : "rwc-iso-packet-slow",
                })
              )
            );
          }
        }
      }

      // Multi-part assemblyRes trans-Pacific CN consolidation arcs
      if (state.assembly) {
        var hubNode = WORLD_PROVIDER_BY_ID[state.assembly.hubProviderId] || WORLD_PROVIDER_BY_ID.cn_consolidation_hub;
        var destAnchor = lod === "global"
          ? (WORLD_REGIONS[state.assembly.destRegionId] || WORLD_REGIONS.us).beaconPos
          : [WORLD_PROVIDER_BY_ID.human_dispatch.x, WORLD_PROVIDER_BY_ID.human_dispatch.y];

        // 1) CN factory streams converging to cn_consolidation_hub
        for (var ci = 0; ci < state.assembly.cnProviderIds.length; ci++) {
          var cPid = state.assembly.cnProviderIds[ci];
          var cnSrc = WORLD_PROVIDER_BY_ID[cPid];
          if (!cnSrc || !hubNode || cnSrc.id === hubNode.id) continue;
          var convArc = makeParabolicArc(cnSrc.x, cnSrc.y, hubNode.x, hubNode.y, 18);
          arcEls.push(
            h(
              "g",
              {
                key: "asm-cn-stream-" + cPid,
                "data-rwc-map-arc": "cn_converge",
                "data-rwc-map-arc-provider": cPid,
                style: { pointerEvents: "none" },
              },
              h("path", {
                d: convArc.d,
                fill: "none",
                stroke: WORLD_PALETTE.cyanBright,
                strokeWidth: +(1.7 * invStroke).toFixed(2),
                strokeOpacity: 0.42,
              }),
              h("path", {
                d: convArc.d,
                fill: "none",
                stroke: WORLD_PALETTE.emeraldBright,
                strokeWidth: +(1.45 * invStroke).toFixed(2),
                strokeDasharray: "4 4",
                strokeLinecap: "round",
                className: "rwc-iso-packet-fast",
              })
            )
          );
        }

        // 2) Hero high-altitude emerald trans-Pacific / polar air-freight consolidation arc
        //    Control point tuned so apex clears Europe cleanly at y ~= 30..34
        var heroX1 = hubNode.x;
        var heroY1 = hubNode.y;
        var heroX2 = destAnchor[0];
        var heroY2 = destAnchor[1];
        var heroCtrlX = +((heroX1 + heroX2) * 0.5).toFixed(1);
        var heroCtrlY = -106;
        var heroD = "M " + heroX1 + " " + heroY1 + " Q " + heroCtrlX + " " + heroCtrlY + " " + heroX2 + " " + heroY2;
        var heroShadowD = "M " + heroX1 + " " + (heroY1 + 8) + " Q " + heroCtrlX + " " + (heroCtrlY + 92) + " " + heroX2 + " " + (heroY2 + 8);

        // Subtle trans-Pacific sea-lane edge hints (east out of China, west into California)
        var pacificEastD = "M " + heroX1 + " " + heroY1 + " Q 796 200 854 188";
        var pacificWestD = "M 6 176 Q 68 172 " + heroX2 + " " + heroY2;

        arcEls.push(
          h(
            "g",
            {
              key: "asm-transpacific-hero",
              "data-rwc-map-arc": "assembly_consolidation",
              "data-rwc-map-assembly-arc": "true",
              style: { pointerEvents: "none" },
            },
            h("path", {
              d: pacificEastD,
              fill: "none",
              stroke: WORLD_PALETTE.emerald,
              strokeWidth: +(1.2 * invStroke).toFixed(2),
              strokeOpacity: 0.34,
              strokeDasharray: "4 5",
              className: "rwc-iso-packet-slow",
            }),
            h("path", {
              d: pacificWestD,
              fill: "none",
              stroke: WORLD_PALETTE.emerald,
              strokeWidth: +(1.2 * invStroke).toFixed(2),
              strokeOpacity: 0.34,
              strokeDasharray: "4 5",
              className: "rwc-iso-packet-slow",
            }),
            h("path", {
              d: heroShadowD,
              fill: "none",
              stroke: lod === "global" ? "rgba(0, 0, 0, 0.26)" : "rgba(0, 0, 0, 0.10)",
              strokeWidth: +(2.2 * invStroke).toFixed(2),
            }),
            h("path", {
              d: heroD,
              fill: "none",
              stroke: WORLD_PALETTE.emerald,
              strokeWidth: +(5.2 * invStroke).toFixed(2),
              strokeOpacity: 0.22,
              strokeLinecap: "round",
            }),
            h("path", {
              d: heroD,
              fill: "none",
              stroke: WORLD_PALETTE.emeraldBright,
              strokeWidth: +(2.3 * invStroke).toFixed(2),
              strokeDasharray: "8 6",
              strokeLinecap: "round",
              className: "rwc-iso-packet-fast",
            }),
            h("circle", {
              cx: heroX1,
              cy: heroY1,
              r: +(5.2 * invStroke).toFixed(2),
              fill: WORLD_PALETTE.emerald,
              fillOpacity: 0.3,
              className: "rwc-iso-dot-pulse",
            }),
            h("circle", {
              cx: heroX2,
              cy: heroY2,
              r: +(5.2 * invStroke).toFixed(2),
              fill: WORLD_PALETTE.emeraldBright,
              fillOpacity: 0.28,
              className: "rwc-iso-dot-pulse",
            })
          )
        );
      }

      // -----------------------------------------------------------------------
      // Layer D: Semantic LOD 1 (Global Beacons) vs LOD 2/3 (15 Factory Nodes)
      // -----------------------------------------------------------------------
      var beaconEls = [];
      var nodeEls = [];
      var microBuilderEls = [];
      var overlayPillEls = [];
      var orderBeaconEls = [];
      var orderMilestones = normalizeOrderMilestones(o);
      var primaryOrderMilestone = pickPrimaryOrderMilestone(orderMilestones);

      // Pulsing copper/amber active-order geographic beacons (deduplicated by proximity)
      if (orderMilestones.length > 0) {
        var placedOrderPoints = [];
        var orderRingScale = +(1 / Math.pow(vp.zoom, 0.35)).toFixed(2);
        for (var omi = 0; omi < orderMilestones.length && placedOrderPoints.length < 4; omi++) {
          var om = orderMilestones[omi];
          var tooClose = false;
          for (var opi = 0; opi < placedOrderPoints.length; opi++) {
            if (Math.hypot(om.x - placedOrderPoints[opi][0], om.y - placedOrderPoints[opi][1]) < 12) {
              tooClose = true;
              break;
            }
          }
          if (tooClose) continue;
          if (lod !== "global") {
            var omScr = worldToScreen(vp, om.x, om.y);
            if (omScr[0] < 10 || omScr[0] > MAP_WIDTH - 10 || omScr[1] < 10 || omScr[1] > MAP_HEIGHT - 10) {
              continue;
            }
          }
          placedOrderPoints.push([om.x, om.y]);
          orderBeaconEls.push(
            h(
              "g",
              {
                key: "order-beacon-" + om.orderId,
                "data-rwc-map-order-beacon": om.orderId,
                "data-rwc-map-order-state": om.state,
                style: { pointerEvents: "none" },
              },
              h("circle", {
                cx: om.x,
                cy: om.y,
                r: +(13.5 * orderRingScale).toFixed(2),
                fill: WORLD_PALETTE.amber,
                fillOpacity: 0.16,
                stroke: WORLD_PALETTE.copperGlow,
                strokeWidth: +(1.1 * orderRingScale).toFixed(2),
                strokeOpacity: 0.72,
                className: "rwc-iso-radar-ring",
              }),
              h("circle", {
                cx: om.x,
                cy: om.y,
                r: +(5.2 * orderRingScale).toFixed(2),
                fill: "#1C1208",
                stroke: WORLD_PALETTE.amber,
                strokeWidth: +(1.5 * orderRingScale).toFixed(2),
              }),
              h("circle", {
                cx: om.x,
                cy: om.y,
                r: +(2.4 * orderRingScale).toFixed(2),
                fill: WORLD_PALETTE.copperGlow,
                className: "rwc-iso-dot-pulse",
              })
            )
          );
        }
      }

      if (lod === "global") {
        // Subtle ambient night-light constellation dots for all 15 providers (zero text!)
        for (var di = 0; di < WORLD_PROVIDER_NODES.length; di++) {
          var dn = WORLD_PROVIDER_NODES[di];
          var isDnWin = state.selectedId === dn.id || Boolean(state.assembly && state.assembly.selectedProviderSet[dn.id]);
          var isDnSkip = Boolean(state.skippedById[dn.id]);
          var isDnHov = hoveredProviderId === dn.id;
          nodeEls.push(
            h("circle", {
              key: "dot-" + dn.id,
              cx: dn.x,
              cy: dn.y,
              r: isDnWin || isDnSkip || isDnHov ? 3.2 : 2.0,
              fill: isDnSkip
                ? WORLD_PALETTE.crimson
                : (isDnWin ? WORLD_PALETTE.emeraldBright : (dn.isEdgeBench ? WORLD_PALETTE.copperGlow : "rgba(244, 241, 234, 0.42)")),
              opacity: isDnWin || isDnSkip || isDnHov ? 0.95 : 0.65,
              "data-rwc-map-provider": dn.id,
              style: { pointerEvents: "none" },
            })
          );
        }

        // 3 glowing regional hub beacons (亚太 CN, 欧洲 EU, 北美 US)
        var beaconRegions = [WORLD_REGIONS.us, WORLD_REGIONS.eu, WORLD_REGIONS.cn];
        var fsGlobal = computeCounterScaledFontSize(9.5, vp.zoom);
        for (var bi2 = 0; bi2 < beaconRegions.length; bi2++) {
          var bReg = beaconRegions[bi2];
          var bContId = bReg.continentIds[0];
          var bWin = state.winningContinentId === bContId;
          var bSkip = Boolean(state.continentSkipped[bContId] && state.continentSkipped[bContId].length > 0);
          var bColor = bWin ? WORLD_PALETTE.emerald : (bSkip ? WORLD_PALETTE.crimson : bReg.accent);
          var bLabel = zh ? bReg.shortZh : bReg.shortEn;

          (function (regionObj, colorVal, labelStr) {
            beaconEls.push(
              h(
                "g",
                {
                  key: "beacon-" + regionObj.id,
                  "data-rwc-map-beacon": regionObj.id,
                  onClick: function (e) {
                    if (e && e.stopPropagation) e.stopPropagation();
                    if (onFocusRegion) onFocusRegion(regionObj.id);
                  },
                  style: { cursor: onFocusRegion ? "pointer" : "default" },
                },
                h("circle", {
                  cx: regionObj.beaconPos[0],
                  cy: regionObj.beaconPos[1],
                  r: 14,
                  fill: colorVal,
                  fillOpacity: 0.14,
                  className: "rwc-iso-radar-ring",
                }),
                h("circle", {
                  cx: regionObj.beaconPos[0],
                  cy: regionObj.beaconPos[1],
                  r: 6.2,
                  fill: "#0D131B",
                  stroke: colorVal,
                  strokeWidth: 1.8,
                }),
                h("circle", {
                  cx: regionObj.beaconPos[0],
                  cy: regionObj.beaconPos[1],
                  r: 2.8,
                  fill: colorVal,
                  className: "rwc-iso-dot-pulse",
                }),
                renderFloatingPill(h, {
                  key: "beacon-lbl-" + regionObj.id,
                  x: regionObj.labelPos[0],
                  y: regionObj.labelPos[1],
                  text: labelStr,
                  fontSize: fsGlobal,
                  fontFamily: SANS_FONT,
                  anchor: "middle",
                  padX: 7,
                  padY: 4,
                  bg: "rgba(11, 15, 21, 0.9)",
                  border: bWin ? WORLD_PALETTE.emerald : "rgba(244, 241, 234, 0.22)",
                  color: bWin ? WORLD_PALETTE.emeraldBright : WORLD_PALETTE.ink,
                })
              )
            );
          })(bReg, bColor, bLabel);
        }

        // Floating assembly savings pill (top open sky, zero overlap with EU beacon)
        if (state.assembly) {
          var asmPillText = formatAssemblyPillText(state.assembly, zh);
          overlayPillEls.push(
            renderFloatingPill(h, {
              key: "global-pill-assembly",
              x: 448,
              y: 28,
              text: asmPillText,
              fontSize: computeCounterScaledFontSize(9.0, vp.zoom),
              anchor: "middle",
              padX: 9,
              padY: 4.5,
              bg: "rgba(10, 28, 18, 0.95)",
              border: WORLD_PALETTE.emerald,
              color: WORLD_PALETTE.emeraldBright,
              strokeWidth: 1.15,
              dataAttrs: { "data-rwc-map-assembly-pill": "true" },
            })
          );
        }

        // Single-part #1 winner pill
        if (state.router && state.router.selected) {
          var winNode = WORLD_PROVIDER_BY_ID[state.router.selected.provider_id];
          var winReg = winNode ? WORLD_REGIONS[winNode.regionId] : WORLD_REGIONS.cn;
          if (winReg && winReg.labelPos) {
            overlayPillEls.push(
              renderFloatingPill(h, {
                key: "global-pill-winner",
                x: winReg.labelPos[0],
                y: winReg.labelPos[1] - 25,
                text: formatWinnerPillText(state.router.selected),
                fontSize: computeCounterScaledFontSize(8.6, vp.zoom),
                anchor: "middle",
                padX: 7,
                padY: 4,
                bg: "rgba(10, 28, 18, 0.95)",
                border: WORLD_PALETTE.emerald,
                color: WORLD_PALETTE.emeraldBright,
                strokeWidth: 1.1,
                dataAttrs: { "data-rwc-map-winner-pill": state.router.selected.provider_id },
              })
            );
          }
        }

        // Crimson DFM breaker pill(s) on skipped continent(s)
        var sContKeys = Object.keys(state.continentSkipped);
        for (var sk = 0; sk < sContKeys.length; sk++) {
          var scId = sContKeys[sk];
          var sCont = CONTINENT_BY_ID[scId];
          var sRegObj = sCont && sCont.regionId ? WORLD_REGIONS[sCont.regionId] : null;
          var firstSk = state.continentSkipped[scId][0];
          if (sRegObj && sRegObj.beaconPos && firstSk) {
            overlayPillEls.push(
              renderFloatingPill(h, {
                key: "global-pill-skip-" + firstSk.provider_id,
                x: sRegObj.beaconPos[0],
                y: sRegObj.beaconPos[1] + 28,
                text: formatSkipPillText(firstSk, zh),
                fontSize: computeCounterScaledFontSize(8.3, vp.zoom),
                anchor: "middle",
                padX: 7,
                padY: 3.8,
                bg: "rgba(42, 12, 14, 0.95)",
                border: WORLD_PALETTE.crimson,
                color: WORLD_PALETTE.crimsonBright,
                strokeWidth: 1.05,
                className: "rwc-iso-arc-break",
                dataAttrs: { "data-rwc-map-failover": firstSk.provider_id },
              })
            );
          }
        }

        // Collision-free active order milestone pill (📦 <state>)
        if (primaryOrderMilestone) {
          var existingGlobalBoxes = getVisibleLabelBoxes(Object.assign({}, o, { orderMilestones: [], activeOrders: [] }));
          var placedOrd = resolveGlobalOrderPillPlacement(primaryOrderMilestone, existingGlobalBoxes, vp.zoom);
          if (placedOrd) {
            var distToAnchor = Math.hypot(placedOrd.x - primaryOrderMilestone.x, placedOrd.y - primaryOrderMilestone.y);
            if (distToAnchor > 20) {
              overlayPillEls.push(
                h("line", {
                  key: "global-order-leader-" + primaryOrderMilestone.orderId,
                  x1: primaryOrderMilestone.x,
                  y1: primaryOrderMilestone.y,
                  x2: placedOrd.x,
                  y2: placedOrd.y > primaryOrderMilestone.y ? placedOrd.box.y1 : placedOrd.box.y2,
                  stroke: WORLD_PALETTE.amber,
                  strokeOpacity: 0.55,
                  strokeWidth: 0.9,
                  strokeDasharray: "2.5 2.5",
                  style: { pointerEvents: "none" },
                })
              );
            }
            overlayPillEls.push(
              renderFloatingPill(h, {
                key: "global-pill-order-" + primaryOrderMilestone.orderId,
                x: placedOrd.x,
                y: placedOrd.y,
                text: placedOrd.text,
                fontSize: placedOrd.fontSize,
                anchor: "middle",
                padX: 7,
                padY: 3.8,
                bg: "rgba(38, 22, 8, 0.95)",
                border: WORLD_PALETTE.amber,
                color: WORLD_PALETTE.amberBright,
                strokeWidth: 1.15,
                dataAttrs: {
                  "data-rwc-map-order-pill": primaryOrderMilestone.orderId,
                  "data-rwc-map-order-state": primaryOrderMilestone.state,
                },
              })
            );
          }
        }
      } else {
        // ---------------------------------------------------------------------
        // LOD 2 (Regional) & LOD 3 (Micro): Individual Clickable Factory Nodes
        // ---------------------------------------------------------------------
        var fsNode = computeCounterScaledFontSize(8.4, vp.zoom);
        var nodePadX = +(5.6 / Math.pow(vp.zoom, 0.45)).toFixed(2);
        var nodePadY = +(2.5 / Math.pow(vp.zoom, 0.45)).toFixed(2);
        var pinScale = +(1 / Math.pow(vp.zoom, 0.35)).toFixed(2);
        var microCastForPins = lod === "micro" ? selectMicroBuilders(state) : [];
        var microAlertHosts = {};
        for (var mah = 0; mah < microCastForPins.length; mah++) {
          if (microCastForPins[mah].alertMode) {
            microAlertHosts[microCastForPins[mah].providerId] = true;
          }
        }

        for (var ni = 0; ni < WORLD_PROVIDER_NODES.length; ni++) {
          var node = WORLD_PROVIDER_NODES[ni];
          var isWinNode = state.selectedId === node.id;
          var isAsmSelected = Boolean(state.assembly && (state.assembly.selectedProviderSet[node.id] || node.id === state.assembly.hubProviderId));
          var rankInfo = state.rankedById[node.id] || null;
          var skipInfo = state.skippedById[node.id] || null;
          var isHovNode = hoveredProviderId === node.id;
          var isLive = Boolean(state.liveProviderSet[node.id]);

          var pinAccent = skipInfo
            ? WORLD_PALETTE.crimson
            : (isWinNode || isAsmSelected
              ? WORLD_PALETTE.emerald
              : (rankInfo
                ? WORLD_PALETTE.amber
                : (isHovNode ? WORLD_PALETTE.copperGlow : node.accent)));

          var nodeLabel = zh ? node.labelZh : node.labelEn;
          var lblX = +(node.x + node.labelOffset[0]).toFixed(1);
          var lblY = +(node.y + node.labelOffset[1]).toFixed(1);
          var nodeLabelBox = computeLabelBox(lblX, lblY, nodeLabel, fsNode, node.labelAnchor, nodePadX, nodePadY);
          var showNodePill = isNodeLabelInViewport(vp, node, nodeLabelBox, 8);

          (function (nd, accentColor, lblText, lx, ly, isWin, isAsm, isSkip, isHov, liveFlag, showPillFlag) {
            var handleClick = function (e) {
              if (e && e.stopPropagation) e.stopPropagation();
              if (onSelectHub) onSelectHub(nd);
              if (onSelectPreset && nd.presetId) onSelectPreset(nd.presetId);
            };

            nodeEls.push(
              h(
                "g",
                {
                  key: "hub-" + nd.id,
                  "data-rwc-map-provider": nd.id,
                  "data-rwc-map-provider-state": isSkip ? "skipped" : (isWin || isAsm ? "winner" : (rankInfo ? "ranked" : "idle")),
                  onClick: handleClick,
                  onMouseEnter: onHoverProvider ? function () { onHoverProvider(nd.id); } : undefined,
                  onMouseLeave: onHoverProvider ? function () { onHoverProvider(null); } : undefined,
                  style: { cursor: "pointer" },
                },
                // Subtle radar ring on winner, assembly hub, hover, or DFM skip
                (isWin || isAsm || isSkip || isHov) &&
                  h("circle", {
                    cx: nd.x,
                    cy: nd.y,
                    r: +(10.5 * pinScale).toFixed(2),
                    fill: accentColor,
                    fillOpacity: 0.16,
                    className: isSkip ? "rwc-iso-arc-break" : "rwc-iso-radar-ring",
                  }),
                // 2.5D isometric diamond factory pad under pin
                h("polygon", {
                  points:
                    nd.x + "," + +(nd.y - 4.4 * pinScale).toFixed(1) + " " +
                    +(nd.x + 7.2 * pinScale).toFixed(1) + "," + nd.y + " " +
                    nd.x + "," + +(nd.y + 4.4 * pinScale).toFixed(1) + " " +
                    +(nd.x - 7.2 * pinScale).toFixed(1) + "," + nd.y,
                  fill: isWin || isAsm ? "#153222" : (isSkip ? "#3A1215" : "#151D27"),
                  stroke: accentColor,
                  strokeWidth: +((isWin || isHov || isSkip ? 1.3 : 0.9) * pinScale).toFixed(2),
                }),
                // Crisp center LED beacon
                h("circle", {
                  cx: nd.x,
                  cy: nd.y,
                  r: +(2.4 * pinScale).toFixed(2),
                  fill: accentColor,
                  className: isWin || isAsm || liveFlag || nd.isEdgeBench ? "rwc-iso-dot-pulse" : "",
                }),
                // Skipped X overlay directly over pin (avoid duplicating micro builder's alert sign)
                isSkip &&
                  !microAlertHosts[nd.id] &&
                  h(
                    "g",
                    {
                      transform: "translate(" + nd.x + ", " + +(nd.y - 8 * pinScale).toFixed(1) + ")",
                      "data-rwc-map-failover": nd.id,
                      className: "rwc-iso-arc-break",
                    },
                    h("circle", { cx: 0, cy: 0, r: +(4.8 * pinScale).toFixed(2), fill: WORLD_PALETTE.crimsonDeep, stroke: WORLD_PALETTE.crimson, strokeWidth: +(0.9 * pinScale).toFixed(2) }),
                    h("line", { x1: -2.1 * pinScale, y1: -2.1 * pinScale, x2: 2.1 * pinScale, y2: 2.1 * pinScale, stroke: "#FEE2E2", strokeWidth: +(1.2 * pinScale).toFixed(2), strokeLinecap: "round" }),
                    h("line", { x1: 2.1 * pinScale, y1: -2.1 * pinScale, x2: -2.1 * pinScale, y2: 2.1 * pinScale, stroke: "#FEE2E2", strokeWidth: +(1.2 * pinScale).toFixed(2), strokeLinecap: "round" })
                  ),
                // Micro-LOD 2.5D hardware prop icon (bench / crates / PCB / CNC billet)
                lod === "micro" && renderMicroHardwareProp(h, nd, +(0.72 * pinScale).toFixed(2)),
                // Counter-scaled crisp readable node label (suppressed cleanly if straddling SVG edge)
                showPillFlag &&
                  renderFloatingPill(h, {
                    key: "hub-lbl-" + nd.id,
                    x: lx,
                    y: ly,
                    text: lblText,
                    fontSize: fsNode,
                    fontFamily: SANS_FONT,
                    anchor: nd.labelAnchor,
                    padX: nodePadX,
                    padY: nodePadY,
                    bg: isSkip
                      ? "rgba(42, 12, 14, 0.94)"
                      : (isWin || isAsm ? "rgba(10, 28, 18, 0.94)" : "rgba(11, 15, 21, 0.9)"),
                    border: isSkip
                      ? WORLD_PALETTE.crimson
                      : (isWin || isAsm
                        ? WORLD_PALETTE.emerald
                        : (rankInfo
                          ? "rgba(245, 158, 11, 0.52)"
                          : (isHov ? WORLD_PALETTE.copperGlow : "rgba(244, 241, 234, 0.24)"))),
                    color: isSkip
                      ? WORLD_PALETTE.crimsonBright
                      : (isWin || isAsm
                        ? WORLD_PALETTE.emeraldBright
                        : (isHov ? WORLD_PALETTE.copperSoft : WORLD_PALETTE.ink)),
                    strokeWidth: +(0.9 * pinScale).toFixed(2),
                    dataAttrs: { "data-rwc-map-provider-label": nd.id },
                  })
              )
            );
          })(node, pinAccent, nodeLabel, lblX, lblY, isWinNode, isAsmSelected, Boolean(skipInfo), isHovNode, isLive, showNodePill);
        }

        // ---------------------------------------------------------------------
        // LOD 3 (Micro, zoom >= 1.75): Articulated 2.5D Little Builders on Land!
        // ---------------------------------------------------------------------
        if (lod === "micro") {
          var cast = selectMicroBuilders(state);
          var builderScale = +(0.5 / Math.pow(vp.zoom / LOD_MICRO_MIN, 0.35)).toFixed(3);

          for (var mi = 0; mi < cast.length; mi++) {
            var item = cast[mi];
            var hostNode = WORLD_PROVIDER_BY_ID[item.providerId];
            if (!hostNode) continue;
            var bx = +(hostNode.x + hostNode.builderOffset[0]).toFixed(1);
            var by = +(hostNode.y + hostNode.builderOffset[1]).toFixed(1);
            var bScr = worldToScreen(vp, bx, by);
            if (bScr[0] < 18 || bScr[0] > MAP_WIDTH - 18 || bScr[1] < 28 || bScr[1] > MAP_HEIGHT - 12) {
              continue;
            }

            (function (spec, nd, posX, posY) {
              var onBuilderClick = function (e) {
                if (e && e.stopPropagation) e.stopPropagation();
                if (onSelectHub) onSelectHub(nd);
                if (onSelectPreset && nd.presetId) onSelectPreset(nd.presetId);
              };

              var builderTree;
              if (isoChars && typeof isoChars.renderBuilderCharacter === "function") {
                var pointProj = makeMapPointProjector(posX, posY);
                builderTree = isoChars.renderBuilderCharacter(h, pointProj, {
                  key: "mb-" + spec.builderId + "-" + nd.id,
                  id: spec.builderId,
                  x: 0,
                  y: 0,
                  z: 0,
                  scale: builderScale,
                  facing: nd.builderFacing || "se",
                  mode: spec.mode,
                  alertMode: spec.alertMode,
                  celebrate: spec.mode === "celebrate",
                  carrying: spec.carrying,
                  active: true,
                  onClick: onBuilderClick,
                });
              } else {
                builderTree = renderFallbackMiniBuilder(h, {
                  key: "mb-fb-" + spec.builderId + "-" + nd.id,
                  id: spec.builderId,
                  x: posX,
                  y: posY,
                  scale: builderScale,
                  facing: nd.builderFacing || "se",
                  mode: spec.mode,
                  alertMode: spec.alertMode,
                  celebrate: spec.mode === "celebrate",
                  onClick: onBuilderClick,
                });
              }

              microBuilderEls.push(
                h(
                  "g",
                  {
                    key: "micro-wrap-" + spec.builderId + "-" + nd.id,
                    "data-rwc-map-builder": spec.builderId + ":" + nd.id,
                  },
                  builderTree
                )
              );
            })(item, hostNode, bx, by);
          }
        }
      }

      // Screen-space corner compass / scale telemetry (crisp, non-intrusive, always legible)
      var lodMeta = LOD_META[lod];
      var screenHudEls = [
        h(
          "g",
          {
            key: "map-hud-frame",
            "data-rwc-map-hud-ticks": "true",
            style: { pointerEvents: "none" },
          },
          h("text", { x: 14, y: 18, fill: "rgba(148, 163, 184, 0.55)", fontFamily: MONO_FONT, fontSize: "8.2", fontWeight: "600" }, "60°N"),
          h("text", { x: 14, y: 202, fill: "rgba(148, 163, 184, 0.48)", fontFamily: MONO_FONT, fontSize: "8.2", fontWeight: "600" }, "0° EQ"),
          h("text", { x: 14, y: 396, fill: "rgba(148, 163, 184, 0.55)", fontFamily: MONO_FONT, fontSize: "8.2", fontWeight: "600" }, "45°S"),
          h("text", { x: MAP_WIDTH - 14, y: 18, textAnchor: "end", fill: "rgba(148, 163, 184, 0.62)", fontFamily: MONO_FONT, fontSize: "8.2", fontWeight: "700" },
            (zh ? lodMeta.labelZh : lodMeta.labelEn) + " · " + Math.round(vp.zoom * 100) + "%"
          )
        ),
      ];

      // In regional/micro LOD, keep a compact screen-anchored assembly savings chip at top-center
      // so zooming into CN still displays the active consolidation route status cleanly
      if (lod !== "global" && state.assembly) {
        screenHudEls.push(
          renderFloatingPill(h, {
            key: "screen-pill-assembly",
            x: MAP_CX,
            y: 18,
            text: formatAssemblyPillText(state.assembly, zh),
            fontSize: 8.8,
            anchor: "middle",
            padX: 8,
            padY: 3.8,
            bg: "rgba(10, 28, 18, 0.94)",
            border: WORLD_PALETTE.emerald,
            color: WORLD_PALETTE.emeraldBright,
            strokeWidth: 1.05,
            dataAttrs: { "data-rwc-map-assembly-pill": "true" },
          })
        );
      }

      if (lod !== "global" && primaryOrderMilestone) {
        screenHudEls.push(
          renderFloatingPill(h, {
            key: "screen-pill-order-" + primaryOrderMilestone.orderId,
            x: MAP_CX,
            y: 390,
            text: formatOrderPillText(primaryOrderMilestone),
            fontSize: 8.6,
            anchor: "middle",
            padX: 8,
            padY: 3.8,
            bg: "rgba(38, 22, 8, 0.94)",
            border: WORLD_PALETTE.amber,
            color: WORLD_PALETTE.amberBright,
            strokeWidth: 1.1,
            dataAttrs: {
              "data-rwc-map-order-pill": primaryOrderMilestone.orderId,
              "data-rwc-map-order-state": primaryOrderMilestone.state,
            },
          })
        );
      }

      var svgProps = Object.assign(
        {
          viewBox: MAP_VIEWBOX,
          width: o.width || "100%",
          role: "img",
          "aria-label": zh
            ? "RealWorld Router 2.5D 全球制造版图"
            : "RealWorld Router 2.5D Global Manufacturing Atlas",
          "data-rwc-world-map": "true",
          "data-rwc-map-lod": lod,
          "data-rwc-map-zoom-value": String(vp.zoom),
          className: o.className || "rwc-world-map-svg",
          style: o.style || {
            display: "block",
            width: "100%",
            height: "auto",
            userSelect: "none",
            touchAction: "none",
          },
        },
        o.svgProps || {}
      );
      if (typeof o.onWheel === "function") svgProps.onWheel = o.onWheel;
      if (typeof o.onPointerDown === "function") svgProps.onPointerDown = o.onPointerDown;
      if (typeof o.onPointerMove === "function") svgProps.onPointerMove = o.onPointerMove;
      if (typeof o.onPointerUp === "function") svgProps.onPointerUp = o.onPointerUp;
      if (typeof o.onPointerCancel === "function") svgProps.onPointerCancel = o.onPointerCancel;
      if (o.svgRef) svgProps.ref = o.svgRef;

      return h(
        "svg",
        svgProps,
        h(
          "defs",
          null,
          h(
            "radialGradient",
            { id: "rwc-wm-ocean", cx: "52%", cy: "46%", r: "68%" },
            h("stop", { offset: "0%", stopColor: WORLD_PALETTE.oceanCenter }),
            h("stop", { offset: "58%", stopColor: WORLD_PALETTE.oceanMid }),
            h("stop", { offset: "100%", stopColor: WORLD_PALETTE.oceanDeep })
          ),
          h(
            "linearGradient",
            { id: "rwc-wm-land-base", x1: "0%", y1: "0%", x2: "0%", y2: "100%" },
            h("stop", { offset: "0%", stopColor: "#242E3C" }),
            h("stop", { offset: "100%", stopColor: WORLD_PALETTE.landTop })
          ),
          h(
            "linearGradient",
            { id: "rwc-wm-land-active", x1: "0%", y1: "0%", x2: "0%", y2: "100%" },
            h("stop", { offset: "0%", stopColor: "#2A3647" }),
            h("stop", { offset: "100%", stopColor: WORLD_PALETTE.landTopHover })
          ),
          h(
            "linearGradient",
            { id: "rwc-wm-land-win", x1: "0%", y1: "0%", x2: "0%", y2: "100%" },
            h("stop", { offset: "0%", stopColor: "#234332" }),
            h("stop", { offset: "100%", stopColor: WORLD_PALETTE.landTopWin })
          ),
          h(
            "clipPath",
            { id: "rwc-wm-clip" },
            h("rect", { x: 0, y: 0, width: MAP_WIDTH, height: MAP_HEIGHT, rx: 6 })
          )
        ),
        // Ocean Canvas Background
        h("rect", {
          x: 0,
          y: 0,
          width: MAP_WIDTH,
          height: MAP_HEIGHT,
          rx: 6,
          fill: "url(#rwc-wm-ocean)",
        }),
        // Clipped Zoomable & Pannable 2.5D World Camera Group
        h(
          "g",
          { clipPath: "url(#rwc-wm-clip)" },
          h(
            "g",
            {
              "data-rwc-map-camera": "true",
              transform: worldTransform,
            },
            // Ocean Latitude & Longitude Graticule
            h(
              "g",
              { "data-rwc-map-grid": "true", style: { pointerEvents: "none" } },
              latLines.map(function (yVal) {
                var isEq = yVal === 205;
                return h("line", {
                  key: "lat-" + yVal,
                  x1: 0,
                  y1: yVal,
                  x2: MAP_WIDTH,
                  y2: yVal,
                  stroke: isEq ? WORLD_PALETTE.gridEquator : WORLD_PALETTE.gridLine,
                  strokeWidth: isEq ? 0.9 : 0.65,
                  strokeDasharray: isEq ? "5 5" : "2 6",
                });
              }),
              lonLines.map(function (xVal) {
                var isPrime = xVal === 430;
                return h("line", {
                  key: "lon-" + xVal,
                  x1: xVal,
                  y1: 0,
                  x2: xVal,
                  y2: MAP_HEIGHT,
                  stroke: isPrime ? WORLD_PALETTE.gridEquator : WORLD_PALETTE.gridLine,
                  strokeWidth: isPrime ? 0.85 : 0.65,
                  strokeDasharray: "2 6",
                });
              })
            ),
            // 1. Extruded 2.5D Continents
            h("g", { "data-rwc-map-continents": "true" }, continentEls),
            // 2. Continental Feeder Conduits
            feederLines.length > 0 && h("g", { "data-rwc-map-feeders": "true" }, feederLines),
            // 3. Elevated 2.5D Parabolic Shipping & Routing Arcs
            h("g", { "data-rwc-map-arcs": "true" }, arcEls),
            // 4. Individual Factory Nodes (or Global night-light dots)
            h("g", { "data-rwc-map-nodes": "true" }, nodeEls),
            // 5. Global Regional Beacons (LOD 1)
            beaconEls.length > 0 && h("g", { "data-rwc-map-beacons": "true" }, beaconEls),
            // 5b. Active Physical Order Milestones (pulsing copper/amber beacons)
            orderBeaconEls.length > 0 && h("g", { "data-rwc-map-order-beacons": "true" }, orderBeaconEls),
            // 6. Micro-Workshop Articulated 2.5D Little Builders (LOD 3)
            microBuilderEls.length > 0 && h("g", { "data-rwc-map-builders": "true" }, microBuilderEls),
            // 7. Global Floating Route/Failover Pills
            overlayPillEls.length > 0 && h("g", { "data-rwc-map-pills": "true" }, overlayPillEls)
          ),
          // Screen-anchored subtle graticule ticks & LOD indicator
          screenHudEls
        )
      );
    }

    // -------------------------------------------------------------------------
    // Public Module Exports
    // -------------------------------------------------------------------------

    return Object.freeze({
      VERSION: VERSION,
      MAP_WIDTH: MAP_WIDTH,
      MAP_HEIGHT: MAP_HEIGHT,
      MAP_VIEWBOX: MAP_VIEWBOX,
      MIN_ZOOM: MIN_ZOOM,
      MAX_ZOOM: MAX_ZOOM,
      DEFAULT_VIEWPORT: DEFAULT_VIEWPORT,
      WORLD_PALETTE: WORLD_PALETTE,
      LOD_META: LOD_META,
      WORLD_CONTINENTS: WORLD_CONTINENTS,
      WORLD_REGIONS: WORLD_REGIONS,
      WORLD_REGION_LIST: WORLD_REGION_LIST,
      WORLD_PROVIDER_NODES: WORLD_PROVIDER_NODES,
      WORLD_PROVIDER_BY_ID: WORLD_PROVIDER_BY_ID,
      clampViewport: clampViewport,
      zoomAroundPoint: zoomAroundPoint,
      panViewport: panViewport,
      worldToScreen: worldToScreen,
      screenToWorld: screenToWorld,
      getLodLevel: getLodLevel,
      getLodMeta: getLodMeta,
      getRegionViewport: getRegionViewport,
      computeCounterScaledFontSize: computeCounterScaledFontSize,
      getVisibleLabelBoxes: getVisibleLabelBoxes,
      computeLabelOverlapReport: computeLabelOverlapReport,
      renderWorldMapSvg: renderWorldMapSvg,
    });
  }
);
