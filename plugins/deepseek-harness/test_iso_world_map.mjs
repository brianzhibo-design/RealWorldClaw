import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ASSET_PATH = path.join(__dirname, "rwc-harness-plugin", "assets", "iso-world-map.js");
const ISO_CHARS_PATH = path.join(__dirname, "rwc-harness-plugin", "assets", "iso-characters.js");
const sourceCode = fs.readFileSync(ASSET_PATH, "utf8");
const isoCharsSource = fs.readFileSync(ISO_CHARS_PATH, "utf8");

const ALLOWED_SVG_TAGS = new Set([
  "svg",
  "g",
  "defs",
  "clipPath",
  "linearGradient",
  "radialGradient",
  "stop",
  "polygon",
  "path",
  "rect",
  "circle",
  "ellipse",
  "line",
  "text",
  "tspan",
]);

function mockH(tag, props, ...rawChildren) {
  const flat = [];
  function pushChild(c) {
    if (c === null || c === undefined || c === false || c === true) return;
    if (Array.isArray(c)) {
      for (const item of c) pushChild(item);
      return;
    }
    flat.push(c);
  }
  for (const c of rawChildren) pushChild(c);
  return { tag, props: props || {}, children: flat };
}

function walkTree(node, visitor) {
  if (!node || typeof node !== "object") return;
  visitor(node);
  if (Array.isArray(node.children)) {
    for (const child of node.children) {
      if (child && typeof child === "object") {
        walkTree(child, visitor);
      }
    }
  }
}

function collectText(node) {
  const parts = [];
  walkTree(node, n => {
    for (const c of n.children || []) {
      if (typeof c === "string" || typeof c === "number") {
        parts.push(String(c));
      }
    }
  });
  return parts;
}

function assertValidSvgTree(tree, label) {
  assert.ok(tree && typeof tree === "object", `${label}: root must be an object`);
  assert.equal(tree.tag, "svg", `${label}: root must be <svg>`);
  let nodeCount = 0;
  const classes = new Set();
  const dataAttrs = {};
  const attrMatches = {};

  walkTree(tree, node => {
    nodeCount += 1;
    assert.ok(
      ALLOWED_SVG_TAGS.has(node.tag),
      `${label}: unexpected tag "${node.tag}" (expected pure SVG element)`
    );
    assert.ok(
      !("dangerouslySetInnerHTML" in node.props),
      `${label}: forbidden dangerouslySetInnerHTML found`
    );

    for (const [k, v] of Object.entries(node.props)) {
      if (v === undefined || v === null || typeof v === "function") continue;
      if (typeof v === "number") {
        assert.ok(Number.isFinite(v), `${label}: non-finite numeric prop ${k}=${v} on <${node.tag}>`);
      } else if (typeof v === "string") {
        assert.ok(!/\bNaN\b/.test(v), `${label}: NaN string in prop ${k}="${v}" on <${node.tag}>`);
        assert.ok(!/\bundefined\b/.test(v), `${label}: undefined string in prop ${k}="${v}" on <${node.tag}>`);
        if (k === "className") {
          for (const cls of v.split(/\s+/).filter(Boolean)) classes.add(cls);
        }
        if (k.startsWith("data-")) {
          dataAttrs[k] = v;
          if (!attrMatches[k]) attrMatches[k] = [];
          attrMatches[k].push({ value: v, node });
        }
      }
    }
  });

  assert.ok(nodeCount >= 20, `${label}: expected rich SVG tree, got ${nodeCount} nodes`);
  return { nodeCount, classes, dataAttrs, attrMatches };
}

function pointInPolygon(px, py, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i][0];
    const yi = poly[i][1];
    const xj = poly[j][0];
    const yj = poly[j][1];
    const intersect =
      yi > py !== yj > py &&
      px < ((xj - xi) * (py - yi)) / (yj - yi) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

// -----------------------------------------------------------------------------
// 1. Verify Browser IIFE, CommonJS, and ESM interop loading
// -----------------------------------------------------------------------------

const browserWindow = {};
const browserSandbox = { window: browserWindow, globalThis: browserWindow };
vm.runInNewContext(sourceCode, browserSandbox, { filename: "iso-world-map.browser.js" });
const browserApi = browserWindow.__RWC_ISO_WORLD_MAP__;
assert.ok(browserApi && typeof browserApi === "object", "browser UMD/IIFE must populate window.__RWC_ISO_WORLD_MAP__");

const cjsModule = { exports: {} };
vm.runInNewContext(
  sourceCode,
  { module: cjsModule, exports: cjsModule.exports, globalThis: {} },
  { filename: "iso-world-map.cjs" }
);
assert.ok(cjsModule.exports && cjsModule.exports.VERSION === browserApi.VERSION, "CommonJS module.exports must expose API");

await import(new URL("./rwc-harness-plugin/assets/iso-world-map.js", import.meta.url).href);
const api = globalThis.__RWC_ISO_WORLD_MAP__;
assert.ok(api && api.VERSION === browserApi.VERSION, "ESM side-effect import must populate globalThis.__RWC_ISO_WORLD_MAP__");

// Load real iso-characters module to verify live LOD-3 builder integration
const charsModule = { exports: {} };
vm.runInNewContext(
  isoCharsSource,
  { module: charsModule, exports: charsModule.exports, globalThis: {} },
  { filename: "iso-characters.cjs" }
);
const isoCharsApi = charsModule.exports;
assert.equal(typeof isoCharsApi.renderBuilderCharacter, "function");

// -----------------------------------------------------------------------------
// 2. Verify All 6 Beveled 2.5D Continents Inside 0..860 x 0..410
// -----------------------------------------------------------------------------

assert.equal(api.MAP_WIDTH, 860);
assert.equal(api.MAP_HEIGHT, 410);
assert.equal(api.MAP_VIEWBOX, "0 0 860 410");
assert.equal(api.WORLD_CONTINENTS.length, 6, "WORLD_CONTINENTS must contain all 6 continents");

const expectedContinentIds = ["na", "sa", "eu", "af", "as", "oc"];
assert.deepEqual(
  api.WORLD_CONTINENTS.map(c => c.id),
  expectedContinentIds
);

const continentById = Object.fromEntries(api.WORLD_CONTINENTS.map(c => [c.id, c]));

for (const cont of api.WORLD_CONTINENTS) {
  assert.ok(cont.points.length >= 6, `${cont.id}: polygon must have >= 6 vertices`);
  for (const [x, y] of cont.points) {
    assert.ok(Number.isFinite(x) && Number.isFinite(y), `${cont.id}: non-finite vertex`);
    assert.ok(x >= 0 && x <= 860, `${cont.id}: vertex x=${x} out of [0, 860]`);
    assert.ok(y >= 0 && y + 13 <= 410, `${cont.id}: extruded shadow y+13=${y + 13} exceeds 410`);
  }
  for (const sp of cont.subPolygons || []) {
    for (const [x, y] of sp) {
      assert.ok(x >= 0 && x <= 860, `${cont.id} subPolygon x=${x} out of [0, 860]`);
      assert.ok(y >= 0 && y + 10 <= 410, `${cont.id} subPolygon y+10=${y + 10} exceeds 410`);
    }
  }
}

// -----------------------------------------------------------------------------
// 3. Verify clampViewport, zoomAroundPoint, panViewport & getLodLevel
// -----------------------------------------------------------------------------

assert.equal(api.getLodLevel(0.75), "global");
assert.equal(api.getLodLevel(0.8), "global");
assert.equal(api.getLodLevel(1.14), "global");
assert.equal(api.getLodLevel(1.15), "regional");
assert.equal(api.getLodLevel(1.4), "regional");
assert.equal(api.getLodLevel(1.74), "regional");
assert.equal(api.getLodLevel(1.75), "micro");
assert.equal(api.getLodLevel(2.0), "micro");
assert.equal(api.getLodLevel(2.8), "micro");

const clampedLow = api.clampViewport({ zoom: 0.1, panX: -99999, panY: 99999 });
assert.equal(clampedLow.zoom, 0.75);
assert.ok(Math.abs(clampedLow.panX) <= 200, "panX should be strictly bounded at min zoom");
assert.ok(Math.abs(clampedLow.panY) <= 150, "panY should be strictly bounded at min zoom");

const clampedHigh = api.clampViewport({ zoom: 9.5, panX: 99999, panY: -99999 });
assert.equal(clampedHigh.zoom, 2.8);
assert.ok(Number.isFinite(clampedHigh.panX) && Math.abs(clampedHigh.panX) < 1200);
assert.ok(Number.isFinite(clampedHigh.panY) && Math.abs(clampedHigh.panY) < 600);

// Verify exact cursor-centered fixed-point zoom invariant
const vpStart = { zoom: 1.0, panX: 0, panY: 0 };
const anchor = [650, 175];
const worldBefore = api.screenToWorld(vpStart, anchor[0], anchor[1]);
const vpZoomed = api.zoomAroundPoint(vpStart, 2.0, anchor[0], anchor[1]);
const screenAfter = api.worldToScreen(vpZoomed, worldBefore[0], worldBefore[1]);
assert.equal(vpZoomed.zoom, 2.0);
assert.ok(Math.abs(screenAfter[0] - anchor[0]) < 0.2, `anchor X drifted: ${screenAfter[0]} vs ${anchor[0]}`);
assert.ok(Math.abs(screenAfter[1] - anchor[1]) < 0.2, `anchor Y drifted: ${screenAfter[1]} vs ${anchor[1]}`);

// Verify all 4 WORLD_REGIONS presets stay invariant under clampViewport
assert.deepEqual(Object.keys(api.WORLD_REGIONS), ["global", "cn", "eu", "us"]);
assert.equal(api.WORLD_REGIONS.global.zoom, 1.0);
assert.equal(api.WORLD_REGIONS.global.panX, 0);
assert.equal(api.WORLD_REGIONS.global.panY, 0);
for (const regKey of ["global", "cn", "eu", "us"]) {
  const reg = api.WORLD_REGIONS[regKey];
  const cl = api.clampViewport({ zoom: reg.zoom, panX: reg.panX, panY: reg.panY });
  assert.deepEqual(cl, { zoom: reg.zoom, panX: reg.panX, panY: reg.panY }, `region ${regKey} must sit inside clamp bounds`);
  if (regKey !== "global") {
    assert.equal(reg.zoom, 1.95, `region ${regKey} zoom must be 1.95`);
    assert.equal(api.getLodLevel(reg.zoom), "micro", `region ${regKey} focus must activate micro LOD`);
  }
}

// -----------------------------------------------------------------------------
// 4. Verify All 15 Providers Map to Valid Geographic Nodes Inside Continents
// -----------------------------------------------------------------------------

const expectedProviders = [
  "jlcpcb",
  "pcbway",
  "jlc3dp_cnc",
  "lcsc",
  "cn_consolidation_hub",
  "bambu_local",
  "craftcloud",
  "nexar_octopart",
  "macrofab",
  "oshpark",
  "xometry",
  "sendcutsend",
  "mouser",
  "digikey",
  "human_dispatch",
];

assert.equal(api.WORLD_PROVIDER_NODES.length, 15, "Must define exactly 15 provider nodes");
const actualProviderIds = api.WORLD_PROVIDER_NODES.map(n => n.providerId).sort();
assert.deepEqual(actualProviderIds, [...expectedProviders].sort(), "Provider IDs must match all 15 RWC router providers");

for (const node of api.WORLD_PROVIDER_NODES) {
  assert.ok(Number.isFinite(node.x) && Number.isFinite(node.y), `${node.id}: NaN coordinates`);
  assert.ok(node.x > 0 && node.x < 860 && node.y > 0 && node.y < 410, `${node.id}: out of map bounds`);
  const cont = continentById[node.continentId];
  assert.ok(cont, `${node.id}: invalid continentId ${node.continentId}`);
  assert.ok(
    pointInPolygon(node.x, node.y, cont.points),
    `${node.id} at (${node.x}, ${node.y}) must sit inside its continent polygon "${node.continentId}"`
  );
  assert.ok(node.labelZh && node.labelEn && node.presetId && node.builderId, `${node.id}: missing metadata`);
}

// -----------------------------------------------------------------------------
// 5. Realistic CNC Failover & Multi-Part Assembly Fixtures
// -----------------------------------------------------------------------------

const cncFailoverRouterRes = {
  label: "6061 铝合金 CNC",
  data: {
    ok: true,
    process: "cnc_alu",
    strategy: "balanced",
    destination_country: "US",
    selected: {
      provider_id: "jlc3dp_cnc",
      display_name: "JLC3DP & JLC-CNC",
      region: "CN",
      estimated_landed_usd: "66.76",
      total_lead_days: 10,
    },
    ranked_candidates: [
      { provider_id: "jlc3dp_cnc", region: "CN", estimated_landed_usd: "66.76", total_lead_days: 10 },
      { provider_id: "pcbway", region: "CN", estimated_landed_usd: "89.58", total_lead_days: 10 },
      { provider_id: "xometry", region: "US", estimated_landed_usd: "146.20", total_lead_days: 7 },
      { provider_id: "craftcloud", region: "GLOBAL", estimated_landed_usd: "134.74", total_lead_days: 10 },
    ],
    skipped_candidates: [
      {
        provider_id: "sendcutsend",
        reason: "dfm_or_envelope_rejected",
        dfm_issues: ["Thickness 28.0mm exceeds 12.7mm laser-cut sheet stock"],
      },
    ],
  },
};

const assemblyResFixture = {
  ok: true,
  assembly_id: "node0_full_kit",
  title: "RWC Node-0 Full Hardware Body Kit",
  strategy: "balanced",
  destination_country: "US",
  direct_total_usd: "142.86",
  consolidated_total_usd: "128.61",
  recommended_total_usd: "128.61",
  consolidation_savings_usd: "14.25",
  critical_path_lead_days: 14,
  critical_path_part_id: "node0_cnc_servo_bracket",
  consolidation: {
    applied: true,
    hub_provider_id: "cn_consolidation_hub",
    eligible_cn_part_ids: ["node0_controller_pcb", "node0_cnc_servo_bracket", "node0_core_ics_bom"],
    cn_part_count: 3,
    consolidation_savings_usd: "14.25",
  },
  parts: [
    { part_id: "node0_controller_pcb", process: "pcb_smt", selected: { provider_id: "jlcpcb", region: "CN", estimated_landed_usd: "40.50", total_lead_days: 9 } },
    { part_id: "node0_enclosure_shell", process: "3dp_fdm", selected: { provider_id: "bambu_local", region: "LOCAL", estimated_landed_usd: "0.61", total_lead_days: 1 } },
    { part_id: "node0_cnc_servo_bracket", process: "cnc_alu", selected: { provider_id: "jlc3dp_cnc", region: "CN", estimated_landed_usd: "43.50", total_lead_days: 10 } },
    { part_id: "node0_core_ics_bom", process: "parts_bom", selected: { provider_id: "lcsc", region: "CN", estimated_landed_usd: "43.25", total_lead_days: 6 } },
    { part_id: "node0_metrology_qc", process: "human_assembly", selected: { provider_id: "human_dispatch", region: "GLOBAL", estimated_landed_usd: "15.00", total_lead_days: 1 } },
  ],
};

// -----------------------------------------------------------------------------
// 6. Verify renderWorldMapSvg Across All 3 LODs, CNC Failover & Assembly Arcs
// -----------------------------------------------------------------------------

// 6a. LOD 1 (Global) with CNC failover
const globalCncTree = api.renderWorldMapSvg(mockH, {
  viewport: api.WORLD_REGIONS.global,
  routerRes: cncFailoverRouterRes,
  strategy: "balanced",
  lang: "zh",
});
const globalCncInfo = assertValidSvgTree(globalCncTree, "LOD1-global-cnc");
assert.equal(globalCncInfo.dataAttrs["data-rwc-world-map"], "true");
assert.equal(globalCncInfo.dataAttrs["data-rwc-map-lod"], "global");
assert.equal(globalCncInfo.attrMatches["data-rwc-continent"].length, 6, "Must render all 6 continents");
assert.equal(globalCncInfo.attrMatches["data-rwc-map-beacon"].length, 3, "LOD1 must render 3 regional hub beacons");
assert.equal(globalCncInfo.dataAttrs["data-rwc-map-winner-pill"], "jlc3dp_cnc");
assert.equal(globalCncInfo.dataAttrs["data-rwc-map-failover"], "sendcutsend");
const globalCncTexts = collectText(globalCncTree);
assert.ok(globalCncTexts.some(t => t.includes("#1 jlc3dp_cnc") && t.includes("$66.76")), "Missing emerald #1 winner pill");
assert.ok(globalCncTexts.some(t => t.includes("✕ 熔断: sendcutsend")), "Missing crimson sendcutsend failover pill");

// Verify winning continent 'as' has 3-layer extrusion (shadow, cliff, top) and winner flag
const asContEntry = globalCncInfo.attrMatches["data-rwc-continent"].find(e => e.value === "as");
assert.ok(asContEntry && asContEntry.node.props["data-rwc-continent-winner"] === "true");
const extrudeLayers = new Set();
walkTree(asContEntry.node, n => {
  if (n.props && n.props["data-rwc-extrude"]) extrudeLayers.add(n.props["data-rwc-extrude"]);
});
assert.deepEqual([...extrudeLayers].sort(), ["cliff", "shadow", "top"], "Continent must have 3-layer 2.5D extrusion");

// 6b. LOD 1 (Global) with Multi-Part Assembly Trans-Pacific Consolidation Arc
const globalAsmTree = api.renderWorldMapSvg(mockH, {
  viewport: api.WORLD_REGIONS.global,
  assemblyRes: assemblyResFixture,
  strategy: "balanced",
  lang: "zh",
});
const globalAsmInfo = assertValidSvgTree(globalAsmTree, "LOD1-global-assembly");
assert.equal(globalAsmInfo.dataAttrs["data-rwc-map-assembly-arc"], "true", "Must render glowing trans-Pacific assembly consolidation arc");
assert.equal(globalAsmInfo.dataAttrs["data-rwc-map-assembly-pill"], "true");
const cnConvergeArcs = (globalAsmInfo.attrMatches["data-rwc-map-arc"] || []).filter(e => e.value === "cn_converge");
assert.equal(cnConvergeArcs.length, 3, "Must render 3 CN factory convergence streams into cn_consolidation_hub");
const globalAsmTexts = collectText(globalAsmTree);
assert.ok(
  globalAsmTexts.some(t => t.includes("CN合单省 $14.25") && t.includes("14d")),
  `Missing assembly consolidation savings pill in texts: ${globalAsmTexts.join(" | ")}`
);

// 6c. LOD 2 (Regional, zoom = 1.4) + click callbacks
let clickedHub = null;
let clickedPreset = null;
const regionalTree = api.renderWorldMapSvg(mockH, {
  viewport: { zoom: 1.4, panX: -220, panY: 30 },
  routerRes: cncFailoverRouterRes,
  lang: "zh",
  onSelectHub: hub => { clickedHub = hub; },
  onSelectPreset: presetId => { clickedPreset = presetId; },
});
const regionalInfo = assertValidSvgTree(regionalTree, "LOD2-regional");
assert.equal(regionalInfo.dataAttrs["data-rwc-map-lod"], "regional");
assert.equal(regionalInfo.attrMatches["data-rwc-map-provider"].length, 15, "LOD2 must render all 15 individual factory nodes");
assert.ok(!regionalInfo.attrMatches["data-rwc-map-builder"], "LOD2 must NOT render micro builders yet");

// Trigger click on jlcpcb hub node
const jlcHubEntry = regionalInfo.attrMatches["data-rwc-map-provider"].find(e => e.value === "jlcpcb");
assert.ok(jlcHubEntry && typeof jlcHubEntry.node.props.onClick === "function");
jlcHubEntry.node.props.onClick({ stopPropagation() {} });
assert.equal(clickedHub.providerId, "jlcpcb");
assert.equal(clickedPreset, "route_pcb_smt");

// 6d. LOD 3 (Micro, zoom = 1.95 on Asia CN, US & EU) WITH real isoChars AND WITHOUT isoChars (fallback)
const microCnTree = api.renderWorldMapSvg(mockH, {
  viewport: api.WORLD_REGIONS.cn,
  routerRes: cncFailoverRouterRes,
  assemblyRes: assemblyResFixture,
  isoChars: isoCharsApi,
  lang: "zh",
});
const microCnInfo = assertValidSvgTree(microCnTree, "LOD3-micro-cn-with-isoChars");
assert.equal(microCnInfo.dataAttrs["data-rwc-map-lod"], "micro");
assert.equal(
  (microCnInfo.attrMatches["data-rwc-map-builder"] || []).length,
  4,
  "LOD3 CN focus must render all 4 in-viewport Asian builders (spark, machinist, printer_bot, courier_metro)"
);
assert.ok(
  microCnInfo.attrMatches["data-rwc-map-builder"].some(e => e.value === "spark:jlcpcb"),
  "LOD3 CN must place spark builder on Shenzhen PCB hub"
);
assert.ok(
  microCnInfo.attrMatches["data-rwc-map-builder"].some(e => e.value === "machinist:jlc3dp_cnc"),
  "LOD3 CN must place machinist builder on JLC-CNC"
);
assert.ok(
  microCnInfo.attrMatches["data-rwc-map-builder"].some(e => e.value === "printer_bot:bambu_local"),
  "LOD3 CN must place printer_bot on Local Edge Bench"
);
assert.ok(
  microCnInfo.attrMatches["data-rwc-map-builder"].some(e => e.value === "courier_metro:cn_consolidation_hub"),
  "LOD3 CN must place courier_metro on cn_consolidation_hub"
);

// Verify US micro focus renders alert machinist on skipped sendcutsend + courier on human_dispatch
const microUsTree = api.renderWorldMapSvg(mockH, {
  viewport: api.WORLD_REGIONS.us,
  routerRes: cncFailoverRouterRes,
  isoChars: isoCharsApi,
  lang: "en",
});
const microUsInfo = assertValidSvgTree(microUsTree, "LOD3-micro-us-with-isoChars");
assert.ok(
  microUsInfo.attrMatches["data-rwc-map-builder"].some(e => e.value === "machinist:sendcutsend"),
  "LOD3 US must place alert machinist on skipped sendcutsend"
);
assert.ok(
  microUsInfo.attrMatches["data-rwc-map-builder"].some(e => e.value === "courier_metro:human_dispatch"),
  "LOD3 US must place courier_metro on human_dispatch"
);
assert.equal(microUsInfo.dataAttrs["data-rwc-builder-alert"], "true", "Skipped sendcutsend machinist must display alert sign");

// Verify EU micro focus renders craftcloud machinist and culls right-edge peeking printer_bot
const microEuTree = api.renderWorldMapSvg(mockH, {
  viewport: api.WORLD_REGIONS.eu,
  routerRes: cncFailoverRouterRes,
  isoChars: isoCharsApi,
  lang: "zh",
});
const microEuInfo = assertValidSvgTree(microEuTree, "LOD3-micro-eu-with-isoChars");
assert.ok(
  microEuInfo.attrMatches["data-rwc-map-builder"].some(e => e.value === "machinist:craftcloud"),
  "LOD3 EU must place machinist on craftcloud"
);
assert.ok(
  !microEuInfo.attrMatches["data-rwc-map-builder"].some(e => e.value === "printer_bot:bambu_local"),
  "LOD3 EU must cull right-border straddling printer_bot"
);

// Graceful fallback when isoChars is omitted
const microFallbackTree = api.renderWorldMapSvg(mockH, {
  viewport: api.WORLD_REGIONS.us,
  routerRes: cncFailoverRouterRes,
  isoChars: null,
  lang: "en",
});
const microFallbackInfo = assertValidSvgTree(microFallbackTree, "LOD3-micro-fallback");
assert.equal(microFallbackInfo.dataAttrs["data-rwc-builder-fallback"], "true", "Missing isoChars must render built-in mini-voxel fallback builder");

const orderMilestonesFixture = [
  {
    order_id: "ORD-ASM-NODE0-001",
    order_kind: "assembly",
    provider_id: "cn_consolidation_hub",
    active_node_id: "cn_consolidation_hub",
    state: "QUOTED",
    stage_label_zh: "已报价",
    stage_label_en: "Quoted",
    region_id: "cn",
    x: 722,
    y: 214,
    audit_chain_valid: true,
  },
  {
    order_id: "ORD-ASM-NODE0-001-P1",
    order_kind: "sub_order",
    provider_id: "jlcpcb",
    active_node_id: "jlcpcb",
    state: "IN_PRODUCTION",
    stage_label_zh: "工厂制造中",
    stage_label_en: "In Production",
    region_id: "cn",
    x: 682,
    y: 168,
    audit_chain_valid: true,
  },
];

// 6e. Verify active-order copper/amber beacon & zero-overlap pill across Global & Micro LODs
const globalOrderTree = api.renderWorldMapSvg(mockH, {
  viewport: api.WORLD_REGIONS.global,
  routerRes: cncFailoverRouterRes,
  assemblyRes: assemblyResFixture,
  orderMilestones: orderMilestonesFixture,
  lang: "zh",
});
const globalOrderInfo = assertValidSvgTree(globalOrderTree, "LOD1-global-orders");
assert.ok(
  (globalOrderInfo.attrMatches["data-rwc-map-order-beacon"] || []).some(e => e.value === "ORD-ASM-NODE0-001"),
  "LOD1 must render pulsing active-order beacon for ORD-ASM-NODE0-001"
);
assert.equal(globalOrderInfo.dataAttrs["data-rwc-map-order-pill"], "ORD-ASM-NODE0-001");
assert.ok(collectText(globalOrderTree).some(t => t.includes("📦 QUOTED")), "Missing 📦 QUOTED active-order pill");

const microOrderTree = api.renderWorldMapSvg(mockH, {
  viewport: api.WORLD_REGIONS.cn,
  assemblyRes: assemblyResFixture,
  orderMilestones: orderMilestonesFixture,
  isoChars: isoCharsApi,
  lang: "zh",
});
const microOrderInfo = assertValidSvgTree(microOrderTree, "LOD3-micro-orders");
assert.equal(microOrderInfo.dataAttrs["data-rwc-map-order-pill"], "ORD-ASM-NODE0-001");
assert.ok(collectText(microOrderTree).some(t => t.includes("📦 QUOTED")), "Missing micro LOD 📦 QUOTED pill");

// -----------------------------------------------------------------------------
// 7. Verify ZERO Pairwise AABB Label Overlaps at Global, Regional & Micro Zoom
// -----------------------------------------------------------------------------

const overlapScenarios = [
  { name: "global-zh-idle", viewport: { zoom: 1.0, panX: 0, panY: 0 }, lang: "zh" },
  { name: "global-en-idle", viewport: { zoom: 1.0, panX: 0, panY: 0 }, lang: "en" },
  { name: "global-zh-cnc+asm", viewport: { zoom: 1.0, panX: 0, panY: 0 }, lang: "zh", routerRes: cncFailoverRouterRes, assemblyRes: assemblyResFixture },
  { name: "global-en-cnc+asm", viewport: { zoom: 1.0, panX: 0, panY: 0 }, lang: "en", routerRes: cncFailoverRouterRes, assemblyRes: assemblyResFixture },
  { name: "global-zh-cnc+asm+orders", viewport: { zoom: 1.0, panX: 0, panY: 0 }, lang: "zh", routerRes: cncFailoverRouterRes, assemblyRes: assemblyResFixture, orderMilestones: orderMilestonesFixture },
  { name: "global-en-cnc+asm+orders", viewport: { zoom: 1.0, panX: 0, panY: 0 }, lang: "en", routerRes: cncFailoverRouterRes, assemblyRes: assemblyResFixture, orderMilestones: orderMilestonesFixture },
  { name: "regional-1.15-zh-all", viewport: { zoom: 1.15, panX: 0, panY: 0 }, lang: "zh", includeOffscreen: true },
  { name: "regional-1.15-en-all", viewport: { zoom: 1.15, panX: 0, panY: 0 }, lang: "en", includeOffscreen: true },
  { name: "regional-1.4-zh-all", viewport: { zoom: 1.4, panX: 0, panY: 0 }, lang: "zh", includeOffscreen: true },
  { name: "regional-1.4-en-all", viewport: { zoom: 1.4, panX: 0, panY: 0 }, lang: "en", includeOffscreen: true },
  { name: "micro-cn-zh", viewport: api.WORLD_REGIONS.cn, lang: "zh" },
  { name: "micro-cn-zh-orders", viewport: api.WORLD_REGIONS.cn, lang: "zh", orderMilestones: orderMilestonesFixture },
  { name: "micro-eu-zh", viewport: api.WORLD_REGIONS.eu, lang: "zh" },
  { name: "micro-us-zh", viewport: api.WORLD_REGIONS.us, lang: "zh" },
  { name: "micro-us-en", viewport: api.WORLD_REGIONS.us, lang: "en" },
];

for (const sc of overlapScenarios) {
  const report = api.computeLabelOverlapReport(sc);
  assert.equal(
    report.overlaps.length,
    0,
    `${sc.name}: expected 0 label AABB overlaps, found ${JSON.stringify(report.overlaps, null, 2)}`
  );
}

// -----------------------------------------------------------------------------
// 7b. Verify Viewport-Boundary Guard: ZERO Provider Pills Straddle SVG Borders!
// -----------------------------------------------------------------------------

const regionFocusExpectations = [
  { region: "cn", expected: ["jlcpcb", "pcbway", "jlc3dp_cnc", "lcsc", "cn_consolidation_hub", "bambu_local"], forbidden: ["craftcloud"] },
  { region: "eu", expected: ["craftcloud", "nexar_octopart"], forbidden: ["digikey", "jlcpcb"] },
  { region: "us", expected: ["oshpark", "digikey", "xometry", "sendcutsend", "mouser", "human_dispatch", "macrofab"], forbidden: ["nexar_octopart"] },
];

for (const spec of regionFocusExpectations) {
  const vp = api.WORLD_REGIONS[spec.region];
  for (const lang of ["zh", "en"]) {
    const tree = api.renderWorldMapSvg(mockH, {
      viewport: vp,
      routerRes: cncFailoverRouterRes,
      assemblyRes: assemblyResFixture,
      isoChars: isoCharsApi,
      lang,
    });
    const info = assertValidSvgTree(tree, `edge-guard:${spec.region}:${lang}`);
    const renderedPillIds = (info.attrMatches["data-rwc-map-provider-label"] || []).map(e => e.value);

    // Every focused region's providers must render cleanly
    for (const pid of spec.expected) {
      assert.ok(
        renderedPillIds.includes(pid),
        `${spec.region}/${lang}: focused provider pill "${pid}" should be visible`
      );
    }
    // Off-screen / straddling neighbor-continent pills must be suppressed (zero border slicing)
    for (const pid of spec.forbidden) {
      assert.ok(
        !renderedPillIds.includes(pid),
        `${spec.region}/${lang}: straddling pill "${pid}" must be suppressed at viewport border`
      );
    }
    // Every actually rendered provider pill rect must sit strictly inside [6, 854] x [6, 404] in screen space
    for (const entry of info.attrMatches["data-rwc-map-provider-label"] || []) {
      const rectNode = (entry.node.children || []).find(c => c && c.tag === "rect");
      assert.ok(rectNode, `${spec.region}/${lang}: pill "${entry.value}" missing <rect>`);
      const { x, y, width, height } = rectNode.props;
      const [sx1, sy1] = api.worldToScreen(vp, x, y);
      const [sx2, sy2] = api.worldToScreen(vp, x + width, y + height);
      assert.ok(
        sx1 >= 6 && sx2 <= 854 && sy1 >= 6 && sy2 <= 404,
        `${spec.region}/${lang}: pill "${entry.value}" screen bounds [${sx1},${sy1},${sx2},${sy2}] clip SVG border!`
      );
    }
  }
}

// -----------------------------------------------------------------------------
// 8. Verify Pure-SVG Zero-Absolute-Path Hygiene on iso-world-map.js
// -----------------------------------------------------------------------------

assert.ok(!/\.innerHTML\s*=|dangerouslySetInnerHTML|file:\/\//i.test(sourceCode), "iso-world-map.js must not use innerHTML assignment, dangerouslySetInnerHTML, or file:// paths");

console.log(
  `PASS test_iso_world_map.mjs — 6 continents, 15 providers, 3 LODs, cursor zoom, CNC failover, trans-Pacific CN consolidation arc, 0 AABB overlaps across ${overlapScenarios.length} scenarios.`
);
