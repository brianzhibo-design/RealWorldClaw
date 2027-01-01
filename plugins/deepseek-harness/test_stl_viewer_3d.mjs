import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { Readable } from "node:stream";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../..");
const ASSET_PATH = path.join(__dirname, "rwc-harness-plugin", "assets", "stl-viewer-3d.js");
const sourceCode = fs.readFileSync(ASSET_PATH, "utf8");

function buildSyntheticBinaryBoxStl(dx, dy, dz, headerText = "RWC Test Cube") {
  const v = [
    [0, 0, 0],
    [dx, 0, 0],
    [dx, dy, 0],
    [0, dy, 0],
    [0, 0, dz],
    [dx, 0, dz],
    [dx, dy, dz],
    [0, dy, dz],
  ];
  // 12 CCW outward-facing triangles
  const tris = [
    [0, 3, 2], [0, 2, 1], // -Z
    [4, 5, 6], [4, 6, 7], // +Z
    [0, 1, 5], [0, 5, 4], // -Y
    [2, 3, 7], [2, 7, 6], // +Y
    [1, 2, 6], [1, 6, 5], // +X
    [3, 0, 4], [3, 4, 7], // -X
  ];
  const buf = Buffer.alloc(84 + tris.length * 50);
  buf.write(headerText.slice(0, 80), 0, "ascii");
  buf.writeUInt32LE(tris.length, 80);
  tris.forEach(([a, b, c], i) => {
    const off = 84 + i * 50;
    const va = v[a], vb = v[b], vc = v[c];
    const ux = vb[0] - va[0], uy = vb[1] - va[1], uz = vb[2] - va[2];
    const wx = vc[0] - va[0], wy = vc[1] - va[1], wz = vc[2] - va[2];
    let nx = uy * wz - uz * wy;
    let ny = uz * wx - ux * wz;
    let nz = ux * wy - uy * wx;
    const len = Math.hypot(nx, ny, nz) || 1;
    nx /= len; ny /= len; nz /= len;
    const floats = [nx, ny, nz, ...va, ...vb, ...vc];
    for (let k = 0; k < 12; k++) {
      buf.writeFloatLE(floats[k], off + k * 4);
    }
    buf.writeUInt16LE(0, off + 48);
  });
  return buf;
}

function createMockCanvas(width = 640, height = 400) {
  const stats = {
    fills: 0,
    strokes: 0,
    texts: [],
    rectCalls: 0,
    arcs: 0,
    moves: 0,
    lines: 0,
    nonFiniteCoords: 0,
  };
  const checkNums = (...nums) => {
    for (const n of nums) {
      if (typeof n !== "number" || !Number.isFinite(n)) stats.nonFiniteCoords += 1;
    }
  };
  const ctx = {
    fillStyle: "",
    strokeStyle: "",
    lineWidth: 1,
    lineJoin: "miter",
    font: "",
    textAlign: "left",
    textBaseline: "alphabetic",
    globalAlpha: 1,
    save() {},
    restore() {},
    setTransform() {},
    setLineDash() {},
    createRadialGradient(x0, y0, r0, x1, y1, r1) {
      checkNums(x0, y0, r0, x1, y1, r1);
      return { addColorStop() {} };
    },
    fillRect(x, y, w, h) { checkNums(x, y, w, h); stats.rectCalls += 1; },
    beginPath() {},
    closePath() {},
    moveTo(x, y) { checkNums(x, y); stats.moves += 1; },
    lineTo(x, y) { checkNums(x, y); stats.lines += 1; },
    rect(x, y, w, h) { checkNums(x, y, w, h); stats.rectCalls += 1; },
    arc(x, y, r, s, e) { checkNums(x, y, r, s, e); stats.arcs += 1; },
    fill() { stats.fills += 1; },
    stroke() { stats.strokes += 1; },
    measureText(str) { return { width: String(str).length * 6 }; },
    fillText(str, x, y) {
      checkNums(x, y);
      stats.texts.push(String(str));
    },
  };
  const listeners = new Map();
  const canvas = {
    width,
    height,
    clientWidth: width,
    clientHeight: height,
    style: {},
    getContext(kind) {
      assert.equal(kind, "2d");
      return ctx;
    },
    getBoundingClientRect() {
      return { width, height, left: 0, top: 0 };
    },
    addEventListener(ev, fn) {
      if (!listeners.has(ev)) listeners.set(ev, new Set());
      listeners.get(ev).add(fn);
    },
    removeEventListener(ev, fn) {
      if (listeners.has(ev)) listeners.get(ev).delete(fn);
    },
    dispatch(ev, payload) {
      if (!listeners.has(ev)) return;
      for (const fn of listeners.get(ev)) fn(payload);
    },
  };
  return { canvas, ctx, stats, listeners };
}

// -----------------------------------------------------------------------------
// 1. Verify Browser UMD/IIFE, CommonJS, and ESM Interop
// -----------------------------------------------------------------------------

const browserWin = {};
vm.runInNewContext(sourceCode, { window: browserWin, globalThis: browserWin }, { filename: "stl-viewer-3d.browser.js" });
const browserApi = browserWin.__RWC_STL_VIEWER_3D__;
assert.ok(browserApi && typeof browserApi.parseStl === "function", "browser UMD must set window.__RWC_STL_VIEWER_3D__");

const cjsMod = { exports: {} };
vm.runInNewContext(sourceCode, { module: cjsMod, exports: cjsMod.exports, globalThis: {} }, { filename: "stl-viewer-3d.cjs" });
assert.equal(cjsMod.exports.VERSION, browserApi.VERSION, "CJS module.exports must expose STL viewer API");

await import(new URL("./rwc-harness-plugin/assets/stl-viewer-3d.js", import.meta.url).href);
const api = globalThis.__RWC_STL_VIEWER_3D__;
assert.equal(api.VERSION, browserApi.VERSION, "ESM import must populate globalThis.__RWC_STL_VIEWER_3D__");

// -----------------------------------------------------------------------------
// 2. Binary STL Parsing (Synthetic Box + "solid " Header Trap)
// -----------------------------------------------------------------------------

const boxBuf = buildSyntheticBinaryBoxStl(10, 20, 30, "RWC Test Box 10x20x30");
const parsedBox = api.parseStl(boxBuf);
assert.equal(parsedBox.format, "binary");
assert.equal(parsedBox.triangleCount, 12);
assert.equal(parsedBox.vertexCount, 36);
assert.equal(parsedBox.triangles.length, 12 * 9);
assert.equal(parsedBox.boundsMm.x, 10);
assert.equal(parsedBox.boundsMm.y, 20);
assert.equal(parsedBox.boundsMm.z, 30);
assert.deepEqual(parsedBox.boundsMm.min, [0, 0, 0]);
assert.deepEqual(parsedBox.boundsMm.max, [10, 20, 30]);
assert.deepEqual(parsedBox.centroid, [5, 10, 15]);
assert.equal(parsedBox.featureEdges.length, 12 * 6, "a box must have exactly 12 sharp CAD crease edges (0 flat diagonals)");

// Binary STL starting with "solid " must STILL parse as binary!
const solidTrapBuf = buildSyntheticBinaryBoxStl(12.5, 8.25, 4.5, "solid tricky_binary_header");
const parsedTrap = api.parseStl(solidTrapBuf.buffer.slice(solidTrapBuf.byteOffset, solidTrapBuf.byteOffset + solidTrapBuf.byteLength));
assert.equal(parsedTrap.format, "binary", "binary STL starting with 'solid ' must parse as binary");
assert.equal(parsedTrap.boundsMm.x, 12.5);
assert.equal(parsedTrap.boundsMm.y, 8.25);
assert.equal(parsedTrap.boundsMm.z, 4.5);

// -----------------------------------------------------------------------------
// 3. ASCII STL Parsing (including scientific notation & CRLF)
// -----------------------------------------------------------------------------

const asciiStl = [
  "solid rwc_ascii_wedge",
  "  facet normal 0.0 0.0 -1.0",
  "    outer loop",
  "      vertex -5.0e+0 -2.5 0.0",
  "      vertex 1.5e+1 -2.5 0.0",
  "      vertex 1.5e+1 7.5 0.0",
  "    endloop",
  "  endfacet",
  "  facet normal 0 0 1",
  "    outer loop",
  "      vertex -5.0 -2.5 1.2e+1",
  "      vertex 15.0 7.5 12.0",
  "      vertex -5.0 7.5 12.0",
  "    endloop",
  "  endfacet",
  "endsolid rwc_ascii_wedge",
].join("\r\n");

const parsedAscii = api.parseStl(Buffer.from(asciiStl, "utf8"));
assert.equal(parsedAscii.format, "ascii");
assert.equal(parsedAscii.header, "rwc_ascii_wedge");
assert.equal(parsedAscii.triangleCount, 2);
assert.equal(parsedAscii.vertexCount, 6);
assert.equal(parsedAscii.boundsMm.x, 20);
assert.equal(parsedAscii.boundsMm.y, 10);
assert.equal(parsedAscii.boundsMm.z, 12);
assert.deepEqual(parsedAscii.boundsMm.min, [-5, -2.5, 0]);
assert.deepEqual(parsedAscii.boundsMm.max, [15, 7.5, 12]);
assert.deepEqual(parsedAscii.centroid, [5, 2.5, 6]);

// Malformed STL rejection
assert.throws(() => api.parseStl(Buffer.from("not an stl", "utf8")), /too small|neither valid binary/i);
assert.throws(() => api.parseStl(boxBuf.subarray(0, 120)), /Truncated|neither valid binary/i);

// -----------------------------------------------------------------------------
// 4. Real Compiled Node-0 Enclosure STL & Organ-Compiler Reference STLs
// -----------------------------------------------------------------------------

const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "rwc-stl-test-"));
try {
  const compiler = path.join(REPO_ROOT, "hardware", "node-0", "compile_node0_enclosure.py");
  const reportRaw = execFileSync("python3", ["-B", compiler, "--out-dir", tmpDir], { encoding: "utf8" });
  const report = JSON.parse(reportRaw);
  assert.equal(report.ok, true);

  const node0StlPath = path.join(tmpDir, "rwc_node0_enclosure.stl");
  const node0Bytes = fs.readFileSync(node0StlPath);
  const node0Mesh = api.parseStl(node0Bytes);

  assert.equal(node0Mesh.format, "binary");
  assert.equal(node0Mesh.triangleCount, report.mesh.triangle_count);
  assert.equal(node0Mesh.vertexCount, report.mesh.triangle_count * 3);
  assert.ok(Math.abs(node0Mesh.boundsMm.x - 64.0) < 0.01, `expected X=64.0mm, got ${node0Mesh.boundsMm.x}`);
  assert.ok(Math.abs(node0Mesh.boundsMm.y - 46.0) < 0.01, `expected Y=46.0mm, got ${node0Mesh.boundsMm.y}`);
  assert.ok(Math.abs(node0Mesh.boundsMm.z - 28.0) < 0.01, `expected Z=28.0mm, got ${node0Mesh.boundsMm.z}`);
  assert.deepEqual(node0Mesh.centroid, [32, 23, 14]);
  assert.ok(node0Mesh.featureEdges.length > 0, "node0 enclosure must produce sharp CAD feature edges");

  // Also test organ-compiler dovetail dock & fit coupon if present
  const dockPath = path.join(REPO_ROOT, "hardware", "organ-compiler", "stl", "so101_wrist_dock.stl");
  if (fs.existsSync(dockPath)) {
    const dockMesh = api.parseStl(fs.readFileSync(dockPath));
    assert.equal(dockMesh.format, "binary");
    assert.ok(dockMesh.triangleCount > 1000);
    assert.ok(Math.abs(dockMesh.boundsMm.x - 36.5) < 0.2);
    assert.ok(Math.abs(dockMesh.boundsMm.z - 10.2) < 0.2);
  }

  // ---------------------------------------------------------------------------
  // 5. Auto-Decimation Gate (> 30k triangles only)
  // ---------------------------------------------------------------------------
  const noDec = api.decimateMesh(node0Mesh);
  assert.equal(noDec.decimated, false);
  assert.equal(noDec.triangleCount, node0Mesh.triangleCount);

  const syntheticLarge = {
    triangles: new Float32Array(35000 * 9),
    normals: new Float32Array(35000 * 3),
    triangleCount: 35000,
  };
  const decLarge = api.decimateMesh(syntheticLarge);
  assert.equal(decLarge.decimated, true);
  assert.equal(decLarge.triangleCount, api.MAX_INTERACTIVE_TRIANGLES);
  assert.equal(decLarge.triangles.length, api.MAX_INTERACTIVE_TRIANGLES * 9);

  // ---------------------------------------------------------------------------
  // 6. Camera Basis Orthonormality & Perspective Projection Math
  // ---------------------------------------------------------------------------
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross = (a, b) => [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];

  for (const preset of Object.values(api.VIEW_PRESETS)) {
    const b = api.createCameraBasis(preset.yaw, preset.pitch);
    assert.ok(Math.abs(dot(b.right, b.right) - 1) < 1e-6);
    assert.ok(Math.abs(dot(b.up, b.up) - 1) < 1e-6);
    assert.ok(Math.abs(dot(b.camDir, b.camDir) - 1) < 1e-6);
    assert.ok(Math.abs(dot(b.right, b.up)) < 1e-6);
    assert.ok(Math.abs(dot(b.right, b.camDir)) < 1e-6);
    assert.ok(Math.abs(dot(b.up, b.camDir)) < 1e-6);
    const rxu = cross(b.right, b.up);
    assert.ok(Math.hypot(rxu[0] - b.camDir[0], rxu[1] - b.camDir[1], rxu[2] - b.camDir[2]) < 1e-6, `right-handed basis failed for ${preset.id}`);
  }

  // Front view: centroid -> center, +X goes right, +Z goes up (smaller sy)
  const frontCam = api.createCameraState(node0Mesh, 640, 400, { yaw: 0, pitch: 0, zoom: 1.0 });
  const pC = api.projectPoint(32, 23, 14, frontCam);
  assert.equal(pC.visible, true);
  assert.ok(Math.abs(pC.sx - 320) < 1e-4);
  assert.ok(Math.abs(pC.sy - 200) < 1e-4);
  const pPlusX = api.projectPoint(64, 23, 14, frontCam);
  const pPlusZ = api.projectPoint(32, 23, 28, frontCam);
  assert.ok(pPlusX.sx > pC.sx, "+X must project to the right in Front view");
  assert.ok(pPlusZ.sy < pC.sy, "+Z must project upward in Front view");

  // Zoom increases projected span
  const zoomedCam = api.createCameraState(node0Mesh, 640, 400, { yaw: 0, pitch: 0, zoom: 2.0 });
  const pPlusXZoom = api.projectPoint(64, 23, 14, zoomedCam);
  assert.ok(pPlusXZoom.sx - 320 > (pPlusX.sx - 320) * 1.8, "2x zoom must expand screen projection");

  // Top view: +X goes right, +Y goes up (smaller sy)
  const topCam = api.createCameraState(node0Mesh, 640, 400, { yaw: 0, pitch: api.VIEW_PRESETS.top.pitch, zoom: 1.0 });
  const pTopY = api.projectPoint(32, 46, 14, topCam);
  assert.ok(pTopY.sy < 200, "+Y must project upward in Top view");

  // ---------------------------------------------------------------------------
  // 6b. Per-Triangle Sharp-Edge Mask (Solid-Mode Occlusion) & Zero-Overlap Pills
  // ---------------------------------------------------------------------------
  assert.equal(parsedBox.triSharpMask.length, 12, "box triSharpMask length must equal triangleCount");
  for (let i = 0; i < 12; i++) {
    const m = parsedBox.triSharpMask[i];
    const bits = ((m & 1) ? 1 : 0) + ((m & 2) ? 1 : 0) + ((m & 4) ? 1 : 0);
    assert.equal(bits, 2, `cube triangle ${i} must have exactly 2 sharp boundary edges and 1 flat diagonal (got mask ${m})`);
  }
  assert.equal(node0Mesh.triSharpMask.length, node0Mesh.triangleCount);

  // Verify X/Y/Z dimension pills NEVER overlap across 72 orbit angles (default Iso + full 360°)
  const testAngles = [
    [api.VIEW_PRESETS.iso.yaw, api.VIEW_PRESETS.iso.pitch],
    [api.VIEW_PRESETS.front.yaw, api.VIEW_PRESETS.front.pitch],
    [api.VIEW_PRESETS.top.yaw, api.VIEW_PRESETS.top.pitch],
    [api.VIEW_PRESETS.right.yaw, api.VIEW_PRESETS.right.pitch],
  ];
  for (let yi = 0; yi < 24; yi++) {
    const yaw = (yi / 24) * Math.PI * 2;
    for (const pitch of [-0.45, 0.35, 0.72]) {
      testAngles.push([yaw, pitch]);
    }
  }
  for (const [yaw, pitch] of testAngles) {
    const cam800 = api.createCameraState(node0Mesh, 800, 410, { yaw, pitch, zoom: 1.0 });
    const callouts = api.computeDimensionCallouts(node0Mesh, cam800);
    const shown = callouts.pills.filter(p => p.showPill);
    for (let a = 0; a < shown.length; a++) {
      for (let b = a + 1; b < shown.length; b++) {
        const pa = shown[a];
        const pb = shown[b];
        const overlapX = (pa.w + pb.w) * 0.5 - Math.abs(pa.x - pb.x);
        const overlapY = (pa.h + pb.h) * 0.5 - Math.abs(pa.y - pb.y);
        assert.ok(
          overlapX <= 0 || overlapY <= 0,
          `Dimension pills ${pa.axis} and ${pb.axis} overlapped at yaw=${yaw.toFixed(2)}, pitch=${pitch.toFixed(2)} (ovX=${overlapX.toFixed(1)}, ovY=${overlapY.toFixed(1)})`
        );
      }
    }
  }

  // ---------------------------------------------------------------------------
  // 7. Canvas Render Pipeline & Interactive Viewer Controller Verification
  // ---------------------------------------------------------------------------
  for (const mode of Object.keys(api.DISPLAY_MODES)) {
    for (const preset of Object.values(api.VIEW_PRESETS)) {
      const { canvas, stats } = createMockCanvas(640, 400);
      const res = api.renderStlFrame(canvas.getContext("2d"), node0Mesh, {
        width: 640,
        height: 400,
        yaw: preset.yaw,
        pitch: preset.pitch,
        zoom: 1.0,
        mode,
      });
      assert.ok(res.renderedTriangles > 50, `${mode}/${preset.id}: expected >50 rendered tris, got ${res.renderedTriangles}`);
      assert.ok(stats.fills > 50, `${mode}/${preset.id}: expected canvas fills`);
      assert.ok(stats.strokes > 10, `${mode}/${preset.id}: expected canvas strokes`);
      assert.equal(stats.nonFiniteCoords, 0, `${mode}/${preset.id}: zero NaN/Infinity canvas coordinates allowed`);
      assert.ok(stats.texts.includes("X") && stats.texts.includes("Y") && stats.texts.includes("Z"), "XYZ gizmo labels required");
      if (preset.id === "iso") {
        assert.ok(stats.texts.some(t => t.includes("64.0 mm")), "expected X 64.0 mm dimension callout");
        assert.ok(stats.texts.some(t => t.includes("46.0 mm")), "expected Y 46.0 mm dimension callout");
        assert.ok(stats.texts.some(t => t.includes("28.0 mm")), "expected Z 28.0 mm dimension callout");
      }
    }
  }

  // Interactive controller orbit + wheel zoom + mode switch + double-click reset + destroy
  const { canvas } = createMockCanvas(640, 400);
  const viewer = api.createStlViewer(canvas, { mesh: node0Mesh });
  const initialState = viewer.getState();
  assert.equal(initialState.mode, "solid");
  assert.equal(initialState.triangleCount, node0Mesh.triangleCount);
  assert.ok(initialState.renderedTriangles > 50);

  canvas.dispatch("pointerdown", { button: 0, clientX: 200, clientY: 200, pointerId: 1 });
  canvas.dispatch("pointermove", { clientX: 260, clientY: 170, pointerId: 1 });
  canvas.dispatch("pointerup", { pointerId: 1 });
  const orbited = viewer.getState();
  assert.notEqual(orbited.yaw, initialState.yaw, "pointer drag must change yaw");
  assert.notEqual(orbited.pitch, initialState.pitch, "pointer drag must change pitch");
  assert.equal(orbited.preset, "custom");

  canvas.dispatch("wheel", { deltaY: -100, preventDefault() {} });
  assert.ok(viewer.getState().zoom > initialState.zoom, "wheel up must zoom in");

  viewer.setDisplayMode("wireframe");
  assert.equal(viewer.getState().mode, "wireframe");
  viewer.setDisplayMode("xray");
  assert.equal(viewer.getState().mode, "xray");

  canvas.dispatch("dblclick", {});
  assert.equal(viewer.getState().preset, "iso");
  viewer.destroy();
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}

// -----------------------------------------------------------------------------
// 8. Plugin Backend Routes (/rwc/assets/stl-viewer-3d.js, /rwc/physical-artifacts*)
// -----------------------------------------------------------------------------

const pluginMod = await import(new URL("./rwc-harness-plugin/lib/index.js", import.meta.url).href);
assert.equal(pluginMod.RWC_ASSET_STL_VIEWER_3D_PATH, "/rwc/assets/stl-viewer-3d.js");
assert.equal(pluginMod.RWC_PHYSICAL_ARTIFACTS_PATH, "/rwc/physical-artifacts");
assert.equal(pluginMod.RWC_PHYSICAL_ARTIFACT_STL_PATH, "/rwc/physical-artifacts/stl");
assert.equal(pluginMod.RWC_ROUTER_ASSEMBLY_PATH, "/rwc/router/assembly");

const routes = new Map();
const disposers = [];
pluginMod.apply(
  {
    systemPrompt: { section() {} },
    inject(_deps, fn) {
      fn({
        webServer: {
          register(r) {
            routes.set(r.path, r);
            return () => {};
          },
        },
        effect(fn2) {
          const d = fn2();
          if (typeof d === "function") disposers.push(d);
        },
      });
    },
  },
  {}
);

async function invokeRoute(pathname, method, role, body) {
  const u = new URL(pathname, "http://127.0.0.1");
  const route = routes.get(u.pathname);
  assert.ok(route, `Missing route: ${u.pathname}`);
  let statusCode = 200;
  const headers = {};
  const chunks = [];
  const rawBuf = body !== undefined ? Buffer.from(JSON.stringify(body), "utf8") : Buffer.alloc(0);
  const req = Readable.from(body !== undefined ? [rawBuf] : []);
  req.method = method;
  req.url = pathname;
  req.headers = body !== undefined
    ? { "content-type": "application/json", "content-length": String(rawBuf.byteLength) }
    : {};
  const res = {
    get statusCode() { return statusCode; },
    set statusCode(v) { statusCode = v; },
    setHeader(k, v) { headers[k.toLowerCase()] = v; },
    end(chunk) {
      if (chunk !== undefined) chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
    },
  };
  await route.handler(req, res, { principal: { kind: role } });
  return { statusCode, headers, buf: Buffer.concat(chunks) };
}

try {
  // Asset served to all authorized roles (public_status scope)
  for (const role of ["owner", "operator", "viewer"]) {
    const assetRes = await invokeRoute("/rwc/assets/stl-viewer-3d.js", "GET", role);
    assert.equal(assetRes.statusCode, 200);
    assert.match(assetRes.headers["content-type"], /application\/javascript/);
    assert.ok(assetRes.buf.toString("utf8").includes("__RWC_STL_VIEWER_3D__"));
  }

  // Physical artifacts catalog: owner + operator OK, viewer -> 403
  assert.equal((await invokeRoute("/rwc/physical-artifacts", "GET", "viewer")).statusCode, 403);
  const catRes = await invokeRoute("/rwc/physical-artifacts", "GET", "operator");
  assert.equal(catRes.statusCode, 200);
  const catalog = JSON.parse(catRes.buf.toString("utf8"));
  assert.equal(catalog.ok, true);
  assert.equal(catalog.schema, "rwap.catalog.v1");
  assert.ok(Array.isArray(catalog.artifacts) && catalog.artifacts.length >= 1);

  const node0Meta = catalog.artifacts.find(a => a.artifact_id === "node0_enclosure");
  assert.ok(node0Meta, "node0_enclosure must be present in /rwc/physical-artifacts");
  assert.equal(node0Meta.schema, "rwap.physical_artifact.v1");
  assert.equal(node0Meta.representation_class, "physical_truth");
  assert.equal(node0Meta.is_non_physical_metaphor, false);
  assert.equal(node0Meta.truth_layer, "stl_3d_cad");
  assert.equal(node0Meta.verification_state, "DESIGN_CAD");
  assert.match(node0Meta.sha256, /^[0-9a-f]{64}$/);
  assert.deepEqual(node0Meta.bounds_mm, [64, 46, 28]);

  // Raw STL route: viewer -> 403, traversal/unknown -> 400, owner/operator -> 200 model/stl + exact SHA-256
  assert.equal((await invokeRoute("/rwc/physical-artifacts/stl?id=node0_enclosure", "GET", "viewer")).statusCode, 403);
  assert.equal((await invokeRoute("/rwc/physical-artifacts/stl?id=../etc/passwd", "GET", "owner")).statusCode, 400);
  assert.equal((await invokeRoute("/rwc/physical-artifacts/stl?id=unknown_part", "GET", "owner")).statusCode, 400);

  const rawNode0 = await invokeRoute("/rwc/physical-artifacts/stl?id=node0_enclosure", "GET", "operator");
  assert.equal(rawNode0.statusCode, 200);
  assert.equal(rawNode0.headers["content-type"], "model/stl");
  const digest = createHash("sha256").update(rawNode0.buf).digest("hex");
  assert.equal(digest, node0Meta.sha256);
  assert.equal(rawNode0.headers["x-rwc-sha256"], node0Meta.sha256);
  const parsedFromHttp = api.parseStl(rawNode0.buf);
  assert.equal(parsedFromHttp.triangleCount, node0Meta.triangle_count);
  assert.equal(parsedFromHttp.boundsMm.x, 64);

  // RWC Industrial Node-1 3D STL catalog + binary fetch + parse verification
  const expectedNode1Stls = [
    ["node1_chassis_base", "Node-1 工业导轨底座", "node1_chassis_base.stl"],
    ["node1_top_cover", "Node-1 喷塑金属上盖", "node1_top_cover.stl"],
    ["node1_din_rail_clip", "Node-1 35mm DIN 导轨卡扣", "node1_din_rail_clip.stl"],
    ["node1_minipcie_carrier_mock", "Node-1 Mini-PCIe 器官子板装配体", "node1_minipcie_carrier_mock.stl"],
  ];
  for (const [n1Id, n1Zh, n1File] of expectedNode1Stls) {
    const n1Meta = catalog.artifacts.find(a => a.artifact_id === n1Id);
    assert.ok(n1Meta, `${n1Id} must be present in /rwc/physical-artifacts`);
    assert.equal(n1Meta.machine_group, "node-1");
    assert.equal(n1Meta.display_name_zh, n1Zh);
    assert.equal(n1Meta.filename, n1File);
    assert.equal(n1Meta.watertight, true);
    assert.match(n1Meta.sha256, /^[0-9a-f]{64}$/);
    const rawN1 = await invokeRoute(`/rwc/physical-artifacts/stl?id=${encodeURIComponent(n1Id)}`, "GET", "operator");
    assert.equal(rawN1.statusCode, 200);
    assert.equal(rawN1.headers["content-type"], "model/stl");
    assert.equal(createHash("sha256").update(rawN1.buf).digest("hex"), n1Meta.sha256);
    const parsedN1 = api.parseStl(rawN1.buf);
    assert.equal(parsedN1.format, "binary");
    assert.equal(parsedN1.triangleCount, n1Meta.triangle_count);
    assert.ok(parsedN1.boundsMm.x > 0 && parsedN1.boundsMm.y > 0 && parsedN1.boundsMm.z > 0);
  }
  assert.equal((await invokeRoute("/rwc/physical-artifacts/stl?id=node1_chassis_base/../../etc/passwd", "GET", "owner")).statusCode, 400);

  // RWC Industrial Node-1 2D Board / Panel SVG views + path traversal rejection
  assert.ok(Array.isArray(catalog.pcb_boards));
  const node1Board = catalog.pcb_boards.find(b => b.id === "node1");
  assert.ok(node1Board, "node1 must be present in pcb_boards");
  assert.equal(node1Board.machine_group, "node-1");
  assert.deepEqual(
    node1Board.views.map(v => v.id),
    ["floorplan", "front_panel", "rear_panel"]
  );
  assert.equal((await invokeRoute("/rwc/fab/pcb-svg?board=node1&side=floorplan", "GET", "viewer")).statusCode, 403);
  assert.equal((await invokeRoute("/rwc/fab/pcb-svg?board=../etc/passwd&side=top", "GET", "owner")).statusCode, 400);
  assert.equal((await invokeRoute("/rwc/fab/pcb-svg?board=node1&side=../etc/passwd", "GET", "owner")).statusCode, 400);
  assert.equal((await invokeRoute("/rwc/fab/pcb-svg?board=node1&side=../../README.md", "GET", "owner")).statusCode, 400);
  for (const [viewId, expectedFile] of [
    ["floorplan", "node1_floorplan.svg"],
    ["front_panel", "front_panel_cutouts.svg"],
    ["rear_panel", "rear_panel_cutouts.svg"],
  ]) {
    const svgRes = await invokeRoute(`/rwc/fab/pcb-svg?board=node1&side=${viewId}`, "GET", "operator");
    assert.equal(svgRes.statusCode, 200);
    assert.match(svgRes.headers["content-type"], /image\/svg\+xml/i);
    assert.equal(svgRes.headers["content-security-policy"], "default-src 'none'; sandbox");
    assert.ok(svgRes.buf.toString("utf8").includes("<svg"));
    const jsonRes = await invokeRoute(`/rwc/fab/pcb-svg?board=node1&side=${viewId}&format=json`, "GET", "operator");
    assert.equal(jsonRes.statusCode, 200);
    const metaJson = JSON.parse(jsonRes.buf.toString("utf8"));
    assert.equal(metaJson.ok, true);
    assert.equal(metaJson.board, "node1");
    assert.equal(metaJson.side, viewId);
    assert.equal(metaJson.filename, expectedFile);
    assert.equal(metaJson.sha256, svgRes.headers["x-rwc-sha256"]);
  }

  // Assembly route fails closed (403) for non-owner, and returns live Node-0 assembly plan for owner
  assert.equal((await invokeRoute("/rwc/router/assembly", "POST", "operator", { preset: "node0_full_kit" })).statusCode, 403);
  assert.equal((await invokeRoute("/rwc/router/assembly", "POST", "viewer", { preset: "node0_full_kit" })).statusCode, 403);
  const asmRes = await invokeRoute("/rwc/router/assembly", "POST", "owner", { preset: "node0_full_kit", strategy: "balanced" });
  assert.equal(asmRes.statusCode, 200);
  const asmJson = JSON.parse(asmRes.buf.toString("utf8"));
  assert.equal(asmJson.ok, true);
  assert.equal(asmJson.schema, "rwrp.assembly_plan.v1");
  assert.equal(asmJson.assembly_id, "node0_full_kit");
  assert.ok(Array.isArray(asmJson.parts) && asmJson.parts.length >= 4);
  assert.ok(Number(asmJson.critical_path_lead_days) > 0);
  assert.ok(parseFloat(asmJson.consolidation_savings_usd) > 0);
} finally {
  for (const d of disposers) d();
}

console.log("PASS: test_stl_viewer_3d.mjs — binary/ASCII STL parsing, real Node-0 64x46x28mm mesh, camera projection, canvas 3D pipeline & HTTP routes verified.");
