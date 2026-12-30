import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ASSET_PATH = path.join(__dirname, "rwc-harness-plugin", "assets", "iso-characters.js");
const sourceCode = fs.readFileSync(ASSET_PATH, "utf8");

const ALLOWED_SVG_TAGS = new Set([
  "svg",
  "g",
  "defs",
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

function assertValidSvgTree(tree, label) {
  assert.ok(tree && typeof tree === "object", `${label}: root must be an object`);
  let nodeCount = 0;
  const classes = new Set();
  const dataAttrs = {};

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
        }
      }
    }
  });

  assert.ok(nodeCount >= 3, `${label}: expected substantial SVG tree, got ${nodeCount} nodes`);
  return { nodeCount, classes, dataAttrs };
}

// -----------------------------------------------------------------------------
// 1. Verify Browser IIFE, CommonJS, and ESM interop loading
// -----------------------------------------------------------------------------

// 1a. Browser <script> environment
const browserWindow = {};
const browserSandbox = { window: browserWindow, globalThis: browserWindow };
vm.runInNewContext(sourceCode, browserSandbox, { filename: "iso-characters.browser.js" });
const browserApi = browserWindow.__RWC_ISO_CHARACTERS__;
assert.ok(browserApi && typeof browserApi === "object", "browser UMD/IIFE must populate window.__RWC_ISO_CHARACTERS__");

// 1b. CommonJS environment
const cjsModule = { exports: {} };
const cjsGlobal = {};
vm.runInNewContext(
  sourceCode,
  { module: cjsModule, exports: cjsModule.exports, globalThis: cjsGlobal },
  { filename: "iso-characters.cjs" }
);
assert.ok(cjsModule.exports && cjsModule.exports.VERSION === browserApi.VERSION, "CommonJS module.exports must expose API");

// 1c. Native ESM dynamic import interop (side-effect sets globalThis.__RWC_ISO_CHARACTERS__)
await import(new URL("./rwc-harness-plugin/assets/iso-characters.js", import.meta.url).href);
const api = globalThis.__RWC_ISO_CHARACTERS__;
assert.ok(api && api.VERSION === browserApi.VERSION, "ESM side-effect import must populate globalThis.__RWC_ISO_CHARACTERS__");

// -----------------------------------------------------------------------------
// 2. Verify Pure Geometry Helpers
// -----------------------------------------------------------------------------

const proj = api.createIsoProjector(410, 206, 24);
assert.deepEqual(proj(0, 0, 0), [410, 206]);
assert.deepEqual(proj(0, 0, 1), [410, 182]);
assert.equal(api.isoPts([[1, 2], [3.5, 4]]), "1,2 3.5,4");

const faces = api.isoBoxFaces(proj, 0, 0, 0, 1, 1, 1);
assert.ok(typeof faces.top === "string" && faces.top.split(" ").length === 4);
assert.ok(typeof faces.left === "string" && faces.left.split(" ").length === 4);
assert.ok(typeof faces.right === "string" && faces.right.split(" ").length === 4);
assert.ok(typeof faces.bottom === "string" && faces.bottom.split(" ").length === 4);
assert.deepEqual(faces.centerTop, [410, 194]);

const prismTree = api.renderIsoPrism(mockH, proj, { x: 0, y: 0, z: 0, dx: 1, dy: 1, dz: 1 });
assertValidSvgTree(prismTree, "renderIsoPrism");

// -----------------------------------------------------------------------------
// 3. Verify Bilingual Metadata Constants
// -----------------------------------------------------------------------------

assert.equal(api.CHARACTER_ROSTER.length, 4, "CHARACTER_ROSTER must have 4 builders");
const expectedBuilderIds = ["spark", "machinist", "printer_bot", "courier_metro"];
assert.deepEqual(
  api.CHARACTER_ROSTER.map(c => c.id),
  expectedBuilderIds
);
for (const c of api.CHARACTER_ROSTER) {
  assert.ok(c.roleZh && c.roleEn && c.islandId && c.toolZh && c.toolEn && c.accent && c.mottoZh && c.mottoEn);
  assert.match(c.accent, /^#[0-9A-Fa-f]{6}$/);
}

assert.equal(api.AI_EVOLUTION_STAGES.length, 4, "AI_EVOLUTION_STAGES must have 4 stages (0..3)");
assert.deepEqual(
  api.AI_EVOLUTION_STAGES.map(s => s.stage),
  [0, 1, 2, 3]
);
for (const s of api.AI_EVOLUTION_STAGES) {
  assert.ok(s.code && s.nameZh && s.nameEn && s.shortZh && s.shortEn && s.descZh && s.descEn);
}

// -----------------------------------------------------------------------------
// 4. Verify All 4 Articulated Little Builders Across All Modes & Props
// -----------------------------------------------------------------------------

const builderModes = ["idle", "working", "walking", "carrying", "alert", "celebrate"];
const carryingVariants = ["crate", "caliper", "pcb", "billet", "spool"];

for (const id of expectedBuilderIds) {
  for (const mode of builderModes) {
    const tree = api.renderBuilderCharacter(mockH, proj, {
      id,
      x: 1,
      y: -1,
      z: 0.5,
      facing: mode === "walking" ? "sw" : "se",
      mode,
      alertMode: mode === "alert",
      celebrate: mode === "celebrate",
      active: mode === "working",
    });
    const info = assertValidSvgTree(tree, `builder:${id}:${mode}`);
    assert.equal(info.dataAttrs["data-rwc-builder-id"], id);
    assert.equal(info.dataAttrs["data-rwc-builder-mode"], mode);

    if (mode === "idle") {
      assert.ok(info.classes.has("rwc-iso-blink"), `${id} idle should include rwc-iso-blink`);
    }
    if (mode === "alert") {
      assert.equal(info.dataAttrs["data-rwc-builder-alert"], "true", `${id} alert must emit alert badge`);
    }
    if (mode === "celebrate") {
      assert.equal(info.dataAttrs["data-rwc-builder-celebrate"], "true", `${id} celebrate must emit celebrate emote`);
    }
    if (mode === "walking") {
      assert.ok(info.classes.has("rwc-iso-step"), `${id} walking must include rwc-iso-step`);
    }
    if (id === "spark" && mode === "working") {
      assert.ok(info.classes.has("rwc-iso-weld-spark"), "spark working must emit welding sparks");
    }
  }
}

for (const prop of carryingVariants) {
  const tree = api.renderBuilderCharacter(mockH, proj, {
    id: "courier_metro",
    x: 2,
    y: 1,
    z: 0,
    mode: "carrying",
    carrying: prop,
  });
  const info = assertValidSvgTree(tree, `courier_metro:carrying:${prop}`);
  assert.equal(info.dataAttrs["data-rwc-prop"], prop);
  assert.ok(info.classes.has("rwc-iso-arm-carry"), `carrying ${prop} must apply rwc-iso-arm-carry`);
}

// -----------------------------------------------------------------------------
// 5. Verify Walking Couriers Along All 4 Diorama Walkways
// -----------------------------------------------------------------------------

const layout = api.ROUTER_DIORAMA_LAYOUT;
const layoutProj = api.createIsoProjector(layout.origin[0], layout.origin[1], layout.scale);

for (const isl of layout.islands) {
  const courierTree = api.renderWalkingCourier(mockH, {
    proj: layoutProj,
    fromIso: isl.walkway.fromIso,
    toIso: isl.walkway.toIso,
    builderId: isl.walkway.builderId,
    carrying: isl.walkway.carrying,
    accent: isl.walkway.accent,
    animClass: isl.walkway.animClass,
    active: true,
  });
  const info = assertValidSvgTree(courierTree, `walkingCourier:${isl.id}`);
  assert.equal(info.dataAttrs["data-rwc-courier-id"], isl.walkway.builderId);
  assert.equal(info.dataAttrs["data-rwc-courier-carrying"], isl.walkway.carrying);
  assert.ok(info.classes.has(isl.walkway.animClass), `courier must carry ${isl.walkway.animClass}`);
}

// -----------------------------------------------------------------------------
// 6. Verify All 4 AI-Derived Avatar Evolution Stages x 4 Moods x 2 Languages
// -----------------------------------------------------------------------------

const moods = ["idle", "working", "happy", "alert"];
for (const stage of [0, 1, 2, 3]) {
  for (const mood of moods) {
    for (const lang of ["zh", "en"]) {
      const avatarTree = api.renderAiDerivedAvatar(mockH, layoutProj, {
        stage,
        mood,
        lang,
        strategyLabel: lang === "zh" ? "综合最优" : "BALANCED",
        activeBuilderCount: stage + 1,
      });
      const info = assertValidSvgTree(avatarTree, `avatar:stage${stage}:${mood}:${lang}`);
      assert.equal(info.dataAttrs["data-rwc-avatar-stage"], String(stage));
      assert.equal(info.dataAttrs["data-rwc-avatar-mood"], mood);
      assert.equal(info.dataAttrs["data-rwc-avatar-stage-body"], String(stage));

      if (stage === 0) {
        assert.equal(info.dataAttrs["data-rwc-avatar-scaffolding"], "true");
      }
      if (stage >= 1) {
        assert.equal(info.dataAttrs["data-rwc-avatar-head"], "true");
      }
      if (stage === 2) {
        assert.ok(info.classes.has("rwc-iso-weld-spark"), "stage 2 must show second-arm welding spark");
      }
      if (stage === 3) {
        assert.ok(info.classes.has("rwc-iso-claw-wave"), "stage 3 Claw-Bot must animate dual claw arms");
      }
    }
  }
}

// Hero vignette check
const heroVignette = api.renderHeroWorkshopVignette(mockH, { stage: 3, mood: "idle" });
assertValidSvgTree(heroVignette, "renderHeroWorkshopVignette");
assert.equal(heroVignette.tag, "svg");

// -----------------------------------------------------------------------------
// 7. Mathematically Guaranteed Zero-Overlap Layout Verification (820x400)
// -----------------------------------------------------------------------------

assert.equal(layout.viewBox, "0 0 820 400");
assert.deepEqual(layout.origin, [410, 206]);
assert.equal(layout.scale, 24);
assert.equal(layout.islands.length, 4);

// Enforce visual-first, ultra-minimal 1-line island tags (no multi-provider subtitle strings)
for (const isl of layout.islands) {
  assert.ok(isl.labelZh && isl.labelZh.length <= 8, `${isl.id}: labelZh must stay ultra-minimal (<=8 chars)`);
  assert.ok(isl.labelEn && isl.labelEn.length <= 6, `${isl.id}: labelEn must stay ultra-minimal (<=6 chars)`);
  assert.equal(isl.subZh, undefined, `${isl.id}: must not carry verbose multi-provider subZh`);
  assert.equal(isl.subEn, undefined, `${isl.id}: must not carry verbose multi-provider subEn`);
}

const report = api.computeDioramaOverlapReport(layout);
assert.equal(
  report.outOfBounds.length,
  0,
  `Elements out of 820x400 viewBox: ${JSON.stringify(report.outOfBounds)}`
);
assert.equal(
  report.overlaps.length,
  0,
  `Pairwise bounding-box overlaps detected: ${JSON.stringify(report.overlaps)}`
);
assert.equal(report.ok, true, "computeDioramaOverlapReport must pass cleanly");

// Independent cross-check: also verify walking courier midpoints don't overlap core/islands/labels
function rectsIntersect(a, b) {
  return !(a.x2 <= b.x1 || b.x2 <= a.x1 || a.y2 <= b.y1 || b.y2 <= a.y1);
}

const courierBoxes = layout.islands.map(isl => {
  const s = layoutProj(isl.walkway.fromIso[0], isl.walkway.fromIso[1], 0.08);
  const e = layoutProj(isl.walkway.toIso[0], isl.walkway.toIso[1], 0.08);
  const mx = (s[0] + e[0]) * 0.5;
  const my = (s[1] + e[1]) * 0.5;
  return {
    id: `courier:${isl.id}`,
    rect: { x1: mx - 12, y1: my - 26, x2: mx + 12, y2: my + 5 },
  };
});

for (const cb of courierBoxes) {
  assert.ok(
    cb.rect.x1 >= 0 && cb.rect.y1 >= 0 && cb.rect.x2 <= layout.width && cb.rect.y2 <= layout.height,
    `${cb.id} midpoint out of viewBox`
  );
  for (const box of report.boxes) {
    assert.ok(
      !rectsIntersect(cb.rect, box.rect),
      `${cb.id} midpoint overlaps ${box.id}: ${JSON.stringify(cb.rect)} vs ${JSON.stringify(box.rect)}`
    );
  }
}

// -----------------------------------------------------------------------------
// 8. Public-Repo Hygiene Check
// -----------------------------------------------------------------------------

const forbiddenTerms = [
  "xelect" + "buy",
  "open" + "claw",
  "world-" + "factory",
  "\u4e16\u754c\u5de5\u5382",
  "\u4e0d\u53ef\u601d\u8bae",
  "/" + "Users/",
];
const lowerSrc = sourceCode.toLowerCase();
for (const term of forbiddenTerms) {
  assert.ok(
    !lowerSrc.includes(term.toLowerCase()),
    `Public-repo hygiene violation: forbidden term detected in iso-characters.js`
  );
}

console.log(
  `PASS: iso-characters.js v${api.VERSION} — 4 builders x 6 modes, 5 props, 4 couriers, 4 AI stages x 4 moods x 2 langs, ${report.boxCount} layout boxes + 4 courier midpoints verified with ZERO overlaps & ZERO hygiene issues.`
);
