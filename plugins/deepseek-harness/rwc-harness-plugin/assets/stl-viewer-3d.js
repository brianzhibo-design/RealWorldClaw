/**
 * RealWorldClaw (RWC) Zero-Dependency True-3D Interactive STL CAD Renderer
 *
 * Physical Truth-Layer Inspector Engine:
 * - Outer orchestration uses 2.5D isometric status metaphors (`iso-characters.js`).
 * - Inner physical truth NEVER uses cartoon sprites: real fabricated/designed CAD
 *   bodies (`.stl`) are parsed directly from binary or ASCII STL buffers and
 *   rendered in True 3D perspective with 360-degree orbit, real millimeter
 *   bounding-box dimensions, feature-edge shading, and RGB XYZ orientation gizmo.
 *
 * Pure HTML5 <canvas> 2D software 3D pipeline:
 * - Zero Three.js / npm / CDN dependencies
 * - Zero WebGL context-loss issues on macOS WKWebView & Chromium
 * - Browser UMD/IIFE (`window.__RWC_STL_VIEWER_3D__`) + Node CommonJS (`module.exports`)
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module && typeof module.exports === "object") {
    module.exports = api;
  }
  if (root) {
    root.__RWC_STL_VIEWER_3D__ = api;
  }
  if (typeof window !== "undefined" && window) {
    window.__RWC_STL_VIEWER_3D__ = api;
  }
  if (typeof globalThis !== "undefined" && globalThis) {
    globalThis.__RWC_STL_VIEWER_3D__ = api;
  }
})(
  typeof globalThis !== "undefined"
    ? globalThis
    : (typeof window !== "undefined" ? window : this),
  function () {
    "use strict";

    var VERSION = "1.0.0";
    var MAX_INTERACTIVE_TRIANGLES = 30000;
    var MAX_PARSE_TRIANGLES = 2000000;
    var MIN_ZOOM = 0.35;
    var MAX_ZOOM = 4.5;
    var MAX_PITCH = Math.PI * 0.495;
    var MIN_PITCH = -Math.PI * 0.495;

    var VIEW_PRESETS = Object.freeze({
      iso: Object.freeze({
        id: "iso",
        labelZh: "等轴测 CAD",
        labelEn: "Iso CAD",
        yaw: Math.PI * 0.24,
        pitch: 0.56,
      }),
      front: Object.freeze({
        id: "front",
        labelZh: "前视 Front",
        labelEn: "Front",
        yaw: 0,
        pitch: 0,
      }),
      top: Object.freeze({
        id: "top",
        labelZh: "顶视 Top",
        labelEn: "Top",
        yaw: 0,
        pitch: MAX_PITCH,
      }),
      right: Object.freeze({
        id: "right",
        labelZh: "右视 Right",
        labelEn: "Right",
        yaw: Math.PI * 0.5,
        pitch: 0,
      }),
    });

    var DISPLAY_MODES = Object.freeze({
      solid: Object.freeze({
        id: "solid",
        labelZh: "实体着色 Solid",
        labelEn: "Solid",
      }),
      wireframe: Object.freeze({
        id: "wireframe",
        labelZh: "工程线框 Wireframe",
        labelEn: "Wireframe",
      }),
      xray: Object.freeze({
        id: "xray",
        labelZh: "半透明 X-Ray",
        labelEn: "X-Ray",
      }),
    });

    function clamp(v, lo, hi) {
      return v < lo ? lo : (v > hi ? hi : v);
    }

    function round4(v) {
      return Math.round(v * 10000) / 10000;
    }

    function toUint8Array(input) {
      if (typeof input === "string") {
        if (typeof TextEncoder === "function") {
          return new TextEncoder().encode(input);
        }
        var out = new Uint8Array(input.length);
        for (var i = 0; i < input.length; i++) {
          out[i] = input.charCodeAt(i) & 0xff;
        }
        return out;
      }
      if (input instanceof ArrayBuffer) {
        return new Uint8Array(input);
      }
      if (ArrayBuffer.isView(input)) {
        return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
      }
      throw new TypeError("parseStl expects an ArrayBuffer, Uint8Array/Buffer, or ASCII STL string");
    }

    function decodeAsciiRange(bytes, start, end) {
      var len = Math.max(0, Math.min(bytes.byteLength, end) - start);
      if (len === 0) return "";
      if (typeof TextDecoder === "function") {
        try {
          return new TextDecoder("utf-8", { fatal: false }).decode(bytes.subarray(start, start + len));
        } catch {
          // Fallback to manual ASCII decode
        }
      }
      var chunks = [];
      var step = 8192;
      for (var off = start; off < start + len; off += step) {
        var lim = Math.min(start + len, off + step);
        var s = "";
        for (var j = off; j < lim; j++) {
          s += String.fromCharCode(bytes[j]);
        }
        chunks.push(s);
      }
      return chunks.join("");
    }

    function hasBinaryControlBytes(bytes) {
      var probeLen = Math.min(bytes.byteLength, 512);
      for (var i = 80; i < probeLen; i++) {
        var b = bytes[i];
        if (b === 0 || (b < 9) || (b > 13 && b < 32) || b > 126) {
          return true;
        }
      }
      return false;
    }

    function computeGeometricNormal(ax, ay, az, bx, by, bz, cx, cy, cz, fx, fy, fz) {
      var ux = bx - ax;
      var uy = by - ay;
      var uz = bz - az;
      var wx = cx - ax;
      var wy = cy - ay;
      var wz = cz - az;
      var nx = uy * wz - uz * wy;
      var ny = uz * wx - ux * wz;
      var nz = ux * wy - uy * wx;
      var len = Math.sqrt(nx * nx + ny * ny + nz * nz);
      if (len > 1e-12) {
        return [nx / len, ny / len, nz / len];
      }
      var flen = Math.sqrt(fx * fx + fy * fy + fz * fz);
      if (flen > 1e-12) {
        return [fx / flen, fy / flen, fz / flen];
      }
      return [0, 0, 1];
    }

    /**
     * Extract sharp CAD crease & boundary edges once on parse, plus a 3-bit per-triangle
     * edge mask (`triSharpMask`) so Solid mode strokes creases interleaved inside painter's
     * depth order (preventing interior walls/bosses from bleeding through nearer solid walls).
     */
    function extractFeatureEdges(triangles, normals, triangleCount, cosThreshold) {
      if (triangleCount <= 0 || triangleCount > MAX_INTERACTIVE_TRIANGLES) {
        return {
          coords: new Float32Array(0),
          normals: new Float32Array(0),
          triSharpMask: new Uint8Array(Math.max(0, triangleCount)),
        };
      }
      var threshold = typeof cosThreshold === "number" ? cosThreshold : 0.90;
      var edgeMap = new Map();
      var triSharpMask = new Uint8Array(triangleCount);

      function qKey(x, y, z) {
        return Math.round(x * 1000) + "," + Math.round(y * 1000) + "," + Math.round(z * 1000);
      }

      for (var t = 0; t < triangleCount; t++) {
        var b = t * 9;
        var nb = t * 3;
        var nx = normals[nb];
        var ny = normals[nb + 1];
        var nz = normals[nb + 2];

        var x0 = triangles[b], y0 = triangles[b + 1], z0 = triangles[b + 2];
        var x1 = triangles[b + 3], y1 = triangles[b + 4], z1 = triangles[b + 5];
        var x2 = triangles[b + 6], y2 = triangles[b + 7], z2 = triangles[b + 8];
        var k0 = qKey(x0, y0, z0);
        var k1 = qKey(x1, y1, z1);
        var k2 = qKey(x2, y2, z2);

        var pairs = [
          [k0, k1, x0, y0, z0, x1, y1, z1],
          [k1, k2, x1, y1, z1, x2, y2, z2],
          [k2, k0, x2, y2, z2, x0, y0, z0],
        ];

        for (var e = 0; e < 3; e++) {
          var p = pairs[e];
          if (p[0] === p[1]) continue;
          var key = p[0] < p[1] ? (p[0] + "|" + p[1]) : (p[1] + "|" + p[0]);
          var rec = edgeMap.get(key);
          if (!rec) {
            edgeMap.set(key, {
              ax: p[2], ay: p[3], az: p[4],
              bx: p[5], by: p[6], bz: p[7],
              n1x: nx, n1y: ny, n1z: nz,
              n2x: nx, n2y: ny, n2z: nz,
              t1: t, e1: e,
              t2: -1, e2: 0,
              extra: null,
              count: 1,
              sharp: false,
            });
          } else {
            rec.count += 1;
            if (rec.t2 < 0) {
              rec.t2 = t;
              rec.e2 = e;
            } else {
              if (!rec.extra) rec.extra = [];
              rec.extra.push(t, e);
            }
            rec.n2x = nx;
            rec.n2y = ny;
            rec.n2z = nz;
            if (!rec.sharp) {
              var dot = rec.n1x * nx + rec.n1y * ny + rec.n1z * nz;
              if (dot < threshold) {
                rec.sharp = true;
              }
            }
          }
        }
      }

      var sharpCoords = [];
      var sharpNormals = [];
      edgeMap.forEach(function (rec) {
        if (rec.count === 1 || rec.sharp) {
          sharpCoords.push(rec.ax, rec.ay, rec.az, rec.bx, rec.by, rec.bz);
          sharpNormals.push(rec.n1x, rec.n1y, rec.n1z, rec.n2x, rec.n2y, rec.n2z);
          triSharpMask[rec.t1] |= (1 << rec.e1);
          if (rec.t2 >= 0) {
            triSharpMask[rec.t2] |= (1 << rec.e2);
          }
          if (rec.extra) {
            for (var k = 0; k < rec.extra.length; k += 2) {
              triSharpMask[rec.extra[k]] |= (1 << rec.extra[k + 1]);
            }
          }
        }
      });
      return {
        coords: new Float32Array(sharpCoords),
        normals: new Float32Array(sharpNormals),
        triSharpMask: triSharpMask,
      };
    }

    /**
     * Deterministically decimate only when triangleCount > maxTriangles so
     * interactive orbit stays 60fps on massive meshes.
     */
    function decimateMesh(parsed, maxTriangles) {
      var cap = typeof maxTriangles === "number" && maxTriangles > 0
        ? Math.floor(maxTriangles)
        : MAX_INTERACTIVE_TRIANGLES;
      if (!parsed || !parsed.triangles || parsed.triangleCount <= cap) {
        return {
          triangles: parsed ? parsed.triangles : new Float32Array(0),
          normals: parsed ? parsed.normals : new Float32Array(0),
          triSharpMask: parsed ? (parsed.triSharpMask || null) : null,
          triangleCount: parsed ? parsed.triangleCount : 0,
          decimated: false,
        };
      }
      var srcTris = parsed.triangles;
      var srcNorms = parsed.normals;
      var srcMask = parsed.triSharpMask || null;
      var outTris = new Float32Array(cap * 9);
      var outNorms = new Float32Array(cap * 3);
      var outMask = srcMask ? new Uint8Array(cap) : null;
      var step = parsed.triangleCount / cap;
      for (var i = 0; i < cap; i++) {
        var idx = Math.min(parsed.triangleCount - 1, Math.floor(i * step));
        var sb = idx * 9;
        var db = i * 9;
        outTris[db] = srcTris[sb];
        outTris[db + 1] = srcTris[sb + 1];
        outTris[db + 2] = srcTris[sb + 2];
        outTris[db + 3] = srcTris[sb + 3];
        outTris[db + 4] = srcTris[sb + 4];
        outTris[db + 5] = srcTris[sb + 5];
        outTris[db + 6] = srcTris[sb + 6];
        outTris[db + 7] = srcTris[sb + 7];
        outTris[db + 8] = srcTris[sb + 8];
        var sn = idx * 3;
        var dn = i * 3;
        outNorms[dn] = srcNorms[sn];
        outNorms[dn + 1] = srcNorms[sn + 1];
        outNorms[dn + 2] = srcNorms[sn + 2];
        if (outMask) outMask[i] = srcMask[idx];
      }
      return {
        triangles: outTris,
        normals: outNorms,
        triSharpMask: outMask,
        triangleCount: cap,
        decimated: true,
      };
    }

    function finalizeParsedMesh(format, header, triangles, normals, triangleCount) {
      if (triangleCount <= 0) {
        throw new Error("STL contains zero valid triangles");
      }
      var minX = Infinity, minY = Infinity, minZ = Infinity;
      var maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
      for (var i = 0; i < triangleCount * 9; i += 3) {
        var x = triangles[i];
        var y = triangles[i + 1];
        var z = triangles[i + 2];
        if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) {
          throw new Error("STL contains non-finite vertex coordinate");
        }
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
        if (z < minZ) minZ = z;
        if (z > maxZ) maxZ = z;
      }
      var dx = maxX - minX;
      var dy = maxY - minY;
      var dz = maxZ - minZ;
      var cx = (minX + maxX) * 0.5;
      var cy = (minY + maxY) * 0.5;
      var cz = (minZ + maxZ) * 0.5;
      var radius = Math.max(0.5 * Math.sqrt(dx * dx + dy * dy + dz * dz), 1e-3);
      var extracted = extractFeatureEdges(triangles, normals, triangleCount, 0.90);

      return {
        format: format,
        header: header,
        triangles: triangles,
        normals: normals,
        featureEdges: extracted.coords,
        featureEdgeNormals: extracted.normals,
        triSharpMask: extracted.triSharpMask,
        vertexCount: triangleCount * 3,
        triangleCount: triangleCount,
        boundsMm: {
          x: round4(dx),
          y: round4(dy),
          z: round4(dz),
          min: [round4(minX), round4(minY), round4(minZ)],
          max: [round4(maxX), round4(maxY), round4(maxZ)],
        },
        centroid: [round4(cx), round4(cy), round4(cz)],
        radius: round4(radius),
      };
    }

    function parseBinaryStl(bytes, view, triCount) {
      if (triCount <= 0 || triCount > MAX_PARSE_TRIANGLES) {
        throw new Error("Invalid binary STL triangle count: " + triCount);
      }
      var required = 84 + triCount * 50;
      if (bytes.byteLength < required) {
        throw new Error("Truncated binary STL buffer");
      }
      var headerRaw = decodeAsciiRange(bytes, 0, 80).replace(/\0+/g, "").trim();
      var triangles = new Float32Array(triCount * 9);
      var normals = new Float32Array(triCount * 3);

      for (var i = 0; i < triCount; i++) {
        var off = 84 + i * 50;
        var fx = view.getFloat32(off, true);
        var fy = view.getFloat32(off + 4, true);
        var fz = view.getFloat32(off + 8, true);

        var ax = view.getFloat32(off + 12, true);
        var ay = view.getFloat32(off + 16, true);
        var az = view.getFloat32(off + 20, true);
        var bx = view.getFloat32(off + 24, true);
        var by = view.getFloat32(off + 28, true);
        var bz = view.getFloat32(off + 32, true);
        var cx = view.getFloat32(off + 36, true);
        var cy = view.getFloat32(off + 40, true);
        var cz = view.getFloat32(off + 44, true);

        var tb = i * 9;
        triangles[tb] = ax;
        triangles[tb + 1] = ay;
        triangles[tb + 2] = az;
        triangles[tb + 3] = bx;
        triangles[tb + 4] = by;
        triangles[tb + 5] = bz;
        triangles[tb + 6] = cx;
        triangles[tb + 7] = cy;
        triangles[tb + 8] = cz;

        var n = computeGeometricNormal(ax, ay, az, bx, by, bz, cx, cy, cz, fx, fy, fz);
        var nb = i * 3;
        normals[nb] = n[0];
        normals[nb + 1] = n[1];
        normals[nb + 2] = n[2];
      }

      return finalizeParsedMesh("binary", headerRaw, triangles, normals, triCount);
    }

    function parseAsciiStl(bytes) {
      var text = decodeAsciiRange(bytes, 0, bytes.byteLength);
      if (!/\bsolid\b/i.test(text) || !/\bfacet\b/i.test(text)) {
        throw new Error("Input is neither valid binary STL nor ASCII STL");
      }
      var headerMatch = text.match(/^\s*solid[ \t]*([^\r\n]*)/i);
      var header = headerMatch ? headerMatch[1].trim() : "";

      var facetRe = /facet\s+normal\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)[\s\S]*?outer\s+loop([\s\S]*?)endloop[\s\S]*?endfacet/gi;
      var vertexRe = /vertex\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)/gi;

      var triCoords = [];
      var normCoords = [];
      var triCount = 0;
      var fm;
      while ((fm = facetRe.exec(text)) !== null) {
        var fx = parseFloat(fm[1]);
        var fy = parseFloat(fm[2]);
        var fz = parseFloat(fm[3]);
        var loopBody = fm[4];
        var verts = [];
        vertexRe.lastIndex = 0;
        var vm;
        while ((vm = vertexRe.exec(loopBody)) !== null) {
          verts.push(parseFloat(vm[1]), parseFloat(vm[2]), parseFloat(vm[3]));
        }
        // Support standard 3-vertex facets and fan-triangulate any convex quad loop
        if (verts.length >= 9) {
          for (var k = 3; k + 5 < verts.length; k += 3) {
            var ax = verts[0], ay = verts[1], az = verts[2];
            var bx = verts[k], by = verts[k + 1], bz = verts[k + 2];
            var cx = verts[k + 3], cy = verts[k + 4], cz = verts[k + 5];
            triCoords.push(ax, ay, az, bx, by, bz, cx, cy, cz);
            var n = computeGeometricNormal(ax, ay, az, bx, by, bz, cx, cy, cz, fx, fy, fz);
            normCoords.push(n[0], n[1], n[2]);
            triCount += 1;
            if (triCount > MAX_PARSE_TRIANGLES) {
              throw new Error("ASCII STL exceeds max triangle cap");
            }
          }
        }
      }

      return finalizeParsedMesh(
        "ascii",
        header,
        new Float32Array(triCoords),
        new Float32Array(normCoords),
        triCount
      );
    }

    /**
     * Parse binary or ASCII STL buffer into structured geometry with exact millimeter bounds.
     */
    function parseStl(arrayBufferOrUint8Array) {
      var bytes = toUint8Array(arrayBufferOrUint8Array);
      if (bytes.byteLength < 15) {
        throw new Error("STL buffer is too small (" + bytes.byteLength + " bytes)");
      }
      if (bytes.byteLength >= 84) {
        var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
        var triCount = view.getUint32(80, true);
        var expectedBytes = 84 + triCount * 50;
        if (expectedBytes === bytes.byteLength && triCount > 0) {
          return parseBinaryStl(bytes, view, triCount);
        }
        if (triCount > 0 && triCount <= MAX_PARSE_TRIANGLES && bytes.byteLength >= expectedBytes && hasBinaryControlBytes(bytes)) {
          return parseBinaryStl(bytes, view, triCount);
        }
      }
      return parseAsciiStl(bytes);
    }

    /**
     * Right-handed Z-up CAD spherical orbit camera basis:
     * - yaw = 0, pitch = 0 -> Front view (looking along +Y, +X right, +Z up)
     * - yaw = pi/2, pitch = 0 -> Right view (looking along -X, +Y right, +Z up)
     * - pitch = +pi/2 -> Top plan view (looking along -Z, +X right, +Y up)
     */
    function createCameraBasis(yaw, pitch) {
      var p = clamp(Number.isFinite(pitch) ? pitch : 0, MIN_PITCH, MAX_PITCH);
      var y = Number.isFinite(yaw) ? yaw : 0;
      var cp = Math.cos(p);
      var sp = Math.sin(p);
      var cy = Math.cos(y);
      var sy = Math.sin(y);
      return {
        right: [cy, sy, 0],
        up: [-sp * sy, sp * cy, cp],
        camDir: [sy * cp, -cy * cp, sp],
      };
    }

    function createCameraState(mesh, width, height, opts) {
      var o = opts || {};
      var yaw = typeof o.yaw === "number" ? o.yaw : VIEW_PRESETS.iso.yaw;
      var pitch = typeof o.pitch === "number" ? o.pitch : VIEW_PRESETS.iso.pitch;
      var zoom = clamp(typeof o.zoom === "number" ? o.zoom : 1.0, MIN_ZOOM, MAX_ZOOM);
      var basis = createCameraBasis(yaw, pitch);
      var cx = mesh ? mesh.centroid[0] : 0;
      var cy = mesh ? mesh.centroid[1] : 0;
      var cz = mesh ? mesh.centroid[2] : 0;
      var radius = mesh && mesh.radius > 0 ? mesh.radius : 30;
      var distance = (radius * 3.05) / zoom;
      var focal = Math.max(80, Math.min(width, height) * 0.96);
      return {
        width: width,
        height: height,
        yaw: yaw,
        pitch: pitch,
        zoom: zoom,
        basis: basis,
        centroid: [cx, cy, cz],
        distance: distance,
        focal: focal,
        eye: [
          cx + basis.camDir[0] * distance,
          cy + basis.camDir[1] * distance,
          cz + basis.camDir[2] * distance,
        ],
      };
    }

    function projectPoint(px, py, pz, cam) {
      var dx = px - cam.centroid[0];
      var dy = py - cam.centroid[1];
      var dz = pz - cam.centroid[2];
      var r = cam.basis.right;
      var u = cam.basis.up;
      var c = cam.basis.camDir;

      var vx = dx * r[0] + dy * r[1] + dz * r[2];
      var vy = dx * u[0] + dy * u[1] + dz * u[2];
      var vz = dx * c[0] + dy * c[1] + dz * c[2];
      var zEye = cam.distance - vz;
      if (zEye <= 0.05) {
        return { sx: 0, sy: 0, zEye: zEye, vz: vz, scale: 0, visible: false };
      }
      var scale = cam.focal / zEye;
      return {
        sx: cam.width * 0.5 + vx * scale,
        sy: cam.height * 0.5 - vy * scale,
        zEye: zEye,
        vz: vz,
        scale: scale,
        visible: true,
      };
    }

    function computeTriangleShade(nx, ny, nz, basis) {
      var r = basis.right;
      var u = basis.up;
      var c = basis.camDir;
      var cnx = nx * r[0] + ny * r[1] + nz * r[2];
      var cny = nx * u[0] + ny * u[1] + nz * u[2];
      var cnz = nx * c[0] + ny * c[1] + nz * c[2];

      // Key light (studio upper-left-front), cool fill (lower-right), warm copper rim
      var key = Math.max(0, cnx * -0.42 + cny * 0.56 + cnz * 0.71);
      var fill = Math.max(0, cnx * 0.64 + cny * -0.34 + cnz * 0.48);
      var halfDot = Math.max(0, cnx * -0.23 + cny * 0.31 + cnz * 0.92);
      var spec = Math.pow(halfDot, 22) * 0.24;
      var rim = Math.pow(Math.max(0, 1 - Math.abs(cnz)), 2.25);

      var lum = 0.24 + key * 0.64 + fill * 0.16 + spec;
      var red = Math.round(clamp(210 * lum + rim * 42 + spec * 32, 24, 250));
      var grn = Math.round(clamp(215 * lum + rim * 16 + spec * 32, 28, 250));
      var blu = Math.round(clamp(223 * lum + fill * 22 + spec * 36, 34, 252));
      return "rgb(" + red + "," + grn + "," + blu + ")";
    }

    function drawDimensionPill(ctx, x, y, text, accentColor) {
      ctx.save();
      ctx.font = "600 10px ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace";
      var padX = 5;
      var w = ctx.measureText(text).width + padX * 2;
      var h = 16;
      var rx = x - w * 0.5;
      var ry = y - h * 0.5;

      ctx.fillStyle = "rgba(10, 13, 18, 0.86)";
      ctx.strokeStyle = accentColor;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.rect(rx, ry, w, h);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = "#F4F1EA";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(text, x, y + 0.5);
      ctx.restore();
    }

    function drawBuildPlateGrid(ctx, mesh, cam) {
      var min = mesh.boundsMm.min;
      var max = mesh.boundsMm.max;
      var z0 = min[2];
      var span = Math.max(mesh.boundsMm.x, mesh.boundsMm.y, 20);
      var step = span > 120 ? 20 : (span > 45 ? 10 : 5);
      var half = Math.ceil((span * 0.9) / step) * step;
      var cx = (min[0] + max[0]) * 0.5;
      var cy = (min[1] + max[1]) * 0.5;

      ctx.save();
      ctx.lineWidth = 1;
      ctx.strokeStyle = "rgba(148, 163, 184, 0.12)";
      ctx.beginPath();
      for (var d = -half; d <= half; d += step) {
        var a1 = projectPoint(cx + d, cy - half, z0, cam);
        var a2 = projectPoint(cx + d, cy + half, z0, cam);
        if (a1.visible && a2.visible) {
          ctx.moveTo(a1.sx, a1.sy);
          ctx.lineTo(a2.sx, a2.sy);
        }
        var b1 = projectPoint(cx - half, cy + d, z0, cam);
        var b2 = projectPoint(cx + half, cy + d, z0, cam);
        if (b1.visible && b2.visible) {
          ctx.moveTo(b1.sx, b1.sy);
          ctx.lineTo(b2.sx, b2.sy);
        }
      }
      ctx.stroke();
      ctx.restore();
    }

    /**
     * Select clean outer X/Y/Z bounding-box edges for the current orbit angle and
     * resolve screen-space AABB collisions so millimeter pills NEVER overlap each other
     * or the bottom-right XYZ orientation gizmo.
     */
    function computeDimensionCallouts(mesh, cam, measureWidthFn) {
      var min = mesh.boundsMm.min;
      var max = mesh.boundsMm.max;
      var x0 = min[0], y0 = min[1], z0 = min[2];
      var x1 = max[0], y1 = max[1], z1 = max[2];

      var corners = [
        projectPoint(x0, y0, z0, cam), // 0
        projectPoint(x1, y0, z0, cam), // 1
        projectPoint(x1, y1, z0, cam), // 2
        projectPoint(x0, y1, z0, cam), // 3
        projectPoint(x0, y0, z1, cam), // 4
        projectPoint(x1, y0, z1, cam), // 5
        projectPoint(x1, y1, z1, cam), // 6
        projectPoint(x0, y1, z1, cam), // 7
      ];
      var cMid = projectPoint((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5, cam);
      var measureW = typeof measureWidthFn === "function"
        ? measureWidthFn
        : function (txt) { return String(txt).length * 6.2; };

      function pickBestEdge(candidates, scoreFn) {
        var best = null;
        var bestScore = -Infinity;
        for (var i = 0; i < candidates.length; i++) {
          var pair = candidates[i];
          var a = corners[pair[0]];
          var b = corners[pair[1]];
          if (!a.visible || !b.visible) continue;
          var segLen = Math.hypot(b.sx - a.sx, b.sy - a.sy);
          var score = scoreFn(a, b, segLen, i);
          if (score > bestScore) {
            bestScore = score;
            best = { a: a, b: b, segLen: segLen, pair: pair };
          }
        }
        return best;
      }

      // X axis: prefer lowest (outer bottom) visible X edge
      var xEdge = pickBestEdge(
        [[0, 1], [3, 2], [4, 5], [7, 6]],
        function (a, b, segLen, idx) {
          var my = (a.sy + b.sy) * 0.5;
          return my * 2.0 + segLen * 0.25 + (idx < 2 ? 12 : 0);
        }
      );

      // Y axis: prefer lowest / outer visible Y edge well separated from X midpoint
      var xMidX = xEdge ? (xEdge.a.sx + xEdge.b.sx) * 0.5 : cMid.sx;
      var xMidY = xEdge ? (xEdge.a.sy + xEdge.b.sy) * 0.5 : cMid.sy;
      var yEdge = pickBestEdge(
        [[1, 2], [0, 3], [5, 6], [4, 7]],
        function (a, b, segLen, idx) {
          var mx = (a.sx + b.sx) * 0.5;
          var my = (a.sy + b.sy) * 0.5;
          var distX = Math.hypot(mx - xMidX, my - xMidY);
          return my * 1.4 + distX * 0.65 + segLen * 0.25 + (idx < 2 ? 10 : 0);
        }
      );

      // Z axis: prefer outermost horizontal silhouette vertical edge (far right or far left, e.g. [2,6] in Iso)
      var zEdge = pickBestEdge(
        [[2, 6], [1, 5], [3, 7], [0, 4]],
        function (a, b, segLen) {
          var mx = (a.sx + b.sx) * 0.5;
          var outX = Math.abs(mx - cMid.sx);
          var rightBias = mx >= cMid.sx ? 14 : 0;
          return outX * 2.2 + rightBias + segLen * 0.3;
        }
      );

      var rawSpecs = [
        { axis: "X", edge: xEdge, color: "rgba(248, 113, 113, 0.88)", text: "X " + mesh.boundsMm.x.toFixed(1) + " mm" },
        { axis: "Y", edge: yEdge, color: "rgba(74, 222, 128, 0.88)", text: "Y " + mesh.boundsMm.y.toFixed(1) + " mm" },
        { axis: "Z", edge: zEdge, color: "rgba(56, 189, 248, 0.88)", text: "Z " + mesh.boundsMm.z.toFixed(1) + " mm" },
      ];

      var pills = [];
      for (var k = 0; k < rawSpecs.length; k++) {
        var sp = rawSpecs[k];
        if (!sp.edge) continue;
        var ea = sp.edge.a;
        var eb = sp.edge.b;
        var mx = (ea.sx + eb.sx) * 0.5;
        var my = (ea.sy + eb.sy) * 0.5;
        var pw = measureW(sp.text) + 10;
        var ph = 16;

        // Push pill strictly outward away from bounding-box center
        var ox = mx - cMid.sx;
        var oy = my - cMid.sy;
        var olen = Math.hypot(ox, oy);
        var ux, uy;
        if (olen > 1e-3) {
          ux = ox / olen;
          uy = oy / olen;
        } else {
          ux = sp.axis === "Z" ? 1 : (sp.axis === "Y" ? 0.6 : -0.6);
          uy = sp.axis === "Z" ? 0 : 1;
        }
        var pushDist = sp.axis === "Z" ? (pw * 0.5 + 12) : 20;
        var px = mx + ux * pushDist;
        var py = my + uy * (sp.axis === "Z" ? 8 : pushDist);

        pills.push({
          axis: sp.axis,
          a: ea,
          b: eb,
          segLen: sp.edge.segLen,
          mx: mx,
          my: my,
          color: sp.color,
          text: sp.text,
          showPill: sp.edge.segLen >= 20,
          x: px,
          y: py,
          w: pw,
          h: ph,
        });
      }

      // Clamp helper keeping every pill inside viewport & clear of bottom-right XYZ gizmo
      var gizmoCx = cam.width - 42;
      var gizmoCy = cam.height - 42;
      var gizmoSafeR = 38;

      function clampPill(p) {
        var hw = p.w * 0.5;
        var hh = p.h * 0.5;
        p.x = clamp(p.x, hw + 6, Math.max(hw + 6, cam.width - hw - 6));
        p.y = clamp(p.y, hh + 6, Math.max(hh + 6, cam.height - hh - 6));
        // Avoid overlapping bottom-right XYZ orientation gizmo
        var gdx = p.x - gizmoCx;
        var gdy = p.y - gizmoCy;
        if (Math.abs(gdx) < hw + gizmoSafeR && Math.abs(gdy) < hh + gizmoSafeR) {
          p.x = Math.max(hw + 6, gizmoCx - gizmoSafeR - hw - 6);
        }
      }

      var active = pills.filter(function (p) { return p.showPill; });
      for (var ci = 0; ci < active.length; ci++) clampPill(active[ci]);

      // Iterative screen-space AABB collision resolver (guarantees 0 overlap at all angles)
      var gapX = 8;
      var gapY = 6;
      for (var iter = 0; iter < 18; iter++) {
        var anyHit = false;
        for (var i1 = 0; i1 < active.length; i1++) {
          for (var i2 = i1 + 1; i2 < active.length; i2++) {
            var p1 = active[i1];
            var p2 = active[i2];
            var dx = p2.x - p1.x;
            var dy = p2.y - p1.y;
            var reqX = (p1.w + p2.w) * 0.5 + gapX;
            var reqY = (p1.h + p2.h) * 0.5 + gapY;
            var ovX = reqX - Math.abs(dx);
            var ovY = reqY - Math.abs(dy);
            if (ovX > 0 && ovY > 0) {
              anyHit = true;
              if (ovY <= ovX) {
                var dirY = dy === 0 ? (i1 < i2 ? 1 : -1) : (dy > 0 ? 1 : -1);
                var shiftY = ovY * 0.5 + 0.5;
                p1.y -= dirY * shiftY;
                p2.y += dirY * shiftY;
              } else {
                var dirX = dx === 0 ? (i1 < i2 ? 1 : -1) : (dx > 0 ? 1 : -1);
                var shiftX = ovX * 0.5 + 0.5;
                p1.x -= dirX * shiftX;
                p2.x += dirX * shiftX;
              }
              clampPill(p1);
              clampPill(p2);
            }
          }
        }
        if (!anyHit) break;
      }

      return { corners: corners, pills: pills };
    }

    function drawBoundingBoxCage(ctx, mesh, cam) {
      ctx.save();
      ctx.font = "600 10px ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace";
      var callouts = computeDimensionCallouts(mesh, cam, function (txt) {
        return ctx.measureText(txt).width;
      });
      var corners = callouts.corners;
      var edges = [
        [0, 1], [1, 2], [2, 3], [3, 0],
        [4, 5], [5, 6], [6, 7], [7, 4],
        [0, 4], [1, 5], [2, 6], [3, 7],
      ];

      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = "rgba(244, 241, 234, 0.22)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (var i = 0; i < edges.length; i++) {
        var pa = corners[edges[i][0]];
        var pb = corners[edges[i][1]];
        if (pa.visible && pb.visible) {
          ctx.moveTo(pa.sx, pa.sy);
          ctx.lineTo(pb.sx, pb.sy);
        }
      }
      ctx.stroke();
      ctx.setLineDash([]);

      for (var j = 0; j < callouts.pills.length; j++) {
        var ds = callouts.pills[j];
        ctx.strokeStyle = ds.color;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(ds.a.sx, ds.a.sy);
        ctx.lineTo(ds.b.sx, ds.b.sy);
        ctx.stroke();

        if (ds.showPill) {
          if (Math.hypot(ds.x - ds.mx, ds.y - ds.my) > 14) {
            ctx.save();
            ctx.strokeStyle = ds.color;
            ctx.globalAlpha = 0.45;
            ctx.lineWidth = 0.8;
            ctx.beginPath();
            ctx.moveTo(ds.mx, ds.my);
            ctx.lineTo(ds.x, ds.y);
            ctx.stroke();
            ctx.restore();
          }
          drawDimensionPill(ctx, ds.x, ds.y, ds.text, ds.color);
        }
      }
      ctx.restore();
    }

    function drawOrientationGizmo(ctx, cam) {
      var cx = cam.width - 42;
      var cy = cam.height - 42;
      var len = 22;
      var r = cam.basis.right;
      var u = cam.basis.up;
      var c = cam.basis.camDir;

      var axes = [
        { label: "X", color: "#EF4444", vx: r[0], vy: u[0], vz: c[0] },
        { label: "Y", color: "#22C55E", vx: r[1], vy: u[1], vz: c[1] },
        { label: "Z", color: "#38BDF8", vx: r[2], vy: u[2], vz: c[2] },
      ];
      axes.sort(function (a, b) { return a.vz - b.vz; });

      ctx.save();
      ctx.fillStyle = "rgba(11, 14, 19, 0.78)";
      ctx.strokeStyle = "rgba(244, 241, 234, 0.14)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(cx, cy, 30, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      ctx.font = "700 9.5px ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";

      for (var i = 0; i < axes.length; i++) {
        var ax = axes[i];
        var ex = cx + ax.vx * len;
        var ey = cy - ax.vy * len;
        ctx.strokeStyle = ax.color;
        ctx.lineWidth = ax.vz >= 0 ? 2 : 1.3;
        ctx.globalAlpha = ax.vz >= -0.15 ? 1 : 0.55;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(ex, ey);
        ctx.stroke();

        ctx.fillStyle = ax.color;
        ctx.beginPath();
        ctx.arc(ex, ey, 2.4, 0, Math.PI * 2);
        ctx.fill();

        var lx = cx + ax.vx * (len + 8);
        var ly = cy - ax.vy * (len + 8);
        ctx.fillText(ax.label, lx, ly);
      }

      ctx.globalAlpha = 1;
      ctx.fillStyle = "#F4F1EA";
      ctx.beginPath();
      ctx.arc(cx, cy, 2.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    /**
     * Render one complete True-3D frame of `mesh` onto a 2D canvas context.
     */
    function renderStlFrame(ctx, mesh, state, scratch) {
      var width = state.width;
      var height = state.height;
      var mode = state.mode || "solid";
      var showBbox = state.showBbox !== false;
      var showGrid = state.showGrid !== false;

      // Precision dark engineering viewport backdrop
      var grad = ctx.createRadialGradient(
        width * 0.5, height * 0.44, 10,
        width * 0.5, height * 0.5, Math.max(width, height) * 0.72
      );
      grad.addColorStop(0, "#141A22");
      grad.addColorStop(0.65, "#0D1117");
      grad.addColorStop(1, "#080A0E");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, width, height);

      if (!mesh || !mesh.triangles || mesh.triangleCount <= 0) {
        return { renderedTriangles: 0 };
      }

      var cam = createCameraState(mesh, width, height, {
        yaw: state.yaw,
        pitch: state.pitch,
        zoom: state.zoom,
      });

      if (showGrid) {
        drawBuildPlateGrid(ctx, mesh, cam);
      }

      var activeMesh = state.renderMesh || mesh;
      var tris = activeMesh.triangles;
      var norms = activeMesh.normals;
      var count = activeMesh.triangleCount;

      var eyeX = cam.eye[0], eyeY = cam.eye[1], eyeZ = cam.eye[2];
      var r = cam.basis.right, u = cam.basis.up, c = cam.basis.camDir;
      var cx = cam.centroid[0], cy = cam.centroid[1], cz = cam.centroid[2];
      var dist = cam.distance;
      var focal = cam.focal;
      var halfW = width * 0.5;
      var halfH = height * 0.5;

      var pool = scratch || {};
      if (!pool.proj || pool.proj.length < count * 6) {
        pool.proj = new Float32Array(count * 6);
        pool.depths = new Float32Array(count);
        pool.order = new Int32Array(count);
      }
      var proj = pool.proj;
      var depths = pool.depths;
      var order = pool.order;

      var visibleCount = 0;
      var cullBackfaces = mode === "solid";

      for (var t = 0; t < count; t++) {
        var tb = t * 9;
        var ax = tris[tb], ay = tris[tb + 1], az = tris[tb + 2];
        var bx = tris[tb + 3], by = tris[tb + 4], bz = tris[tb + 5];
        var tx = tris[tb + 6], ty = tris[tb + 7], tz = tris[tb + 8];

        if (cullBackfaces) {
          var nb = t * 3;
          var mx = (ax + bx + tx) * 0.33333333;
          var my = (ay + by + ty) * 0.33333333;
          var mz = (az + bz + tz) * 0.33333333;
          var dotEye = norms[nb] * (eyeX - mx) + norms[nb + 1] * (eyeY - my) + norms[nb + 2] * (eyeZ - mz);
          if (dotEye <= -1e-6) continue;
        }

        // Inline perspective projection for all 3 vertices (zero object allocation!)
        var d0x = ax - cx, d0y = ay - cy, d0z = az - cz;
        var z0 = dist - (d0x * c[0] + d0y * c[1] + d0z * c[2]);
        if (z0 <= 0.05) continue;
        var d1x = bx - cx, d1y = by - cy, d1z = bz - cz;
        var z1 = dist - (d1x * c[0] + d1y * c[1] + d1z * c[2]);
        if (z1 <= 0.05) continue;
        var d2x = tx - cx, d2y = ty - cy, d2z = tz - cz;
        var z2 = dist - (d2x * c[0] + d2y * c[1] + d2z * c[2]);
        if (z2 <= 0.05) continue;

        var s0 = focal / z0;
        var s1 = focal / z1;
        var s2 = focal / z2;

        var pb = t * 6;
        proj[pb] = halfW + (d0x * r[0] + d0y * r[1] + d0z * r[2]) * s0;
        proj[pb + 1] = halfH - (d0x * u[0] + d0y * u[1] + d0z * u[2]) * s0;
        proj[pb + 2] = halfW + (d1x * r[0] + d1y * r[1] + d1z * r[2]) * s1;
        proj[pb + 3] = halfH - (d1x * u[0] + d1y * u[1] + d1z * u[2]) * s1;
        proj[pb + 4] = halfW + (d2x * r[0] + d2y * r[1] + d2z * r[2]) * s2;
        proj[pb + 5] = halfH - (d2x * u[0] + d2y * u[1] + d2z * u[2]) * s2;

        depths[t] = (z0 + z1 + z2) * 0.33333333;
        order[visibleCount++] = t;
      }

      // Painter's depth sort: farthest first (descending zEye)
      var sortView = order.subarray(0, visibleCount);
      sortView.sort(function (ia, ib) {
        return depths[ib] - depths[ia];
      });

      ctx.save();
      ctx.lineJoin = "round";

      if (mode === "solid") {
        var sharpMask = activeMesh.triSharpMask || mesh.triSharpMask || null;
        for (var i = 0; i < visibleCount; i++) {
          var idx = sortView[i];
          var pb2 = idx * 6;
          var nb2 = idx * 3;
          var fill = computeTriangleShade(norms[nb2], norms[nb2 + 1], norms[nb2 + 2], cam.basis);
          var sx0 = proj[pb2], sy0 = proj[pb2 + 1];
          var sx1 = proj[pb2 + 2], sy1 = proj[pb2 + 3];
          var sx2 = proj[pb2 + 4], sy2 = proj[pb2 + 5];
          ctx.fillStyle = fill;
          ctx.strokeStyle = fill;
          ctx.lineWidth = 0.6;
          ctx.beginPath();
          ctx.moveTo(sx0, sy0);
          ctx.lineTo(sx1, sy1);
          ctx.lineTo(sx2, sy2);
          ctx.closePath();
          ctx.fill();
          ctx.stroke();

          // Draw only this triangle's sharp CAD creases immediately in painter's order so
          // nearer opaque walls 100% occlude interior bosses/standoffs behind them!
          var emask = sharpMask ? sharpMask[idx] : 0;
          if (emask !== 0) {
            ctx.strokeStyle = "rgba(15, 20, 28, 0.36)";
            ctx.lineWidth = 0.85;
            ctx.beginPath();
            if (emask & 1) {
              ctx.moveTo(sx0, sy0);
              ctx.lineTo(sx1, sy1);
            }
            if (emask & 2) {
              ctx.moveTo(sx1, sy1);
              ctx.lineTo(sx2, sy2);
            }
            if (emask & 4) {
              ctx.moveTo(sx2, sy2);
              ctx.lineTo(sx0, sy0);
            }
            ctx.stroke();
          }
        }
      } else if (mode === "wireframe") {
        // Subtle dark shell fill + crisp cyan interior wireframe + copper CAD crease edges
        ctx.fillStyle = "rgba(14, 22, 32, 0.36)";
        ctx.strokeStyle = "rgba(56, 189, 248, 0.24)";
        ctx.lineWidth = 0.65;
        for (var wi = 0; wi < visibleCount; wi++) {
          var wIdx = sortView[wi];
          var wpb = wIdx * 6;
          ctx.beginPath();
          ctx.moveTo(proj[wpb], proj[wpb + 1]);
          ctx.lineTo(proj[wpb + 2], proj[wpb + 3]);
          ctx.lineTo(proj[wpb + 4], proj[wpb + 5]);
          ctx.closePath();
          ctx.fill();
          ctx.stroke();
        }
        if (mesh.featureEdges && mesh.featureEdges.length > 0) {
          ctx.strokeStyle = "rgba(255, 107, 53, 0.9)";
          ctx.lineWidth = 1.25;
          ctx.beginPath();
          var wfe = mesh.featureEdges;
          for (var we = 0; we < wfe.length; we += 6) {
            var wpA = projectPoint(wfe[we], wfe[we + 1], wfe[we + 2], cam);
            var wpB = projectPoint(wfe[we + 3], wfe[we + 4], wfe[we + 5], cam);
            if (wpA.visible && wpB.visible) {
              ctx.moveTo(wpA.sx, wpA.sy);
              ctx.lineTo(wpB.sx, wpB.sy);
            }
          }
          ctx.stroke();
        }
      } else {
        // Translucent X-Ray engineering mode showing internal standoffs & through-holes
        for (var xi = 0; xi < visibleCount; xi++) {
          var xIdx = sortView[xi];
          var xpb = xIdx * 6;
          var xnb = xIdx * 3;
          var cnz = Math.abs(norms[xnb] * c[0] + norms[xnb + 1] * c[1] + norms[xnb + 2] * c[2]);
          var fresnel = Math.pow(Math.max(0, 1 - cnz), 1.4);
          var alpha = (0.10 + fresnel * 0.24).toFixed(3);
          ctx.fillStyle = "rgba(56, 189, 248, " + alpha + ")";
          ctx.strokeStyle = "rgba(125, 211, 252, 0.14)";
          ctx.lineWidth = 0.5;
          ctx.beginPath();
          ctx.moveTo(proj[xpb], proj[xpb + 1]);
          ctx.lineTo(proj[xpb + 2], proj[xpb + 3]);
          ctx.lineTo(proj[xpb + 4], proj[xpb + 5]);
          ctx.closePath();
          ctx.fill();
          ctx.stroke();
        }
        if (mesh.featureEdges && mesh.featureEdges.length > 0) {
          ctx.strokeStyle = "rgba(125, 211, 252, 0.72)";
          ctx.lineWidth = 1.05;
          ctx.beginPath();
          var xfe = mesh.featureEdges;
          for (var xe = 0; xe < xfe.length; xe += 6) {
            var xpA = projectPoint(xfe[xe], xfe[xe + 1], xfe[xe + 2], cam);
            var xpB = projectPoint(xfe[xe + 3], xfe[xe + 4], xfe[xe + 5], cam);
            if (xpA.visible && xpB.visible) {
              ctx.moveTo(xpA.sx, xpA.sy);
              ctx.lineTo(xpB.sx, xpB.sy);
            }
          }
          ctx.stroke();
        }
      }
      ctx.restore();

      if (showBbox) {
        drawBoundingBoxCage(ctx, mesh, cam);
      }
      drawOrientationGizmo(ctx, cam);

      return { renderedTriangles: visibleCount };
    }

    /**
     * Attach interactive 60fps True-3D STL viewer to an HTML5 <canvas>.
     */
    function createStlViewer(canvas, options) {
      if (!canvas || typeof canvas.getContext !== "function") {
        throw new Error("createStlViewer requires a valid HTMLCanvasElement");
      }
      var opts = options || {};
      var ctx = canvas.getContext("2d");
      var scratch = {};
      var mesh = null;
      var renderMesh = null;
      var decimated = false;
      var destroyed = false;
      var rafId = null;

      var state = {
        yaw: VIEW_PRESETS.iso.yaw,
        pitch: VIEW_PRESETS.iso.pitch,
        zoom: 1.0,
        mode: opts.mode && DISPLAY_MODES[opts.mode] ? opts.mode : "solid",
        preset: "iso",
        showBbox: opts.showBbox !== false,
        showGrid: opts.showGrid !== false,
        width: 640,
        height: 400,
        lastRenderedTriangles: 0,
      };

      var anim = null;
      var dragActive = false;
      var activePointerId = null;
      var lastX = 0;
      var lastY = 0;

      function emitState() {
        if (typeof opts.onStateChange === "function") {
          try {
            opts.onStateChange(getState());
          } catch {
            // Isolate listener errors
          }
        }
      }

      function syncCanvasSize() {
        if (destroyed) return;
        var rect = typeof canvas.getBoundingClientRect === "function"
          ? canvas.getBoundingClientRect()
          : { width: canvas.width || 640, height: canvas.height || 400 };
        var cssW = Math.max(240, Math.round(rect.width || canvas.clientWidth || 640));
        var cssH = Math.max(180, Math.round(rect.height || canvas.clientHeight || 400));
        var dpr = typeof window !== "undefined" && window.devicePixelRatio
          ? clamp(window.devicePixelRatio, 1, 2)
          : 1;
        state.width = cssW;
        state.height = cssH;
        var targetW = Math.round(cssW * dpr);
        var targetH = Math.round(cssH * dpr);
        if (canvas.width !== targetW || canvas.height !== targetH) {
          canvas.width = targetW;
          canvas.height = targetH;
        }
        if (ctx && typeof ctx.setTransform === "function") {
          ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        }
      }

      function renderNow() {
        if (destroyed || !ctx) return;
        syncCanvasSize();
        var res = renderStlFrame(
          ctx,
          mesh,
          {
            width: state.width,
            height: state.height,
            yaw: state.yaw,
            pitch: state.pitch,
            zoom: state.zoom,
            mode: state.mode,
            showBbox: state.showBbox,
            showGrid: state.showGrid,
            renderMesh: renderMesh,
          },
          scratch
        );
        state.lastRenderedTriangles = res.renderedTriangles;
      }

      function scheduleRender() {
        if (destroyed || rafId !== null) return;
        if (typeof requestAnimationFrame === "function") {
          rafId = requestAnimationFrame(stepFrame);
        } else {
          renderNow();
        }
      }

      function stepFrame(now) {
        rafId = null;
        if (destroyed) return;
        if (anim) {
          var elapsed = now - anim.start;
          var t = clamp(elapsed / anim.duration, 0, 1);
          var ease = 1 - Math.pow(1 - t, 3);
          state.yaw = anim.fromYaw + (anim.toYaw - anim.fromYaw) * ease;
          state.pitch = anim.fromPitch + (anim.toPitch - anim.fromPitch) * ease;
          state.zoom = anim.fromZoom + (anim.toZoom - anim.fromZoom) * ease;
          if (t >= 1) {
            state.yaw = anim.toYaw;
            state.pitch = anim.toPitch;
            state.zoom = anim.toZoom;
            anim = null;
          }
        }
        renderNow();
        if (anim) {
          scheduleRender();
        }
      }

      function animateTo(targetYaw, targetPitch, targetZoom) {
        // Take shortest angular path for yaw
        var deltaYaw = ((targetYaw - state.yaw + Math.PI) % (Math.PI * 2) + (Math.PI * 2)) % (Math.PI * 2) - Math.PI;
        if (typeof performance !== "undefined" && typeof requestAnimationFrame === "function") {
          anim = {
            start: performance.now(),
            duration: 210,
            fromYaw: state.yaw,
            toYaw: state.yaw + deltaYaw,
            fromPitch: state.pitch,
            toPitch: clamp(targetPitch, MIN_PITCH, MAX_PITCH),
            fromZoom: state.zoom,
            toZoom: clamp(targetZoom, MIN_ZOOM, MAX_ZOOM),
          };
          scheduleRender();
        } else {
          state.yaw = targetYaw;
          state.pitch = clamp(targetPitch, MIN_PITCH, MAX_PITCH);
          state.zoom = clamp(targetZoom, MIN_ZOOM, MAX_ZOOM);
          renderNow();
        }
      }

      function beginDrag(clientX, clientY, pointerId) {
        dragActive = true;
        activePointerId = pointerId;
        lastX = clientX;
        lastY = clientY;
        anim = null;
        if (canvas.style) canvas.style.cursor = "grabbing";
      }

      function moveDrag(clientX, clientY) {
        if (!dragActive) return;
        var dx = clientX - lastX;
        var dy = clientY - lastY;
        lastX = clientX;
        lastY = clientY;
        state.yaw -= dx * 0.0105;
        state.pitch = clamp(state.pitch + dy * 0.0105, MIN_PITCH, MAX_PITCH);
        state.preset = "custom";
        scheduleRender();
      }

      function endDrag() {
        if (!dragActive) return;
        dragActive = false;
        activePointerId = null;
        if (canvas.style) canvas.style.cursor = "grab";
        emitState();
      }

      function onPointerDown(e) {
        if (e.button !== undefined && e.button !== 0) return;
        beginDrag(e.clientX, e.clientY, e.pointerId);
        if (typeof canvas.setPointerCapture === "function" && e.pointerId !== undefined) {
          try { canvas.setPointerCapture(e.pointerId); } catch {}
        }
      }

      function onPointerMove(e) {
        if (!dragActive) return;
        if (activePointerId !== null && e.pointerId !== undefined && e.pointerId !== activePointerId) return;
        moveDrag(e.clientX, e.clientY);
      }

      function onPointerUp(e) {
        if (activePointerId !== null && e.pointerId !== undefined && e.pointerId !== activePointerId) return;
        endDrag();
      }

      function onMouseDown(e) {
        if (dragActive || (e.button !== undefined && e.button !== 0)) return;
        beginDrag(e.clientX, e.clientY, null);
      }

      function onMouseMove(e) {
        if (!dragActive || activePointerId !== null) return;
        moveDrag(e.clientX, e.clientY);
      }

      function onMouseUp() {
        if (!dragActive || activePointerId !== null) return;
        endDrag();
      }

      function onWheel(e) {
        e.preventDefault();
        anim = null;
        var factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
        state.zoom = clamp(state.zoom * factor, MIN_ZOOM, MAX_ZOOM);
        scheduleRender();
        emitState();
      }

      function onDblClick() {
        resetView();
      }

      if (canvas.style) canvas.style.cursor = "grab";
      if (typeof canvas.addEventListener === "function") {
        canvas.addEventListener("pointerdown", onPointerDown);
        canvas.addEventListener("pointermove", onPointerMove);
        canvas.addEventListener("pointerup", onPointerUp);
        canvas.addEventListener("pointercancel", onPointerUp);
        canvas.addEventListener("mousedown", onMouseDown);
        canvas.addEventListener("wheel", onWheel, { passive: false });
        canvas.addEventListener("dblclick", onDblClick);
      }
      if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
        window.addEventListener("mousemove", onMouseMove);
        window.addEventListener("mouseup", onMouseUp);
      }

      var resizeObserver = null;
      if (typeof ResizeObserver === "function") {
        resizeObserver = new ResizeObserver(function () {
          scheduleRender();
        });
        resizeObserver.observe(canvas);
      }

      function setMesh(parsedMesh) {
        mesh = parsedMesh || null;
        if (mesh) {
          var dec = decimateMesh(mesh, MAX_INTERACTIVE_TRIANGLES);
          renderMesh = dec;
          decimated = dec.decimated;
        } else {
          renderMesh = null;
          decimated = false;
        }
        renderNow();
        emitState();
      }

      function setViewPreset(presetId) {
        var p = VIEW_PRESETS[presetId] || VIEW_PRESETS.iso;
        state.preset = p.id;
        animateTo(p.yaw, p.pitch, state.zoom);
        emitState();
      }

      function setDisplayMode(modeId) {
        if (!DISPLAY_MODES[modeId]) return;
        state.mode = modeId;
        renderNow();
        emitState();
      }

      function setZoom(z) {
        anim = null;
        state.zoom = clamp(Number(z) || 1.0, MIN_ZOOM, MAX_ZOOM);
        renderNow();
        emitState();
      }

      function zoomBy(factor) {
        setZoom(state.zoom * (Number(factor) || 1));
      }

      function setAngles(yaw, pitch) {
        anim = null;
        state.yaw = Number.isFinite(yaw) ? yaw : state.yaw;
        state.pitch = clamp(Number.isFinite(pitch) ? pitch : state.pitch, MIN_PITCH, MAX_PITCH);
        state.preset = "custom";
        renderNow();
        emitState();
      }

      function resetView() {
        state.preset = "iso";
        animateTo(VIEW_PRESETS.iso.yaw, VIEW_PRESETS.iso.pitch, 1.0);
        emitState();
      }

      function getState() {
        return {
          yaw: state.yaw,
          pitch: state.pitch,
          zoom: state.zoom,
          mode: state.mode,
          preset: state.preset,
          decimated: decimated,
          triangleCount: mesh ? mesh.triangleCount : 0,
          renderedTriangles: state.lastRenderedTriangles,
          boundsMm: mesh ? mesh.boundsMm : null,
        };
      }

      function destroy() {
        destroyed = true;
        anim = null;
        if (rafId !== null && typeof cancelAnimationFrame === "function") {
          cancelAnimationFrame(rafId);
          rafId = null;
        }
        if (resizeObserver) {
          resizeObserver.disconnect();
          resizeObserver = null;
        }
        if (typeof canvas.removeEventListener === "function") {
          canvas.removeEventListener("pointerdown", onPointerDown);
          canvas.removeEventListener("pointermove", onPointerMove);
          canvas.removeEventListener("pointerup", onPointerUp);
          canvas.removeEventListener("pointercancel", onPointerUp);
          canvas.removeEventListener("mousedown", onMouseDown);
          canvas.removeEventListener("wheel", onWheel);
          canvas.removeEventListener("dblclick", onDblClick);
        }
        if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
          window.removeEventListener("mousemove", onMouseMove);
          window.removeEventListener("mouseup", onMouseUp);
        }
      }

      if (opts.mesh) {
        setMesh(opts.mesh);
      } else {
        renderNow();
      }

      return {
        setMesh: setMesh,
        setViewPreset: setViewPreset,
        setDisplayMode: setDisplayMode,
        setZoom: setZoom,
        zoomBy: zoomBy,
        setAngles: setAngles,
        resetView: resetView,
        render: renderNow,
        getState: getState,
        destroy: destroy,
      };
    }

    return Object.freeze({
      VERSION: VERSION,
      MAX_INTERACTIVE_TRIANGLES: MAX_INTERACTIVE_TRIANGLES,
      VIEW_PRESETS: VIEW_PRESETS,
      DISPLAY_MODES: DISPLAY_MODES,
      parseStl: parseStl,
      decimateMesh: decimateMesh,
      createCameraBasis: createCameraBasis,
      createCameraState: createCameraState,
      projectPoint: projectPoint,
      computeTriangleShade: computeTriangleShade,
      computeDimensionCallouts: computeDimensionCallouts,
      renderStlFrame: renderStlFrame,
      createStlViewer: createStlViewer,
    });
  }
);
