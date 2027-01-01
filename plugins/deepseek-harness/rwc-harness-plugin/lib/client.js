window.__ModuleLoader__.load({
  id: `@realworldclaw/dsh-plugin-rwc`,
  factory: require => {
    var module = { exports: {} };
    var exports = module.exports;
    Object.defineProperty(exports, Symbol.toStringTag, { value: `Module` });
    const react = require("react");
    const h = react.createElement;

    const RWC_PANEL_ID = "rwc-control";
    const RWC_TAB_ID = "@realworldclaw/dsh-plugin-rwc";
    const RWC_TAB_KIND = "rwc-control";
    const RWC_STATUS_ROUTE = "rwc/status";
    const RWC_EDGE_ROUTE = "rwc/edge";
    const RWC_ESTOP_ROUTE = "rwc/estop";
    const RWC_SETTLE_METROLOGY_ROUTE = "rwc/settle-metrology";
    const RWC_MEMORY_ROUTE = "rwc/memory";
    const RWC_WO_ISSUE_LINK_ROUTE = "rwc/wo/issue-link";
    const RWC_FAB_ADAPTERS_ROUTE = "rwc/fab/adapters";
    const RWC_FAB_QUOTE_ROUTE = "rwc/fab/quote";
    const RWC_FAB_CREDENTIALS_ROUTE = "rwc/fab/credentials";
    const RWC_FAB_ORDER_PACK_ROUTE = "rwc/fab/order-pack";
    const RWC_FAB_ORDER_PACK_FILE_ROUTE = "rwc/fab/order-pack/file";
    const RWC_FAB_PCB_SVG_ROUTE = "rwc/fab/pcb-svg";
    const RWC_ROUTER_PROVIDERS_ROUTE = "rwc/router/providers";
    const RWC_ROUTER_ROUTE_ROUTE = "rwc/router/route";
    const RWC_ROUTER_ASSEMBLY_ROUTE = "rwc/router/assembly";
    const RWC_ROUTER_CREDENTIALS_ROUTE = "rwc/router/credentials";
    const RWC_ROUTER_ORDERS_ROUTE = "rwc/router/orders";
    const RWC_ROUTER_ORDERS_ADVANCE_ROUTE = "rwc/router/orders/advance";
    const RWC_FLEET_DEVICES_ROUTE = "rwc/fleet/devices";
    const RWC_FLEET_REMOVE_ROUTE = "rwc/fleet/remove";
    const RWC_FLEET_STATUS_ROUTE = "rwc/fleet/status";
    const RWC_PHYSICAL_ARTIFACTS_ROUTE = "rwc/physical-artifacts";
    const RWC_PHYSICAL_ARTIFACT_STL_ROUTE = "rwc/physical-artifacts/stl";
    const RWC_PRINTER_STATUS_ROUTE = "rwc/printer/status";
    const RWC_PRINTER_COMMAND_ROUTE = "rwc/printer/command";
    const RWC_PRINTER_SLICE_ROUTE = "rwc/printer/slice";
    const RWC_PRINTER_CAMERA_CONFIG_ROUTE = "rwc/printer/camera/config";
    const RWC_PRINTER_CAMERA_STREAM_ROUTE = "rwc/printer/camera/stream";
    const RWC_PRINTER_CAMERA_SNAPSHOT_ROUTE = "rwc/printer/camera/snapshot";
    const RWC_ARUCO_MAT_ROUTE = "/rwc/aruco-mat.svg";
    const RWC_ASSET_EMBLEM_ROUTE = "rwc/assets/emblem.webp";
    const RWC_ASSET_BACKDROP_ROUTE = "rwc/assets/backdrop.webp";
    const RWC_ASSET_ISO_CHARACTERS_ROUTE = "rwc/assets/iso-characters.js?v=25d";
    const RWC_ASSET_ISO_WORLD_MAP_ROUTE = "rwc/assets/iso-world-map.js?v=25d2";
    const RWC_ASSET_STL_VIEWER_3D_ROUTE = "rwc/assets/stl-viewer-3d.js?v=3d1";
    const POLL_INTERVAL_MS = 30000;
    const FETCH_TIMEOUT_MS = 8000;
    const ACTION_TIMEOUT_MS = 12000;
    const ESTOP_ARM_TIMEOUT_MS = 15000;

    const MEMORY_KIND_FILTERS = ["all", "constraint", "pitfall", "acceptance", "decision", "fact"];
    const FALLBACK_METROLOGY_CRITERIA = [
      { key: "overall_x_width_mm", type: "number", nominal: 22.4, passRangeMm: [22.15, 22.65], criterion: null },
      { key: "overall_y_length_mm", type: "number", nominal: 32.2, passRangeMm: [31.95, 32.45], criterion: null },
      { key: "dovetail_stub_z_height_mm", type: "number", nominal: 5.8, passRangeMm: [5.6, 6.0], criterion: null },
      { key: "center_pilot_hole_diameter_mm", type: "number", nominal: 6.2, passRangeMm: [5.85, 6.4], criterion: null },
      { key: "visual_defects", type: "boolean", nominal: null, passRangeMm: null, criterion: "Clean surfaces with zero corner warping" },
    ];

    const MONO = "var(--ds-font-family-code, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace)";
    const SANS = "var(--dsw-font-family, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif)";

    const PALETTE = {
      canvas: "#0E1114",
      surface: "#121518",
      well: "#171B20",
      border: "rgba(244, 241, 234, 0.09)",
      borderSoft: "rgba(244, 241, 234, 0.06)",
      ink: "#F4F1EA",
      inkSecondary: "#B0B7C0",
      inkMuted: "#79828D",
      orange: "#FF5416",
      orangeGlow: "#FF6B35",
      orangeBg: "rgba(255, 84, 22, 0.13)",
      orangeBorder: "rgba(255, 84, 22, 0.36)",
      green: "#22C55E",
      greenBg: "rgba(34, 197, 94, 0.12)",
      greenBorder: "rgba(34, 197, 94, 0.35)",
      amber: "#F59E0B",
      amberBg: "rgba(245, 158, 11, 0.14)",
      amberBorder: "rgba(245, 158, 11, 0.42)",
      red: "#EF4444",
      redBg: "rgba(239, 68, 68, 0.16)",
      redBorder: "rgba(239, 68, 68, 0.48)",
    };

    function detectInitialLocale() {
      if (typeof document !== "undefined" && document.documentElement && document.documentElement.lang) {
        return String(document.documentElement.lang).toLowerCase();
      }
      if (typeof navigator !== "undefined" && navigator.language) {
        return String(navigator.language).toLowerCase();
      }
      return "zh";
    }

    function createLocaleStore() {
      let current = detectInitialLocale();
      const listeners = new Set();

      function emit() {
        for (const fn of listeners) {
          try { fn(); } catch {}
        }
      }

      return {
        get() {
          return current;
        },
        isZh() {
          return String(current || "").toLowerCase().startsWith("zh");
        },
        set(nextLocale) {
          const normalized = String(nextLocale || "").trim().toLowerCase();
          if (!normalized || normalized === current) return;
          current = normalized;
          emit();
        },
        subscribe(fn) {
          listeners.add(fn);
          return () => listeners.delete(fn);
        },
      };
    }

    const rwcLocaleStore = createLocaleStore();

    function rwcT(zhText, enText) {
      return rwcLocaleStore.isZh() ? zhText : enText;
    }

    function useRwcI18n() {
      const [lang, setLang] = react.useState(() => rwcLocaleStore.get());
      react.useEffect(() => {
        setLang(rwcLocaleStore.get());
        return rwcLocaleStore.subscribe(() => setLang(rwcLocaleStore.get()));
      }, []);
      const isZh = String(lang || "").toLowerCase().startsWith("zh");
      return {
        lang,
        isZh,
        t: (zhText, enText) => (isZh ? zhText : enText),
      };
    }

    function createStatusStore() {
      let state = {
        phase: "idle",
        data: null,
        error: null,
        refreshing: false,
        lastSyncMs: null,
        viewAs: "",
      };
      const listeners = new Set();
      let inflight = null;
      let pollTimer = null;

      function emit() {
        for (const fn of listeners) {
          try {
            fn();
          } catch {
            // Isolate subscriber errors
          }
        }
      }

      function setState(patch) {
        state = Object.assign({}, state, patch);
        emit();
      }

      async function fetchStatus(options) {
        const silent = Boolean(options && options.silent);
        const force = Boolean(options && options.force);
        if (inflight && !force) return inflight;
        const requestedViewAs = state.viewAs;
        if (!silent) {
          setState({
            phase: state.data ? state.phase : "loading",
            refreshing: true,
            error: null,
          });
        } else {
          setState({ refreshing: true });
        }

        const controller = typeof AbortController === "function" ? new AbortController() : null;
        const timer = controller ? setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS) : null;
        const url = requestedViewAs
          ? `${RWC_STATUS_ROUTE}?view_as=${encodeURIComponent(requestedViewAs)}`
          : RWC_STATUS_ROUTE;

        const run = (async () => {
          try {
            const response = await fetch(url, {
              method: "GET",
              credentials: "same-origin",
              cache: "no-store",
              headers: { accept: "application/json" },
              signal: controller ? controller.signal : undefined,
            });
            if (!response.ok) {
              throw new Error(`HTTP ${response.status}`);
            }
            const payload = await response.json();
            if (!payload || typeof payload !== "object" || payload.ok !== true) {
              throw new Error("Invalid status payload");
            }
            // Discard stale responses if viewAs changed mid-flight.
            if (requestedViewAs !== state.viewAs) return;
            setState({
              phase: "ready",
              data: payload,
              error: null,
              refreshing: false,
              lastSyncMs: Date.now(),
            });
          } catch (err) {
            if (requestedViewAs !== state.viewAs) return;
            const message = err && err.name === "AbortError"
              ? "Status request timed out"
              : (err && err.message) ? String(err.message) : "Unable to reach host status endpoint";
            setState({
              phase: state.data ? "ready" : "error",
              error: message,
              refreshing: false,
            });
          } finally {
            if (timer !== null) clearTimeout(timer);
            if (inflight === run) inflight = null;
          }
        })();
        inflight = run;
        return run;
      }

      function startPolling() {
        if (pollTimer !== null || typeof setInterval !== "function") return;
        pollTimer = setInterval(() => {
          if (listeners.size === 0) return;
          if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
          void fetchStatus({ silent: true });
        }, POLL_INTERVAL_MS);
      }

      function stopPolling() {
        if (pollTimer !== null) {
          clearInterval(pollTimer);
          pollTimer = null;
        }
      }

      return {
        getSnapshot() {
          return state;
        },
        subscribe(listener) {
          listeners.add(listener);
          if (listeners.size === 1) {
            startPolling();
            if (state.phase === "idle") {
              void fetchStatus({ silent: false });
            }
          }
          return () => {
            listeners.delete(listener);
            if (listeners.size === 0) {
              stopPolling();
            }
          };
        },
        refresh() {
          return fetchStatus({ silent: false, force: true });
        },
        setViewAs(nextRole) {
          const normalized = (nextRole === "operator" || nextRole === "viewer") ? nextRole : "";
          if (normalized === state.viewAs) return Promise.resolve();
          setState({ viewAs: normalized });
          return fetchStatus({ silent: false, force: true });
        },
      };
    }

    const statusStore = createStatusStore();

    function useRwcStatus() {
      return react.useSyncExternalStore(statusStore.subscribe, statusStore.getSnapshot, statusStore.getSnapshot);
    }

    const isoCharListeners = new Set();
    let isoCharLoadInitiated = false;

    function getIsoCharactersApi() {
      if (typeof window !== "undefined" && window.__RWC_ISO_CHARACTERS__) {
        return window.__RWC_ISO_CHARACTERS__;
      }
      return null;
    }

    function notifyIsoCharactersReady() {
      for (const fn of isoCharListeners) {
        try {
          fn();
        } catch {
          // Isolate subscriber errors
        }
      }
    }

    function ensureIsoCharactersLoaded() {
      if (getIsoCharactersApi()) return;
      if (typeof document === "undefined") return;
      const existing = document.querySelector('script[data-rwc-iso-characters="true"]');
      if (existing) {
        if (!isoCharLoadInitiated) {
          isoCharLoadInitiated = true;
          existing.addEventListener("load", notifyIsoCharactersReady, { once: true });
        }
        return;
      }
      isoCharLoadInitiated = true;
      const script = document.createElement("script");
      script.src = RWC_ASSET_ISO_CHARACTERS_ROUTE;
      script.async = true;
      script.setAttribute("data-rwc-iso-characters", "true");
      script.addEventListener("load", notifyIsoCharactersReady, { once: true });
      script.addEventListener("error", notifyIsoCharactersReady, { once: true });
      const mountTarget = document.head || document.documentElement || document.body;
      if (mountTarget) mountTarget.appendChild(script);
    }

    function useIsoCharacters() {
      const [api, setApi] = react.useState(() => getIsoCharactersApi());
      react.useEffect(() => {
        const sync = () => {
          const loaded = getIsoCharactersApi();
          if (loaded) setApi(loaded);
        };
        isoCharListeners.add(sync);
        ensureIsoCharactersLoaded();
        sync();
        return () => {
          isoCharListeners.delete(sync);
        };
      }, []);
      return api;
    }

    const isoWorldMapListeners = new Set();
    let isoWorldMapLoadInitiated = false;

    function getIsoWorldMapApi() {
      if (typeof window !== "undefined" && window.__RWC_ISO_WORLD_MAP__) {
        return window.__RWC_ISO_WORLD_MAP__;
      }
      return null;
    }

    function notifyIsoWorldMapReady() {
      for (const fn of isoWorldMapListeners) {
        try {
          fn();
        } catch {
          // Isolate subscriber errors
        }
      }
    }

    function ensureIsoWorldMapLoaded() {
      if (getIsoWorldMapApi()) return;
      if (typeof document === "undefined") return;
      const existing = document.querySelector('script[data-rwc-iso-world-map="true"]');
      if (existing) {
        if (!isoWorldMapLoadInitiated) {
          isoWorldMapLoadInitiated = true;
          existing.addEventListener("load", notifyIsoWorldMapReady, { once: true });
        }
        return;
      }
      isoWorldMapLoadInitiated = true;
      const script = document.createElement("script");
      script.src = RWC_ASSET_ISO_WORLD_MAP_ROUTE;
      script.async = true;
      script.setAttribute("data-rwc-iso-world-map", "true");
      script.addEventListener("load", notifyIsoWorldMapReady, { once: true });
      script.addEventListener("error", notifyIsoWorldMapReady, { once: true });
      const mountTarget = document.head || document.documentElement || document.body;
      if (mountTarget) mountTarget.appendChild(script);
    }

    function useIsoWorldMap() {
      const [api, setApi] = react.useState(() => getIsoWorldMapApi());
      react.useEffect(() => {
        const sync = () => {
          const loaded = getIsoWorldMapApi();
          if (loaded) setApi(loaded);
        };
        isoWorldMapListeners.add(sync);
        ensureIsoWorldMapLoaded();
        sync();
        return () => {
          isoWorldMapListeners.delete(sync);
        };
      }, []);
      return api;
    }

    const stlViewerListeners = new Set();
    let stlViewerLoadInitiated = false;

    function getStlViewer3dApi() {
      if (typeof window !== "undefined" && window.__RWC_STL_VIEWER_3D__) {
        return window.__RWC_STL_VIEWER_3D__;
      }
      return null;
    }

    function notifyStlViewer3dReady() {
      for (const fn of stlViewerListeners) {
        try {
          fn();
        } catch {
          // Isolate subscriber errors
        }
      }
    }

    function ensureStlViewer3dLoaded() {
      if (getStlViewer3dApi()) return;
      if (typeof document === "undefined") return;
      const existing = document.querySelector('script[data-rwc-stl-viewer-3d="true"]');
      if (existing) {
        if (!stlViewerLoadInitiated) {
          stlViewerLoadInitiated = true;
          existing.addEventListener("load", notifyStlViewer3dReady, { once: true });
        }
        return;
      }
      stlViewerLoadInitiated = true;
      const script = document.createElement("script");
      script.src = RWC_ASSET_STL_VIEWER_3D_ROUTE;
      script.async = true;
      script.setAttribute("data-rwc-stl-viewer-3d", "true");
      script.addEventListener("load", notifyStlViewer3dReady, { once: true });
      script.addEventListener("error", notifyStlViewer3dReady, { once: true });
      const mountTarget = document.head || document.documentElement || document.body;
      if (mountTarget) mountTarget.appendChild(script);
    }

    function useStlViewer3d() {
      const [api, setApi] = react.useState(() => getStlViewer3dApi());
      react.useEffect(() => {
        const sync = () => {
          const loaded = getStlViewer3dApi();
          if (loaded) setApi(loaded);
        };
        stlViewerListeners.add(sync);
        ensureStlViewer3dLoaded();
        sync();
        return () => {
          stlViewerListeners.delete(sync);
        };
      }, []);
      return api;
    }

    function computeAutoAiStage(statusData) {
      if (!statusData || !statusData.runtime || !statusData.runtime.initialized) return 0;
      const goalItems = statusData.goals && Array.isArray(statusData.goals.items) ? statusData.goals.items : [];
      const completedCount = statusData.goals ? Number(statusData.goals.completed || 0) : 0;
      const isGoalDone = id =>
        goalItems.some(
          g =>
            String((g && g.id) || "").toUpperCase() === id &&
            (g.status === "completed" || g.status === "done" || Number(g.progress || 0) >= 1)
        );
      const safety = statusData.safety || {};
      const hwConnected = Boolean(
        safety.telemetryVerified || (safety.connectionMode && safety.connectionMode !== "offline")
      );
      const hwBuilt = Boolean(safety.hardwareBuilt);
      const hasG0 = isGoalDone("G0") || completedCount >= 1 || Boolean(statusData.soul && statusData.soul.layers && statusData.soul.layers.m1);
      const hasG1 = isGoalDone("G1") || completedCount >= 2 || hwConnected;
      const hasG2 = isGoalDone("G2") || completedCount >= 3 || (hwBuilt && hwConnected);
      if (hasG2) return 3;
      if (hwBuilt || hasG1) return 2;
      if (hasG0) return 1;
      return 0;
    }

    async function postJsonAction(route, body) {
      const controller = typeof AbortController === "function" ? new AbortController() : null;
      const timer = controller ? setTimeout(() => controller.abort(), ACTION_TIMEOUT_MS) : null;
      try {
        const response = await fetch(route, {
          method: "POST",
          credentials: "same-origin",
          cache: "no-store",
          headers: {
            "content-type": "application/json",
            accept: "application/json",
          },
          body: JSON.stringify(body || {}),
          signal: controller ? controller.signal : undefined,
        });
        let parsed = null;
        try {
          parsed = await response.json();
        } catch {
          parsed = null;
        }
        if (!response.ok) {
          const errMsg = parsed && typeof parsed.message === "string"
            ? parsed.message
            : `HTTP ${response.status}`;
          const err = new Error(errMsg);
          err.status = response.status;
          err.code = parsed && parsed.code ? parsed.code : "request-failed";
          throw err;
        }
        return parsed;
      } finally {
        if (timer !== null) clearTimeout(timer);
      }
    }

    function computeAlertTone(data) {
      if (!data) return { color: PALETTE.inkMuted, level: "idle", tag: "" };
      if (data.safety && (data.safety.estopActive || (data.safety.watchdog && data.safety.watchdog.escalated))) {
        return {
          color: PALETTE.red,
          level: "critical",
          tag: data.safety.estopActive ? "E-STOP" : "AUDIT",
        };
      }
      if (!data.runtime || !data.runtime.initialized) {
        return { color: PALETTE.amber, level: "warn", tag: "SETUP" };
      }
      if (data.workOrders && data.workOrders.awaitingMetrologyCount > 0) {
        return {
          color: PALETTE.amber,
          level: "attention",
          tag: `${data.workOrders.awaitingMetrologyCount} WO`,
        };
      }
      return { color: PALETTE.green, level: "nominal", tag: "NOMINAL" };
    }

    function formatClock(ms) {
      if (!ms) return "--:--:--";
      try {
        const d = new Date(ms);
        const hh = String(d.getHours()).padStart(2, "0");
        const mm = String(d.getMinutes()).padStart(2, "0");
        const ss = String(d.getSeconds()).padStart(2, "0");
        return `${hh}:${mm}:${ss}`;
      } catch {
        return "--:--:--";
      }
    }

    function formatCurrency(amount, currency) {
      const sym = currency === "USD" || !currency ? "$" : `${currency} `;
      return `${sym}${amount || "0.00"}`;
    }

    function formatPrintStage(stage) {
      if (!stage) return "";
      return String(stage).replace(/_/g, " ");
    }

    function formatMetricLabel(key) {
      return String(key || "")
        .replace(/_mm$/i, "")
        .replace(/_/g, " ")
        .toUpperCase();
    }

    function formatFileSize(bytes) {
      if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes <= 0) return "";
      if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
      if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
      return `${bytes} B`;
    }

    function formatSignedMm(value) {
      if (typeof value !== "number" || !Number.isFinite(value)) return "--";
      const sign = value >= 0 ? "+" : "";
      return `${sign}${value.toFixed(4)} mm`;
    }

    function formatWorkOrderStageHeadline(wo, t) {
      const tr = typeof t === "function" ? t : rwcT;
      const rawStage = String(wo.printStage || "");
      if (wo.verdict === "REWORK") {
        return tr("需返工重打 · 请按校准补偿重新切片", "Rework needed · Re-slice with calibrated offsets");
      }
      if (/printed|100/i.test(rawStage) || wo.awaitingMetrology) {
        return tr("已打印完成 · 等待卡尺测量与拍照验收", "Printed 100% · Ready for caliper metrology & photo check");
      }
      return tr("进行中 · 等待物理验收", "In progress · Awaiting physical acceptance");
    }

    function isInternalAuditPrinciple(title) {
      return /clean\s+rwc\s+identity|3rd-party\s+read-only|owner-only\s+m0/i.test(String(title || ""));
    }

    function getPulsePriorityTone(priority) {
      switch (priority) {
        case "P0_SAFETY":
          return {
            color: PALETTE.red,
            bg: PALETTE.redBg,
            border: PALETTE.redBorder,
            label: "P0_SAFETY",
          };
        case "P1_ACCEPTANCE":
          return {
            color: PALETTE.amber,
            bg: PALETTE.amberBg,
            border: PALETTE.amberBorder,
            label: "P1_ACCEPTANCE",
          };
        case "P2_GOAL_GAP":
          return {
            color: PALETTE.orangeGlow,
            bg: PALETTE.orangeBg,
            border: PALETTE.orangeBorder,
            label: "P2_GOAL_GAP",
          };
        case "IDLE_COMPLETE":
          return {
            color: PALETTE.green,
            bg: PALETTE.greenBg,
            border: PALETTE.greenBorder,
            label: "IDLE_COMPLETE",
          };
        default:
          return {
            color: PALETTE.inkMuted,
            bg: "rgba(244, 241, 234, 0.05)",
            border: PALETTE.border,
            label: priority || "STANDBY",
          };
      }
    }

    function RwcEmblemSvg({ size = 24, className }) {
      const px = typeof size === "number" ? size : 24;
      return h(
        "svg",
        {
          width: px,
          height: px,
          viewBox: "0 0 36 36",
          fill: "none",
          xmlns: "http://www.w3.org/2000/svg",
          "aria-label": "RWC",
          className,
          style: { display: "block", flexShrink: 0 },
        },
        h("rect", {
          x: 2,
          y: 2,
          width: 32,
          height: 32,
          rx: 8,
          fill: "#121518",
          stroke: "#FF5416",
          strokeWidth: 2,
        }),
        h("path", {
          d: "M10 13.5L18 9L26 13.5V22.5L18 27L10 22.5V13.5Z",
          stroke: "#F4F1EA",
          strokeWidth: 1.8,
          strokeLinejoin: "round",
        }),
        h("path", {
          d: "M18 9V18M18 18L25.5 13.8M18 18L10.5 13.8",
          stroke: "#FF5416",
          strokeWidth: 1.8,
          strokeLinecap: "round",
        }),
        h("circle", { cx: 18, cy: 18, r: 2.6, fill: "#FF5416" })
      );
    }

    function RwcEmblem({ size = 24, className }) {
      const px = typeof size === "number" ? size : 24;
      const [imgFailed, setImgFailed] = react.useState(false);

      if (imgFailed) {
        return h(RwcEmblemSvg, { size: px, className });
      }

      const borderPx = px >= 32 ? 2 : 1.5;
      const chamfer = "polygon(22% 0%, 78% 0%, 100% 22%, 100% 78%, 78% 100%, 22% 100%, 0% 78%, 0% 22%)";

      return h(
        "span",
        {
          className,
          style: {
            display: "inline-flex",
            alignItems: "center",
            justifyContent: "center",
            width: `${px}px`,
            height: `${px}px`,
            padding: `${borderPx}px`,
            boxSizing: "border-box",
            flexShrink: 0,
            background: "linear-gradient(135deg, #FF5416 0%, rgba(255, 107, 53, 0.72) 48%, rgba(244, 241, 234, 0.28) 100%)",
            clipPath: chamfer,
            WebkitClipPath: chamfer,
          },
        },
        h(
          "span",
          {
            style: {
              width: "100%",
              height: "100%",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              overflow: "hidden",
              background: PALETTE.canvas,
              clipPath: chamfer,
              WebkitClipPath: chamfer,
            },
          },
          h("img", {
            src: RWC_ASSET_EMBLEM_ROUTE,
            alt: "RWC",
            width: px,
            height: px,
            draggable: false,
            "data-rwc-asset": "emblem",
            onError: () => setImgFailed(true),
            style: {
              width: "100%",
              height: "100%",
              objectFit: "cover",
              transform: "scale(1.22)",
              display: "block",
            },
          })
        )
      );
    }

    function RwcNavIcon({ size = 16, active = false }) {
      const px = typeof size === "number" ? size : 16;
      const stroke = active ? PALETTE.orange : "currentColor";
      return h(
        "svg",
        {
          width: px,
          height: px,
          viewBox: "0 0 20 20",
          fill: "none",
          xmlns: "http://www.w3.org/2000/svg",
          "aria-hidden": "true",
          style: { display: "block", flexShrink: 0 },
        },
        h("path", {
          d: "M10 2.2L16.8 6.1V13.9L10 17.8L3.2 13.9V6.1L10 2.2Z",
          stroke,
          strokeWidth: 1.6,
          strokeLinejoin: "round",
        }),
        h("path", {
          d: "M10 2.6V10M10 10L16.3 6.4M10 10L3.7 6.4",
          stroke: active ? PALETTE.orangeGlow : stroke,
          strokeWidth: 1.4,
          strokeLinecap: "round",
          opacity: active ? 1 : 0.8,
        }),
        h("circle", { cx: 10, cy: 10, r: 2.1, fill: active ? PALETTE.orange : "currentColor" })
      );
    }

    function RwcNavTrailing({ wide = false }) {
      const snap = useRwcStatus();
      const tone = computeAlertTone(snap.data);
      const showTag = wide && (tone.level === "critical" || tone.level === "attention" || tone.level === "warn");

      return h(
        "span",
        {
          style: {
            display: "inline-flex",
            alignItems: "center",
            gap: "5px",
            verticalAlign: "middle",
          },
        },
        showTag &&
          h(
            "span",
            {
              "aria-hidden": "true",
              style: {
                fontFamily: MONO,
                fontSize: "9px",
                fontWeight: 700,
                letterSpacing: "0.06em",
                padding: "1px 5px",
                borderRadius: "4px",
                color: tone.level === "critical" ? PALETTE.red : PALETTE.amber,
                background: tone.level === "critical" ? PALETTE.redBg : PALETTE.amberBg,
                border: `1px solid ${tone.level === "critical" ? PALETTE.redBorder : PALETTE.amberBorder}`,
                lineHeight: "14px",
              },
            },
            tone.tag
          ),
        h("span", {
          "aria-hidden": "true",
          style: {
            display: "inline-block",
            width: "7px",
            height: "7px",
            borderRadius: "50%",
            background: tone.color,
            boxShadow: tone.level === "idle" ? "none" : `0 0 6px ${tone.color}`,
            flexShrink: 0,
          },
        }),
        h(
          "span",
          {
            style: {
              position: "absolute",
              width: "1px",
              height: "1px",
              overflow: "hidden",
              clip: "rect(0 0 0 0)",
              whiteSpace: "nowrap",
            },
          },
          tone.level === "critical"
            ? "RWC alert active"
            : tone.level === "attention"
              ? "RWC work order ready for metrology"
              : tone.level === "warn"
                ? "RWC runtime ready for bootstrap"
                : "RWC nominal"
        )
      );
    }

    function RwcSidebarName() {
      return h(
        "span",
        {
          style: {
            display: "inline-flex",
            alignItems: "center",
            gap: "6px",
            fontWeight: 700,
            fontSize: "15px",
            letterSpacing: "0.08em",
            whiteSpace: "nowrap",
          },
        },
        h("span", null, "RWC")
      );
    }

    function RwcHeroMark({ size = 44 }) {
      const { t } = useRwcI18n();
      const px = typeof size === "number" ? Math.max(size, 40) : 44;
      return h(
        "span",
        {
          style: {
            display: "inline-flex",
            alignItems: "center",
            gap: "12px",
            padding: "6px 14px 6px 8px",
            borderRadius: "10px",
            background: "rgba(14, 17, 20, 0.72)",
            border: `1px solid ${PALETTE.orangeBorder}`,
            boxShadow: "0 8px 28px rgba(0, 0, 0, 0.42)",
            backdropFilter: "blur(8px)",
          },
        },
        h(
          "span",
          {
            style: {
              display: "inline-flex",
              filter: "drop-shadow(0 0 12px rgba(255, 84, 22, 0.28))",
            },
          },
          h(RwcEmblem, { size: px })
        ),
        h(
          "span",
          {
            style: {
              display: "flex",
              flexDirection: "column",
              alignItems: "flex-start",
              gap: "1px",
            },
          },
          h(
            "span",
            {
              style: {
                fontSize: "16px",
                fontFamily: MONO,
                letterSpacing: "0.22em",
                textTransform: "uppercase",
                color: PALETTE.ink,
                fontWeight: 700,
                lineHeight: 1.1,
              },
            },
            "RWC"
          ),
          h(
            "span",
            {
              style: {
                fontSize: "9.5px",
                fontFamily: MONO,
                letterSpacing: "0.14em",
                textTransform: "uppercase",
                color: PALETTE.orangeGlow,
                fontWeight: 600,
                lineHeight: 1.2,
              },
            },
            t("物理具身控制", "REALWORLDCLAW")
          )
        )
      );
    }

    function Pill({ text, color, bg, border, mono = true }) {
      return h(
        "span",
        {
          style: {
            display: "inline-flex",
            alignItems: "center",
            gap: "5px",
            padding: "2px 7px",
            borderRadius: "4px",
            fontSize: "10px",
            fontFamily: mono ? MONO : SANS,
            fontWeight: 700,
            letterSpacing: mono ? "0.07em" : "0.02em",
            textTransform: "uppercase",
            color,
            background: bg,
            border: `1px solid ${border}`,
            lineHeight: "15px",
            whiteSpace: "nowrap",
            maxWidth: "100%",
          },
        },
        text
      );
    }

    function SectionCard({ title, eyebrow, right, children, compact, accentBorder }) {
      return h(
        "section",
        {
          className: "rwc-iso-card",
          style: {
            background: PALETTE.surface,
            border: `1px solid ${accentBorder || PALETTE.border}`,
            borderRadius: "10px",
            padding: compact ? "12px" : "16px 18px",
            display: "flex",
            flexDirection: "column",
            gap: compact ? "10px" : "13px",
            minWidth: 0,
          },
        },
        h(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
              paddingBottom: "8px",
              borderBottom: `1px solid ${PALETTE.borderSoft}`,
            },
          },
          h(
            "div",
            { style: { display: "flex", flexDirection: "column", gap: "2px", minWidth: 0 } },
            eyebrow &&
              h(
                "span",
                {
                  style: {
                    fontFamily: MONO,
                    fontSize: "9px",
                    letterSpacing: "0.14em",
                    textTransform: "uppercase",
                    color: PALETTE.orangeGlow,
                    fontWeight: 700,
                  },
                },
                eyebrow
              ),
            h(
              "h2",
              {
                style: {
                  margin: 0,
                  fontSize: compact ? "13px" : "14px",
                  fontWeight: 650,
                  color: PALETTE.ink,
                  letterSpacing: "0.01em",
                },
              },
              title
            )
          ),
          right
        ),
        children
      );
    }

    function InterlockTile({ label, value, detail, statusColor, statusBg, statusBorder, compact }) {
      return h(
        "div",
        {
          style: {
            background: PALETTE.well,
            border: `1px solid ${statusBorder || PALETTE.borderSoft}`,
            borderRadius: "8px",
            padding: compact ? "9px 10px" : "11px 12px",
            display: "flex",
            flexDirection: "column",
            gap: "5px",
            minWidth: 0,
          },
        },
        h(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "6px",
            },
          },
          h(
            "span",
            {
              style: {
                fontFamily: MONO,
                fontSize: "9.5px",
                letterSpacing: "0.11em",
                textTransform: "uppercase",
                color: PALETTE.inkMuted,
                fontWeight: 600,
              },
            },
            label
          ),
          h("span", {
            "aria-hidden": "true",
            style: {
              width: "7px",
              height: "7px",
              borderRadius: "50%",
              background: statusColor,
              boxShadow: `0 0 6px ${statusColor}`,
              flexShrink: 0,
            },
          })
        ),
        h(
          "div",
          {
            style: {
              fontFamily: MONO,
              fontSize: compact ? "12px" : "13px",
              fontWeight: 700,
              color: statusColor,
              background: statusBg,
              borderRadius: "4px",
              padding: "3px 6px",
              alignSelf: "flex-start",
              letterSpacing: "0.04em",
              wordBreak: "break-word",
            },
          },
          value
        ),
        detail &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10.5px",
                color: PALETTE.inkSecondary,
                lineHeight: 1.4,
                wordBreak: "break-word",
              },
            },
            detail
          )
      );
    }

    function GlobalEstopControl({ compact, onReceipt, onError }) {
      const { t } = useRwcI18n();
      const [phase, setPhase] = react.useState("idle");

      react.useEffect(() => {
        if (phase !== "armed") return undefined;
        const timer = setTimeout(() => {
          setPhase("idle");
        }, ESTOP_ARM_TIMEOUT_MS);
        return () => clearTimeout(timer);
      }, [phase]);

      async function confirmHalt() {
        setPhase("submitting");
        try {
          const receipt = await postJsonAction(RWC_ESTOP_ROUTE, {
            reason: "owner_console_estop",
          });
          onReceipt(receipt);
          void statusStore.refresh();
        } catch (err) {
          onError((err && err.message) ? String(err.message) : "E-STOP request failed");
        } finally {
          setPhase("idle");
        }
      }

      if (phase === "armed") {
        return h(
          "div",
          {
            role: "group",
            "aria-label": "Confirm global E-STOP halt",
            style: {
              display: "inline-flex",
              alignItems: "center",
              gap: "6px",
              padding: "2px 4px",
              borderRadius: "7px",
              background: PALETTE.redBg,
              border: `1px solid ${PALETTE.redBorder}`,
            },
          },
          h(
            "button",
            {
              type: "button",
              "data-rwc-action": "confirm-estop",
              onClick: () => {
                void confirmHalt();
              },
              style: {
                padding: compact ? "4px 8px" : "5px 10px",
                borderRadius: "5px",
                border: `1px solid ${PALETTE.red}`,
                background: PALETTE.red,
                color: "#FFFFFF",
                fontFamily: MONO,
                fontSize: "10px",
                fontWeight: 700,
                letterSpacing: "0.08em",
                cursor: "pointer",
                whiteSpace: "nowrap",
              },
            },
            t("确认急停", "CONFIRM HALT")
          ),
          h(
            "button",
            {
              type: "button",
              "data-rwc-action": "cancel-estop",
              onClick: () => setPhase("idle"),
              style: {
                padding: compact ? "4px 7px" : "5px 9px",
                borderRadius: "5px",
                border: `1px solid ${PALETTE.border}`,
                background: PALETTE.surface,
                color: PALETTE.inkSecondary,
                fontFamily: MONO,
                fontSize: "10px",
                fontWeight: 600,
                letterSpacing: "0.06em",
                cursor: "pointer",
                whiteSpace: "nowrap",
              },
            },
            t("取消", "CANCEL")
          )
        );
      }

      return h(
        "button",
        {
          type: "button",
          disabled: phase === "submitting",
          "data-rwc-action": "arm-estop",
          "aria-label": t("预备两步全局急停", "Arm two-step global E-STOP control"),
          onClick: () => setPhase("armed"),
          style: {
            display: "inline-flex",
            alignItems: "center",
            gap: "6px",
            padding: compact ? "4px 9px" : "5px 11px",
            borderRadius: "6px",
            border: `1px solid ${PALETTE.redBorder}`,
            background: phase === "submitting" ? "rgba(239, 68, 68, 0.28)" : PALETTE.redBg,
            color: PALETTE.ink,
            fontFamily: MONO,
            fontSize: "10px",
            fontWeight: 700,
            letterSpacing: "0.08em",
            cursor: phase === "submitting" ? "wait" : "pointer",
            whiteSpace: "nowrap",
          },
        },
        h("span", {
          "aria-hidden": "true",
          style: {
            width: "7px",
            height: "7px",
            borderRadius: "50%",
            background: PALETTE.red,
            boxShadow: `0 0 6px ${PALETTE.red}`,
            flexShrink: 0,
          },
        }),
        phase === "submitting" ? t("急停中...", "HALTING...") : t("预备急停", "ARM E-STOP")
      );
    }

    function EstopReceiptBanner({ receipt, error, onDismiss }) {
      if (!receipt && !error) return null;
      const isOk = Boolean(receipt && receipt.ok === true && !error);
      const soulGuard = receipt && receipt.receipts && receipt.receipts.soul_guard ? receipt.receipts.soul_guard : null;
      const telemetryLog = receipt && receipt.receipts && receipt.receipts.telemetry_log ? receipt.receipts.telemetry_log : null;
      const printerHook = receipt && receipt.receipts && receipt.receipts.printer_bridge ? receipt.receipts.printer_bridge : null;
      const pilotHook = receipt && receipt.receipts && receipt.receipts.pilot ? receipt.receipts.pilot : null;

      return h(
        "div",
        {
          role: "status",
          "data-rwc-banner": "estop-receipt",
          style: {
            background: isOk ? "rgba(239, 68, 68, 0.12)" : PALETTE.amberBg,
            border: `1px solid ${isOk ? PALETTE.redBorder : PALETTE.amberBorder}`,
            borderLeft: `3px solid ${isOk ? PALETTE.red : PALETTE.amber}`,
            borderRadius: "8px",
            padding: "10px 12px",
            display: "flex",
            flexDirection: "column",
            gap: "6px",
          },
        },
        h(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
            },
          },
          h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "7px", flexWrap: "wrap" } },
            h(Pill, {
              text: isOk ? "E-STOP CONFIRMED" : "E-STOP NOTICE",
              color: isOk ? PALETTE.red : PALETTE.amber,
              bg: isOk ? PALETTE.redBg : PALETTE.amberBg,
              border: isOk ? PALETTE.redBorder : PALETTE.amberBorder,
            }),
            soulGuard && soulGuard.code &&
              h(Pill, {
                text: `${soulGuard.code}${soulGuard.zero_io_fastpath ? " · ZERO-IO" : ""}`,
                color: PALETTE.ink,
                bg: PALETTE.well,
                border: PALETTE.border,
              }),
            receipt && receipt.timestamp &&
              h(
                "span",
                { style: { fontFamily: MONO, fontSize: "10px", color: PALETTE.inkMuted } },
                receipt.timestamp
              )
          ),
          h(
            "button",
            {
              type: "button",
              "aria-label": "Dismiss E-STOP receipt",
              onClick: onDismiss,
              style: {
                background: "transparent",
                border: `1px solid ${PALETTE.border}`,
                borderRadius: "4px",
                padding: "1px 6px",
                color: PALETTE.inkSecondary,
                fontFamily: MONO,
                fontSize: "10px",
                cursor: "pointer",
              },
            },
            "DISMISS"
          )
        ),
        error
          ? h("div", { style: { fontFamily: MONO, fontSize: "11px", color: PALETTE.ink } }, error)
          : h(
              "div",
              {
                style: {
                  display: "flex",
                  flexWrap: "wrap",
                  gap: "6px 12px",
                  fontFamily: MONO,
                  fontSize: "10.5px",
                  color: PALETTE.inkSecondary,
                },
              },
              h("span", null, `REASON: ${receipt.reason || "owner_console_estop"}`),
              telemetryLog && telemetryLog.logged &&
                h("span", null, `RECEIPT: ${telemetryLog.file} (${telemetryLog.event_id})`),
              printerHook && printerHook.invoked &&
                h("span", null, `PRINTER HOOK: ${printerHook.ok ? "HALTED (MOCK)" : "CHECK"}`),
              pilotHook && pilotHook.invoked &&
                h("span", null, `PILOT HOOK: ${pilotHook.ok ? "STOP_ALL OK (SIM)" : "CHECK"}`)
            )
      );
    }

    function GoalRow({ goal, compact }) {
      const pct = Math.round((typeof goal.progress === "number" ? goal.progress : 0) * 100);
      const isDone = goal.status === "completed" || pct >= 100;
      const isActive = goal.status === "in_progress" || (pct > 0 && !isDone);
      const barColor = isDone ? PALETTE.green : isActive ? PALETTE.orange : "rgba(244, 241, 234, 0.25)";
      const badgeTone = isDone
        ? { c: PALETTE.green, bg: PALETTE.greenBg, b: PALETTE.greenBorder }
        : isActive
          ? { c: PALETTE.orangeGlow, bg: PALETTE.orangeBg, b: PALETTE.orangeBorder }
          : { c: PALETTE.inkMuted, bg: "rgba(244,241,234,0.05)", b: PALETTE.border };

      return h(
        "div",
        {
          style: {
            background: PALETTE.well,
            border: `1px solid ${PALETTE.borderSoft}`,
            borderRadius: "8px",
            padding: compact ? "9px 10px" : "10px 12px",
            display: "flex",
            flexDirection: "column",
            gap: "6px",
            minWidth: 0,
          },
        },
        h(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
            },
          },
          h(
            "div",
            {
              style: {
                display: "inline-flex",
                alignItems: "center",
                gap: "7px",
                minWidth: 0,
                flex: "1 1 auto",
              },
            },
            h(
              "span",
              {
                style: {
                  fontFamily: MONO,
                  fontSize: "11px",
                  fontWeight: 700,
                  color: PALETTE.ink,
                  background: "rgba(255, 84, 22, 0.16)",
                  border: `1px solid ${PALETTE.orangeBorder}`,
                  borderRadius: "4px",
                  padding: "1px 6px",
                  flexShrink: 0,
                },
              },
              goal.id
            ),
            h(
              "span",
              {
                style: {
                  fontSize: compact ? "11.5px" : "12.5px",
                  color: PALETTE.ink,
                  fontWeight: 500,
                  lineHeight: 1.35,
                  overflowWrap: "anywhere",
                },
              },
              goal.title || goal.id
            )
          ),
          h(
            "div",
            {
              style: {
                display: "inline-flex",
                alignItems: "center",
                gap: "6px",
                flexShrink: 0,
              },
            },
            goal.subgoalsTotal > 0 &&
              h(
                "span",
                {
                  style: {
                    fontFamily: MONO,
                    fontSize: "10px",
                    color: PALETTE.inkMuted,
                  },
                },
                `${goal.subgoalsCompleted}/${goal.subgoalsTotal}`
              ),
            h(Pill, {
              text: `${pct}%`,
              color: badgeTone.c,
              bg: badgeTone.bg,
              border: badgeTone.b,
            })
          )
        ),
        h(
          "div",
          {
            role: "progressbar",
            "aria-valuemin": 0,
            "aria-valuemax": 100,
            "aria-valuenow": pct,
            "aria-label": `${goal.id} progress`,
            style: {
              height: "5px",
              width: "100%",
              borderRadius: "999px",
              background: "rgba(244, 241, 234, 0.08)",
              overflow: "hidden",
            },
          },
          h("div", {
            style: {
              height: "100%",
              width: `${Math.max(pct, isActive ? 4 : 0)}%`,
              borderRadius: "999px",
              background: barColor,
              transition: "width 220ms ease",
            },
          })
        )
      );
    }

    function MetrologyReceiptBox({ receipt, onDismiss }) {
      if (!receipt) return null;
      const isPass = receipt.verdict === "PASS";
      const calibration = receipt.calibration && typeof receipt.calibration === "object" ? receipt.calibration : null;
      const offsets = calibration && calibration.recommended_cad_offset_mm && typeof calibration.recommended_cad_offset_mm === "object"
        ? Object.entries(calibration.recommended_cad_offset_mm)
        : [];
      const failures = Array.isArray(receipt.failures) ? receipt.failures : [];

      return h(
        "div",
        {
          role: "status",
          "data-rwc-receipt": "metrology",
          style: {
            background: isPass ? "rgba(34, 197, 94, 0.09)" : "rgba(245, 158, 11, 0.11)",
            border: `1px solid ${isPass ? PALETTE.greenBorder : PALETTE.amberBorder}`,
            borderRadius: "7px",
            padding: "9px 11px",
            display: "flex",
            flexDirection: "column",
            gap: "6px",
          },
        },
        h(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
            },
          },
          h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
            h(Pill, {
              text: `VERDICT: ${receipt.verdict}`,
              color: isPass ? PALETTE.green : PALETTE.amber,
              bg: isPass ? PALETTE.greenBg : PALETTE.amberBg,
              border: isPass ? PALETTE.greenBorder : PALETTE.amberBorder,
            }),
            receipt.memory_recorded &&
              h(Pill, {
                text: `M2: ${receipt.memory_recorded}`,
                color: PALETTE.orangeGlow,
                bg: PALETTE.orangeBg,
                border: PALETTE.orangeBorder,
              })
          ),
          onDismiss &&
            h(
              "button",
              {
                type: "button",
                onClick: onDismiss,
                style: {
                  background: "transparent",
                  border: `1px solid ${PALETTE.border}`,
                  borderRadius: "4px",
                  padding: "1px 6px",
                  color: PALETTE.inkSecondary,
                  fontFamily: MONO,
                  fontSize: "9.5px",
                  cursor: "pointer",
                },
              },
              "HIDE"
            )
        ),
        receipt.acceptance_evidence &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10.5px",
                color: PALETTE.ink,
                overflowWrap: "anywhere",
              },
            },
            receipt.acceptance_evidence
          ),
        failures.length > 0 &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10px",
                color: PALETTE.amber,
                overflowWrap: "anywhere",
              },
            },
            `OUT-OF-TOLERANCE: ${failures.join(" · ")}`
          ),
        calibration &&
          h(
            "div",
            {
              style: {
                display: "flex",
                flexDirection: "column",
                gap: "4px",
                paddingTop: "5px",
                borderTop: `1px solid ${PALETTE.borderSoft}`,
              },
            },
            h(
              "span",
              {
                style: {
                  fontFamily: MONO,
                  fontSize: "9.5px",
                  color: PALETTE.inkMuted,
                  letterSpacing: "0.08em",
                  textTransform: "uppercase",
                },
              },
              `CALIBRATED CAD OFFSETS · ${calibration.profile_key || "PROFILE"} (N=${calibration.sample_count ?? 1})`
            ),
            offsets.length > 0 &&
              h(
                "div",
                { style: { display: "flex", flexWrap: "wrap", gap: "5px" } },
                ...offsets.map(([axis, val]) =>
                  h(Pill, {
                    key: axis,
                    text: `${axis}: ${formatSignedMm(val)}`,
                    color: PALETTE.orangeGlow,
                    bg: PALETTE.surface,
                    border: PALETTE.orangeBorder,
                  })
                )
              )
          )
      );
    }

    function MetrologySettlementDrawer({ wo, evidencePhotos, compact, onSettled, onClose }) {
      const criteriaList = Array.isArray(wo.criteria) && wo.criteria.length > 0
        ? wo.criteria
        : FALLBACK_METROLOGY_CRITERIA;
      const numericCriteria = criteriaList.filter(c => c.type === "number");
      const booleanCriteria = criteriaList.filter(c => c.type === "boolean");

      const [numericValues, setNumericValues] = react.useState(() => {
        const init = {};
        for (const item of numericCriteria) init[item.key] = "";
        return init;
      });
      const [boolValues, setBoolValues] = react.useState(() => {
        const init = {};
        for (const item of booleanCriteria) init[item.key] = true;
        return init;
      });
      const [selectedPhotos, setSelectedPhotos] = react.useState(() => {
        const photos = Array.isArray(evidencePhotos) ? evidencePhotos : [];
        const idPrefix = String(wo.id || "").toLowerCase();
        const matching = photos
          .filter(p => p && p.filename && idPrefix && p.filename.toLowerCase().includes(idPrefix))
          .map(p => p.filename);
        if (matching.length > 0) return matching.slice(0, 2);
        return photos.length > 0 && photos[0].filename ? [photos[0].filename] : [];
      });
      const [actualTimeMin, setActualTimeMin] = react.useState("");
      const [actualMassG, setActualMassG] = react.useState("");
      const [humanMinutes, setHumanMinutes] = react.useState("");
      const [recordMemoryId, setRecordMemoryId] = react.useState("");
      const [submitting, setSubmitting] = react.useState(false);
      const [submitError, setSubmitError] = react.useState(null);

      function togglePhoto(filename) {
        setSelectedPhotos(prev =>
          prev.includes(filename) ? prev.filter(f => f !== filename) : prev.concat([filename])
        );
      }

      async function handleSubmit(ev) {
        ev.preventDefault();
        setSubmitError(null);

        const measurements = {};
        for (const item of numericCriteria) {
          const raw = String(numericValues[item.key] ?? "").trim();
          if (!raw) {
            setSubmitError(`Enter caliper measurement for ${formatMetricLabel(item.key)}`);
            return;
          }
          const num = Number(raw);
          if (!Number.isFinite(num)) {
            setSubmitError(`Invalid number for ${formatMetricLabel(item.key)}`);
            return;
          }
          measurements[item.key] = num;
        }
        for (const item of booleanCriteria) {
          measurements[item.key] = boolValues[item.key] === true;
        }
        if (selectedPhotos.length === 0) {
          setSubmitError("Select at least one evidence photo from WORK_ORDERS/evidence/");
          return;
        }

        const payload = {
          work_order: wo.filename,
          measurements,
          photo_paths: selectedPhotos,
        };
        const parseOpt = (rawVal, label) => {
          const trimmed = String(rawVal || "").trim();
          if (!trimmed) return undefined;
          const num = Number(trimmed);
          if (!Number.isFinite(num) || num < 0) {
            throw new Error(`${label} must be a non-negative number`);
          }
          return num;
        };

        try {
          const tMin = parseOpt(actualTimeMin, "Actual time");
          const mG = parseOpt(actualMassG, "Actual mass");
          const hMin = parseOpt(humanMinutes, "Human minutes");
          if (tMin !== undefined) payload.actual_time_min = tMin;
          if (mG !== undefined) payload.actual_mass_g = mG;
          if (hMin !== undefined) payload.human_minutes = hMin;
          if (recordMemoryId.trim()) payload.record_memory_id = recordMemoryId.trim();
        } catch (valErr) {
          setSubmitError(valErr.message);
          return;
        }

        setSubmitting(true);
        try {
          const receipt = await postJsonAction(RWC_SETTLE_METROLOGY_ROUTE, payload);
          onSettled(receipt);
          void statusStore.refresh();
          onClose();
        } catch (err) {
          setSubmitError((err && err.message) ? String(err.message) : "Metrology settlement failed");
        } finally {
          setSubmitting(false);
        }
      }

      const inputStyle = {
        width: "100%",
        boxSizing: "border-box",
        padding: "6px 8px",
        borderRadius: "5px",
        border: `1px solid ${PALETTE.border}`,
        background: PALETTE.surface,
        color: PALETTE.ink,
        fontFamily: MONO,
        fontSize: "11px",
        outline: "none",
      };

      return h(
        "form",
        {
          "data-rwc-drawer": "metrology",
          onSubmit: handleSubmit,
          style: {
            background: PALETTE.canvas,
            border: `1px solid ${PALETTE.orangeBorder}`,
            borderRadius: "8px",
            padding: compact ? "10px" : "12px",
            display: "flex",
            flexDirection: "column",
            gap: "10px",
          },
        },
        h(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
            },
          },
          h(
            "span",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10px",
                fontWeight: 700,
                letterSpacing: "0.1em",
                color: PALETTE.orangeGlow,
                textTransform: "uppercase",
              },
            },
            `CALIPER METROLOGY · ${wo.filename}`
          ),
          h(
            "span",
            { style: { fontFamily: MONO, fontSize: "9.5px", color: PALETTE.inkMuted } },
            "UNITS: mm"
          )
        ),

        // Numeric dimensions
        h(
          "div",
          {
            style: {
              display: "grid",
              gridTemplateColumns: compact ? "1fr" : "repeat(2, minmax(0, 1fr))",
              gap: "8px",
            },
          },
          ...numericCriteria.map(item => {
            const rawVal = numericValues[item.key] ?? "";
            const parsed = rawVal.trim() !== "" ? Number(rawVal) : Number.NaN;
            const hasNum = Number.isFinite(parsed);
            const inRange = hasNum && item.passRangeMm
              ? parsed >= item.passRangeMm[0] && parsed <= item.passRangeMm[1]
              : null;

            return h(
              "label",
              {
                key: item.key,
                style: {
                  display: "flex",
                  flexDirection: "column",
                  gap: "4px",
                  minWidth: 0,
                },
              },
              h(
                "div",
                {
                  style: {
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "6px",
                  },
                },
                h(
                  "span",
                  {
                    style: {
                      fontFamily: MONO,
                      fontSize: "9.5px",
                      color: PALETTE.inkSecondary,
                      fontWeight: 600,
                      overflowWrap: "anywhere",
                    },
                  },
                  formatMetricLabel(item.key)
                ),
                inRange !== null &&
                  h(
                    "span",
                    {
                      style: {
                        fontFamily: MONO,
                        fontSize: "9px",
                        fontWeight: 700,
                        color: inRange ? PALETTE.green : PALETTE.amber,
                        flexShrink: 0,
                      },
                    },
                    inRange ? "IN RANGE" : "REWORK"
                  )
              ),
              h("input", {
                type: "number",
                step: "0.01",
                inputMode: "decimal",
                "data-rwc-metric": item.key,
                "aria-label": `${formatMetricLabel(item.key)} in mm`,
                placeholder: item.nominal !== null ? `nom ${item.nominal.toFixed(2)}` : "measured mm",
                value: rawVal,
                onChange: e => {
                  const val = e.target.value;
                  setNumericValues(prev => Object.assign({}, prev, { [item.key]: val }));
                },
                style: Object.assign({}, inputStyle, {
                  borderColor: inRange === true
                    ? PALETTE.greenBorder
                    : inRange === false
                      ? PALETTE.amberBorder
                      : PALETTE.border,
                }),
              }),
              item.passRangeMm &&
                h(
                  "span",
                  { style: { fontFamily: MONO, fontSize: "9px", color: PALETTE.inkMuted } },
                  `PASS [${item.passRangeMm[0].toFixed(2)} – ${item.passRangeMm[1].toFixed(2)} mm]`
                )
            );
          })
        ),

        // Boolean / visual inspection toggles
        booleanCriteria.length > 0 &&
          h(
            "div",
            { style: { display: "flex", flexDirection: "column", gap: "5px" } },
            h(
              "span",
              {
                style: {
                  fontFamily: MONO,
                  fontSize: "9.5px",
                  color: PALETTE.inkMuted,
                  letterSpacing: "0.09em",
                  textTransform: "uppercase",
                },
              },
              "VISUAL & FIT CHECKS"
            ),
            ...booleanCriteria.map(item => {
              const passed = boolValues[item.key] === true;
              return h(
                "button",
                {
                  key: item.key,
                  type: "button",
                  "data-rwc-bool-metric": item.key,
                  "aria-pressed": passed,
                  onClick: () => {
                    setBoolValues(prev => Object.assign({}, prev, { [item.key]: !passed }));
                  },
                  style: {
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "8px",
                    width: "100%",
                    padding: "6px 9px",
                    borderRadius: "6px",
                    border: `1px solid ${passed ? PALETTE.greenBorder : PALETTE.amberBorder}`,
                    background: passed ? PALETTE.greenBg : PALETTE.amberBg,
                    color: PALETTE.ink,
                    cursor: "pointer",
                    textAlign: "left",
                  },
                },
                h(
                  "span",
                  { style: { display: "flex", flexDirection: "column", gap: "2px", minWidth: 0 } },
                  h(
                    "span",
                    { style: { fontFamily: MONO, fontSize: "10px", fontWeight: 700, color: PALETTE.ink } },
                    formatMetricLabel(item.key)
                  ),
                  item.criterion &&
                    h(
                      "span",
                      { style: { fontSize: "10.5px", color: PALETTE.inkSecondary, lineHeight: 1.3 } },
                      item.criterion
                    )
                ),
                h(Pill, {
                  text: passed ? "PASS" : "FAIL",
                  color: passed ? PALETTE.green : PALETTE.amber,
                  bg: PALETTE.surface,
                  border: passed ? PALETTE.greenBorder : PALETTE.amberBorder,
                })
              );
            })
          ),

        // Discovered Evidence Photos inside WORK_ORDERS/evidence/
        h(
          "div",
          { style: { display: "flex", flexDirection: "column", gap: "5px" } },
          h(
            "span",
            {
              style: {
                fontFamily: MONO,
                fontSize: "9.5px",
                color: PALETTE.inkMuted,
                letterSpacing: "0.09em",
                textTransform: "uppercase",
              },
            },
            `EVIDENCE PHOTOS (WORK_ORDERS/evidence/ · ${selectedPhotos.length} SELECTED)`
          ),
          Array.isArray(evidencePhotos) && evidencePhotos.length > 0
            ? h(
                "div",
                { style: { display: "flex", flexWrap: "wrap", gap: "6px" } },
                ...evidencePhotos.map(photo => {
                  const active = selectedPhotos.includes(photo.filename);
                  return h(
                    "button",
                    {
                      key: photo.filename,
                      type: "button",
                      "data-rwc-photo": photo.filename,
                      "aria-pressed": active,
                      onClick: () => togglePhoto(photo.filename),
                      style: {
                        display: "inline-flex",
                        alignItems: "center",
                        gap: "6px",
                        padding: "4px 8px",
                        borderRadius: "5px",
                        border: `1px solid ${active ? PALETTE.orangeBorder : PALETTE.border}`,
                        background: active ? PALETTE.orangeBg : PALETTE.surface,
                        color: active ? PALETTE.ink : PALETTE.inkSecondary,
                        fontFamily: MONO,
                        fontSize: "10px",
                        cursor: "pointer",
                        maxWidth: "100%",
                      },
                    },
                    h("span", null, active ? "✓" : "○"),
                    h("span", { style: { overflowWrap: "anywhere" } }, photo.filename),
                    photo.sizeBytes > 0 &&
                      h("span", { style: { color: PALETTE.inkMuted, fontSize: "9px" } }, formatFileSize(photo.sizeBytes))
                  );
                })
              )
            : h(
                "div",
                {
                  style: {
                    fontFamily: MONO,
                    fontSize: "10.5px",
                    color: PALETTE.amber,
                    background: PALETTE.amberBg,
                    border: `1px solid ${PALETTE.amberBorder}`,
                    borderRadius: "6px",
                    padding: "7px 9px",
                  },
                },
                "Add inspection photos (.png/.jpg/.webp) to WORK_ORDERS/evidence/ and click PULSE / REFRESH."
              )
        ),

        // Optional print metrics + M2 record id
        h(
          "div",
          {
            style: {
              display: "grid",
              gridTemplateColumns: compact ? "repeat(2, minmax(0, 1fr))" : "repeat(4, minmax(0, 1fr))",
              gap: "6px",
            },
          },
          ...[
            ["TIME (MIN)", "actual_time_min", actualTimeMin, setActualTimeMin, "number", "opt"],
            ["MASS (G)", "actual_mass_g", actualMassG, setActualMassG, "number", "opt"],
            ["HUMAN (MIN)", "human_minutes", humanMinutes, setHumanMinutes, "number", "opt"],
            ["M2 ID", "record_memory_id", recordMemoryId, setRecordMemoryId, "text", "pm-wo-001"],
          ].map(([label, metaKey, val, setter, inputType, ph]) =>
            h(
              "label",
              { key: metaKey, style: { display: "flex", flexDirection: "column", gap: "3px", minWidth: 0 } },
              h(
                "span",
                { style: { fontFamily: MONO, fontSize: "9px", color: PALETTE.inkMuted } },
                label
              ),
              h("input", {
                type: inputType,
                step: inputType === "number" ? "0.1" : undefined,
                "data-rwc-meta": metaKey,
                placeholder: ph,
                value: val,
                onChange: e => setter(e.target.value),
                style: inputStyle,
              })
            )
          )
        ),

        submitError &&
          h(
            "div",
            {
              role: "alert",
              style: {
                fontFamily: MONO,
                fontSize: "10.5px",
                color: PALETTE.red,
                background: PALETTE.redBg,
                border: `1px solid ${PALETTE.redBorder}`,
                borderRadius: "6px",
                padding: "6px 9px",
              },
            },
            submitError
          ),

        h(
          "div",
          { style: { display: "flex", alignItems: "center", justifyContent: "flex-end", gap: "7px", flexWrap: "wrap" } },
          h(
            "button",
            {
              type: "button",
              onClick: onClose,
              style: {
                padding: "5px 10px",
                borderRadius: "5px",
                border: `1px solid ${PALETTE.border}`,
                background: PALETTE.surface,
                color: PALETTE.inkSecondary,
                fontFamily: MONO,
                fontSize: "10px",
                fontWeight: 600,
                cursor: "pointer",
              },
            },
            "CANCEL"
          ),
          h(
            "button",
            {
              type: "submit",
              disabled: submitting,
              "data-rwc-action": "submit-metrology",
              style: {
                padding: "5px 12px",
                borderRadius: "5px",
                border: `1px solid ${PALETTE.orange}`,
                background: submitting ? PALETTE.orangeBg : PALETTE.orange,
                color: "#FFFFFF",
                fontFamily: MONO,
                fontSize: "10.5px",
                fontWeight: 700,
                letterSpacing: "0.07em",
                cursor: submitting ? "wait" : "pointer",
                opacity: submitting ? 0.75 : 1,
              },
            },
            submitting ? "SETTLING..." : "SETTLE METROLOGY"
          )
        )
      );
    }

    function WorkOrderCard({ wo, evidencePhotos, compact, receipt, onSettled, onDismissReceipt }) {
      const { t } = useRwcI18n();
      const [drawerOpen, setDrawerOpen] = react.useState(false);
      const [magicLink, setMagicLink] = react.useState(null);
      const [magicBusy, setMagicBusy] = react.useState(false);
      const [magicCopied, setMagicCopied] = react.useState(false);
      const [magicErr, setMagicErr] = react.useState(null);
      const isCertified = wo.certified === true;
      const canSettle = !isCertified && Boolean(wo.filename) && (
        wo.awaitingMetrology || wo.status === "in_progress" || wo.status === "pending" || wo.verdict === "REWORK"
      );

      async function handleIssueMagicLink() {
        if (!wo.filename || magicBusy) return;
        setMagicBusy(true);
        setMagicErr(null);
        setMagicCopied(false);
        try {
          const origin = typeof window !== "undefined" && window.location ? window.location.origin : "http://127.0.0.1:8765";
          const res = await postJsonAction(RWC_WO_ISSUE_LINK_ROUTE, {
            work_order: wo.filename,
            base_url: origin,
          });
          setMagicLink(res);
        } catch (err) {
          setMagicErr(err && err.message ? String(err.message) : "Unable to issue mobile link");
        } finally {
          setMagicBusy(false);
        }
      }

      return h(
        "div",
        {
          "data-rwc-workorder": wo.id,
          style: {
            background: PALETTE.well,
            border: `1px solid ${isCertified ? PALETTE.greenBorder : PALETTE.amberBorder}`,
            borderRadius: "8px",
            padding: compact ? "10px" : "12px 14px",
            display: "flex",
            flexDirection: "column",
            gap: "8px",
            minWidth: 0,
          },
        },
        h(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
            },
          },
          h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "7px", flexWrap: "wrap" } },
            h(
              "span",
              {
                style: {
                  fontFamily: MONO,
                  fontSize: "12px",
                  fontWeight: 700,
                  color: PALETTE.ink,
                  letterSpacing: "0.04em",
                },
              },
              wo.id
            ),
            wo.goalId &&
              h(
                "span",
                {
                  style: {
                    fontFamily: MONO,
                    fontSize: "10px",
                    color: PALETTE.inkMuted,
                  },
                },
                wo.subgoalId ? `${wo.goalId} / ${wo.subgoalId}` : wo.goalId
              )
          ),
          h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
            h(Pill, {
              text: isCertified
                ? t("已认证通过", "CERTIFIED PASS")
                : (wo.status === "in_progress"
                  ? t("进行中", "IN PROGRESS")
                  : String(wo.status || "IN_PROGRESS").replace(/_/g, " ")),
              color: isCertified ? PALETTE.green : PALETTE.orangeGlow,
              bg: isCertified ? PALETTE.greenBg : PALETTE.orangeBg,
              border: isCertified ? PALETTE.greenBorder : PALETTE.orangeBorder,
            }),
            canSettle &&
              h(
                "button",
                {
                  type: "button",
                  "data-rwc-action": "issue-mobile-link",
                  disabled: magicBusy,
                  onClick: handleIssueMagicLink,
                  style: {
                    padding: "2px 8px",
                    borderRadius: "4px",
                    border: `1px solid ${PALETTE.border}`,
                    background: PALETTE.surface,
                    color: PALETTE.inkSecondary,
                    fontFamily: MONO,
                    fontSize: "10px",
                    fontWeight: 700,
                    letterSpacing: "0.06em",
                    cursor: magicBusy ? "wait" : "pointer",
                    whiteSpace: "nowrap",
                  },
                },
                magicBusy ? t("生成中...", "ISSUING...") : t("手机扫码验收", "MOBILE CHECK")
              ),
            canSettle &&
              h(
                "button",
                {
                  type: "button",
                  "data-rwc-action": "toggle-metrology-drawer",
                  "aria-expanded": drawerOpen,
                  onClick: () => setDrawerOpen(v => !v),
                  style: {
                    padding: "2px 8px",
                    borderRadius: "4px",
                    border: `1px solid ${PALETTE.orangeBorder}`,
                    background: drawerOpen ? PALETTE.surface : PALETTE.orangeBg,
                    color: PALETTE.ink,
                    fontFamily: MONO,
                    fontSize: "10px",
                    fontWeight: 700,
                    letterSpacing: "0.06em",
                    cursor: "pointer",
                    whiteSpace: "nowrap",
                  },
                },
                drawerOpen ? t("收起表单", "CLOSE") : t("录入实测", "LOG METROLOGY")
              )
          )
        ),
        !isCertified &&
          h(
            "div",
            {
              style: {
                display: "flex",
                alignItems: "center",
                gap: "8px",
                flexWrap: "wrap",
                padding: "6px 9px",
                borderRadius: "6px",
                background: PALETTE.amberBg,
                border: `1px solid ${PALETTE.amberBorder}`,
                fontFamily: SANS,
                fontSize: "11px",
                fontWeight: 600,
                color: PALETTE.amber,
              },
            },
            h("span", {
              "aria-hidden": "true",
              style: {
                width: "7px",
                height: "7px",
                borderRadius: "50%",
                background: PALETTE.amber,
                boxShadow: `0 0 6px ${PALETTE.amber}`,
                flexShrink: 0,
              },
            }),
            h("span", null, formatWorkOrderStageHeadline(wo, t))
          ),
        h(
          "div",
          {
            style: {
              display: "flex",
              flexWrap: "wrap",
              gap: "6px 12px",
              fontFamily: MONO,
              fontSize: "10.5px",
              color: PALETTE.inkSecondary,
            },
          },
          wo.printerModel && h("span", null, `${t("设备", "Device")}: ${wo.printerModel}`),
          wo.material && h("span", null, `${t("耗材", "Material")}: ${wo.material}`),
          wo.criteriaCount > 0 && h("span", null, `${t("验收项", "Checks")}: ${wo.criteriaCount}`),
          h(
            "span",
            null,
            `${t("结论", "Result")}: ${
              wo.verdict === "PASS"
                ? t("已通过", "PASS")
                : wo.verdict === "REWORK"
                  ? t("需返工", "REWORK")
                  : t("待验收", "PENDING")
            }`
          )
        ),
        wo.acceptanceEvidence &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10px",
                color: PALETTE.green,
                overflowWrap: "anywhere",
              },
            },
            `${t("证据", "Evidence")}: ${wo.acceptanceEvidence}`
          ),
        wo.observation &&
          h(
            "p",
            {
              style: {
                margin: 0,
                fontSize: "11.5px",
                lineHeight: 1.45,
                color: PALETTE.inkSecondary,
                overflowWrap: "anywhere",
              },
            },
            wo.observation
          ),
        magicErr &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10px",
                color: PALETTE.red,
                padding: "5px 8px",
                borderRadius: "5px",
                background: PALETTE.redBg,
                border: `1px solid ${PALETTE.redBorder}`,
              },
            },
            `MOBILE LINK ERROR: ${magicErr}`
          ),
        magicLink &&
          h(
            "div",
            {
              "data-rwc-magic-link": wo.id,
              style: {
                background: PALETTE.canvas,
                border: `1px solid ${PALETTE.orangeBorder}`,
                borderRadius: "7px",
                padding: "8px 10px",
                display: "flex",
                flexDirection: "column",
                gap: "6px",
              },
            },
            h(
              "div",
              { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px", flexWrap: "wrap" } },
              h(
                "span",
                { style: { fontFamily: MONO, fontSize: "10px", fontWeight: 700, color: PALETTE.orangeGlow } },
                `NONCE: ${magicLink.challenge_nonce}`
              ),
              h(
                "div",
                { style: { display: "inline-flex", gap: "6px" } },
                h(
                  "button",
                  {
                    type: "button",
                    onClick: () => {
                      if (typeof navigator !== "undefined" && navigator.clipboard) {
                        navigator.clipboard.writeText(magicLink.magic_url).then(() => setMagicCopied(true)).catch(() => {});
                      }
                    },
                    style: {
                      padding: "2px 7px",
                      borderRadius: "4px",
                      border: `1px solid ${PALETTE.border}`,
                      background: PALETTE.surface,
                      color: magicCopied ? PALETTE.green : PALETTE.ink,
                      fontFamily: MONO,
                      fontSize: "9.5px",
                      fontWeight: 700,
                      cursor: "pointer",
                    },
                  },
                  magicCopied ? "COPIED" : "COPY URL"
                ),
                h(
                  "a",
                  {
                    href: magicLink.magic_url,
                    target: "_blank",
                    rel: "noreferrer",
                    style: {
                      padding: "2px 7px",
                      borderRadius: "4px",
                      border: `1px solid ${PALETTE.orangeBorder}`,
                      background: PALETTE.orangeBg,
                      color: PALETTE.ink,
                      fontFamily: MONO,
                      fontSize: "9.5px",
                      fontWeight: 700,
                      textDecoration: "none",
                    },
                  },
                  "OPEN"
                )
              )
            ),
            h(
              "div",
              { style: { fontFamily: MONO, fontSize: "9.5px", color: PALETTE.inkMuted, overflowWrap: "anywhere" } },
              magicLink.magic_url
            )
          ),
        drawerOpen && canSettle &&
          h(MetrologySettlementDrawer, {
            wo,
            evidencePhotos,
            compact,
            onSettled,
            onClose: () => setDrawerOpen(false),
          }),
        receipt &&
          h(MetrologyReceiptBox, {
            receipt,
            onDismiss: onDismissReceipt,
          })
      );
    }

    function MemoryLedgerSection({ provenMemory, lastSyncMs, compact }) {
      const { t } = useRwcI18n();
      const [queryText, setQueryText] = react.useState("");
      const [selectedKind, setSelectedKind] = react.useState("all");
      const [searchState, setSearchState] = react.useState({
        loading: false,
        error: null,
        totalActive: null,
        matched: null,
        results: null,
      });

      const runSearch = react.useCallback((q, kind, signal) => {
        const params = new URLSearchParams();
        if (q.trim()) params.set("q", q.trim());
        if (kind && kind !== "all") params.set("kind", kind);
        params.set("limit", "20");
        const url = `${RWC_MEMORY_ROUTE}?${params.toString()}`;

        setSearchState(prev => Object.assign({}, prev, { loading: true, error: null }));
        fetch(url, {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
          headers: { accept: "application/json" },
          signal,
        })
          .then(async response => {
            const payload = await response.json().catch(() => null);
            if (!response.ok || !payload || payload.ok !== true) {
              throw new Error((payload && payload.message) ? payload.message : `HTTP ${response.status}`);
            }
            setSearchState({
              loading: false,
              error: null,
              totalActive: payload.total_active,
              matched: payload.matched,
              results: Array.isArray(payload.results) ? payload.results : [],
            });
          })
          .catch(err => {
            if (err && err.name === "AbortError") return;
            setSearchState(prev => Object.assign({}, prev, {
              loading: false,
              error: (err && err.message) ? String(err.message) : "Unable to query proven memory",
            }));
          });
      }, []);

      react.useEffect(() => {
        const controller = typeof AbortController === "function" ? new AbortController() : null;
        const delayMs = queryText.trim() ? 140 : 0;
        const timer = setTimeout(() => {
          runSearch(queryText, selectedKind, controller ? controller.signal : undefined);
        }, delayMs);
        return () => {
          clearTimeout(timer);
          if (controller) controller.abort();
        };
      }, [queryText, selectedKind, lastSyncMs, runSearch]);

      const memoryKindEntries = provenMemory && provenMemory.byKind
        ? Object.entries(provenMemory.byKind)
        : [];
      const isFiltering = Boolean(queryText.trim()) || selectedKind !== "all";
      const displayEntries = searchState.results !== null
        ? searchState.results
        : (provenMemory && Array.isArray(provenMemory.recentActive) ? provenMemory.recentActive : []);
      const totalActive = searchState.totalActive !== null
        ? searchState.totalActive
        : (provenMemory ? provenMemory.activeCount : 0);
      const matchedCount = searchState.matched !== null
        ? searchState.matched
        : displayEntries.length;

      return h(
        SectionCard,
        {
          eyebrow: t("已验证 M2 记忆账本", "VERIFIED M2 MEMORY LEDGER"),
          title: t("生效中的实证记忆", "Active Proven Memory"),
          compact,
          right: h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "5px", flexWrap: "wrap" } },
            h(Pill, {
              text: t(`${totalActive} 条生效`, `${totalActive} ACTIVE`),
              color: PALETTE.green,
              bg: PALETTE.greenBg,
              border: PALETTE.greenBorder,
            }),
            ...memoryKindEntries.map(([kind, count]) =>
              h(Pill, {
                key: kind,
                text: `${kind} ${count}`,
                color: PALETTE.inkSecondary,
                bg: PALETTE.well,
                border: PALETTE.borderSoft,
              })
            )
          ),
        },
        // Live search bar + kind filter chips
        h(
          "div",
          { style: { display: "flex", flexDirection: "column", gap: "7px" } },
          h(
            "div",
            { style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
            h("input", {
              type: "search",
              "data-rwc-input": "memory-search",
              "aria-label": t("搜索生效中的 M2 实证记忆", "Search active M2 proven memory"),
              placeholder: t("搜索 M2 实证条目、标签或证据...", "Search M2 claims, tags, or evidence..."),
              value: queryText,
              onChange: e => setQueryText(e.target.value),
              style: {
                flex: "1 1 200px",
                minWidth: 0,
                padding: "6px 10px",
                borderRadius: "6px",
                border: `1px solid ${queryText.trim() ? PALETTE.orangeBorder : PALETTE.border}`,
                background: PALETTE.well,
                color: PALETTE.ink,
                fontFamily: MONO,
                fontSize: "11px",
                outline: "none",
              },
            }),
            isFiltering &&
              h(
                "button",
                {
                  type: "button",
                  "data-rwc-action": "clear-memory-search",
                  onClick: () => {
                    setQueryText("");
                    setSelectedKind("all");
                  },
                  style: {
                    padding: "5px 9px",
                    borderRadius: "6px",
                    border: `1px solid ${PALETTE.border}`,
                    background: PALETTE.well,
                    color: PALETTE.inkSecondary,
                    fontFamily: MONO,
                    fontSize: "10px",
                    fontWeight: 600,
                    cursor: "pointer",
                  },
                },
                t("清除", "CLEAR")
              )
          ),
          h(
            "div",
            {
              style: {
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "8px",
                flexWrap: "wrap",
              },
            },
            h(
              "div",
              { style: { display: "flex", flexWrap: "wrap", gap: "4px" } },
              ...MEMORY_KIND_FILTERS.map(kind => {
                const active = selectedKind === kind;
                return h(
                  "button",
                  {
                    key: kind,
                    type: "button",
                    "data-rwc-kind-filter": kind,
                    "aria-pressed": active,
                    onClick: () => setSelectedKind(kind),
                    style: {
                      padding: "2px 7px",
                      borderRadius: "4px",
                      border: `1px solid ${active ? PALETTE.orangeBorder : PALETTE.borderSoft}`,
                      background: active ? PALETTE.orangeBg : PALETTE.well,
                      color: active ? PALETTE.ink : PALETTE.inkMuted,
                      fontFamily: MONO,
                      fontSize: "9.5px",
                      fontWeight: 700,
                      textTransform: "uppercase",
                      letterSpacing: "0.06em",
                      cursor: "pointer",
                    },
                  },
                  kind
                );
              })
            ),
            h(
              "span",
              {
                "data-rwc-memory-meta": "summary",
                style: {
                  fontFamily: MONO,
                  fontSize: "9.5px",
                  color: PALETTE.inkMuted,
                  letterSpacing: "0.06em",
                },
              },
              searchState.loading
                ? t("检索中...", "SEARCHING M2...")
                : t(`匹配 ${matchedCount} / ${totalActive} 条生效`, `MATCHED ${matchedCount} / ${totalActive} ACTIVE`)
            )
          )
        ),

        searchState.error &&
          h(
            "div",
            {
              role: "alert",
              style: {
                fontFamily: MONO,
                fontSize: "10.5px",
                color: PALETTE.red,
                background: PALETTE.redBg,
                border: `1px solid ${PALETTE.redBorder}`,
                borderRadius: "6px",
                padding: "6px 9px",
              },
            },
            searchState.error
          ),

        displayEntries.length > 0
          ? h(
              "div",
              {
                "data-rwc-memory-results": "list",
                style: { display: "flex", flexDirection: "column", gap: "6px" },
              },
              ...displayEntries.map(mem => {
                const verifiedAt = mem.verified_at || mem.verifiedAt || null;
                const tags = Array.isArray(mem.tags) ? mem.tags : [];
                return h(
                  "div",
                  {
                    key: mem.id || mem.claim,
                    "data-rwc-memory-item": mem.id || "",
                    style: {
                      background: PALETTE.well,
                      border: `1px solid ${PALETTE.borderSoft}`,
                      borderRadius: "7px",
                      padding: "8px 10px",
                      display: "flex",
                      flexDirection: "column",
                      gap: "4px",
                    },
                  },
                  h(
                    "div",
                    {
                      style: {
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "8px",
                        flexWrap: "wrap",
                      },
                    },
                    h(
                      "div",
                      { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
                      h(
                        "span",
                        {
                          style: {
                            fontFamily: MONO,
                            fontSize: "10.5px",
                            fontWeight: 700,
                            color: PALETTE.orangeGlow,
                          },
                        },
                        mem.id
                      ),
                      h(Pill, {
                        text: mem.kind,
                        color: mem.kind === "pitfall"
                          ? PALETTE.amber
                          : mem.kind === "acceptance"
                            ? PALETTE.green
                            : PALETTE.inkSecondary,
                        bg: mem.kind === "pitfall"
                          ? PALETTE.amberBg
                          : mem.kind === "acceptance"
                            ? PALETTE.greenBg
                            : "rgba(244,241,234,0.05)",
                        border: mem.kind === "pitfall"
                          ? PALETTE.amberBorder
                          : mem.kind === "acceptance"
                            ? PALETTE.greenBorder
                            : PALETTE.borderSoft,
                      }),
                      queryText.trim() && typeof mem.score === "number" &&
                        h(
                          "span",
                          { style: { fontFamily: MONO, fontSize: "9.5px", color: PALETTE.inkMuted } },
                          `SCORE ${mem.score.toFixed(1)}`
                        )
                    ),
                    verifiedAt &&
                      h(
                        "span",
                        { style: { fontFamily: MONO, fontSize: "9.5px", color: PALETTE.inkMuted } },
                        String(verifiedAt).slice(0, 10)
                      )
                  ),
                  h(
                    "div",
                    {
                      style: {
                        fontSize: compact ? "11.5px" : "12px",
                        lineHeight: 1.4,
                        color: PALETTE.ink,
                        overflowWrap: "anywhere",
                      },
                    },
                    mem.claim
                  ),
                  mem.evidence &&
                    h(
                      "div",
                      {
                        style: {
                          fontFamily: MONO,
                          fontSize: "10px",
                          color: PALETTE.inkMuted,
                          overflowWrap: "anywhere",
                        },
                      },
                      `EV: ${mem.evidence}`
                    ),
                  tags.length > 0 &&
                    h(
                      "div",
                      { style: { display: "flex", flexWrap: "wrap", gap: "4px", marginTop: "2px" } },
                      ...tags.map(tag =>
                        h(
                          "span",
                          {
                            key: tag,
                            style: {
                              fontFamily: MONO,
                              fontSize: "9px",
                              color: PALETTE.inkSecondary,
                              background: PALETTE.surface,
                              border: `1px solid ${PALETTE.borderSoft}`,
                              borderRadius: "4px",
                              padding: "1px 5px",
                            },
                          },
                          `#${tag}`
                        )
                      )
                    )
                );
              })
            )
          : h(
              "div",
              {
                style: {
                  background: PALETTE.well,
                  border: `1px solid ${PALETTE.borderSoft}`,
                  borderRadius: "8px",
                  padding: "10px 12px",
                  fontFamily: MONO,
                  fontSize: "11px",
                  color: PALETTE.inkMuted,
                },
              },
              isFiltering
                ? "No active M2 entries match the current query or kind filter."
                : "M2 ledger ready for verified entries."
            )
      );
    }

    function PulseDirectiveBanner({ pulse, compact, refreshing, phase, onRefresh }) {
      const { t } = useRwcI18n();
      const tone = getPulsePriorityTone(pulse && pulse.priority);
      const tools = pulse && Array.isArray(pulse.recommended_tools) ? pulse.recommended_tools : [];
      const gapPct = pulse && typeof pulse.goal_gap === "number" ? Math.round(pulse.goal_gap * 100) : null;

      return h(
        "section",
        {
          "aria-label": "Autonomous Pulse Directive",
          style: {
            background: "linear-gradient(135deg, rgba(18, 21, 24, 0.98) 0%, rgba(23, 27, 32, 0.96) 100%)",
            border: `1px solid ${pulse ? tone.border : PALETTE.border}`,
            borderLeft: `3px solid ${pulse ? tone.color : PALETTE.inkMuted}`,
            borderRadius: "10px",
            padding: compact ? "11px 12px" : "14px 16px",
            display: "flex",
            flexDirection: "column",
            gap: compact ? "9px" : "11px",
            minWidth: 0,
            boxShadow: pulse ? `0 0 24px ${tone.bg}` : "none",
          },
        },
        h(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
            },
          },
          h(
            "div",
            {
              style: {
                display: "flex",
                alignItems: "center",
                gap: "7px",
                flexWrap: "wrap",
                minWidth: 0,
              },
            },
            h("span", {
              "aria-hidden": "true",
              style: {
                width: "8px",
                height: "8px",
                borderRadius: "50%",
                background: tone.color,
                boxShadow: pulse ? `0 0 8px ${tone.color}` : "none",
                flexShrink: 0,
              },
            }),
            h(
              "span",
              {
                style: {
                  fontFamily: MONO,
                  fontSize: "10px",
                  fontWeight: 700,
                  letterSpacing: "0.14em",
                  textTransform: "uppercase",
                  color: PALETTE.ink,
                },
              },
              t("自驱脉冲指令", "AUTONOMOUS PULSE DIRECTIVE")
            ),
            h(Pill, {
              text: pulse ? tone.label : phase === "loading" ? t("脉冲中", "PULSING") : t("待命", "STANDBY"),
              color: tone.color,
              bg: tone.bg,
              border: tone.border,
            }),
            pulse &&
              h(Pill, {
                text: pulse.requires_human ? t("需创始人确认", "FOUNDER STEP") : t("自主推进", "AUTONOMOUS"),
                color: pulse.requires_human ? PALETTE.amber : PALETTE.green,
                bg: pulse.requires_human ? PALETTE.amberBg : PALETTE.greenBg,
                border: pulse.requires_human ? PALETTE.amberBorder : PALETTE.greenBorder,
              })
          ),
          h(
            "button",
            {
              type: "button",
              disabled: refreshing,
              "aria-label": t("运行自驱脉冲并刷新 RWC 状态", "Run autonomous pulse and refresh RWC status"),
              onClick: onRefresh,
              style: {
                display: "inline-flex",
                alignItems: "center",
                gap: "6px",
                padding: compact ? "4px 9px" : "5px 11px",
                borderRadius: "6px",
                border: `1px solid ${PALETTE.orangeBorder}`,
                background: refreshing ? "rgba(255, 84, 22, 0.08)" : PALETTE.orangeBg,
                color: PALETTE.ink,
                fontFamily: MONO,
                fontSize: "10.5px",
                fontWeight: 700,
                letterSpacing: "0.07em",
                cursor: refreshing ? "wait" : "pointer",
                opacity: refreshing ? 0.7 : 1,
                whiteSpace: "nowrap",
              },
            },
            refreshing ? t("刷新中...", "PULSING...") : t("刷新脉冲", "PULSE / REFRESH")
          )
        ),
        pulse
          ? h(
              react.Fragment,
              null,
              h(
                "div",
                {
                  style: {
                    display: "grid",
                    gridTemplateColumns: compact ? "repeat(2, minmax(0, 1fr))" : "repeat(4, minmax(0, 1fr))",
                    gap: "7px",
                  },
                },
                ...[
                  [t("当前动作", "ACTION"), pulse.action_kind || "none", PALETTE.ink],
                  [t("目标对象", "TARGET"), pulse.target_id || t("无", "NONE"), pulse.target_id ? tone.color : PALETTE.inkMuted],
                  [t("灵魂谱系", "LINEAGE"), pulse.lineage_id || t("待命", "STANDBY"), PALETTE.orangeGlow],
                  [
                    t("目标缺口", "GOAL GAP"),
                    t(
                      `${pulse.open_units ?? 0}/${pulse.total_units ?? 0} 未完成${gapPct !== null ? ` · ${gapPct}%` : ""}`,
                      `${pulse.open_units ?? 0}/${pulse.total_units ?? 0} OPEN${gapPct !== null ? ` · ${gapPct}%` : ""}`
                    ),
                    PALETTE.inkSecondary,
                  ],
                ].map(([label, val, valColor]) =>
                  h(
                    "div",
                    {
                      key: label,
                      style: {
                        background: PALETTE.well,
                        border: `1px solid ${PALETTE.borderSoft}`,
                        borderRadius: "6px",
                        padding: "6px 8px",
                        display: "flex",
                        flexDirection: "column",
                        gap: "2px",
                        minWidth: 0,
                      },
                    },
                    h(
                      "span",
                      {
                        style: {
                          fontFamily: MONO,
                          fontSize: "9px",
                          letterSpacing: "0.1em",
                          color: PALETTE.inkMuted,
                          textTransform: "uppercase",
                        },
                      },
                      label
                    ),
                    h(
                      "span",
                      {
                        style: {
                          fontFamily: MONO,
                          fontSize: compact ? "10.5px" : "11px",
                          fontWeight: 700,
                          color: valColor,
                          overflowWrap: "anywhere",
                        },
                      },
                      val
                    )
                  )
                )
              ),
              pulse.reason &&
                h(
                  "div",
                  {
                    style: {
                      borderLeft: `2px solid ${tone.color}`,
                      paddingLeft: "10px",
                      fontSize: compact ? "11.5px" : "12.5px",
                      lineHeight: 1.48,
                      color: PALETTE.inkSecondary,
                      overflowWrap: "anywhere",
                    },
                  },
                  pulse.reason
                ),
              tools.length > 0 &&
                h(
                  "div",
                  {
                    style: {
                      display: "flex",
                      alignItems: "center",
                      flexWrap: "wrap",
                      gap: "5px",
                      paddingTop: "4px",
                      borderTop: `1px solid ${PALETTE.borderSoft}`,
                    },
                  },
                  h(
                    "span",
                    {
                      style: {
                        fontFamily: MONO,
                        fontSize: "9.5px",
                        letterSpacing: "0.1em",
                        color: PALETTE.inkMuted,
                        textTransform: "uppercase",
                        marginRight: "3px",
                      },
                    },
                    t("建议工具", "RECOMMENDED TOOLS")
                  ),
                  ...tools.map(toolName =>
                    h(
                      "span",
                      {
                        key: toolName,
                        style: {
                          fontFamily: MONO,
                          fontSize: "10px",
                          fontWeight: 600,
                          color: PALETTE.ink,
                          background: PALETTE.well,
                          border: `1px solid ${PALETTE.border}`,
                          borderRadius: "4px",
                          padding: "2px 7px",
                          letterSpacing: "0.03em",
                        },
                      },
                      toolName
                    )
                  )
                )
            )
          : h(
              "div",
              {
                style: {
                  fontFamily: MONO,
                  fontSize: "11px",
                  color: PALETTE.inkMuted,
                  lineHeight: 1.45,
                },
              },
              phase === "loading"
                ? "Evaluating live M0–M2 pulse directive..."
                : "Bootstrap M0–M2 runtime state or click PULSE / REFRESH to evaluate the next directive."
            )
      );
    }

    function parseAmsSwatchHex(rawColor) {
      const hex = String(rawColor || "").replace(/^#/, "").trim();
      if (/^[0-9a-fA-F]{8}$/.test(hex)) return `#${hex.slice(0, 6)}`;
      if (/^[0-9a-fA-F]{6}$/.test(hex)) return `#${hex}`;
      return "#6B7280";
    }

    function ThermalSparkline({ samples }) {
      const { t } = useRwcI18n();
      if (!Array.isArray(samples) || samples.length === 0) return null;
      const W = 320;
      const H = 64;
      const PAD_X = 6;
      const PAD_Y = 8;
      const vals = [];
      for (const s of samples) {
        if (typeof s.noz === "number" && Number.isFinite(s.noz)) vals.push(s.noz);
        if (typeof s.bed === "number" && Number.isFinite(s.bed)) vals.push(s.bed);
      }
      if (vals.length === 0) return null;
      const minV = Math.max(0, Math.floor(Math.min(...vals) - 4));
      const maxV = Math.max(minV + 10, Math.ceil(Math.max(...vals) + 6));
      const span = Math.max(1, maxV - minV);
      const xAt = idx =>
        samples.length <= 1
          ? W / 2
          : PAD_X + (idx / (samples.length - 1)) * (W - PAD_X * 2);
      const yAt = v => PAD_Y + (1 - (v - minV) / span) * (H - PAD_Y * 2);

      const nozPts = samples
        .map((s, i) => (typeof s.noz === "number" ? `${xAt(i).toFixed(1)},${yAt(s.noz).toFixed(1)}` : null))
        .filter(Boolean);
      const bedPts = samples
        .map((s, i) => (typeof s.bed === "number" ? `${xAt(i).toFixed(1)},${yAt(s.bed).toFixed(1)}` : null))
        .filter(Boolean);
      const latest = samples[samples.length - 1];

      return h(
        "div",
        {
          style: {
            background: PALETTE.well,
            border: `1px solid ${PALETTE.borderSoft}`,
            borderRadius: "6px",
            padding: "8px 10px",
            display: "flex",
            flexDirection: "column",
            gap: "6px",
          },
        },
        h(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
              fontFamily: MONO,
              fontSize: "9.5px",
            },
          },
          h("span", { style: { color: PALETTE.inkMuted, letterSpacing: "0.08em" } }, t(`实时温控曲线（${samples.length} 次采样）`, `THERMAL TELEMETRY (${samples.length} SAMPLE${samples.length === 1 ? "" : "S"})`)),
          h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "10px" } },
            h("span", { style: { color: PALETTE.orangeGlow } }, `● ${t("喷头", "NOZ")} ${latest.noz != null ? `${latest.noz}°C` : "--"}`),
            h("span", { style: { color: "#38BDF8" } }, `● ${t("热床", "BED")} ${latest.bed != null ? `${latest.bed}°C` : "--"}`),
            h("span", { style: { color: PALETTE.inkMuted } }, `[${minV}–${maxV}°C]`)
          )
        ),
        h(
          "svg",
          {
            viewBox: `0 0 ${W} ${H}`,
            width: "100%",
            height: "64",
            role: "img",
            "aria-label": "Live nozzle and bed temperature sparkline",
            style: { display: "block", overflow: "visible" },
          },
          h("line", { x1: PAD_X, y1: PAD_Y, x2: W - PAD_X, y2: PAD_Y, stroke: "rgba(244,241,234,0.08)", strokeWidth: 1 }),
          h("line", { x1: PAD_X, y1: H / 2, x2: W - PAD_X, y2: H / 2, stroke: "rgba(244,241,234,0.06)", strokeWidth: 1, strokeDasharray: "3 3" }),
          h("line", { x1: PAD_X, y1: H - PAD_Y, x2: W - PAD_X, y2: H - PAD_Y, stroke: "rgba(244,241,234,0.08)", strokeWidth: 1 }),
          bedPts.length >= 2 &&
            h("polyline", {
              fill: "none",
              stroke: "#38BDF8",
              strokeWidth: 2,
              strokeLinejoin: "round",
              strokeLinecap: "round",
              points: bedPts.join(" "),
            }),
          nozPts.length >= 2 &&
            h("polyline", {
              fill: "none",
              stroke: PALETTE.orange,
              strokeWidth: 2.2,
              strokeLinejoin: "round",
              strokeLinecap: "round",
              points: nozPts.join(" "),
            }),
          ...samples.map((s, i) =>
            h(
              react.Fragment,
              { key: `${s.ts}-${i}` },
              typeof s.bed === "number" &&
                h("circle", { cx: xAt(i), cy: yAt(s.bed), r: i === samples.length - 1 ? 3.2 : 2, fill: "#38BDF8" }),
              typeof s.noz === "number" &&
                h("circle", { cx: xAt(i), cy: yAt(s.noz), r: i === samples.length - 1 ? 3.4 : 2, fill: PALETTE.orange })
            )
          )
        )
      );
    }

    // ---- 2.5D Isometric Math & Live Hardware Diorama Primitives ----
    function createIsoProjector(ox, oy, scale) {
      const cos30 = 0.8660254;
      const sin30 = 0.5;
      return (x, y, z = 0) => [
        +(ox + (x - y) * cos30 * scale).toFixed(1),
        +(oy + (x + y) * sin30 * scale - z * scale).toFixed(1),
      ];
    }

    function isoPts(pts) {
      return pts.map(([x, y]) => `${x},${y}`).join(" ");
    }

    function isoBoxFaces(proj, x, y, z, dx, dy, dz) {
      const p000 = proj(x, y, z);
      const p100 = proj(x + dx, y, z);
      const p110 = proj(x + dx, y + dy, z);
      const p010 = proj(x, y + dy, z);
      const p001 = proj(x, y, z + dz);
      const p101 = proj(x + dx, y, z + dz);
      const p111 = proj(x + dx, y + dy, z + dz);
      const p011 = proj(x, y + dy, z + dz);
      return {
        top: isoPts([p001, p101, p111, p011]),
        left: isoPts([p011, p111, p110, p010]),
        right: isoPts([p101, p111, p110, p100]),
        bottom: isoPts([p000, p100, p110, p010]),
        centerTop: proj(x + dx * 0.5, y + dy * 0.5, z + dz),
      };
    }

    function IsoPrism({ proj, x, y, z, dx, dy, dz, topFill, leftFill, rightFill, stroke = "rgba(244,241,234,0.12)", strokeWidth = 0.8, opacity = 1 }) {
      const f = isoBoxFaces(proj, x, y, z, dx, dy, dz);
      return h(
        "g",
        { opacity },
        h("polygon", { points: f.left, fill: leftFill, stroke, strokeWidth, strokeLinejoin: "round" }),
        h("polygon", { points: f.right, fill: rightFill, stroke, strokeWidth, strokeLinejoin: "round" }),
        h("polygon", { points: f.top, fill: topFill, stroke, strokeWidth, strokeLinejoin: "round" })
      );
    }

    function IsometricPrinterTwin({ data, gcodeStateRaw, gcodeState, lightText, amsSlots, liveConnected, compact }) {
      const { t } = useRwcI18n();
      const isoChars = useIsoCharacters();
      const [tilt, setTilt] = react.useState({ rx: 0, ry: 0 });
      const [previewMotion, setPreviewMotion] = react.useState(false);

      const bedTemp = data && data.bed_temp_c != null ? Number(data.bed_temp_c) : 23;
      const nozzleTemp = data && data.nozzle_temp_c != null ? Number(data.nozzle_temp_c) : 28;
      const pctRaw = data && data.mc_percent != null
        ? Number(data.mc_percent)
        : (data && data.progress_pct != null ? Number(data.progress_pct) : 100);
      const pct = Math.max(0, Math.min(100, Number.isFinite(pctRaw) ? pctRaw : 0));
      const isPrinting = gcodeStateRaw === "RUNNING" || gcodeStateRaw === "PREPARE" || previewMotion;
      const isFinished = !isPrinting && (gcodeStateRaw === "FINISH" || pct >= 100);
      const lightOn = lightText === "ON";
      const bedWarmth = Math.max(0, Math.min(1, (bedTemp - 28) / 55));
      const partHeight = 0.28 + (pct / 100) * 1.45;
      const spoolCount = Math.max(1, Math.min(4, amsSlots.length || 4));
      const spoolColors = [
        ["#FF6B35", "#CC3D0A", "#8F2905"],
        ["#CBD5E1", "#94A3B8", "#64748B"],
        ["#34D399", "#10B981", "#047857"],
        ["#60A5FA", "#3B82F6", "#1D4ED8"],
      ];

      const proj = createIsoProjector(178, 156, 19.0);
      const baseShadow = isoBoxFaces(proj, -2.25, -2.25, -0.05, 4.7, 4.7, 0.05);
      const glassFront = isoBoxFaces(proj, -1.95, -1.95, 0.65, 3.9, 3.9, 3.6);
      const bedFace = isoBoxFaces(proj, -1.55, -1.55, 0.88, 3.1, 3.1, 0.14);
      const railL1 = proj(-1.75, -0.25, 3.75);
      const railL2 = proj(1.75, -0.25, 3.75);
      const railR1 = proj(-0.25, -1.75, 3.75);
      const railR2 = proj(-0.25, 1.75, 3.75);
      const ptfeStart = proj(3.05, -0.7, 2.35);
      const ptfeCtrl = proj(2.3, -1.6, 5.1);
      const ptfeEnd = proj(0.6, -1.4, 4.35);

      function handleMove(e) {
        const rect = e.currentTarget.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const nx = (e.clientX - rect.left) / rect.width - 0.5;
        const ny = (e.clientY - rect.top) / rect.height - 0.5;
        setTilt({ rx: +(-ny * 9).toFixed(2), ry: +(nx * 11).toFixed(2) });
      }

      return h(
        "div",
        {
          "data-rwc-iso-printer": "true",
          onMouseMove: handleMove,
          onMouseLeave: () => setTilt({ rx: 0, ry: 0 }),
          className: "rwc-iso-stage-shell",
          style: {
            position: "relative",
            background: "radial-gradient(ellipse 85% 75% at 50% 42%, rgba(255, 84, 22, 0.11) 0%, rgba(15, 19, 24, 0.96) 66%, #0B0E12 100%)",
            border: `1px solid ${liveConnected ? PALETTE.greenBorder : PALETTE.border}`,
            borderRadius: "9px",
            padding: compact ? "8px 10px" : "10px 12px",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            gap: "6px",
            overflow: "hidden",
            minHeight: compact ? "210px" : "232px",
          },
        },
        h(
          "div",
          { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "6px", zIndex: 2 } },
          h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "6px" } },
            h("span", {
              className: liveConnected ? "rwc-iso-dot-pulse" : "",
              style: {
                width: "7px",
                height: "7px",
                borderRadius: "999px",
                background: isPrinting ? PALETTE.orange : (liveConnected ? PALETTE.green : PALETTE.inkMuted),
                boxShadow: isPrinting ? `0 0 10px ${PALETTE.orange}` : (liveConnected ? `0 0 8px ${PALETTE.green}` : "none"),
              },
            }),
            h(
              "span",
              { style: { fontFamily: MONO, fontSize: "9.5px", fontWeight: 700, letterSpacing: "0.08em", color: PALETTE.ink } },
              t("2.5D 工坊 · P2S", "2.5D WORKSHOP · P2S")
            )
          ),
          h(
            "button",
            {
              type: "button",
              className: "rwc-iso-btn",
              "data-rwc-action": "toggle-printer-25d-preview",
              onClick: () => setPreviewMotion(v => !v),
              title: t("仅切换前端 2.5D 动效演示，不会向真机下发指令", "Visual-only 2.5D animation preview (sends zero printer commands)"),
              style: {
                padding: "2px 7px",
                borderRadius: "4px",
                border: `1px solid ${previewMotion ? PALETTE.orangeBorder : PALETTE.border}`,
                background: previewMotion ? PALETTE.orangeBg : "rgba(18,21,24,0.85)",
                color: previewMotion ? PALETTE.orangeGlow : PALETTE.inkSecondary,
                fontFamily: MONO,
                fontSize: "9px",
                fontWeight: 700,
                cursor: "pointer",
              },
            },
            previewMotion ? t("演示中", "FX ON") : t("演示 2.5D 动效", "DEMO MOTION")
          )
        ),
        h(
          "div",
          {
            className: "rwc-iso-tilt-plane",
            style: {
              transform: `perspective(900px) rotateX(${tilt.rx}deg) rotateY(${tilt.ry}deg)`,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              width: "100%",
              flex: 1,
            },
          },
          h(
            "svg",
            {
              viewBox: "0 0 384 226",
              width: "100%",
              style: { maxHeight: compact ? "184px" : "206px", display: "block", overflow: "visible" },
              role: "img",
              "aria-label": t("拓竹 P2S 2.5D 等轴测数字孪生与小人工坊", "Bambu Lab P2S 2.5D isometric digital twin workshop"),
            },
            h(
              "defs",
              null,
              h(
                "radialGradient",
                { id: "rwc-p2s-bed-heat", cx: "50%", cy: "50%", r: "58%" },
                h("stop", { offset: "0%", stopColor: isPrinting || bedWarmth > 0.15 ? "#FF5416" : "#38BDF8", stopOpacity: isPrinting ? "0.42" : String((0.12 + bedWarmth * 0.35).toFixed(2)) }),
                h("stop", { offset: "100%", stopColor: "#141920", stopOpacity: "0.05" })
              ),
              h(
                "linearGradient",
                { id: "rwc-p2s-glass", x1: "0%", y1: "0%", x2: "100%", y2: "100%" },
                h("stop", { offset: "0%", stopColor: "#F4F1EA", stopOpacity: lightOn ? "0.14" : "0.08" }),
                h("stop", { offset: "45%", stopColor: "#94A3B8", stopOpacity: "0.02" }),
                h("stop", { offset: "100%", stopColor: "#F4F1EA", stopOpacity: "0.06" })
              )
            ),
            // Floor isometric apron grid
            ...[-4, -3, -2, -1, 0, 1, 2, 3, 4, 5].map(i => {
              const a1 = proj(i, -3, 0);
              const a2 = proj(i, 4.2, 0);
              const b1 = proj(-4, i, 0);
              const b2 = proj(5.8, i, 0);
              return h(
                "g",
                { key: `pg-${i}`, opacity: 0.2 },
                h("line", { x1: a1[0], y1: a1[1], x2: a2[0], y2: a2[1], stroke: "#475569", strokeWidth: 0.6 }),
                i <= 4 && h("line", { x1: b1[0], y1: b1[1], x2: b2[0], y2: b2[1], stroke: "#475569", strokeWidth: 0.6 })
              );
            }),
            // Cast floor shadow under P2S
            h("polygon", { points: baseShadow.bottom, fill: "rgba(0,0,0,0.58)" }),
            // P2S Base pedestal
            h(IsoPrism, { proj, x: -2.0, y: -2.0, z: 0, dx: 4.0, dy: 4.0, dz: 0.62, topFill: "#262C35", leftFill: "#1A1F26", rightFill: "#11151B" }),
            // Back walls inside chamber
            h(IsoPrism, { proj, x: -2.0, y: -2.0, z: 0.62, dx: 4.0, dy: 0.22, dz: 3.65, topFill: "#2E3540", leftFill: "#1A1F26", rightFill: "#14181F" }),
            h(IsoPrism, { proj, x: -2.0, y: -1.78, z: 0.62, dx: 0.22, dy: 3.78, dz: 3.65, topFill: "#2E3540", leftFill: "#1E242D", rightFill: "#12161D" }),
            // Chamber LED light glow when ON
            lightOn && h("polygon", {
              points: glassFront.top,
              fill: "rgba(255, 245, 224, 0.14)",
              stroke: "rgba(255, 245, 224, 0.45)",
              strokeWidth: 1,
            }),
            // Heated PEI build plate
            h(IsoPrism, { proj, x: -1.55, y: -1.55, z: 0.72, dx: 3.1, dy: 3.1, dz: 0.16, topFill: "#28303B", leftFill: "#1F2630", rightFill: "#161B22", stroke: bedWarmth > 0.15 || isPrinting ? "rgba(255,107,53,0.55)" : "rgba(244,241,234,0.14)" }),
            h("polygon", { points: bedFace.top, fill: "url(#rwc-p2s-bed-heat)" }),
            // Growing 2.5D Printed Organ on bed
            h(
              "g",
              { className: isPrinting ? "rwc-iso-part-glow" : "" },
              h(IsoPrism, {
                proj,
                x: -0.78,
                y: -0.62,
                z: 0.88,
                dx: 1.56,
                dy: 1.24,
                dz: partHeight,
                topFill: isPrinting ? "#FF6B35" : (pct >= 100 ? "#FF5416" : "#EA580C"),
                leftFill: "#C2410C",
                rightFill: "#9A3412",
                stroke: "rgba(255, 237, 213, 0.32)",
                strokeWidth: 0.85,
              }),
              // Top dovetail boss feature
              pct > 55 && h(IsoPrism, {
                proj,
                x: -0.38,
                y: -0.32,
                z: 0.88 + partHeight,
                dx: 0.76,
                dy: 0.64,
                dz: 0.34,
                topFill: "#FF8A5B",
                leftFill: "#E5480F",
                rightFill: "#B4370A",
                stroke: "rgba(255, 237, 213, 0.42)",
                strokeWidth: 0.7,
              })
            ),
            // CoreXY Carbon Gantry Rails + Moving Extruder Head
            h(
              "g",
              { className: isPrinting ? "rwc-iso-gantry-active" : "rwc-iso-gantry-idle" },
              h("line", { x1: railL1[0], y1: railL1[1], x2: railL2[0], y2: railL2[1], stroke: "#64748B", strokeWidth: 2.1, strokeLinecap: "round" }),
              h("line", { x1: railR1[0], y1: railR1[1], x2: railR2[0], y2: railR2[1], stroke: "#475569", strokeWidth: 1.6, strokeLinecap: "round" }),
              h(IsoPrism, {
                proj,
                x: -0.45,
                y: -0.45,
                z: 3.12,
                dx: 0.78,
                dy: 0.78,
                dz: 0.82,
                topFill: "#3B4452",
                leftFill: "#252B34",
                rightFill: "#1A1F26",
                stroke: isPrinting ? "rgba(255,107,53,0.75)" : "rgba(244,241,234,0.22)",
              }),
              // Glowing nozzle tip + laser extrusion spark when active
              (() => {
                const tip = proj(-0.06, -0.06, 2.95);
                return h(
                  "g",
                  null,
                  h("circle", { cx: tip[0], cy: tip[1], r: isPrinting ? 3.2 : 2.1, fill: isPrinting ? "#FF6B35" : "#22C55E" }),
                  isPrinting && h("circle", { cx: tip[0], cy: tip[1], r: 7.5, fill: "rgba(255, 84, 22, 0.25)", className: "rwc-iso-dot-pulse" })
                );
              })()
            ),
            // Front corner aluminum vertical pillars
            h(IsoPrism, { proj, x: 1.76, y: -2.0, z: 0.62, dx: 0.24, dy: 0.24, dz: 3.65, topFill: "#475569", leftFill: "#2D3540", rightFill: "#1F2630" }),
            h(IsoPrism, { proj, x: -2.0, y: 1.76, z: 0.62, dx: 0.24, dy: 0.24, dz: 3.65, topFill: "#475569", leftFill: "#2D3540", rightFill: "#1F2630" }),
            h(IsoPrism, { proj, x: 1.76, y: 1.76, z: 0.62, dx: 0.24, dy: 0.24, dz: 3.65, topFill: "#525E6E", leftFill: "#333C48", rightFill: "#222933" }),
            // Translucent smoked front glass door + specular streak
            h("polygon", { points: glassFront.left, fill: "url(#rwc-p2s-glass)", stroke: "rgba(244,241,234,0.16)", strokeWidth: 0.8 }),
            h("polygon", { points: glassFront.right, fill: "url(#rwc-p2s-glass)", stroke: "rgba(244,241,234,0.11)", strokeWidth: 0.8 }),
            // Top dark anodized bezel rim
            h(IsoPrism, { proj, x: -2.0, y: -2.0, z: 4.27, dx: 4.0, dy: 4.0, dz: 0.28, topFill: "#262C36", leftFill: "#1D222A", rightFill: "#14181F", stroke: "rgba(244,241,234,0.18)" }),
            // Top glass viewport
            (() => {
              const lid = isoBoxFaces(proj, -1.55, -1.55, 4.55, 3.1, 3.1, 0.02);
              return h("polygon", { points: lid.top, fill: lightOn ? "rgba(255,244,220,0.16)" : "rgba(15,23,42,0.55)", stroke: "rgba(244,241,234,0.18)", strokeWidth: 0.7 });
            })(),
            // Side 2.5D AMS 4-Spool Unit + PTFE Bowden arc
            h(IsoPrism, { proj, x: 2.55, y: -1.65, z: 0, dx: 1.55, dy: 3.3, dz: 1.25, topFill: "#282F39", leftFill: "#1B2028", rightFill: "#12161C", stroke: "rgba(244,241,234,0.14)" }),
            ...Array.from({ length: spoolCount }).map((_, idx) => {
              const c = spoolColors[idx % spoolColors.length];
              return h(IsoPrism, {
                key: `spool-${idx}`,
                proj,
                x: 2.78,
                y: -1.35 + idx * 0.74,
                z: 1.25,
                dx: 1.08,
                dy: 0.48,
                dz: 0.78,
                topFill: c[0],
                leftFill: c[1],
                rightFill: c[2],
                stroke: "rgba(255,255,255,0.2)",
                strokeWidth: 0.6,
              });
            }),
            // PTFE Filament Feed Tube with animated flow dash when printing
            h("path", {
              d: `M ${ptfeStart[0]} ${ptfeStart[1]} Q ${ptfeCtrl[0]} ${ptfeCtrl[1]} ${ptfeEnd[0]} ${ptfeEnd[1]}`,
              fill: "none",
              stroke: isPrinting ? "#FF6B35" : "rgba(203, 213, 225, 0.45)",
              strokeWidth: isPrinting ? 2.1 : 1.5,
              strokeDasharray: isPrinting ? "5 4" : "none",
              className: isPrinting ? "rwc-iso-packet-fast" : "",
              strokeLinecap: "round",
            }),
            // Front-left apron metrology mat + miniature finished organ for courier_metro to inspect
            h(IsoPrism, {
              proj,
              x: -2.45,
              y: 3.1,
              z: 0,
              dx: 1.15,
              dy: 0.95,
              dz: 0.08,
              topFill: "#1E2530",
              leftFill: "#141920",
              rightFill: "#0D1117",
              stroke: "rgba(245,158,11,0.4)",
              strokeWidth: 0.65,
            }),
            h(IsoPrism, {
              proj,
              x: -2.14,
              y: 3.34,
              z: 0.08,
              dx: 0.56,
              dy: 0.46,
              dz: 0.34,
              topFill: "#FF6B35",
              leftFill: "#C2410C",
              rightFill: "#9A3412",
              stroke: "#FED7AA",
              strokeWidth: 0.65,
            }),
            // Living 2.5D Little Builders tending the P2S (zero overlap with printer or AMS)
            isoChars &&
              h(
                "g",
                { className: isPrinting ? "rwc-iso-builder-fast" : "" },
                isoChars.renderBuilderCharacter(h, proj, {
                  key: "p2s-courier-metro",
                  id: "courier_metro",
                  x: -3.28,
                  y: 2.35,
                  z: 0,
                  scale: 0.94,
                  facing: "se",
                  mode: isPrinting ? "working" : (isFinished ? "celebrate" : "idle"),
                  carrying: "caliper",
                  active: isPrinting || isFinished,
                  celebrate: isFinished,
                }),
                isoChars.renderBuilderCharacter(h, proj, {
                  key: "p2s-printer-bot",
                  id: "printer_bot",
                  x: 5.55,
                  y: -1.55,
                  z: 0,
                  scale: 0.98,
                  facing: "sw",
                  mode: isPrinting ? "working" : (isFinished ? "celebrate" : "idle"),
                  active: isPrinting,
                  celebrate: isFinished,
                })
              )
          )
        ),
        // Bottom live telemetry HUD strip inside 2.5D stage
        h(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "6px",
              flexWrap: "wrap",
              paddingTop: "4px",
              borderTop: `1px solid ${PALETTE.borderSoft}`,
              fontFamily: MONO,
              fontSize: "9.5px",
              color: PALETTE.inkSecondary,
            },
          },
          h("span", { style: { color: isPrinting ? PALETTE.orangeGlow : PALETTE.green, fontWeight: 700 } }, `${gcodeState} · ${pct}%`),
          h("span", null, `N ${nozzleTemp}°C · B ${bedTemp}°C · AMS×${spoolCount}`)
        )
      );
    }

    const ROUTER_ISLAND_PROVIDERS = {
      pcb_pcba: ["jlcpcb", "pcbway", "macrofab", "oshpark"],
      mech_cnc: ["jlc3dp_cnc", "craftcloud", "xometry", "sendcutsend"],
      local_edge: ["bambu_local"],
      bom_hub: ["mouser", "digikey", "nexar_octopart", "lcsc", "cn_consolidation_hub", "human_dispatch"],
    };

    const FALLBACK_ROUTER_DIORAMA_LAYOUT = {
      viewBox: "0 0 820 400",
      width: 820,
      height: 400,
      origin: [410, 206],
      scale: 24,
      gridRange: [-6, 6],
      core: {
        x: 0,
        y: 0,
        z: 0,
        pedestal: { x: -1.15, y: -1.15, z: 0, dx: 2.3, dy: 2.3, dz: 0.36 },
        titlePos: [410, 64],
        badgePos: [410, 84],
        radarCenter: [410, 206],
      },
      islands: [
        {
          id: "pcb_pcba",
          presetId: "route_pcb_smt",
          builderId: "spark",
          labelZh: "板厂 PCB",
          labelEn: "PCB",
          zOrder: "back",
          x: -10.0,
          y: 2.4,
          dx: 2.2,
          dy: 2.0,
          dz: 0.42,
          accent: "#22C55E",
          builderPos: [-8.25, 3.85, 0.54],
          builderFacing: "se",
          labelPos: [154, 178],
          badgePos: [154, 22],
          badgeStackDy: 22,
          walkway: { fromIso: [-7.6, 3.4], toIso: [-1.5, 0.8], builderId: "spark", carrying: "pcb", accent: "#22C55E", animClass: "rwc-iso-courier-a" },
        },
        {
          id: "mech_cnc",
          presetId: "route_cnc_alu",
          builderId: "machinist",
          labelZh: "机加 CNC",
          labelEn: "CNC",
          zOrder: "back",
          x: 2.3,
          y: -9.9,
          dx: 2.2,
          dy: 2.0,
          dz: 0.42,
          accent: "#38BDF8",
          builderPos: [3.85, -8.35, 0.54],
          builderFacing: "sw",
          labelPos: [666, 178],
          badgePos: [666, 22],
          badgeStackDy: 22,
          walkway: { fromIso: [3.3, -7.6], toIso: [0.8, -1.5], builderId: "machinist", carrying: "billet", accent: "#38BDF8", animClass: "rwc-iso-courier-b" },
        },
        {
          id: "local_edge",
          presetId: "route_3dp_fdm",
          builderId: "printer_bot",
          labelZh: "本机 P2S",
          labelEn: "P2S",
          zOrder: "front",
          x: -1.5,
          y: 9.6,
          dx: 2.2,
          dy: 2.0,
          dz: 0.42,
          accent: "#FF6B35",
          builderPos: [0.15, 11.15, 0.54],
          builderFacing: "se",
          labelPos: [181, 372],
          badgePos: [181, 204],
          badgeStackDy: 22,
          walkway: { fromIso: [-0.4, 9.1], toIso: [-0.5, 1.8], builderId: "printer_bot", carrying: "spool", accent: "#FF6B35", animClass: "rwc-iso-courier-c" },
        },
        {
          id: "bom_hub",
          presetId: "route_parts_bom",
          builderId: "courier_metro",
          labelZh: "芯片集运",
          labelEn: "BOM",
          zOrder: "front",
          x: 9.5,
          y: -1.4,
          dx: 2.2,
          dy: 2.0,
          dz: 0.42,
          accent: "#F59E0B",
          builderPos: [11.15, 0.15, 0.54],
          builderFacing: "sw",
          labelPos: [639, 372],
          badgePos: [639, 204],
          badgeStackDy: 22,
          walkway: { fromIso: [9.0, -0.4], toIso: [1.8, -0.5], builderId: "courier_metro", carrying: "crate", accent: "#F59E0B", animClass: "rwc-iso-courier-d" },
        },
      ],
    };

    function IsometricRouterStage({
      providers,
      strategy,
      routerRes,
      routerBusy,
      hoveredProviderId,
      onHoverProvider,
      onTriggerPresetId,
      compact,
    }) {
      const { t, isZh } = useRwcI18n();
      const isoChars = useIsoCharacters();
      const statusSnap = useRwcStatus();
      const [cameraMode, setCameraMode] = react.useState("iso");
      const [stageMode, setStageMode] = react.useState("auto");
      const [tilt, setTilt] = react.useState({ rx: 0, ry: 0 });
      const [hoveredIsland, setHoveredIsland] = react.useState(null);
      const [selectedBuilderId, setSelectedBuilderId] = react.useState(null);

      const layout = (isoChars && isoChars.ROUTER_DIORAMA_LAYOUT) || FALLBACK_ROUTER_DIORAMA_LAYOUT;
      const proj = isoChars && typeof isoChars.createIsoProjector === "function"
        ? isoChars.createIsoProjector(layout.origin[0], layout.origin[1], layout.scale)
        : createIsoProjector(layout.origin[0], layout.origin[1], layout.scale);

      const autoStage = computeAutoAiStage(statusSnap.data);
      const effectiveStage = stageMode === "auto" ? autoStage : Math.max(0, Math.min(3, Number(stageMode) || 0));

      const selectedId = routerRes && routerRes.data && routerRes.data.selected
        ? routerRes.data.selected.provider_id
        : null;
      const rankedMap = {};
      if (routerRes && routerRes.data && Array.isArray(routerRes.data.ranked_candidates)) {
        routerRes.data.ranked_candidates.forEach((c, idx) => {
          rankedMap[c.provider_id] = { rank: idx + 1, cand: c };
        });
      }
      const skippedMap = {};
      if (routerRes && routerRes.data && Array.isArray(routerRes.data.skipped_candidates)) {
        routerRes.data.skipped_candidates.forEach(s => {
          skippedMap[s.provider_id] = s;
        });
      }

      const estopActive = Boolean(statusSnap.data && statusSnap.data.safety && statusSnap.data.safety.estopActive);
      const avatarMood = estopActive
        ? "alert"
        : routerBusy
          ? "working"
          : selectedId
            ? "happy"
            : Object.keys(skippedMap).length > 0
              ? "alert"
              : "idle";

      const cameraTransforms = {
        iso: `perspective(1100px) rotateX(${(3 + tilt.rx).toFixed(2)}deg) rotateY(${tilt.ry.toFixed(2)}deg) scale(1)`,
        hero: `perspective(950px) rotateX(${(13 + tilt.rx).toFixed(2)}deg) rotateY(${(tilt.ry - 2.5).toFixed(2)}deg) scale(1.02)`,
        blueprint: `perspective(1200px) rotateX(${(-5 + tilt.rx * 0.4).toFixed(2)}deg) rotateY(${(tilt.ry * 0.4).toFixed(2)}deg) scale(0.98)`,
      };

      function handlePointerMove(e) {
        const rect = e.currentTarget.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const nx = (e.clientX - rect.left) / rect.width - 0.5;
        const ny = (e.clientY - rect.top) / rect.height - 0.5;
        setTilt({ rx: +(-ny * 5.5).toFixed(2), ry: +(nx * 7.0).toFixed(2) });
      }

      const coreCenterTop = proj(0, 0, 1.55);
      const radarCenter = (layout.core && layout.core.radarCenter) || [410, 206];
      const strategyBadge = {
        balanced: t("综合最优", "BALANCED"),
        cheapest: t("最低总价", "CHEAPEST"),
        fastest: t("最快交付", "FASTEST"),
        local_first: t("本地优先", "LOCAL FIRST"),
      }[strategy] || String(strategy || "balanced").toUpperCase();

      const gridMin = (layout.gridRange && layout.gridRange[0]) != null ? layout.gridRange[0] : -6;
      const gridMax = (layout.gridRange && layout.gridRange[1]) != null ? layout.gridRange[1] : 6;
      const gridLines = [];
      for (let g = gridMin; g <= gridMax; g += 1) gridLines.push(g);

      const backIslands = layout.islands.filter(i => i.zOrder === "back");
      const frontIslands = layout.islands.filter(i => i.zOrder !== "back");

      function handleSelectIsland(isl) {
        setSelectedBuilderId(isl.builderId);
        onTriggerPresetId(isl.presetId);
      }

      function renderIslandNode(isl) {
        const islandProviders = ROUTER_ISLAND_PROVIDERS[isl.id] || [];
        const hasWinner = Boolean(selectedId && islandProviders.includes(selectedId));
        const matchedRanked = islandProviders.map(pid => rankedMap[pid]).filter(Boolean);
        const matchedSkipped = islandProviders.map(pid => skippedMap[pid]).filter(Boolean);
        const isHovered = hoveredIsland === isl.id || Boolean(hoveredProviderId && islandProviders.includes(hoveredProviderId));
        const isBusy = routerBusy === isl.presetId;
        const isSelected = selectedBuilderId === isl.builderId;
        const winInfo = hasWinner ? rankedMap[selectedId] : null;
        const shadow = isoBoxFaces(proj, isl.x - 0.1, isl.y - 0.1, 0, (isl.dx || 2.2) + 0.2, (isl.dy || 2.0) + 0.2, 0.04);
        const liftClass = hasWinner ? "rwc-iso-winner-float" : (isHovered || isSelected ? "rwc-iso-island-hover" : "rwc-iso-island-rest");
        const labelPos = isl.labelPos || proj(isl.x + 1.1, isl.y + 2.25, 0.05);
        const badgePos = isl.badgePos || proj(isl.x + 1.1, isl.y + 1.0, 2.55);
        const badgeStackDy = isl.badgeStackDy || 22;
        const bPos = isl.builderPos || [isl.x + 1.6, isl.y + 1.4, 0.54];

        const builderAlert = matchedSkipped.length > 0;
        const builderCelebrate = hasWinner && !builderAlert;
        const builderMode = builderAlert
          ? "alert"
          : (builderCelebrate ? "celebrate" : "working");

        let hardwareGeo = null;
        if (isl.id === "pcb_pcba") {
          hardwareGeo = h(
            "g",
            null,
            h(IsoPrism, { proj, x: isl.x + 0.22, y: isl.y + 0.2, z: 0.54, dx: 1.55, dy: 1.38, dz: 0.16, topFill: "#15803D", leftFill: "#166534", rightFill: "#14532D", stroke: "#4ADE80", strokeWidth: 0.7 }),
            h(IsoPrism, { proj, x: isl.x + 0.64, y: isl.y + 0.54, z: 0.7, dx: 0.68, dy: 0.68, dz: 0.26, topFill: "#272E38", leftFill: "#181C22", rightFill: "#101318", stroke: "#FBBF24", strokeWidth: 0.75 }),
            h(IsoPrism, { proj, x: isl.x + 0.34, y: isl.y + 1.05, z: 0.7, dx: 0.24, dy: 0.3, dz: 0.18, topFill: "#D97706", leftFill: "#B45309", rightFill: "#92400E" })
          );
        } else if (isl.id === "mech_cnc") {
          hardwareGeo = h(
            "g",
            null,
            h(IsoPrism, { proj, x: isl.x + 0.26, y: isl.y + 0.24, z: 0.54, dx: 1.48, dy: 1.32, dz: 0.52, topFill: "#94A3B8", leftFill: "#64748B", rightFill: "#475569", stroke: "#CBD5E1", strokeWidth: 0.75 }),
            h(IsoPrism, { proj, x: isl.x + 0.52, y: isl.y + 0.48, z: 1.06, dx: 0.88, dy: 0.76, dz: 0.22, topFill: "#CBD5E1", leftFill: "#64748B", rightFill: "#475569" }),
            h(
              "g",
              { className: "rwc-iso-float-fast" },
              h(IsoPrism, { proj, x: isl.x + 0.82, y: isl.y + 0.74, z: 1.54, dx: 0.32, dy: 0.32, dz: 0.52, topFill: "#FF6B35", leftFill: "#CC3D0A", rightFill: "#9A3412", stroke: "#FED7AA", strokeWidth: 0.7 })
            )
          );
        } else if (isl.id === "local_edge") {
          hardwareGeo = h(
            "g",
            null,
            h(IsoPrism, { proj, x: isl.x + 0.32, y: isl.y + 0.28, z: 0.54, dx: 1.24, dy: 1.16, dz: 1.12, topFill: "#334155", leftFill: "#1E293B", rightFill: "#0F172A", stroke: "#4ADE80", strokeWidth: 0.85 }),
            h(IsoPrism, { proj, x: isl.x + 0.62, y: isl.y + 0.56, z: 0.82, dx: 0.62, dy: 0.58, dz: 0.42, topFill: "#FF6B35", leftFill: "#C2410C", rightFill: "#9A3412" }),
            (() => {
              const led = proj(isl.x + 1.42, isl.y + 0.44, 1.72);
              return h("circle", { cx: led[0], cy: led[1], r: 3.1, fill: "#22C55E", className: "rwc-iso-dot-pulse" });
            })()
          );
        } else {
          hardwareGeo = h(
            "g",
            null,
            h(IsoPrism, { proj, x: isl.x + 0.22, y: isl.y + 0.24, z: 0.54, dx: 0.84, dy: 0.84, dz: 0.7, topFill: "#F59E0B", leftFill: "#D97706", rightFill: "#92400E", stroke: "#FDE68A", strokeWidth: 0.7 }),
            h(IsoPrism, { proj, x: isl.x + 1.12, y: isl.y + 0.36, z: 0.54, dx: 0.68, dy: 0.68, dz: 0.4, topFill: "#38BDF8", leftFill: "#0284C7", rightFill: "#0369A1", stroke: "#BAE6FD", strokeWidth: 0.65 })
          );
        }

        return h(
          "g",
          {
            key: isl.id,
            "data-rwc-iso-island": isl.id,
            onClick: () => handleSelectIsland(isl),
            onMouseEnter: () => setHoveredIsland(isl.id),
            onMouseLeave: () => setHoveredIsland(null),
            style: { cursor: "pointer" },
          },
          h("polygon", { points: shadow.bottom, fill: hasWinner ? "rgba(34,197,94,0.22)" : "rgba(0,0,0,0.52)" }),
          hasWinner && h("ellipse", { cx: shadow.centerTop[0], cy: shadow.centerTop[1], rx: 68, ry: 34, fill: "url(#rwc-iso-win-halo)" }),
          h(
            "g",
            { className: liftClass },
            h(IsoPrism, {
              proj,
              x: isl.x,
              y: isl.y,
              z: 0.12,
              dx: isl.dx || 2.2,
              dy: isl.dy || 2.0,
              dz: isl.dz || 0.42,
              topFill: hasWinner ? "#1D3326" : (isHovered || isSelected ? "#2A313D" : "#212730"),
              leftFill: hasWinner ? "#14241B" : "#171C23",
              rightFill: hasWinner ? "#0E1A13" : "#10141A",
              stroke: hasWinner ? "#22C55E" : (isHovered || isBusy || isSelected ? "#FF6B35" : "rgba(244,241,234,0.18)"),
              strokeWidth: hasWinner || isHovered || isSelected ? 1.4 : 0.9,
            }),
            hardwareGeo,
            // Animated 2.5D Little Builder working right on the hardware island
            isoChars &&
              isoChars.renderBuilderCharacter(h, proj, {
                key: `builder-${isl.id}`,
                id: isl.builderId,
                x: bPos[0],
                y: bPos[1],
                z: bPos[2],
                scale: 0.92,
                facing: isl.builderFacing || "se",
                mode: builderMode,
                alertMode: builderAlert,
                celebrate: builderCelebrate,
                carrying: isl.builderId === "courier_metro" ? "crate" : null,
                active: hasWinner || isHovered || isBusy || isSelected || builderAlert,
                onClick: e => {
                  if (e && e.stopPropagation) e.stopPropagation();
                  handleSelectIsland(isl);
                },
              })
          ),
          // Anchored zero-overlap winner / DFM failover / quoted tags at guaranteed layout.badgePos
          winInfo &&
            h(
              "g",
              { transform: `translate(${badgePos[0]}, ${badgePos[1]})` },
              h("rect", { x: -74, y: -10, width: 148, height: 20, rx: 5, fill: "rgba(10, 24, 16, 0.95)", stroke: "#22C55E", strokeWidth: 1.1 }),
              h("text", { x: 0, y: 3, textAnchor: "middle", fill: "#4ADE80", fontFamily: MONO, fontSize: "9.2", fontWeight: "700" }, `#1 ${winInfo.cand.provider_id} · $${winInfo.cand.estimated_landed_usd}`)
            ),
          matchedSkipped.length > 0 &&
            h(
              "g",
              { transform: `translate(${badgePos[0]}, ${badgePos[1] + (winInfo ? badgeStackDy : 0)})`, className: "rwc-iso-arc-break" },
              h("rect", { x: -72, y: -9.5, width: 144, height: 19, rx: 4, fill: "rgba(42, 12, 14, 0.95)", stroke: "#EF4444", strokeWidth: 1 }),
              h("text", { x: 0, y: 3, textAnchor: "middle", fill: "#FCA5A5", fontFamily: MONO, fontSize: "8.5", fontWeight: "700" }, `✕ ${t("熔断", "SKIP")}: ${matchedSkipped[0].provider_id}`)
            ),
          !winInfo && matchedRanked.length > 0 &&
            h(
              "g",
              { transform: `translate(${badgePos[0]}, ${badgePos[1]})` },
              h("rect", { x: -50, y: -9.5, width: 100, height: 19, rx: 4, fill: "rgba(24, 29, 36, 0.94)", stroke: "#F59E0B", strokeWidth: 0.9 }),
              h("text", { x: 0, y: 3, textAnchor: "middle", fill: "#FCD34D", fontFamily: MONO, fontSize: "8.5", fontWeight: "700" }, `${matchedRanked.length} ${t("家比价", "QUOTED")}`)
            ),
          // Ultra-minimal 1-line ground caption (zero provider subtitle clutter!)
          h(
            "text",
            {
              x: labelPos[0],
              y: labelPos[1],
              textAnchor: "middle",
              fill: hasWinner ? "#4ADE80" : (isHovered || isSelected ? "#FF8A5B" : PALETTE.ink),
              fontFamily: SANS,
              fontSize: "10.5",
              fontWeight: "700",
            },
            t(isl.labelZh, isl.labelEn)
          )
        );
      }

      const activeBuilderMeta = selectedBuilderId && isoChars && typeof isoChars.getCharacterById === "function"
        ? isoChars.getCharacterById(selectedBuilderId)
        : null;
      const activeStageMeta = isoChars && typeof isoChars.getEvolutionStage === "function"
        ? isoChars.getEvolutionStage(effectiveStage)
        : { nameZh: `阶段 M${effectiveStage}`, nameEn: `Stage M${effectiveStage}`, accent: PALETTE.orangeGlow };

      const stageButtons = [
        ["auto", t("自动", "Auto")],
        ["0", t("M0 种子", "M0 Seed")],
        ["1", t("M1 电路", "M1 Wired")],
        ["2", t("M2 躯体", "M2 Frame")],
        ["3", t("RWC 完全体", "RWC Full")],
      ];

      return h(
        "div",
        {
          "data-rwc-iso-router": "true",
          onMouseMove: handlePointerMove,
          onMouseLeave: () => {
            setTilt({ rx: 0, ry: 0 });
            setHoveredIsland(null);
          },
          className: "rwc-iso-stage-shell",
          style: {
            position: "relative",
            borderRadius: "9px",
            border: `1px solid ${selectedId ? PALETTE.greenBorder : PALETTE.border}`,
            background: "radial-gradient(ellipse 78% 72% at 50% 48%, rgba(255, 84, 22, 0.12) 0%, rgba(15, 19, 24, 0.98) 64%, #090C10 100%)",
            padding: compact ? "8px 10px" : "10px 12px 8px",
            overflow: "hidden",
            display: "flex",
            flexDirection: "column",
            gap: "6px",
          },
        },
        // Compact Top HUD Bar: AI Evolution Stage Bar + 2.5D Camera Selector
        h(
          "div",
          { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px", flexWrap: "wrap", zIndex: 2 } },
          h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "4px", flexWrap: "wrap" } },
            h("span", {
              className: "rwc-iso-dot-pulse",
              style: {
                width: "7px",
                height: "7px",
                borderRadius: "999px",
                marginRight: "3px",
                background: routerBusy ? PALETTE.amber : (selectedId ? PALETTE.green : PALETTE.orangeGlow),
                boxShadow: `0 0 10px ${routerBusy ? PALETTE.amber : (selectedId ? PALETTE.green : PALETTE.orange)}`,
              },
            }),
            ...stageButtons.map(([sKey, sLbl]) =>
              h(
                "button",
                {
                  key: sKey,
                  type: "button",
                  className: "rwc-iso-btn",
                  "data-rwc-iso-stage": sKey,
                  onClick: () => setStageMode(sKey),
                  style: {
                    padding: "2px 7px",
                    borderRadius: "4px",
                    border: `1px solid ${stageMode === sKey ? PALETTE.orangeBorder : PALETTE.border}`,
                    background: stageMode === sKey ? PALETTE.orangeBg : "rgba(18,21,24,0.85)",
                    color: stageMode === sKey ? PALETTE.ink : PALETTE.inkMuted,
                    fontFamily: MONO,
                    fontSize: "9px",
                    fontWeight: 700,
                    cursor: "pointer",
                  },
                },
                sLbl
              )
            )
          ),
          h(
            "div",
            { style: { display: "inline-flex", gap: "4px", flexWrap: "wrap" } },
            ...[
              ["iso", t("等轴测", "Iso")],
              ["hero", t("低角", "Tilt")],
              ["blueprint", t("蓝图", "Plan")],
            ].map(([mKey, mLbl]) =>
              h(
                "button",
                {
                  key: mKey,
                  type: "button",
                  className: "rwc-iso-btn",
                  "data-rwc-iso-camera": mKey,
                  onClick: () => setCameraMode(mKey),
                  style: {
                    padding: "2px 7px",
                    borderRadius: "4px",
                    border: `1px solid ${cameraMode === mKey ? PALETTE.orangeBorder : PALETTE.border}`,
                    background: cameraMode === mKey ? PALETTE.orangeBg : "rgba(18,21,24,0.85)",
                    color: cameraMode === mKey ? PALETTE.ink : PALETTE.inkMuted,
                    fontFamily: MONO,
                    fontSize: "9px",
                    fontWeight: 700,
                    cursor: "pointer",
                  },
                },
                mLbl
              )
            )
          )
        ),
        // Spacious 820x400 2.5D Living Little-Builder Workshop & AI Avatar Diorama
        h(
          "div",
          {
            className: "rwc-iso-tilt-plane",
            style: {
              transform: cameraTransforms[cameraMode] || cameraTransforms.iso,
              width: "100%",
              display: "flex",
              justifyContent: "center",
            },
          },
          h(
            "svg",
            {
              viewBox: layout.viewBox || "0 0 820 400",
              width: "100%",
              style: { maxHeight: compact ? "240px" : "390px", display: "block", overflow: "visible" },
              role: "img",
              "aria-label": t("RealWorld Router 2.5D 小人搭建 AI 衍生形象沙盘", "RealWorld Router 2.5D living builders & evolving AI avatar diorama"),
            },
            h(
              "defs",
              null,
              h(
                "radialGradient",
                { id: "rwc-iso-core-halo", cx: "50%", cy: "50%", r: "50%" },
                h("stop", { offset: "0%", stopColor: "#FF5416", stopOpacity: "0.34" }),
                h("stop", { offset: "65%", stopColor: "#FF5416", stopOpacity: "0.06" }),
                h("stop", { offset: "100%", stopColor: "#FF5416", stopOpacity: "0" })
              ),
              h(
                "radialGradient",
                { id: "rwc-iso-win-halo", cx: "50%", cy: "50%", r: "50%" },
                h("stop", { offset: "0%", stopColor: "#22C55E", stopOpacity: "0.36" }),
                h("stop", { offset: "100%", stopColor: "#22C55E", stopOpacity: "0" })
              )
            ),
            // Isometric optical bench floor grid (-6..6)
            ...gridLines.map(i => {
              const a1 = proj(i, gridMin, 0);
              const a2 = proj(i, gridMax, 0);
              const b1 = proj(gridMin, i, 0);
              const b2 = proj(gridMax, i, 0);
              const isAxis = i === 0;
              return h(
                "g",
                { key: `rg-${i}`, opacity: isAxis ? 0.3 : 0.14 },
                h("line", { x1: a1[0], y1: a1[1], x2: a2[0], y2: a2[1], stroke: isAxis ? "#FF6B35" : "#64748B", strokeWidth: isAxis ? 0.95 : 0.6 }),
                h("line", { x1: b1[0], y1: b1[1], x2: b2[0], y2: b2[1], stroke: isAxis ? "#FF6B35" : "#64748B", strokeWidth: isAxis ? 0.95 : 0.6 })
              );
            }),
            // Central radar pulse rings on ground plane
            h("ellipse", { cx: radarCenter[0], cy: radarCenter[1], rx: 124, ry: 62, fill: "url(#rwc-iso-core-halo)" }),
            h("ellipse", { cx: radarCenter[0], cy: radarCenter[1], rx: 68, ry: 34, fill: "none", stroke: "rgba(255,107,53,0.34)", strokeWidth: 1, className: "rwc-iso-radar-ring" }),
            h("ellipse", { cx: radarCenter[0], cy: radarCenter[1], rx: 110, ry: 55, fill: "none", stroke: "rgba(255,107,53,0.16)", strokeWidth: 0.9, strokeDasharray: "4 6" }),

            // Subtle Isometric Walkways connecting the 4 islands toward the central AI avatar
            ...layout.islands.map(isl => {
              if (!isl.walkway) return null;
              const pFrom = proj(isl.walkway.fromIso[0], isl.walkway.fromIso[1], 0.04);
              const pTo = proj(isl.walkway.toIso[0], isl.walkway.toIso[1], 0.04);
              const islandProviders = ROUTER_ISLAND_PROVIDERS[isl.id] || [];
              const hasWinner = Boolean(selectedId && islandProviders.includes(selectedId));
              return h("line", {
                key: `walk-${isl.id}`,
                x1: pFrom[0],
                y1: pFrom[1],
                x2: pTo[0],
                y2: pTo[1],
                stroke: hasWinner ? "#22C55E" : isl.accent,
                strokeWidth: hasWinner ? 2.4 : 1.4,
                strokeOpacity: hasWinner ? 0.55 : 0.24,
                strokeDasharray: "5 5",
                strokeLinecap: "round",
                className: hasWinner ? "rwc-iso-packet-fast" : "rwc-iso-packet-slow",
              });
            }),

            // 1. Back 2 islands + builders
            ...backIslands.map(renderIslandNode),

            // 2. Back 2 animated walking couriers carrying glowing modules toward the AI core
            ...(isoChars
              ? backIslands.map((isl, idx) =>
                  isl.walkway
                    ? isoChars.renderWalkingCourier(h, {
                        key: `courier-${isl.id}`,
                        proj,
                        fromIso: isl.walkway.fromIso,
                        toIso: isl.walkway.toIso,
                        builderId: isl.walkway.builderId,
                        carrying: isl.walkway.carrying,
                        accent: isl.walkway.accent,
                        animClass: isl.walkway.animClass,
                        active: Boolean(routerBusy) || Boolean(selectedId && (ROUTER_ISLAND_PROVIDERS[isl.id] || []).includes(selectedId)),
                        scale: 0.74,
                        delaySec: idx * 0.7,
                      })
                    : null
                )
              : []),

            // 3. Central 4-Stage Evolving 2.5D AI-Derived Core Avatar
            h(
              "g",
              { "data-rwc-iso-core": "true" },
              isoChars
                ? isoChars.renderAiDerivedAvatar(h, proj, {
                    stage: effectiveStage,
                    mood: avatarMood,
                    x: 0,
                    y: 0,
                    z: 0,
                    strategyLabel: strategyBadge,
                    activeBuilderCount: 4,
                    showPedestal: true,
                    showLabels: true,
                    titlePos: layout.core && layout.core.titlePos,
                    badgePos: layout.core && layout.core.badgePos,
                    lang: isZh ? "zh" : "en",
                  })
                : h(
                    "g",
                    null,
                    h(IsoPrism, { proj, x: -0.95, y: -0.95, z: 0, dx: 1.9, dy: 1.9, dz: 0.34, topFill: "#282E38", leftFill: "#1A1F26", rightFill: "#11151B", stroke: "rgba(255,107,53,0.45)", strokeWidth: 1 }),
                    h(
                      "g",
                      { className: "rwc-iso-float" },
                      h(IsoPrism, { proj, x: -0.68, y: -0.68, z: 0.65, dx: 1.36, dy: 1.36, dz: 0.92, topFill: "#FF6B35", leftFill: "#D9440D", rightFill: "#9E2E06", stroke: "#FED7AA", strokeWidth: 1 })
                    )
                  )
            ),

            // 4. Front 2 animated walking couriers
            ...(isoChars
              ? frontIslands.map((isl, idx) =>
                  isl.walkway
                    ? isoChars.renderWalkingCourier(h, {
                        key: `courier-${isl.id}`,
                        proj,
                        fromIso: isl.walkway.fromIso,
                        toIso: isl.walkway.toIso,
                        builderId: isl.walkway.builderId,
                        carrying: isl.walkway.carrying,
                        accent: isl.walkway.accent,
                        animClass: isl.walkway.animClass,
                        active: Boolean(routerBusy) || Boolean(selectedId && (ROUTER_ISLAND_PROVIDERS[isl.id] || []).includes(selectedId)),
                        scale: 0.74,
                        delaySec: (idx + 2) * 0.7,
                      })
                    : null
                )
              : []),

            // 5. Front 2 islands + builders
            ...frontIslands.map(renderIslandNode),

            // 6. Subtle elevated optical routing arcs (bright on active/winner/hover)
            ...layout.islands.map(isl => {
              const islandProviders = ROUTER_ISLAND_PROVIDERS[isl.id] || [];
              const hasWinner = Boolean(selectedId && islandProviders.includes(selectedId));
              const hasRanked = islandProviders.some(pid => Boolean(rankedMap[pid]));
              const isHovered = hoveredIsland === isl.id || Boolean(hoveredProviderId && islandProviders.includes(hoveredProviderId));
              const target = proj(isl.x + 1.05, isl.y + 0.95, 1.05);
              const midX = ((coreCenterTop[0] + target[0]) * 0.5).toFixed(1);
              const midY = (Math.min(coreCenterTop[1], target[1]) - (hasWinner ? 42 : 24)).toFixed(1);
              const arcD = `M ${coreCenterTop[0]} ${coreCenterTop[1]} Q ${midX} ${midY} ${target[0]} ${target[1]}`;
              const activeStroke = hasWinner ? "#22C55E" : (isHovered ? "#FF6B35" : (hasRanked ? "#F59E0B" : "rgba(244,241,234,0.14)"));

              return h(
                "g",
                { key: `arc-${isl.id}`, style: { pointerEvents: "none" } },
                h("path", {
                  d: arcD,
                  fill: "none",
                  stroke: activeStroke,
                  strokeWidth: hasWinner ? 2.2 : (isHovered || hasRanked ? 1.6 : 0.9),
                  strokeOpacity: hasWinner || isHovered || hasRanked ? 0.34 : 0.22,
                }),
                (hasWinner || isHovered || hasRanked) &&
                  h("path", {
                    d: arcD,
                    fill: "none",
                    stroke: activeStroke,
                    strokeWidth: hasWinner ? 2.4 : 1.7,
                    strokeDasharray: hasWinner ? "7 7" : "5 7",
                    strokeLinecap: "round",
                    className: hasWinner || isHovered ? "rwc-iso-packet-fast" : "rwc-iso-packet-slow",
                  })
              );
            })
          )
        ),
        // Compact Inline Character / Route HUD Strip (Zero prose clutter)
        h(
          "div",
          {
            "data-rwc-iso-hud": "true",
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
              paddingTop: "5px",
              borderTop: `1px solid ${PALETTE.borderSoft}`,
              fontFamily: MONO,
              fontSize: "9.5px",
              color: PALETTE.inkSecondary,
            },
          },
          activeBuilderMeta
            ? h(
                "div",
                { style: { display: "inline-flex", alignItems: "center", gap: "7px", flexWrap: "wrap" } },
                h("span", {
                  style: {
                    width: "7px",
                    height: "7px",
                    borderRadius: "999px",
                    background: activeBuilderMeta.accent,
                    boxShadow: `0 0 8px ${activeBuilderMeta.accent}`,
                  },
                }),
                h("span", { style: { color: PALETTE.ink, fontWeight: 700, fontFamily: SANS } }, isZh ? activeBuilderMeta.nameZh : activeBuilderMeta.nameEn),
                h("span", { style: { color: PALETTE.inkMuted, fontFamily: SANS } }, isZh ? activeBuilderMeta.toolZh : activeBuilderMeta.toolEn),
                h(
                  "button",
                  {
                    type: "button",
                    onClick: () => setSelectedBuilderId(null),
                    style: {
                      padding: "1px 5px",
                      borderRadius: "3px",
                      border: `1px solid ${PALETTE.border}`,
                      background: "transparent",
                      color: PALETTE.inkMuted,
                      fontFamily: MONO,
                      fontSize: "8.5px",
                      cursor: "pointer",
                    },
                  },
                  "✕"
                )
              )
            : h(
                "span",
                { style: { color: PALETTE.inkMuted, fontFamily: SANS } },
                t(
                  `${activeStageMeta.nameZh} · 点击浮岛或小人触发比价`,
                  `${activeStageMeta.nameEn} · Click any island or builder to route`
                )
              ),
          h(
            "span",
            { style: { color: selectedId ? PALETTE.green : PALETTE.orangeGlow, fontWeight: 700 } },
            selectedId
              ? `#1 ${selectedId.toUpperCase()} · $${routerRes.data.selected.estimated_landed_usd}`
              : `${providers.length || 15} ${t("节点", "NODES")} · ${strategyBadge}`
          )
        )
      );
    }

    function WorldMapRouterStage({
      providers,
      strategy,
      routerRes,
      assemblyRes,
      activeOrders,
      orderMilestones,
      routerBusy,
      assemblyBusy,
      hoveredProviderId,
      onHoverProvider,
      onTriggerPresetId,
      compact,
    }) {
      const { isZh, t } = useRwcI18n();
      const statusSnap = useRwcStatus();
      const worldMapApi = useIsoWorldMap();
      const isoChars = useIsoCharacters();
      const effectiveStage = computeAutoAiStage(statusSnap.data);

      const [viewport, setViewport] = react.useState({ zoom: 1.0, panX: 0, panY: 0 });
      const [activeRegion, setActiveRegion] = react.useState("global");
      const [selectedHub, setSelectedHub] = react.useState(null);
      const [isDragging, setIsDragging] = react.useState(false);

      const containerRef = react.useRef(null);
      const svgRef = react.useRef(null);
      const dragRef = react.useRef(null);
      const suppressClickUntilRef = react.useRef(0);

      react.useEffect(() => {
        const el = containerRef.current;
        if (!el || !worldMapApi) return undefined;
        function handleNativeWheel(e) {
          e.preventDefault();
          const svgEl = svgRef.current || el.querySelector("svg");
          const rect = svgEl && typeof svgEl.getBoundingClientRect === "function"
            ? svgEl.getBoundingClientRect()
            : el.getBoundingClientRect();
          const mapW = worldMapApi.MAP_WIDTH || 860;
          const mapH = worldMapApi.MAP_HEIGHT || 410;
          const anchorX = rect.width > 0 ? ((e.clientX - rect.left) / rect.width) * mapW : mapW * 0.5;
          const anchorY = rect.height > 0 ? ((e.clientY - rect.top) / rect.height) * mapH : mapH * 0.5;
          const zoomFactor = e.deltaY < 0 ? 1.14 : (1 / 1.14);
          setViewport(prev => worldMapApi.zoomAroundPoint(prev, prev.zoom * zoomFactor, anchorX, anchorY));
          setActiveRegion(null);
        }
        el.addEventListener("wheel", handleNativeWheel, { passive: false });
        return () => el.removeEventListener("wheel", handleNativeWheel);
      }, [worldMapApi]);

      function handlePointerDown(e) {
        if (!worldMapApi || e.button !== 0) return;
        dragRef.current = {
          pointerId: e.pointerId,
          startX: e.clientX,
          startY: e.clientY,
          lastX: e.clientX,
          lastY: e.clientY,
          moved: false,
        };
      }

      function handlePointerMove(e) {
        const dr = dragRef.current;
        if (!dr || !worldMapApi || dr.pointerId !== e.pointerId) return;
        const dist = Math.hypot(e.clientX - dr.startX, e.clientY - dr.startY);
        if (!dr.moved && dist < 4) return;
        if (!dr.moved) {
          dr.moved = true;
          setIsDragging(true);
          if (e.currentTarget && typeof e.currentTarget.setPointerCapture === "function") {
            try { e.currentTarget.setPointerCapture(e.pointerId); } catch {}
          }
        }
        const dxPx = e.clientX - dr.lastX;
        const dyPx = e.clientY - dr.lastY;
        dr.lastX = e.clientX;
        dr.lastY = e.clientY;
        const svgEl = svgRef.current || e.currentTarget;
        const rect = svgEl && typeof svgEl.getBoundingClientRect === "function" ? svgEl.getBoundingClientRect() : null;
        const mapW = worldMapApi.MAP_WIDTH || 860;
        const mapH = worldMapApi.MAP_HEIGHT || 410;
        const svgDx = rect && rect.width > 0 ? (dxPx / rect.width) * mapW : dxPx;
        const svgDy = rect && rect.height > 0 ? (dyPx / rect.height) * mapH : dyPx;
        setViewport(prev => worldMapApi.panViewport(prev, svgDx, svgDy));
        setActiveRegion(null);
      }

      function handlePointerUp(e) {
        const dr = dragRef.current;
        if (!dr || dr.pointerId !== e.pointerId) return;
        if (dr.moved) {
          suppressClickUntilRef.current = Date.now() + 180;
          if (e.currentTarget && typeof e.currentTarget.releasePointerCapture === "function") {
            try { e.currentTarget.releasePointerCapture(e.pointerId); } catch {}
          }
        }
        dragRef.current = null;
        setIsDragging(false);
      }

      function focusRegion(regionId) {
        if (worldMapApi && typeof worldMapApi.getRegionViewport === "function") {
          setViewport(worldMapApi.getRegionViewport(regionId));
        } else {
          setViewport({ zoom: 1.0, panX: 0, panY: 0 });
        }
        setActiveRegion(regionId);
      }

      function handleZoomStep(kind) {
        if (!worldMapApi) return;
        if (kind === "reset") {
          focusRegion("global");
          setSelectedHub(null);
          return;
        }
        const cx = (worldMapApi.MAP_WIDTH || 860) * 0.5;
        const cy = (worldMapApi.MAP_HEIGHT || 410) * 0.5;
        const factor = kind === "in" ? 1.28 : (1 / 1.28);
        setViewport(prev => worldMapApi.zoomAroundPoint(prev, prev.zoom * factor, cx, cy));
        setActiveRegion(null);
      }

      const lodLevel = worldMapApi && typeof worldMapApi.getLodLevel === "function"
        ? worldMapApi.getLodLevel(viewport.zoom)
        : (viewport.zoom >= 1.75 ? "micro" : (viewport.zoom >= 1.15 ? "regional" : "global"));
      const lodMeta = worldMapApi && typeof worldMapApi.getLodMeta === "function"
        ? worldMapApi.getLodMeta(viewport.zoom)
        : {
            global: { labelZh: "全球航线", labelEn: "Global Routes" },
            regional: { labelZh: "区域厂区", labelEn: "Regional Hubs" },
            micro: { labelZh: "微缩工坊", labelEn: "Micro Workshop" },
          }[lodLevel];
      const lodColor = lodLevel === "micro" ? PALETTE.green : (lodLevel === "regional" ? "#38BDF8" : PALETTE.orangeGlow);
      const lodBg = lodLevel === "micro" ? PALETTE.greenBg : (lodLevel === "regional" ? "rgba(56, 189, 248, 0.12)" : PALETTE.orangeBg);
      const lodBorder = lodLevel === "micro" ? PALETTE.greenBorder : (lodLevel === "regional" ? "rgba(56, 189, 248, 0.36)" : PALETTE.orangeBorder);

      const selectedId = routerRes && routerRes.data && routerRes.data.selected ? routerRes.data.selected.provider_id : null;
      const asmOk = Boolean(assemblyRes && assemblyRes.ok);
      const asmSavings = asmOk
        ? (parseFloat(assemblyRes.consolidation_savings_usd || (assemblyRes.consolidation && assemblyRes.consolidation.consolidation_savings_usd) || "0") || 0)
        : 0;
      const asmCritDays = asmOk && assemblyRes.critical_path_lead_days != null ? assemblyRes.critical_path_lead_days : null;
      const strategyBadge = {
        balanced: t("综合最优", "BALANCED"),
        cheapest: t("最低总价", "CHEAPEST"),
        fastest: t("最快交付", "FASTEST"),
        local_first: t("本地优先", "LOCAL"),
      }[strategy] || String(strategy || "balanced").toUpperCase();

      const regionButtons = [
        ["global", t("全球", "Global")],
        ["cn", t("亚太 CN", "Asia CN")],
        ["eu", t("欧洲 EU", "Europe EU")],
        ["us", t("北美 US", "North America")],
      ];
      const zoomPct = `${Math.round((viewport.zoom || 1) * 100)}%`;
      const isBusy = Boolean(routerBusy || assemblyBusy);

      return h(
        "div",
        {
          "data-rwc-world-map-stage": "true",
          "data-rwc-map-lod-active": lodLevel,
          className: "rwc-iso-stage-shell",
          style: {
            position: "relative",
            borderRadius: "9px",
            border: `1px solid ${asmOk || selectedId ? PALETTE.greenBorder : PALETTE.border}`,
            background: "radial-gradient(ellipse 84% 76% at 50% 45%, rgba(25, 38, 54, 0.65) 0%, rgba(11, 15, 21, 0.98) 68%, #070A0F 100%)",
            padding: compact ? "8px 10px" : "10px 12px 8px",
            overflow: "hidden",
            display: "flex",
            flexDirection: "column",
            gap: "6px",
          },
        },
        // Compact Top World-Map Controls Bar: Region Focus Presets + Live LOD Badge + Zoom Controls
        h(
          "div",
          { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px", flexWrap: "wrap", zIndex: 2 } },
          h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "4px", flexWrap: "wrap" } },
            h("span", {
              className: "rwc-iso-dot-pulse",
              style: {
                width: "7px",
                height: "7px",
                borderRadius: "999px",
                marginRight: "3px",
                background: isBusy ? PALETTE.amber : (asmOk || selectedId ? PALETTE.green : PALETTE.orangeGlow),
                boxShadow: `0 0 10px ${isBusy ? PALETTE.amber : (asmOk || selectedId ? PALETTE.green : PALETTE.orange)}`,
              },
            }),
            ...regionButtons.map(([rId, rLbl]) =>
              h(
                "button",
                {
                  key: rId,
                  type: "button",
                  className: "rwc-iso-btn",
                  "data-rwc-map-region": rId,
                  "aria-pressed": activeRegion === rId,
                  onClick: () => focusRegion(rId),
                  style: {
                    padding: "2px 8px",
                    borderRadius: "4px",
                    border: `1px solid ${activeRegion === rId ? PALETTE.orangeBorder : PALETTE.border}`,
                    background: activeRegion === rId ? PALETTE.orangeBg : "rgba(18,21,24,0.88)",
                    color: activeRegion === rId ? PALETTE.ink : PALETTE.inkMuted,
                    fontFamily: MONO,
                    fontSize: "9.5px",
                    fontWeight: 700,
                    cursor: "pointer",
                  },
                },
                rLbl
              )
            )
          ),
          h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "5px", flexWrap: "wrap" } },
            h(
              "span",
              {
                "data-rwc-map-lod-badge": lodLevel,
                style: {
                  padding: "2px 7px",
                  borderRadius: "4px",
                  border: `1px solid ${lodBorder}`,
                  background: lodBg,
                  color: lodColor,
                  fontFamily: MONO,
                  fontSize: "9px",
                  fontWeight: 700,
                  letterSpacing: "0.03em",
                },
              },
              isZh ? lodMeta.labelZh : lodMeta.labelEn
            ),
            h(
              "div",
              { style: { display: "inline-flex", alignItems: "center", gap: "3px" } },
              h(
                "button",
                {
                  type: "button",
                  className: "rwc-iso-btn",
                  "data-rwc-map-zoom": "out",
                  "aria-label": t("缩小世界地图", "Zoom out world map"),
                  onClick: () => handleZoomStep("out"),
                  style: {
                    padding: "2px 7px",
                    borderRadius: "4px",
                    border: `1px solid ${PALETTE.border}`,
                    background: "rgba(18,21,24,0.88)",
                    color: PALETTE.ink,
                    fontFamily: MONO,
                    fontSize: "10.5px",
                    fontWeight: 700,
                    cursor: "pointer",
                  },
                },
                "−"
              ),
              h(
                "span",
                {
                  "data-rwc-map-zoom-pct": zoomPct,
                  style: {
                    minWidth: "38px",
                    textAlign: "center",
                    fontFamily: MONO,
                    fontSize: "9.5px",
                    fontWeight: 700,
                    color: PALETTE.inkSecondary,
                  },
                },
                zoomPct
              ),
              h(
                "button",
                {
                  type: "button",
                  className: "rwc-iso-btn",
                  "data-rwc-map-zoom": "in",
                  "aria-label": t("放大世界地图", "Zoom in world map"),
                  onClick: () => handleZoomStep("in"),
                  style: {
                    padding: "2px 7px",
                    borderRadius: "4px",
                    border: `1px solid ${PALETTE.border}`,
                    background: "rgba(18,21,24,0.88)",
                    color: PALETTE.ink,
                    fontFamily: MONO,
                    fontSize: "10.5px",
                    fontWeight: 700,
                    cursor: "pointer",
                  },
                },
                "+"
              ),
              h(
                "button",
                {
                  type: "button",
                  className: "rwc-iso-btn",
                  "data-rwc-map-zoom": "reset",
                  onClick: () => handleZoomStep("reset"),
                  style: {
                    padding: "2px 7px",
                    borderRadius: "4px",
                    border: `1px solid ${PALETTE.border}`,
                    background: "rgba(18,21,24,0.88)",
                    color: PALETTE.inkMuted,
                    fontFamily: MONO,
                    fontSize: "9px",
                    fontWeight: 700,
                    cursor: "pointer",
                  },
                },
                t("重置", "Reset")
              )
            )
          )
        ),
        // Zoomable & Pannable 860x410 Extruded 2.5D World Manufacturing Atlas
        h(
          "div",
          {
            ref: containerRef,
            style: {
              position: "relative",
              width: "100%",
              borderRadius: "6px",
              overflow: "hidden",
              touchAction: "none",
              userSelect: "none",
            },
          },
          worldMapApi && typeof worldMapApi.renderWorldMapSvg === "function"
            ? worldMapApi.renderWorldMapSvg(h, {
                viewport,
                providers,
                routerRes,
                assemblyRes,
                activeOrders,
                orderMilestones,
                strategy,
                hoveredProviderId,
                isoChars,
                lang: isZh ? "zh" : "en",
                stage: effectiveStage,
                svgRef,
                onSelectHub: nd => {
                  if (Date.now() < suppressClickUntilRef.current) return;
                  if (nd) setSelectedHub(nd);
                },
                onSelectPreset: presetId => {
                  if (Date.now() < suppressClickUntilRef.current) return;
                  if (typeof onTriggerPresetId === "function" && presetId) {
                    onTriggerPresetId(presetId);
                  }
                },
                onFocusRegion: regionId => {
                  if (Date.now() < suppressClickUntilRef.current) return;
                  focusRegion(regionId);
                },
                onHoverProvider: id => {
                  if (typeof onHoverProvider === "function") onHoverProvider(id);
                },
                onPointerDown: handlePointerDown,
                onPointerMove: handlePointerMove,
                onPointerUp: handlePointerUp,
                onPointerCancel: handlePointerUp,
                style: {
                  width: "100%",
                  maxHeight: compact ? "260px" : "410px",
                  display: "block",
                  touchAction: "none",
                  userSelect: "none",
                  cursor: isDragging ? "grabbing" : "grab",
                },
              })
            : h(
                "div",
                {
                  style: {
                    width: "100%",
                    height: compact ? "240px" : "390px",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    background: "#0A0F16",
                    fontFamily: MONO,
                    fontSize: "11px",
                    color: PALETTE.inkMuted,
                  },
                },
                t("加载 2.5D 全球制造地图中...", "Loading 2.5D World Manufacturing Atlas...")
              )
        ),
        // Compact Inline Bottom HUD Strip (Zero prose clutter)
        h(
          "div",
          {
            "data-rwc-world-map-hud": "true",
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
              paddingTop: "5px",
              borderTop: `1px solid ${PALETTE.borderSoft}`,
              fontFamily: MONO,
              fontSize: "9.5px",
              color: PALETTE.inkSecondary,
            },
          },
          selectedHub
            ? h(
                "div",
                { style: { display: "inline-flex", alignItems: "center", gap: "7px", flexWrap: "wrap" } },
                h("span", {
                  style: {
                    width: "7px",
                    height: "7px",
                    borderRadius: "999px",
                    background: selectedHub.accent || PALETTE.orangeGlow,
                    boxShadow: `0 0 8px ${selectedHub.accent || PALETTE.orangeGlow}`,
                  },
                }),
                h("span", { style: { color: PALETTE.ink, fontWeight: 700, fontFamily: SANS } }, isZh ? (selectedHub.labelZh || selectedHub.providerId) : (selectedHub.labelEn || selectedHub.providerId)),
                h("span", { style: { color: PALETTE.inkMuted, fontFamily: SANS } }, isZh ? (selectedHub.cityZh || "") : (selectedHub.cityEn || "")),
                h(
                  "button",
                  {
                    type: "button",
                    onClick: () => setSelectedHub(null),
                    style: {
                      padding: "1px 5px",
                      borderRadius: "3px",
                      border: `1px solid ${PALETTE.border}`,
                      background: "transparent",
                      color: PALETTE.inkMuted,
                      fontFamily: MONO,
                      fontSize: "8.5px",
                      cursor: "pointer",
                    },
                  },
                  "✕"
                )
              )
            : h(
                "span",
                { style: { color: PALETTE.inkMuted, fontFamily: SANS } },
                t(
                  "滚轮缩放 · 拖拽平移 · 点击大洲或厂区直达比价",
                  "Scroll Zoom · Drag Pan · Click region or factory hub to route"
                )
              ),
          h(
            "span",
            { style: { color: asmOk || selectedId ? PALETTE.green : PALETTE.orangeGlow, fontWeight: 700 } },
            asmOk && asmSavings > 0
              ? t(
                  `CN合单省 $${asmSavings.toFixed(2)}${asmCritDays != null ? ` · ${asmCritDays}d` : ""}`,
                  `CN SAVE $${asmSavings.toFixed(2)}${asmCritDays != null ? ` · ${asmCritDays}d` : ""}`
                )
              : selectedId
                ? `#1 ${selectedId.toUpperCase()} · $${routerRes.data.selected.estimated_landed_usd}`
                : `${providers.length || 15} ${t("节点", "NODES")} · ${strategyBadge}`
          )
        )
      );
    }

    function True3dPhysicalInspectorModal({ open, initialPartId, onClose }) {
      const { t } = useRwcI18n();
      const stlApi = useStlViewer3d();
      const canvasRef = react.useRef(null);
      const viewerRef = react.useRef(null);
      const meshCacheRef = react.useRef({});

      const [catalog, setCatalog] = react.useState([]);
      const [pcbBoards, setPcbBoards] = react.useState([{ id: "node0", label: "Node-0 Mainboard", label_zh: "Node-0 主板" }]);
      const [truthTab, setTruthTab] = react.useState("stl3d");
      const [activeGroup, setActiveGroup] = react.useState("all");
      const [activeId, setActiveId] = react.useState(initialPartId || "node0_enclosure");
      const [displayMode, setDisplayMode] = react.useState("solid");
      const [activePreset, setActivePreset] = react.useState("iso");
      const [loading, setLoading] = react.useState(false);
      const [loadErr, setLoadErr] = react.useState(null);
      const [parsedMesh, setParsedMesh] = react.useState(null);
      const [gerberBoardId, setGerberBoardId] = react.useState("node0");
      const [gerberMeta, setGerberMeta] = react.useState(null);
      const [gerberLoading, setGerberLoading] = react.useState(false);
      const [gerberErr, setGerberErr] = react.useState(null);
      const [gerberSide, setGerberSide] = react.useState("top");
      const [gerberNonce, setGerberNonce] = react.useState(0);

      react.useEffect(() => {
        if (open) {
          setTruthTab("stl3d");
          setActiveGroup("all");
          if (initialPartId) {
            setActiveId(initialPartId);
          }
        }
      }, [open, initialPartId]);

      const loadGerberSvgMeta = react.useCallback(async (boardId, sideKey, forceRefresh = false) => {
        const b = boardId || "node0";
        const defaultSideForBoard = b === "node1" ? "floorplan" : "top";
        const s = b === "node1"
          ? (["floorplan", "front_panel", "rear_panel"].includes(sideKey) ? sideKey : "floorplan")
          : (sideKey === "top" || sideKey === "bottom" ? sideKey : defaultSideForBoard);
        setGerberLoading(true);
        setGerberErr(null);
        try {
          const url = `${RWC_FAB_PCB_SVG_ROUTE}?board=${encodeURIComponent(b)}&side=${encodeURIComponent(s)}&format=json${forceRefresh ? "&refresh=1" : ""}`;
          const r = await fetch(url, {
            method: "GET",
            credentials: "same-origin",
            cache: "no-store",
            headers: { accept: "application/json" },
          });
          const payload = await r.json().catch(() => ({ ok: false, message: `HTTP ${r.status}` }));
          if (!r.ok || !payload.ok) {
            throw new Error(payload.message || payload.code || `HTTP ${r.status}`);
          }
          setGerberMeta(payload);
          if (Array.isArray(payload.boards) && payload.boards.length > 0) {
            setPcbBoards(payload.boards);
          }
          setGerberNonce(Date.now());
        } catch (err) {
          setGerberErr(err && err.message ? String(err.message) : "Unable to load 2D SVG");
        } finally {
          setGerberLoading(false);
        }
      }, []);

      react.useEffect(() => {
        if (!open || truthTab !== "gerber2d") return;
        void loadGerberSvgMeta(gerberBoardId, gerberSide, false);
      }, [open, truthTab, gerberBoardId, gerberSide, loadGerberSvgMeta]);

      react.useEffect(() => {
        if (!open) return undefined;
        let cancelled = false;
        fetch(RWC_PHYSICAL_ARTIFACTS_ROUTE, {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
          headers: { accept: "application/json" },
        })
          .then(r => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
          .then(data => {
            if (cancelled) return;
            if (data && data.ok && Array.isArray(data.artifacts)) {
              setCatalog(data.artifacts);
            }
            if (data && Array.isArray(data.pcb_boards) && data.pcb_boards.length > 0) {
              setPcbBoards(data.pcb_boards);
            }
          })
          .catch(() => {
            // Allow fallback metadata if catalog fetch fails transiently
          });
        return () => {
          cancelled = true;
        };
      }, [open]);

      react.useEffect(() => {
        if (!open) return undefined;
        function onKeyDown(e) {
          if (e.key === "Escape" && typeof onClose === "function") onClose();
        }
        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
      }, [open, onClose]);

      react.useEffect(() => {
        if (!open || truthTab !== "stl3d" || !stlApi || !canvasRef.current) return undefined;
        const viewer = stlApi.createStlViewer(canvasRef.current, {
          mode: displayMode,
          onStateChange: st => {
            if (st && st.preset) setActivePreset(st.preset);
          },
        });
        viewerRef.current = viewer;
        const existingMesh = meshCacheRef.current[activeId] || parsedMesh;
        if (existingMesh) {
          viewer.setMesh(existingMesh);
          viewer.setViewPreset(activePreset);
        }
        return () => {
          viewer.destroy();
          if (viewerRef.current === viewer) viewerRef.current = null;
        };
      }, [open, truthTab, stlApi]);

      react.useEffect(() => {
        if (!open || truthTab !== "stl3d" || !stlApi) return undefined;
        let cancelled = false;
        const cached = meshCacheRef.current[activeId];
        if (cached) {
          setParsedMesh(cached);
          setLoadErr(null);
          if (viewerRef.current) {
            viewerRef.current.setMesh(cached);
            viewerRef.current.resetView();
          }
          return undefined;
        }
        setLoading(true);
        setLoadErr(null);
        fetch(`${RWC_PHYSICAL_ARTIFACT_STL_ROUTE}?id=${encodeURIComponent(activeId)}`, {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
        })
          .then(r => {
            if (!r.ok) throw new Error(`HTTP ${r.status}`);
            return r.arrayBuffer();
          })
          .then(buf => {
            if (cancelled) return;
            const parsed = stlApi.parseStl(buf);
            meshCacheRef.current[activeId] = parsed;
            setParsedMesh(parsed);
            if (viewerRef.current) {
              viewerRef.current.setMesh(parsed);
              viewerRef.current.resetView();
            }
          })
          .catch(err => {
            if (cancelled) return;
            setLoadErr(err && err.message ? String(err.message) : "Unable to load STL");
          })
          .finally(() => {
            if (!cancelled) setLoading(false);
          });
        return () => {
          cancelled = true;
        };
      }, [open, truthTab, activeId, stlApi]);

      if (!open) return null;

      const inferArtifactGroup = part => {
        if (part && typeof part.machine_group === "string" && part.machine_group) return part.machine_group;
        const pid = String((part && part.artifact_id) || "").toLowerCase();
        if (pid.startsWith("node1")) return "node-1";
        if (pid.startsWith("node0")) return "node-0";
        if (pid.startsWith("fab0")) return "fab-0";
        if (pid.startsWith("filament0")) return "filament-0";
        if (pid.startsWith("mill0")) return "mill-0";
        return "organs";
      };

      const partTabs = catalog.length > 0
        ? catalog
        : [
            { artifact_id: "node0_enclosure", machine_group: "node-0", display_name_zh: "Node-0 外壳", display_name: "Node-0 Enclosure", verification_state: "DESIGN_CAD" },
            { artifact_id: "dovetail_block", machine_group: "organs", display_name_zh: "燕尾器官块", display_name: "Dovetail Block", verification_state: "DESIGN_CAD" },
          ];
      const groupDefs = [
        ["all", t("全部", "All")],
        ["node-0", "Node-0"],
        ["node-1", "Node-1"],
        ["fab-0", "Fab-0"],
        ["filament-0", "Filament-0"],
        ["mill-0", "Mill-0"],
        ["organs", t("器官", "Organs")],
      ];
      const groupCounts = {};
      for (const p of partTabs) {
        const g = inferArtifactGroup(p);
        groupCounts[g] = (groupCounts[g] || 0) + 1;
      }
      const visibleGroups = groupDefs.filter(([gid]) => gid === "all" || (groupCounts[gid] || 0) > 0);
      const filteredPartTabs = activeGroup === "all"
        ? partTabs
        : partTabs.filter(p => inferArtifactGroup(p) === activeGroup);
      const displayPartTabs = filteredPartTabs.length > 0 ? filteredPartTabs : partTabs;
      const activeMeta = catalog.find(a => a.artifact_id === activeId) || displayPartTabs.find(a => a.artifact_id === activeId) || displayPartTabs[0];
      const verState = (activeMeta && activeMeta.verification_state) || "DESIGN_CAD";
      const boundsArr = parsedMesh && parsedMesh.boundsMm
        ? [parsedMesh.boundsMm.x, parsedMesh.boundsMm.y, parsedMesh.boundsMm.z]
        : (activeMeta && Array.isArray(activeMeta.bounds_mm) ? activeMeta.bounds_mm : null);
      const dimText = boundsArr
        ? `${Number(boundsArr[0]).toFixed(1)} × ${Number(boundsArr[1]).toFixed(1)} × ${Number(boundsArr[2]).toFixed(1)} mm`
        : "-- × -- × -- mm";
      const triCount = (parsedMesh && parsedMesh.triangleCount) || (activeMeta && activeMeta.triangle_count) || 0;
      const shaFull = (activeMeta && activeMeta.sha256) || "";
      const shaShort = shaFull ? shaFull.slice(0, 12) : "--------";
      const dlFilename = (activeMeta && activeMeta.filename) || `${activeId}.stl`;
      const gerberReport = gerberMeta && gerberMeta.report ? gerberMeta.report : null;
      const gerberBoard = gerberReport && gerberReport.board_mm ? gerberReport.board_mm : null;
      const gerberDfm = gerberReport && gerberReport.dfm ? gerberReport.dfm : null;
      const gerberW = gerberBoard && gerberBoard.width != null ? Number(gerberBoard.width) : 54;
      const gerberH = gerberBoard && gerberBoard.height != null ? Number(gerberBoard.height) : 38;
      const gerberLayers = gerberBoard && gerberBoard.layers != null ? gerberBoard.layers : 2;
      const gerberThk = gerberBoard && gerberBoard.thickness_mm != null ? gerberBoard.thickness_mm : 1.6;
      const gerberParts = gerberDfm && gerberDfm.component_count != null ? gerberDfm.component_count : 29;
      const gerberShaFull = (gerberMeta && gerberMeta.sha256) || "";
      const gerberShaShort = gerberShaFull ? gerberShaFull.slice(0, 12) : "--------";
      const gerberLayerCount = gerberDfm && Array.isArray(gerberDfm.gerber_layers) ? gerberDfm.gerber_layers.length : 8;
      const isSingleSideSmt = !gerberDfm || gerberDfm.jlc_economic_pcba_eligible !== false;
      const activeBoardInfo = pcbBoards.find(b => b.id === gerberBoardId) || pcbBoards[0] || {
        id: "node0",
        label: "Node-0 Mainboard",
        label_zh: "Node-0 主板",
        default_side: "top",
        kind: "gerber_2d",
      };
      const activeBoardViews = Array.isArray(activeBoardInfo.views) && activeBoardInfo.views.length > 0
        ? activeBoardInfo.views
        : [
            { id: "top", label: "Top (F.Cu)", label_zh: "顶层 Top (F.Cu)" },
            { id: "bottom", label: "Bottom (B.Cu)", label_zh: "底层 Bottom (B.Cu)" },
          ];
      const isLayoutDrawingBoard = activeBoardInfo.kind === "layout_drawing" || gerberBoardId === "node1";
      const effectiveGerberSide = activeBoardViews.some(v => v.id === gerberSide)
        ? gerberSide
        : (activeBoardInfo.default_side || activeBoardViews[0].id);
      const activeViewInfo = activeBoardViews.find(v => v.id === effectiveGerberSide) || activeBoardViews[0];
      const gerberImgUrl = `${RWC_FAB_PCB_SVG_ROUTE}?board=${encodeURIComponent(gerberBoardId)}&side=${encodeURIComponent(effectiveGerberSide)}&t=${gerberNonce}`;
      const gerberDownloadName = (gerberMeta && gerberMeta.filename) || `${gerberBoardId}_pcb_${effectiveGerberSide}.svg`;

      function handleSelectGerberBoard(brd) {
        const nextViews = Array.isArray(brd.views) && brd.views.length > 0 ? brd.views : null;
        const nextSide = brd.default_side || (nextViews ? nextViews[0].id : (brd.id === "node1" ? "floorplan" : "top"));
        setGerberBoardId(brd.id);
        setGerberSide(nextSide);
      }

      function handleSelectGroup(gid) {
        setActiveGroup(gid);
        const nextList = gid === "all" ? partTabs : partTabs.filter(p => inferArtifactGroup(p) === gid);
        if (nextList.length > 0 && !nextList.some(p => p.artifact_id === activeId)) {
          setActiveId(nextList[0].artifact_id);
        }
      }

      function handleMode(nextMode) {
        setDisplayMode(nextMode);
        if (viewerRef.current) viewerRef.current.setDisplayMode(nextMode);
      }

      function handleView(viewId) {
        setActivePreset(viewId);
        if (viewerRef.current) viewerRef.current.setViewPreset(viewId);
      }

      return h(
        "div",
        {
          onClick: e => {
            if (e.target === e.currentTarget && typeof onClose === "function") onClose();
          },
          style: {
            position: "fixed",
            inset: 0,
            zIndex: 9999,
            background: "rgba(7, 9, 13, 0.84)",
            backdropFilter: "blur(6px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "16px",
            boxSizing: "border-box",
          },
        },
        h(
          "div",
          {
            role: "dialog",
            "aria-modal": "true",
            "aria-label": t("物理真实层检视器 (真 3D STL / 2D 正交光绘)", "Physical Truth Inspector (True 3D STL / 2D Gerber)"),
            "data-rwc-true3d-modal": "true",
            style: {
              width: "min(860px, 95vw)",
              maxHeight: "92vh",
              background: PALETTE.surface,
              border: `1px solid ${truthTab === "gerber2d" ? PALETTE.greenBorder : "rgba(56, 189, 248, 0.36)"}`,
              borderRadius: "12px",
              boxShadow: "0 24px 68px rgba(0, 0, 0, 0.72)",
              display: "flex",
              flexDirection: "column",
              overflow: "hidden",
              color: PALETTE.ink,
              fontFamily: SANS,
            },
          },
          // Top bar: Top-level Physical Truth Mode Toggle (STL 3D | Gerber 2D) + Explicit Truth Badge + Close
          h(
            "div",
            {
              style: {
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "8px",
                flexWrap: "wrap",
                padding: "10px 14px",
                background: PALETTE.canvas,
                borderBottom: `1px solid ${PALETTE.border}`,
              },
            },
            h(
              "div",
              { style: { display: "inline-flex", alignItems: "center", gap: "5px", flexWrap: "wrap" } },
              ...[
                ["stl3d", t("真 3D 实体 (STL)", "True 3D Solid (STL)")],
                ["gerber2d", t("2D 板级/图纸 (Gerber/SVG)", "2D Board / Layout (SVG)")],
              ].map(([tabId, tabLbl]) => {
                const isActive = truthTab === tabId;
                return h(
                  "button",
                  {
                    key: tabId,
                    type: "button",
                    "data-rwc-truth-tab": tabId,
                    "aria-pressed": isActive,
                    onClick: () => setTruthTab(tabId),
                    style: {
                      padding: "4px 11px",
                      borderRadius: "6px",
                      border: `1px solid ${isActive ? (tabId === "gerber2d" ? PALETTE.greenBorder : "rgba(56, 189, 248, 0.58)") : PALETTE.border}`,
                      background: isActive ? (tabId === "gerber2d" ? PALETTE.greenBg : "rgba(56, 189, 248, 0.14)") : PALETTE.well,
                      color: isActive ? PALETTE.ink : PALETTE.inkSecondary,
                      fontFamily: SANS,
                      fontSize: "11.5px",
                      fontWeight: isActive ? 700 : 500,
                      cursor: "pointer",
                    },
                  },
                  tabLbl
                );
              })
            ),
            h(
              "div",
              { style: { display: "inline-flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } },
              h(
                "span",
                {
                  "data-rwc-true3d-badge": "true",
                  style: {
                    fontFamily: MONO,
                    fontSize: "10px",
                    fontWeight: 700,
                    letterSpacing: "0.04em",
                    padding: "3px 8px",
                    borderRadius: "5px",
                    color: truthTab === "gerber2d" ? PALETTE.green : (verState === "CERTIFIED_PASS" ? PALETTE.green : "#38BDF8"),
                    background: truthTab === "gerber2d" ? PALETTE.greenBg : (verState === "CERTIFIED_PASS" ? PALETTE.greenBg : "rgba(56, 189, 248, 0.12)"),
                    border: `1px solid ${truthTab === "gerber2d" ? PALETTE.greenBorder : (verState === "CERTIFIED_PASS" ? PALETTE.greenBorder : "rgba(56, 189, 248, 0.36)")}`,
                  },
                },
                truthTab === "gerber2d"
                  ? (isLayoutDrawingBoard
                    ? t("2D 布局与面板图纸 · Rev A · 非 2.5D 示意", "2D LAYOUT & PANEL DWG · REV A · NOT 2.5D")
                    : t("2D 正交光绘 · RS-274X · 非 2.5D 示意", "2D ORTHO GERBER · RS-274X · NOT 2.5D"))
                  : t(`真 3D CAD · 非 2.5D 示意 · ${verState}`, `TRUE 3D CAD · NOT 2.5D · ${verState}`)
              ),
              h(
                "button",
                {
                  type: "button",
                  "data-rwc-action": "close-true3d-inspector",
                  "aria-label": t("关闭物理真实层检视器", "Close Physical Truth Inspector"),
                  onClick: () => { if (typeof onClose === "function") onClose(); },
                  style: {
                    width: "26px",
                    height: "26px",
                    borderRadius: "6px",
                    border: `1px solid ${PALETTE.border}`,
                    background: PALETTE.well,
                    color: PALETTE.inkSecondary,
                    fontFamily: MONO,
                    fontSize: "14px",
                    lineHeight: 1,
                    cursor: "pointer",
                  },
                },
                "×"
              )
            )
          ),
          // Secondary toolbar: STL part switcher + CAD camera/shading OR Gerber Top/Bottom switcher
          truthTab === "stl3d"
            ? h(
                "div",
                {
                  style: {
                    display: "flex",
                    flexDirection: "column",
                    gap: "6px",
                    padding: "7px 14px",
                    background: PALETTE.surface,
                    borderBottom: `1px solid ${PALETTE.borderSoft}`,
                  },
                },
                h(
                  "div",
                  {
                    "data-rwc-truth-group-bar": "true",
                    style: { display: "flex", alignItems: "center", gap: "4px", flexWrap: "wrap" },
                  },
                  ...visibleGroups.map(([gid, gLabel]) => {
                    const isGrpSel = activeGroup === gid;
                    const cnt = gid === "all" ? partTabs.length : (groupCounts[gid] || 0);
                    return h(
                      "button",
                      {
                        key: gid,
                        type: "button",
                        "data-rwc-truth-group": gid,
                        "aria-pressed": isGrpSel,
                        onClick: () => handleSelectGroup(gid),
                        style: {
                          padding: "2px 8px",
                          borderRadius: "4px",
                          border: `1px solid ${isGrpSel ? "rgba(56, 189, 248, 0.6)" : PALETTE.border}`,
                          background: isGrpSel ? "rgba(56, 189, 248, 0.14)" : PALETTE.canvas,
                          color: isGrpSel ? "#7DD3FC" : PALETTE.inkMuted,
                          fontFamily: MONO,
                          fontSize: "10px",
                          fontWeight: isGrpSel ? 700 : 600,
                          cursor: "pointer",
                        },
                      },
                      `${gLabel} (${cnt})`
                    );
                  })
                ),
                h(
                  "div",
                  { style: { display: "flex", alignItems: "center", gap: "5px", flexWrap: "wrap" } },
                  ...displayPartTabs.map(part => {
                    const isSel = part.artifact_id === activeId;
                    return h(
                      "button",
                      {
                        key: part.artifact_id,
                        type: "button",
                        "data-rwc-true3d-part": part.artifact_id,
                        "data-rwc-true3d-part-group": inferArtifactGroup(part),
                        onClick: () => setActiveId(part.artifact_id),
                        style: {
                          padding: "3px 9px",
                          borderRadius: "5px",
                          border: `1px solid ${isSel ? PALETTE.orangeBorder : PALETTE.border}`,
                          background: isSel ? PALETTE.orangeBg : PALETTE.well,
                          color: isSel ? PALETTE.ink : PALETTE.inkSecondary,
                          fontFamily: SANS,
                          fontSize: "11px",
                          fontWeight: isSel ? 700 : 500,
                          cursor: "pointer",
                        },
                      },
                      t(part.display_name_zh || part.display_name, part.display_name || part.artifact_id)
                    );
                  })
                ),
                h(
                  "div",
                  {
                    style: {
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: "8px",
                      flexWrap: "wrap",
                    },
                  },
                  h(
                    "div",
                    { style: { display: "inline-flex", gap: "4px", flexWrap: "wrap" } },
                    ...[
                      ["solid", t("实体着色 Solid", "Solid")],
                      ["wireframe", t("工程线框 Wireframe", "Wireframe")],
                      ["xray", t("半透明 X-Ray", "X-Ray")],
                    ].map(([mId, mLabel]) =>
                      h(
                        "button",
                        {
                          key: mId,
                          type: "button",
                          "data-rwc-true3d-mode": mId,
                          "aria-pressed": displayMode === mId,
                          onClick: () => handleMode(mId),
                          style: {
                            padding: "3px 8px",
                            borderRadius: "4px",
                            border: `1px solid ${displayMode === mId ? "rgba(56, 189, 248, 0.55)" : PALETTE.border}`,
                            background: displayMode === mId ? "rgba(56, 189, 248, 0.14)" : PALETTE.well,
                            color: displayMode === mId ? PALETTE.ink : PALETTE.inkSecondary,
                            fontFamily: MONO,
                            fontSize: "10px",
                            fontWeight: 600,
                            cursor: "pointer",
                          },
                        },
                        mLabel
                      )
                    )
                  ),
                  h(
                    "div",
                    { style: { display: "inline-flex", gap: "4px", flexWrap: "wrap", alignItems: "center" } },
                    ...[
                      ["iso", t("等轴测", "Iso")],
                      ["front", t("前视", "Front")],
                      ["top", t("顶视", "Top")],
                      ["right", t("右视", "Right")],
                    ].map(([vId, vLabel]) =>
                      h(
                        "button",
                        {
                          key: vId,
                          type: "button",
                          "data-rwc-true3d-view": vId,
                          onClick: () => handleView(vId),
                          style: {
                            padding: "3px 7px",
                            borderRadius: "4px",
                            border: `1px solid ${activePreset === vId ? PALETTE.orangeBorder : PALETTE.border}`,
                            background: activePreset === vId ? PALETTE.orangeBg : PALETTE.well,
                            color: activePreset === vId ? PALETTE.ink : PALETTE.inkSecondary,
                            fontFamily: MONO,
                            fontSize: "10px",
                            fontWeight: 600,
                            cursor: "pointer",
                          },
                        },
                        vLabel
                      )
                    ),
                    h(
                      "button",
                      {
                        type: "button",
                        "data-rwc-true3d-zoom": "out",
                        onClick: () => { if (viewerRef.current) viewerRef.current.zoomBy(1 / 1.2); },
                        style: { padding: "3px 7px", borderRadius: "4px", border: `1px solid ${PALETTE.border}`, background: PALETTE.well, color: PALETTE.ink, fontFamily: MONO, fontSize: "10.5px", fontWeight: 700, cursor: "pointer" },
                      },
                      "−"
                    ),
                    h(
                      "button",
                      {
                        type: "button",
                        "data-rwc-true3d-zoom": "in",
                        onClick: () => { if (viewerRef.current) viewerRef.current.zoomBy(1.2); },
                        style: { padding: "3px 7px", borderRadius: "4px", border: `1px solid ${PALETTE.border}`, background: PALETTE.well, color: PALETTE.ink, fontFamily: MONO, fontSize: "10.5px", fontWeight: 700, cursor: "pointer" },
                      },
                      "+"
                    ),
                    h(
                      "button",
                      {
                        type: "button",
                        "data-rwc-true3d-zoom": "reset",
                        onClick: () => {
                          setActivePreset("iso");
                          if (viewerRef.current) viewerRef.current.resetView();
                        },
                        style: { padding: "3px 7px", borderRadius: "4px", border: `1px solid ${PALETTE.border}`, background: PALETTE.well, color: PALETTE.inkSecondary, fontFamily: MONO, fontSize: "10px", fontWeight: 600, cursor: "pointer" },
                      },
                      t("重置", "Reset")
                    )
                  )
                )
              )
            : h(
                "div",
                {
                  style: {
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "8px",
                    flexWrap: "wrap",
                    padding: "7px 14px",
                    background: PALETTE.surface,
                    borderBottom: `1px solid ${PALETTE.borderSoft}`,
                  },
                },
                h(
                  "div",
                  { style: { display: "inline-flex", gap: "5px", flexWrap: "wrap", alignItems: "center" } },
                  ...pcbBoards.map(brd => {
                    const isBrdSel = gerberBoardId === brd.id;
                    return h(
                      "button",
                      {
                        key: brd.id,
                        type: "button",
                        "data-rwc-gerber-board": brd.id,
                        "aria-pressed": isBrdSel,
                        onClick: () => handleSelectGerberBoard(brd),
                        style: {
                          padding: "3px 9px",
                          borderRadius: "4px",
                          border: `1px solid ${isBrdSel ? PALETTE.orangeBorder : PALETTE.border}`,
                          background: isBrdSel ? PALETTE.orangeBg : PALETTE.well,
                          color: isBrdSel ? PALETTE.ink : PALETTE.inkSecondary,
                          fontFamily: SANS,
                          fontSize: "10.5px",
                          fontWeight: isBrdSel ? 700 : 600,
                          cursor: "pointer",
                        },
                      },
                      t(brd.label_zh || brd.label, brd.label || brd.id)
                    );
                  }),
                  ...activeBoardViews.map(viewItem =>
                    h(
                      "button",
                      {
                        key: viewItem.id,
                        type: "button",
                        "data-rwc-gerber-side": viewItem.id,
                        "aria-pressed": effectiveGerberSide === viewItem.id,
                        onClick: () => setGerberSide(viewItem.id),
                        style: {
                          padding: "3px 10px",
                          borderRadius: "4px",
                          border: `1px solid ${effectiveGerberSide === viewItem.id ? PALETTE.greenBorder : PALETTE.border}`,
                          background: effectiveGerberSide === viewItem.id ? PALETTE.greenBg : PALETTE.well,
                          color: effectiveGerberSide === viewItem.id ? PALETTE.ink : PALETTE.inkSecondary,
                          fontFamily: isLayoutDrawingBoard ? SANS : MONO,
                          fontSize: "10.5px",
                          fontWeight: 600,
                          cursor: "pointer",
                        },
                      },
                      t(viewItem.label_zh || viewItem.label, viewItem.label || viewItem.id)
                    )
                  )
                ),
                h(
                  "div",
                  { style: { display: "inline-flex", gap: "6px", alignItems: "center", fontFamily: MONO, fontSize: "10px", color: PALETTE.inkSecondary } },
                  h(
                    "span",
                    {
                      style: {
                        padding: "2px 7px",
                        borderRadius: "4px",
                        background: PALETTE.well,
                        border: `1px solid ${PALETTE.borderSoft}`,
                        color: PALETTE.green,
                      },
                    },
                    isLayoutDrawingBoard
                      ? (effectiveGerberSide === "floorplan"
                        ? `${t(activeBoardInfo.label_zh || activeBoardInfo.label, activeBoardInfo.label)} · ${gerberW} × ${gerberH} mm · ${gerberLayers}L ${gerberThk}mm ENIG`
                        : `${t(activeBoardInfo.label_zh || activeBoardInfo.label, activeBoardInfo.label)} · ${gerberW} × ${gerberH} mm · 1:1 ISO 2768-mK`)
                      : `${t(activeBoardInfo.label_zh || activeBoardInfo.label, activeBoardInfo.label)} · ${gerberW} × ${gerberH} mm · ${gerberLayers}L ${gerberThk}mm`
                  ),
                  h(
                    "button",
                    {
                      type: "button",
                      disabled: gerberLoading,
                      onClick: () => { void loadGerberSvgMeta(gerberBoardId, effectiveGerberSide, true); },
                      style: {
                        padding: "3px 8px",
                        borderRadius: "4px",
                        border: `1px solid ${PALETTE.border}`,
                        background: PALETTE.well,
                        color: PALETTE.inkSecondary,
                        fontFamily: MONO,
                        fontSize: "10px",
                        fontWeight: 600,
                        cursor: gerberLoading ? "wait" : "pointer",
                      },
                    },
                    isLayoutDrawingBoard
                      ? (gerberLoading ? t("加载中...", "Loading...") : t("刷新图纸", "Refresh"))
                      : (gerberLoading ? t("编译中...", "Compiling...") : t("重新编译", "Recompile"))
                  )
                )
              ),
          // Main Viewport: True-3D STL Canvas OR 2D Orthogonal Gerber SVG
          truthTab === "stl3d"
            ? h(
                "div",
                {
                  style: {
                    position: "relative",
                    width: "100%",
                    height: "410px",
                    background: "#080A0E",
                    overflow: "hidden",
                  },
                },
                h("canvas", {
                  ref: canvasRef,
                  "data-rwc-stl-canvas": "true",
                  "data-rwc-stl-part": activeId,
                  "data-rwc-stl-mode": displayMode,
                  width: 800,
                  height: 410,
                  style: {
                    width: "100%",
                    height: "100%",
                    display: "block",
                    touchAction: "none",
                    userSelect: "none",
                  },
                }),
                h(
                  "div",
                  {
                    style: {
                      position: "absolute",
                      left: "10px",
                      bottom: "10px",
                      padding: "2px 7px",
                      borderRadius: "4px",
                      background: "rgba(9, 12, 16, 0.78)",
                      border: `1px solid ${PALETTE.borderSoft}`,
                      fontFamily: MONO,
                      fontSize: "9.5px",
                      color: PALETTE.inkMuted,
                      pointerEvents: "none",
                    },
                  },
                  t("360° 拖拽 · 滚轮缩放 · 双击重置", "Drag 360° · Scroll Zoom · Dbl-Click Reset")
                ),
                (loading || !stlApi) &&
                  h(
                    "div",
                    {
                      style: {
                        position: "absolute",
                        inset: 0,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        background: "rgba(8, 10, 14, 0.55)",
                        fontFamily: MONO,
                        fontSize: "11px",
                        color: "#38BDF8",
                      },
                    },
                    t("加载真 3D STL 网格中...", "Loading True-3D STL mesh...")
                  ),
                loadErr &&
                  h(
                    "div",
                    {
                      style: {
                        position: "absolute",
                        top: "12px",
                        left: "12px",
                        padding: "6px 10px",
                        borderRadius: "6px",
                        background: PALETTE.redBg,
                        border: `1px solid ${PALETTE.redBorder}`,
                        fontFamily: MONO,
                        fontSize: "10.5px",
                        color: "#FCA5A5",
                      },
                    },
                    `STL ERROR: ${loadErr}`
                  )
              )
            : h(
                "div",
                {
                  "data-rwc-gerber-viewport": "true",
                  "data-rwc-gerber-active-side": effectiveGerberSide,
                  style: {
                    position: "relative",
                    width: "100%",
                    height: "410px",
                    background: "#080A0E",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    padding: "16px",
                    boxSizing: "border-box",
                    overflow: "hidden",
                  },
                },
                gerberMeta && !gerberErr &&
                  h("img", {
                    "data-rwc-gerber-img": effectiveGerberSide,
                    "data-rwc-gerber-board-img": gerberBoardId,
                    src: gerberImgUrl,
                    alt: `${activeBoardInfo.label} 2D Truth (${effectiveGerberSide})`,
                    style: {
                      width: "100%",
                      height: "100%",
                      objectFit: "contain",
                      display: "block",
                      borderRadius: "6px",
                      border: `1px solid ${PALETTE.border}`,
                      background: "#0D1117",
                    },
                  }),
                gerberLoading &&
                  h(
                    "div",
                    {
                      style: {
                        position: "absolute",
                        inset: 0,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        background: "rgba(8, 10, 14, 0.72)",
                        fontFamily: MONO,
                        fontSize: "11px",
                        color: PALETTE.green,
                      },
                    },
                    isLayoutDrawingBoard
                      ? t("加载 2D 工业布局/面板图纸 (SVG) 中...", "Loading 2D Layout / Panel Drawing (SVG)...")
                      : t("编译 2D 正交光绘 (Gerber SVG) 中...", "Compiling 2D Orthogonal Gerber SVG...")
                  ),
                gerberErr &&
                  h(
                    "div",
                    {
                      style: {
                        padding: "10px 14px",
                        borderRadius: "7px",
                        background: PALETTE.redBg,
                        border: `1px solid ${PALETTE.redBorder}`,
                        fontFamily: MONO,
                        fontSize: "11px",
                        color: "#FCA5A5",
                        display: "flex",
                        alignItems: "center",
                        gap: "10px",
                      },
                    },
                    h("span", null, `2D SVG ERROR: ${gerberErr}`),
                    h(
                      "button",
                      {
                        type: "button",
                        onClick: () => { void loadGerberSvgMeta(gerberBoardId, effectiveGerberSide, true); },
                        style: {
                          padding: "3px 8px",
                          borderRadius: "4px",
                          border: `1px solid ${PALETTE.border}`,
                          background: PALETTE.well,
                          color: PALETTE.ink,
                          fontFamily: MONO,
                          fontSize: "10px",
                          cursor: "pointer",
                        },
                      },
                      t("重试", "Retry")
                    )
                  ),
                h(
                  "div",
                  {
                    style: {
                      position: "absolute",
                      left: "10px",
                      bottom: "10px",
                      padding: "2px 7px",
                      borderRadius: "4px",
                      background: "rgba(9, 12, 16, 0.82)",
                      border: `1px solid ${PALETTE.borderSoft}`,
                      fontFamily: MONO,
                      fontSize: "9.5px",
                      color: PALETTE.inkMuted,
                      pointerEvents: "none",
                    },
                  },
                  isLayoutDrawingBoard
                    ? t(
                        (gerberMeta && gerberMeta.subtitle_zh) || "1:1 2D 工业布局 / 面板开孔图纸",
                        (gerberMeta && gerberMeta.subtitle) || "1:1 2D Industrial Layout / Panel Cutout Drawing"
                      )
                    : t("1:1 正交光绘 · 铜箔/焊盘/钻孔真实投影", "1:1 Orthogonal Gerber · Real Copper / Pads / Drills")
                )
              ),
          // Compact bottom engineering strip (numbers only, zero prose)
          truthTab === "stl3d"
            ? h(
                "div",
                {
                  "data-rwc-true3d-metrics": "true",
                  style: {
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "10px",
                    flexWrap: "wrap",
                    padding: "8px 14px",
                    background: PALETTE.canvas,
                    borderTop: `1px solid ${PALETTE.border}`,
                    fontFamily: MONO,
                    fontSize: "10.5px",
                    color: PALETTE.inkSecondary,
                  },
                },
                h(
                  "span",
                  { title: shaFull ? `SHA-256 ${shaFull}` : undefined },
                  `${dimText} · ${triCount} tris · SHA-256 ${shaShort}`
                ),
                h(
                  "a",
                  {
                    href: `${RWC_PHYSICAL_ARTIFACT_STL_ROUTE}?id=${encodeURIComponent(activeId)}`,
                    download: dlFilename,
                    style: {
                      padding: "3px 8px",
                      borderRadius: "4px",
                      border: `1px solid ${PALETTE.border}`,
                      background: PALETTE.well,
                      color: PALETTE.ink,
                      fontFamily: MONO,
                      fontSize: "10px",
                      fontWeight: 600,
                      textDecoration: "none",
                    },
                  },
                  `↓ ${dlFilename}`
                )
              )
            : h(
                "div",
                {
                  "data-rwc-true3d-metrics": "true",
                  "data-rwc-gerber-metrics": "true",
                  style: {
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "10px",
                    flexWrap: "wrap",
                    padding: "8px 14px",
                    background: PALETTE.canvas,
                    borderTop: `1px solid ${PALETTE.border}`,
                    fontFamily: MONO,
                    fontSize: "10.5px",
                    color: PALETTE.inkSecondary,
                  },
                },
                h(
                  "span",
                  { title: gerberShaFull ? `SHA-256 ${gerberShaFull}` : undefined },
                  isLayoutDrawingBoard
                    ? (effectiveGerberSide === "floorplan"
                      ? t(
                          `${gerberW} × ${gerberH} mm · 4L JLC04161H-7628 · Rev A 待布线布局 · SHA-256 ${gerberShaShort}`,
                          `${gerberW} × ${gerberH} mm · 4L JLC04161H-7628 · Rev A Pre-Route Floorplan · SHA-256 ${gerberShaShort}`
                        )
                      : t(
                          `${gerberW} × ${gerberH} mm · ${activeViewInfo ? (activeViewInfo.label_zh || activeViewInfo.label) : effectiveGerberSide} · 1:1 ISO 2768-mK · SHA-256 ${gerberShaShort}`,
                          `${gerberW} × ${gerberH} mm · ${activeViewInfo ? activeViewInfo.label : effectiveGerberSide} · 1:1 ISO 2768-mK · SHA-256 ${gerberShaShort}`
                        ))
                    : t(
                        `${gerberW} × ${gerberH} mm · ${gerberParts} 器件${isSingleSideSmt ? "单面贴片" : "双面贴片"} · ${gerberLayerCount} 光绘层 · SHA-256 ${gerberShaShort}`,
                        `${gerberW} × ${gerberH} mm · ${gerberParts} parts ${isSingleSideSmt ? "Single-Side SMT" : "Dual-Side SMT"} · ${gerberLayerCount} layers · SHA-256 ${gerberShaShort}`
                      )
                ),
                gerberMeta &&
                  h(
                    "a",
                    {
                      href: `${RWC_FAB_PCB_SVG_ROUTE}?board=${encodeURIComponent(gerberBoardId)}&side=${encodeURIComponent(effectiveGerberSide)}`,
                      download: gerberDownloadName,
                      style: {
                        padding: "3px 8px",
                        borderRadius: "4px",
                        border: `1px solid ${PALETTE.border}`,
                        background: PALETTE.well,
                        color: PALETTE.ink,
                        fontFamily: MONO,
                        fontSize: "10px",
                        fontWeight: 600,
                        textDecoration: "none",
                      },
                    },
                    `↓ ${gerberDownloadName}`
                  )
              )
        )
      );
    }

    function NativePrinterControlSection({ compact, onOpenTrue3d }) {
      const { t } = useRwcI18n();
      const [statusState, setStatusState] = react.useState({ loading: false, data: null, error: null });
      const [thermalHistory, setThermalHistory] = react.useState([]);
      const [autoPoll, setAutoPoll] = react.useState(false);
      const [slicePreset, setSlicePreset] = react.useState("node0_enclosure");
      const [sliceMaterial, setSliceMaterial] = react.useState("PLA");
      const [busyAction, setBusyAction] = react.useState(null);
      const [cmdReceipt, setCmdReceipt] = react.useState(null);
      const [cmdError, setCmdError] = react.useState(null);
      const [sliceReceipt, setSliceReceipt] = react.useState(null);

      // Open Hardware Fleet Switcher (Bambu P2S + Klipper/OctoPrint/PrusaLink/grblHAL/Filament-0)
      const [fleetDevices, setFleetDevices] = react.useState([]);
      const [activeFleetId, setActiveFleetId] = react.useState("bambu_local");
      const [fleetAddOpen, setFleetAddOpen] = react.useState(false);
      const [fleetProto, setFleetProto] = react.useState("moonraker");
      const [fleetName, setFleetName] = react.useState("");
      const [fleetUrl, setFleetUrl] = react.useState("");
      const [fleetApiKey, setFleetApiKey] = react.useState("");
      const [fleetAllowLan, setFleetAllowLan] = react.useState(false);
      const [fleetSaveBusy, setFleetSaveBusy] = react.useState(false);
      const [fleetErr, setFleetErr] = react.useState(null);
      const [fleetStatusMap, setFleetStatusMap] = react.useState({});
      const [fleetProbeBusyId, setFleetProbeBusyId] = react.useState(null);

      const loadFleetDevices = react.useCallback(() => {
        fetch(RWC_FLEET_DEVICES_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(r => (r.ok ? r.json() : null))
          .then(data => {
            if (data && data.ok && Array.isArray(data.devices)) {
              setFleetDevices(data.devices);
            }
          })
          .catch(() => {});
      }, []);

      const probeFleetDevice = react.useCallback(async deviceId => {
        if (!deviceId || deviceId === "bambu_local") return;
        setFleetProbeBusyId(deviceId);
        try {
          const r = await fetch(`${RWC_FLEET_STATUS_ROUTE}?id=${encodeURIComponent(deviceId)}`, {
            method: "GET",
            credentials: "same-origin",
            cache: "no-store",
            headers: { accept: "application/json" },
          });
          const data = await r.json().catch(() => null);
          if (r.ok && data && data.ok) {
            setFleetStatusMap(prev => Object.assign({}, prev, { [deviceId]: data.status || data }));
          }
        } catch {
          // Offline probe handled gracefully without noisy errors
        } finally {
          setFleetProbeBusyId(prev => (prev === deviceId ? null : prev));
        }
      }, []);

      react.useEffect(() => {
        loadFleetDevices();
      }, [loadFleetDevices]);

      async function saveFleetDevice(e) {
        if (e && e.preventDefault) e.preventDefault();
        setFleetSaveBusy(true);
        setFleetErr(null);
        try {
          const trimmedUrl = fleetUrl.trim();
          const trimmedName = fleetName.trim();
          if (!trimmedName) throw new Error(t("请填写设备名称", "Device name is required"));
          if (!trimmedUrl) throw new Error(t("请填写设备 URL", "Device endpoint URL is required"));
          const payload = {
            protocol: fleetProto,
            name: trimmedName,
            url: trimmedUrl,
            allow_lan: fleetAllowLan,
          };
          if (fleetApiKey.trim()) payload.api_key = fleetApiKey.trim();
          const res = await postJsonAction(RWC_FLEET_DEVICES_ROUTE, payload);
          if (Array.isArray(res.devices)) {
            setFleetDevices(res.devices);
          } else {
            loadFleetDevices();
          }
          setFleetName("");
          setFleetUrl("");
          setFleetApiKey("");
          setFleetAllowLan(false);
          setFleetAddOpen(false);
          if (res.device && res.device.id) {
            setActiveFleetId(res.device.id);
            void probeFleetDevice(res.device.id);
          }
        } catch (err) {
          setFleetErr(err && err.message ? String(err.message) : t("保存设备失败", "Unable to save device"));
        } finally {
          setFleetSaveBusy(false);
        }
      }

      async function removeFleetDeviceById(deviceId) {
        if (!deviceId || deviceId === "bambu_local") return;
        setFleetErr(null);
        try {
          const res = await postJsonAction(RWC_FLEET_REMOVE_ROUTE, { id: deviceId });
          if (Array.isArray(res.devices)) {
            setFleetDevices(res.devices);
          } else {
            loadFleetDevices();
          }
          setFleetStatusMap(prev => {
            const copy = Object.assign({}, prev);
            delete copy[deviceId];
            return copy;
          });
          if (activeFleetId === deviceId) setActiveFleetId("bambu_local");
        } catch (err) {
          setFleetErr(err && err.message ? String(err.message) : t("移除设备失败", "Unable to remove device"));
        }
      }

      // Chamber Vision (Built-in P2S RTSPS :322 + Custom RTSP/HTTP + AI Snapshot)
      const [camCfg, setCamCfg] = react.useState({ loading: false, data: null, error: null });
      const [camLive, setCamLive] = react.useState(false);
      const [camStreamNonce, setCamStreamNonce] = react.useState(0);
      const [camStreamErr, setCamStreamErr] = react.useState(null);
      const [camSnap, setCamSnap] = react.useState(null);
      const [camSnapBusy, setCamSnapBusy] = react.useState(false);
      const [camSetupOpen, setCamSetupOpen] = react.useState(false);
      const [camMode, setCamMode] = react.useState("bambu_rtsps_322");
      const [camHostInput, setCamHostInput] = react.useState("");
      const [camCodeInput, setCamCodeInput] = react.useState("");
      const [camUrlInput, setCamUrlInput] = react.useState("");
      const [camSaveBusy, setCamSaveBusy] = react.useState(false);
      const [camSaveNotice, setCamSaveNotice] = react.useState(null);

      const loadCameraConfig = react.useCallback(() => {
        setCamCfg(prev => Object.assign({}, prev, { loading: true, error: null }));
        fetch(RWC_PRINTER_CAMERA_CONFIG_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(async r => {
            const payload = await r.json().catch(() => ({ ok: false, message: `HTTP ${r.status}` }));
            if (!r.ok) throw new Error(payload.message || payload.code || `HTTP ${r.status}`);
            return payload;
          })
          .then(data => {
            setCamCfg({ loading: false, data, error: null });
            if (data && data.host && !camHostInput) setCamHostInput(String(data.host));
            if (data && data.mode === "custom_rtsp") setCamMode("custom_rtsp");
          })
          .catch(err => setCamCfg({ loading: false, data: null, error: (err && err.message) ? String(err.message) : "Camera config unavailable" }));
      }, []);

      react.useEffect(() => {
        loadCameraConfig();
      }, [loadCameraConfig]);

      async function saveCameraConfig(e) {
        if (e && e.preventDefault) e.preventDefault();
        setCamSaveBusy(true);
        setCamSaveNotice(null);
        setCamStreamErr(null);
        try {
          const payload = camMode === "custom_rtsp"
            ? { mode: "custom_rtsp", camera_url: camUrlInput.trim() }
            : { mode: "bambu_rtsps_322", host: camHostInput.trim(), access_code: camCodeInput.trim() };
          const res = await postJsonAction(RWC_PRINTER_CAMERA_CONFIG_ROUTE, payload);
          setCamCodeInput("");
          setCamSaveNotice(`Saved (${res.target_display || "configured"}) to ~/.rwc-camera.env (0600)`);
          setCamSetupOpen(false);
          loadCameraConfig();
        } catch (err) {
          setCamStreamErr(err && err.message ? String(err.message) : "Unable to save camera settings");
        } finally {
          setCamSaveBusy(false);
        }
      }

      async function clearCameraConfig() {
        setCamSaveBusy(true);
        setCamLive(false);
        setCamSnap(null);
        setCamStreamErr(null);
        setCamSaveNotice(null);
        try {
          await postJsonAction(RWC_PRINTER_CAMERA_CONFIG_ROUTE, { action: "clear" });
          setCamHostInput("");
          setCamCodeInput("");
          setCamUrlInput("");
          setCamSaveNotice("Camera config cleared");
          loadCameraConfig();
        } catch (err) {
          setCamStreamErr(err && err.message ? String(err.message) : "Unable to clear camera settings");
        } finally {
          setCamSaveBusy(false);
        }
      }

      function toggleLiveCamera() {
        setCamStreamErr(null);
        if (camLive) {
          setCamLive(false);
          return;
        }
        setCamSnap(null);
        setCamStreamNonce(Date.now());
        setCamLive(true);
      }

      async function captureAiSnapshot() {
        setCamSnapBusy(true);
        setCamStreamErr(null);
        try {
          const res = await postJsonAction(`${RWC_PRINTER_CAMERA_SNAPSHOT_ROUTE}?format=json`, {});
          setCamLive(false);
          setCamSnap(res);
          loadCameraConfig();
        } catch (err) {
          setCamStreamErr(err && err.message ? String(err.message) : "Snapshot capture failed");
        } finally {
          setCamSnapBusy(false);
        }
      }

      const pollPrinter = react.useCallback(() => {
        setStatusState(prev => Object.assign({}, prev, { loading: true, error: null }));
        fetch(RWC_PRINTER_STATUS_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(async r => {
            const payload = await r.json().catch(() => ({ ok: false, message: `HTTP ${r.status}` }));
            if (!r.ok) throw new Error(payload.message || payload.code || `HTTP ${r.status}`);
            return payload;
          })
          .then(data => {
            setStatusState({ loading: false, data, error: null });
            if (data && (typeof data.nozzle_temp_c === "number" || typeof data.bed_temp_c === "number")) {
              setThermalHistory(prev => [
                ...prev.slice(-23),
                {
                  ts: Date.now(),
                  noz: typeof data.nozzle_temp_c === "number" ? data.nozzle_temp_c : null,
                  bed: typeof data.bed_temp_c === "number" ? data.bed_temp_c : null,
                },
              ]);
            }
          })
          .catch(err => setStatusState({ loading: false, data: null, error: (err && err.message) ? String(err.message) : "Printer poll failed" }));
      }, []);

      react.useEffect(() => {
        pollPrinter();
      }, [pollPrinter]);

      react.useEffect(() => {
        if (!autoPoll || typeof setInterval !== "function") return;
        const timer = setInterval(() => {
          if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
          pollPrinter();
        }, 15000);
        return () => clearInterval(timer);
      }, [autoPoll, pollPrinter]);

      async function runCommand(action) {
        setBusyAction(action);
        setCmdError(null);
        try {
          const res = await postJsonAction(RWC_PRINTER_COMMAND_ROUTE, { action });
          setCmdReceipt(res);
          pollPrinter();
        } catch (err) {
          setCmdError(err && err.message ? String(err.message) : `Command ${action} failed`);
        } finally {
          setBusyAction(null);
        }
      }

      async function runSlicePreflight() {
        setBusyAction("slice");
        setCmdError(null);
        try {
          const res = await postJsonAction(RWC_PRINTER_SLICE_ROUTE, { preset: slicePreset, material: sliceMaterial });
          setSliceReceipt(res);
        } catch (err) {
          setCmdError(err && err.message ? String(err.message) : "Headless slice failed");
        } finally {
          setBusyAction(null);
        }
      }

      const d = statusState.data;
      const liveConnected = Boolean(d && d.physical_printer_connected === true);
      const backendLabel = d && d.backend ? String(d.backend).toUpperCase() : "CONNECTING";
      const gcodeStateRaw = d && d.gcode_state ? String(d.gcode_state).toUpperCase() : "STANDBY";
      const gcodeStateMap = {
        FINISH: t("已完成", "FINISH"),
        IDLE: t("待机", "IDLE"),
        RUNNING: t("打印中", "RUNNING"),
        PAUSE: t("已暂停", "PAUSED"),
        FAILED: t("异常", "FAILED"),
        PREPARE: t("准备中", "PREPARING"),
        STANDBY: t("待命", "STANDBY"),
      };
      const gcodeState = gcodeStateMap[gcodeStateRaw] || gcodeStateRaw;
      const cleanEndpoint = d && d.mqtt_endpoint
        ? String(d.mqtt_endpoint).replace(/^mqtts?:\/\//i, "").replace(/:8883$/, "")
        : (d && d.live_transport_status) || t("原生 MQTT 连接", "Native MQTT");
      const nozText = d && d.nozzle_temp_c != null ? `${d.nozzle_temp_c}/${d.nozzle_target_c ?? 0}°C` : "--";
      const bedText = d && d.bed_temp_c != null ? `${d.bed_temp_c}/${d.bed_target_c ?? 0}°C` : "--";
      const chbText = d && d.chamber_temp_c != null ? `${d.chamber_temp_c}°C` : "--";
      const lightText = d && d.chamber_light_mode ? String(d.chamber_light_mode).toUpperCase() : "UNKNOWN";
      const amsSlots = d && Array.isArray(d.ams_slots) ? d.ams_slots : [];
      const amsHumidity = d && d.ams_humidity_raw != null ? `${d.ams_humidity_raw}%` : null;

      return h(
        SectionCard,
        {
          eyebrow: t("物理设备", "FABRICATOR"),
          title: d && d.printer_name
            ? `${t("拓竹 3D 打印机", "Bambu Fabricator")} · ${d.printer_name}`
            : t("拓竹 3D 打印机", "Bambu Fabricator"),
          compact,
          accentBorder: liveConnected ? PALETTE.greenBorder : PALETTE.border,
          right: h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
            h(Pill, {
              text: liveConnected ? `${backendLabel} · ${t("在线 MQTT", "LIVE MQTT")}` : `${backendLabel} · ${t("待命", "STANDBY")}`,
              color: liveConnected ? PALETTE.green : PALETTE.amber,
              bg: liveConnected ? PALETTE.greenBg : PALETTE.amberBg,
              border: liveConnected ? PALETTE.greenBorder : PALETTE.amberBorder,
            }),
            h(
              "button",
              {
                type: "button",
                onClick: () => setAutoPoll(v => !v),
                style: {
                  padding: "3px 7px",
                  borderRadius: "4px",
                  border: `1px solid ${autoPoll ? PALETTE.greenBorder : PALETTE.border}`,
                  background: autoPoll ? PALETTE.greenBg : PALETTE.well,
                  color: autoPoll ? PALETTE.green : PALETTE.inkMuted,
                  fontFamily: MONO,
                  fontSize: "9.5px",
                  fontWeight: 700,
                  cursor: "pointer",
                },
              },
              autoPoll ? t("15秒轮询开", "AUTO 15s ON") : t("15秒自动轮询", "AUTO 15s")
            ),
            h(
              "button",
              {
                type: "button",
                disabled: statusState.loading,
                onClick: pollPrinter,
                style: {
                  padding: "3px 8px",
                  borderRadius: "4px",
                  border: `1px solid ${PALETTE.border}`,
                  background: PALETTE.well,
                  color: PALETTE.inkSecondary,
                  fontFamily: MONO,
                  fontSize: "9.5px",
                  fontWeight: 700,
                  cursor: statusState.loading ? "wait" : "pointer",
                },
              },
              statusState.loading ? t("轮询中...", "POLLING...") : t("轮询 MQTT", "POLL MQTT")
            )
          ),
        },
        // Compact Open Hardware Fleet Switcher (Bambu P2S + Saved Open Devices + Add Inline Form)
        (() => {
          const protoShort = {
            moonraker: "Klipper",
            octoprint: "OctoPrint",
            prusalink: "PrusaLink",
            grblhal: "grblHAL",
            filament0: "Filament-0",
            bambu_local: "Bambu",
          };
          const selectedOpenDev = activeFleetId !== "bambu_local"
            ? fleetDevices.find(dev => dev && dev.id === activeFleetId) || null
            : null;
          const selectedProbe = selectedOpenDev ? fleetStatusMap[selectedOpenDev.id] || null : null;
          return h(
            "div",
            {
              style: {
                display: "flex",
                flexDirection: "column",
                gap: "6px",
              },
            },
            h(
              "div",
              {
                "data-rwc-fleet-bar": "true",
                style: {
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "6px",
                  flexWrap: "wrap",
                  padding: "6px 8px",
                  borderRadius: "6px",
                  background: PALETTE.well,
                  border: `1px solid ${PALETTE.borderSoft}`,
                },
              },
              h(
                "div",
                { style: { display: "inline-flex", alignItems: "center", gap: "5px", flexWrap: "wrap" } },
                h(
                  "button",
                  {
                    type: "button",
                    "data-rwc-fleet-device": "bambu_local",
                    "aria-pressed": activeFleetId === "bambu_local",
                    onClick: () => setActiveFleetId("bambu_local"),
                    style: {
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "5px",
                      padding: "3px 9px",
                      borderRadius: "5px",
                      border: `1px solid ${activeFleetId === "bambu_local" ? PALETTE.orangeBorder : PALETTE.border}`,
                      background: activeFleetId === "bambu_local" ? PALETTE.orangeBg : PALETTE.surface,
                      color: activeFleetId === "bambu_local" ? PALETTE.ink : PALETTE.inkSecondary,
                      fontFamily: MONO,
                      fontSize: "10px",
                      fontWeight: 700,
                      cursor: "pointer",
                    },
                  },
                  h("span", {
                    style: {
                      width: "6px",
                      height: "6px",
                      borderRadius: "999px",
                      background: liveConnected ? PALETTE.green : PALETTE.amber,
                    },
                  }),
                  d && d.printer_name ? String(d.printer_name) : "Bambu P2S"
                ),
                ...fleetDevices
                  .filter(dev => dev && dev.id && dev.id !== "bambu_local")
                  .map(dev => {
                    const isSel = activeFleetId === dev.id;
                    const pSt = fleetStatusMap[dev.id] || null;
                    const hasAlerts = pSt && Array.isArray(pSt.safety_alerts) && pSt.safety_alerts.length > 0;
                    const dotColor = hasAlerts
                      ? PALETTE.red
                      : (pSt && pSt.online ? PALETTE.green : (pSt ? PALETTE.inkMuted : PALETTE.amber));
                    return h(
                      "div",
                      {
                        key: dev.id,
                        style: { display: "inline-flex", alignItems: "center", gap: "2px" },
                      },
                      h(
                        "button",
                        {
                          type: "button",
                          "data-rwc-fleet-device": dev.id,
                          "data-rwc-fleet-protocol": dev.protocol,
                          "aria-pressed": isSel,
                          onClick: () => {
                            setActiveFleetId(dev.id);
                            void probeFleetDevice(dev.id);
                          },
                          style: {
                            display: "inline-flex",
                            alignItems: "center",
                            gap: "5px",
                            padding: "3px 8px",
                            borderRadius: "5px 0 0 5px",
                            border: `1px solid ${isSel ? PALETTE.greenBorder : PALETTE.border}`,
                            borderRight: "none",
                            background: isSel ? PALETTE.greenBg : PALETTE.surface,
                            color: isSel ? PALETTE.ink : PALETTE.inkSecondary,
                            fontFamily: SANS,
                            fontSize: "10.5px",
                            fontWeight: isSel ? 700 : 600,
                            cursor: "pointer",
                          },
                        },
                        h("span", {
                          style: {
                            width: "6px",
                            height: "6px",
                            borderRadius: "999px",
                            background: dotColor,
                          },
                        }),
                        h("span", null, dev.name),
                        h(
                          "span",
                          { style: { fontFamily: MONO, fontSize: "9px", color: PALETTE.inkMuted } },
                          protoShort[dev.protocol] || dev.protocol
                        )
                      ),
                      h(
                        "button",
                        {
                          type: "button",
                          "data-rwc-action": "remove-fleet-device",
                          "data-rwc-fleet-remove-id": dev.id,
                          title: t("移除设备", "Remove device"),
                          onClick: () => { void removeFleetDeviceById(dev.id); },
                          style: {
                            padding: "3px 6px",
                            borderRadius: "0 5px 5px 0",
                            border: `1px solid ${isSel ? PALETTE.greenBorder : PALETTE.border}`,
                            background: PALETTE.canvas,
                            color: PALETTE.inkMuted,
                            fontFamily: MONO,
                            fontSize: "10px",
                            lineHeight: 1.2,
                            cursor: "pointer",
                          },
                        },
                        "×"
                      )
                    );
                  })
              ),
              h(
                "button",
                {
                  type: "button",
                  "data-rwc-action": "toggle-fleet-add",
                  "aria-expanded": fleetAddOpen,
                  onClick: () => {
                    setFleetErr(null);
                    setFleetAddOpen(v => !v);
                  },
                  style: {
                    padding: "3px 9px",
                    borderRadius: "5px",
                    border: `1px solid ${fleetAddOpen ? PALETTE.orangeBorder : PALETTE.border}`,
                    background: fleetAddOpen ? PALETTE.orangeBg : PALETTE.surface,
                    color: fleetAddOpen ? PALETTE.ink : PALETTE.inkSecondary,
                    fontFamily: SANS,
                    fontSize: "10.5px",
                    fontWeight: 600,
                    cursor: "pointer",
                  },
                },
                fleetAddOpen ? t("收起表单", "Close") : t("+ 开源设备", "+ Open Device")
              )
            ),
            fleetErr &&
              h(
                "div",
                {
                  "data-rwc-fleet-error": "true",
                  style: {
                    fontFamily: MONO,
                    fontSize: "10px",
                    color: "#FCA5A5",
                    background: PALETTE.redBg,
                    border: `1px solid ${PALETTE.redBorder}`,
                    borderRadius: "5px",
                    padding: "5px 8px",
                  },
                },
                fleetErr
              ),
            fleetAddOpen &&
              h(
                "form",
                {
                  "data-rwc-fleet-add-form": "true",
                  onSubmit: saveFleetDevice,
                  style: {
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    gap: "6px",
                    padding: "8px 9px",
                    borderRadius: "6px",
                    background: PALETTE.canvas,
                    border: `1px solid ${PALETTE.orangeBorder}`,
                  },
                },
                h(
                  "select",
                  {
                    "data-rwc-fleet-input": "protocol",
                    value: fleetProto,
                    onChange: e => setFleetProto(e.target.value),
                    style: {
                      padding: "5px 7px",
                      borderRadius: "4px",
                      border: `1px solid ${PALETTE.border}`,
                      background: PALETTE.well,
                      color: PALETTE.ink,
                      fontFamily: SANS,
                      fontSize: "10.5px",
                    },
                  },
                  h("option", { value: "moonraker" }, "Klipper / Moonraker (Fab-0)"),
                  h("option", { value: "octoprint" }, "OctoPrint"),
                  h("option", { value: "prusalink" }, "PrusaLink"),
                  h("option", { value: "grblhal" }, "grblHAL CNC (Mill-0)"),
                  h("option", { value: "filament0" }, t("Filament-0 拉丝机", "Filament-0 Pulltruder"))
                ),
                h("input", {
                  type: "text",
                  "data-rwc-fleet-input": "name",
                  placeholder: t("名称，如 RWC Fab-0 (Klipper)", "Name e.g. RWC Fab-0 (Klipper)"),
                  value: fleetName,
                  onChange: e => setFleetName(e.target.value),
                  style: {
                    flex: "1 1 150px",
                    padding: "5px 8px",
                    borderRadius: "4px",
                    border: `1px solid ${PALETTE.border}`,
                    background: PALETTE.well,
                    color: PALETTE.ink,
                    fontFamily: SANS,
                    fontSize: "10.5px",
                  },
                }),
                h("input", {
                  type: "text",
                  "data-rwc-fleet-input": "url",
                  placeholder: "http://127.0.0.1:7125",
                  value: fleetUrl,
                  onChange: e => setFleetUrl(e.target.value),
                  style: {
                    flex: "1 1 160px",
                    padding: "5px 8px",
                    borderRadius: "4px",
                    border: `1px solid ${PALETTE.border}`,
                    background: PALETTE.well,
                    color: PALETTE.ink,
                    fontFamily: MONO,
                    fontSize: "10.5px",
                  },
                }),
                h("input", {
                  type: "password",
                  "data-rwc-fleet-input": "api_key",
                  placeholder: t("API Key（可选）", "API Key (optional)"),
                  value: fleetApiKey,
                  onChange: e => setFleetApiKey(e.target.value),
                  style: {
                    flex: "0 1 120px",
                    padding: "5px 8px",
                    borderRadius: "4px",
                    border: `1px solid ${PALETTE.border}`,
                    background: PALETTE.well,
                    color: PALETTE.ink,
                    fontFamily: MONO,
                    fontSize: "10.5px",
                  },
                }),
                h(
                  "label",
                  {
                    style: {
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "4px",
                      fontFamily: MONO,
                      fontSize: "9.5px",
                      color: PALETTE.inkMuted,
                      cursor: "pointer",
                    },
                  },
                  h("input", {
                    type: "checkbox",
                    checked: fleetAllowLan,
                    onChange: e => setFleetAllowLan(Boolean(e.target.checked)),
                  }),
                  t("局域网 HTTP", "LAN HTTP")
                ),
                h(
                  "button",
                  {
                    type: "submit",
                    disabled: fleetSaveBusy,
                    "data-rwc-action": "save-fleet-device",
                    style: {
                      padding: "5px 10px",
                      borderRadius: "4px",
                      border: `1px solid ${PALETTE.greenBorder}`,
                      background: PALETTE.greenBg,
                      color: PALETTE.ink,
                      fontFamily: SANS,
                      fontSize: "10.5px",
                      fontWeight: 700,
                      cursor: fleetSaveBusy ? "wait" : "pointer",
                    },
                  },
                  fleetSaveBusy ? t("保存中...", "Saving...") : t("保存设备", "Save Device")
                )
              ),
            selectedOpenDev &&
              h(
                "div",
                {
                  "data-rwc-fleet-selected-status": selectedOpenDev.id,
                  style: {
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "8px",
                    flexWrap: "wrap",
                    padding: "6px 9px",
                    borderRadius: "6px",
                    background: PALETTE.canvas,
                    border: `1px solid ${selectedProbe && selectedProbe.online ? PALETTE.greenBorder : PALETTE.border}`,
                    fontFamily: MONO,
                    fontSize: "10px",
                    color: PALETTE.inkSecondary,
                  },
                },
                h(
                  "div",
                  { style: { display: "inline-flex", alignItems: "center", gap: "7px", flexWrap: "wrap" } },
                  h("span", { style: { color: PALETTE.ink, fontWeight: 700, fontFamily: SANS } }, selectedOpenDev.name),
                  h(
                    "span",
                    {
                      style: {
                        padding: "1px 6px",
                        borderRadius: "4px",
                        background: selectedProbe && selectedProbe.online ? PALETTE.greenBg : PALETTE.well,
                        border: `1px solid ${selectedProbe && selectedProbe.online ? PALETTE.greenBorder : PALETTE.border}`,
                        color: selectedProbe && selectedProbe.online ? PALETTE.green : PALETTE.amber,
                        fontWeight: 700,
                      },
                    },
                    fleetProbeBusyId === selectedOpenDev.id
                      ? t("探测中...", "PROBING...")
                      : (selectedProbe ? String(selectedProbe.state || (selectedProbe.online ? "online" : "offline")).toUpperCase() : "READY")
                  ),
                  selectedOpenDev.endpoint && h("span", { style: { color: PALETTE.inkMuted } }, selectedOpenDev.endpoint),
                  selectedProbe && selectedProbe.online && selectedProbe.nozzle_temp_c != null &&
                    h("span", { style: { color: PALETTE.ink } }, `N ${selectedProbe.nozzle_temp_c}°C${selectedProbe.bed_temp_c != null ? ` · B ${selectedProbe.bed_temp_c}°C` : ""}`),
                  selectedProbe && selectedProbe.online && selectedProbe.progress_pct != null &&
                    h("span", { style: { color: PALETTE.green } }, `${selectedProbe.progress_pct}%`),
                  selectedProbe && selectedProbe.online && selectedProbe.telemetry && selectedProbe.telemetry.diameter_mm != null &&
                    h("span", { style: { color: PALETTE.ink } }, `Ø ${selectedProbe.telemetry.diameter_mm}mm`),
                  selectedProbe && selectedProbe.online && selectedProbe.telemetry && Array.isArray(selectedProbe.telemetry.mpos_mm) &&
                    h("span", { style: { color: PALETTE.ink } }, `MPos ${selectedProbe.telemetry.mpos_mm.join(",")}`),
                  selectedProbe && Array.isArray(selectedProbe.safety_alerts) && selectedProbe.safety_alerts.length > 0 &&
                    h("span", { style: { color: "#FCA5A5", fontWeight: 700 } }, `⚠ ${selectedProbe.safety_alerts[0]}`)
                ),
                h(
                  "button",
                  {
                    type: "button",
                    disabled: fleetProbeBusyId === selectedOpenDev.id,
                    "data-rwc-action": "probe-fleet-device",
                    onClick: () => { void probeFleetDevice(selectedOpenDev.id); },
                    style: {
                      padding: "2px 8px",
                      borderRadius: "4px",
                      border: `1px solid ${PALETTE.border}`,
                      background: PALETTE.well,
                      color: PALETTE.inkSecondary,
                      fontFamily: MONO,
                      fontSize: "9.5px",
                      fontWeight: 700,
                      cursor: fleetProbeBusyId === selectedOpenDev.id ? "wait" : "pointer",
                    },
                  },
                  fleetProbeBusyId === selectedOpenDev.id ? t("探测中...", "PROBING...") : t("探测状态", "PROBE")
                )
              )
          );
        })(),
        h(
          "div",
          {
            style: {
              display: "grid",
              gridTemplateColumns: compact ? "1fr" : "minmax(315px, 395px) 1fr",
              gap: "10px",
              alignItems: "stretch",
            },
          },
          h(IsometricPrinterTwin, {
            data: d,
            gcodeStateRaw,
            gcodeState,
            lightText,
            amsSlots,
            liveConnected,
            compact,
          }),
          h(
            "div",
            {
              style: {
                display: "grid",
                gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                gap: "8px",
                alignContent: "stretch",
              },
            },
            h(InterlockTile, {
              compact,
              label: t("打印机与状态", "PRINTER & STATE"),
              value: d && d.printer_name ? `${d.printer_name} · ${gcodeState}` : gcodeState,
              detail: cleanEndpoint,
              statusColor: liveConnected ? PALETTE.green : PALETTE.inkSecondary,
              statusBg: liveConnected ? PALETTE.greenBg : PALETTE.well,
              statusBorder: PALETTE.borderSoft,
            }),
            h(InterlockTile, {
              compact,
              label: t("实时温度", "THERMALS (LIVE)"),
              value: `${t("喷头", "N")} ${nozText} · ${t("热床", "B")} ${bedText}`,
              detail: `${t("腔温", "CHAMBER")} ${chbText} · ${t("进度", "PROGRESS")} ${d && d.mc_percent != null ? `${d.mc_percent}%` : (d && d.progress_pct != null ? `${d.progress_pct}%` : "--")}`,
              statusColor: PALETTE.ink,
              statusBg: PALETTE.well,
              statusBorder: PALETTE.borderSoft,
            }),
            h(InterlockTile, {
              compact,
              label: t("机箱灯光与 AMS", "CHAMBER LED & AMS"),
              value: `${t("机箱灯", "LED")} ${lightText === "ON" ? t("开", "ON") : lightText === "OFF" ? t("关", "OFF") : lightText}`,
              detail: `${amsSlots.length} ${t("槽", "slots")}${amsHumidity ? ` (${amsHumidity} RH)` : ""} · HMS ${d && d.hms_count != null ? d.hms_count : 0}`,
              statusColor: lightText === "ON" ? PALETTE.orangeGlow : PALETTE.inkSecondary,
              statusBg: lightText === "ON" ? PALETTE.orangeBg : PALETTE.well,
              statusBorder: PALETTE.borderSoft,
            }),
            h(InterlockTile, {
              compact,
              label: t("无头切片引擎", "CLI SLICER ENGINE"),
              value: d && (d.bambu_cli_slicer_available || d.prusaslicer_available) ? t("切片就绪", "READY") : t("待命", "STANDBY"),
              detail: `BambuCLI ${d && d.bambu_cli_slicer_available ? "✓" : "—"} · Prusa ${d && d.prusaslicer_available ? "✓" : "—"}`,
              statusColor: PALETTE.green,
              statusBg: PALETTE.well,
              statusBorder: PALETTE.borderSoft,
            })
          )
        ),
        // Built-In Chamber Vision Panel (P2S RTSPS :322 / Custom RTSP + AI Snapshot)
        h(
          "div",
          {
            style: {
              background: PALETTE.well,
              border: `1px solid ${camLive ? PALETTE.greenBorder : PALETTE.borderSoft}`,
              borderRadius: "6px",
              padding: "9px 10px",
              display: "flex",
              flexDirection: "column",
              gap: "8px",
            },
          },
          h(
            "div",
            { style: { display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "8px" } },
            h(
              "div",
              { style: { display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } },
              h("span", {
                style: {
                  width: "7px",
                  height: "7px",
                  borderRadius: "999px",
                  background: camLive ? PALETTE.green : (camCfg.data && camCfg.data.configured ? PALETTE.orange : PALETTE.inkMuted),
                  boxShadow: camLive ? `0 0 8px ${PALETTE.green}` : "none",
                },
              }),
              h("span", { style: { fontFamily: MONO, fontSize: "10px", fontWeight: 700, color: PALETTE.ink, letterSpacing: "0.08em" } }, t("腔内实时画面 · P2S RTSPS :322", "CHAMBER VISION · P2S RTSPS :322")),
              h("span", { style: { fontFamily: MONO, fontSize: "9.5px", color: camLive ? PALETTE.green : PALETTE.inkMuted } },
                camLive
                  ? `${t("直播中", "LIVE")} · ${camCfg.data?.target_display || "RTSPS :322"}`
                  : (camCfg.data && camCfg.data.configured
                    ? `${t("已就绪", "READY")} · ${camCfg.data.target_display || t("已配置", "CONFIGURED")}`
                    : t("未配置", "NOT SET")))
            ),
            h(
              "div",
              { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
              h(
                "button",
                {
                  type: "button",
                  disabled: !(camCfg.data && camCfg.data.configured && camCfg.data.ffmpeg_available),
                  onClick: toggleLiveCamera,
                  style: {
                    padding: "4px 9px",
                    borderRadius: "4px",
                    border: `1px solid ${camLive ? PALETTE.redBorder : PALETTE.orangeBorder}`,
                    background: camLive ? PALETTE.redBg : PALETTE.orangeBg,
                    color: camLive ? PALETTE.red : PALETTE.orangeGlow,
                    fontFamily: MONO,
                    fontSize: "9.5px",
                    fontWeight: 700,
                    cursor: (camCfg.data && camCfg.data.configured && camCfg.data.ffmpeg_available) ? "pointer" : "not-allowed",
                    opacity: (camCfg.data && camCfg.data.configured && camCfg.data.ffmpeg_available) ? 1 : 0.45,
                  },
                },
                camLive ? t("停止画面", "STOP LIVE VIEW") : t("开启实时画面", "START LIVE VIEW")
              ),
              h(
                "button",
                {
                  type: "button",
                  disabled: camSnapBusy || !(camCfg.data && camCfg.data.configured && camCfg.data.ffmpeg_available),
                  onClick: captureAiSnapshot,
                  style: {
                    padding: "4px 9px",
                    borderRadius: "4px",
                    border: `1px solid ${PALETTE.border}`,
                    background: PALETTE.surface,
                    color: PALETTE.inkSecondary,
                    fontFamily: MONO,
                    fontSize: "9.5px",
                    fontWeight: 700,
                    cursor: (camSnapBusy || !(camCfg.data && camCfg.data.configured && camCfg.data.ffmpeg_available)) ? "not-allowed" : "pointer",
                    opacity: (camCfg.data && camCfg.data.configured && camCfg.data.ffmpeg_available) ? 1 : 0.45,
                  },
                },
                camSnapBusy ? t("抓拍中...", "SNAPPING...") : t("抓帧给 AI", "SNAP FOR AI")
              ),
              h(
                "button",
                {
                  type: "button",
                  onClick: () => setCamSetupOpen(v => !v),
                  style: {
                    padding: "4px 9px",
                    borderRadius: "4px",
                    border: `1px solid ${camSetupOpen ? PALETTE.orangeBorder : PALETTE.border}`,
                    background: camSetupOpen ? PALETTE.orangeBg : PALETTE.surface,
                    color: camSetupOpen ? PALETTE.orangeGlow : PALETTE.inkSecondary,
                    fontFamily: MONO,
                    fontSize: "9.5px",
                    fontWeight: 700,
                    cursor: "pointer",
                  },
                },
                camSetupOpen ? t("收起配置", "HIDE SETUP") : t("配置摄像头", "SETUP CAMERA")
              )
            )
          ),
          // 16:9 Live MJPEG Stream or Captured AI Snapshot Viewport
          (camLive || (camSnap && camSnap.data_url)) &&
            h(
              "div",
              {
                style: {
                  position: "relative",
                  width: "100%",
                  aspectRatio: "16 / 9",
                  maxHeight: "360px",
                  background: "#07090C",
                  border: `1px solid ${PALETTE.border}`,
                  borderRadius: "5px",
                  overflow: "hidden",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                },
              },
              h("img", {
                src: camLive ? `${RWC_PRINTER_CAMERA_STREAM_ROUTE}?t=${camStreamNonce}` : camSnap.data_url,
                alt: "Bambu P2S Built-In Chamber Camera",
                onError: () => {
                  if (camLive) {
                    setCamLive(false);
                    setCamStreamErr("Stream unreachable. Confirm P2S 'LAN Only Liveview' is ON and Printer IP is reachable via same Wi-Fi or Tailscale subnet route.");
                  }
                },
                style: {
                  width: "100%",
                  height: "100%",
                  objectFit: "contain",
                  display: "block",
                },
              }),
              h(
                "div",
                {
                  style: {
                    position: "absolute",
                    top: "8px",
                    left: "8px",
                    padding: "3px 7px",
                    borderRadius: "4px",
                    background: "rgba(10,13,17,0.82)",
                    border: `1px solid ${camLive ? PALETTE.greenBorder : PALETTE.border}`,
                    fontFamily: MONO,
                    fontSize: "9.5px",
                    fontWeight: 700,
                    color: camLive ? PALETTE.green : PALETTE.ink,
                  },
                },
                camLive
                  ? "● LIVE · BUILT-IN CHAMBER"
                  : `AI SNAPSHOT · ${Math.round((camSnap?.bytes || 0) / 1024)} KB · ${camSnap?.artifact_relpath || "captured"}`
              )
            ),
          // Inline Setup Form (writes chmod 0600 ~/.rwc-printer.env on host; credentials never echoed back)
          camSetupOpen &&
            h(
              "form",
              {
                onSubmit: saveCameraConfig,
                style: {
                  background: PALETTE.surface,
                  border: `1px solid ${PALETTE.border}`,
                  borderRadius: "5px",
                  padding: "9px 10px",
                  display: "flex",
                  flexDirection: "column",
                  gap: "8px",
                },
              },
              h(
                "div",
                { style: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: "8px" } },
                h(
                  "select",
                  {
                    value: camMode,
                    onChange: e => setCamMode(e.target.value),
                    style: {
                      padding: "5px 8px",
                      borderRadius: "4px",
                      border: `1px solid ${PALETTE.border}`,
                      background: PALETTE.well,
                      color: PALETTE.ink,
                      fontFamily: MONO,
                      fontSize: "10px",
                    },
                  },
                  h("option", { value: "bambu_rtsps_322" }, "Bambu P2S / X1 Built-In (RTSPS :322)"),
                  h("option", { value: "custom_rtsp" }, "Custom RTSP / HTTP Camera URL")
                ),
                camMode === "bambu_rtsps_322"
                  ? [
                      h("input", {
                        key: "cam-host",
                        type: "text",
                        placeholder: "Printer LAN IP (e.g. 192.168.1.42)",
                        value: camHostInput,
                        onChange: e => setCamHostInput(e.target.value),
                        style: {
                          flex: "1 1 180px",
                          padding: "5px 8px",
                          borderRadius: "4px",
                          border: `1px solid ${PALETTE.border}`,
                          background: PALETTE.well,
                          color: PALETTE.ink,
                          fontFamily: MONO,
                          fontSize: "10.5px",
                        },
                      }),
                      h("input", {
                        key: "cam-code",
                        type: "password",
                        placeholder: "8-Digit LAN Access Code",
                        value: camCodeInput,
                        onChange: e => setCamCodeInput(e.target.value),
                        style: {
                          flex: "1 1 160px",
                          padding: "5px 8px",
                          borderRadius: "4px",
                          border: `1px solid ${PALETTE.border}`,
                          background: PALETTE.well,
                          color: PALETTE.ink,
                          fontFamily: MONO,
                          fontSize: "10.5px",
                        },
                      }),
                    ]
                  : h("input", {
                      type: "text",
                      placeholder: "rtsp://... or http://.../stream",
                      value: camUrlInput,
                      onChange: e => setCamUrlInput(e.target.value),
                      style: {
                        flex: "1 1 300px",
                        padding: "5px 8px",
                        borderRadius: "4px",
                        border: `1px solid ${PALETTE.border}`,
                        background: PALETTE.well,
                        color: PALETTE.ink,
                        fontFamily: MONO,
                        fontSize: "10.5px",
                      },
                    }),
                h(
                  "button",
                  {
                    type: "submit",
                    disabled: camSaveBusy,
                    style: {
                      padding: "5px 10px",
                      borderRadius: "4px",
                      border: `1px solid ${PALETTE.greenBorder}`,
                      background: PALETTE.greenBg,
                      color: PALETTE.green,
                      fontFamily: MONO,
                      fontSize: "10px",
                      fontWeight: 700,
                      cursor: camSaveBusy ? "wait" : "pointer",
                    },
                  },
                  camSaveBusy ? "SAVING..." : "SAVE (0600)"
                ),
                camCfg.data && camCfg.data.configured &&
                  h(
                    "button",
                    {
                      type: "button",
                      disabled: camSaveBusy,
                      onClick: clearCameraConfig,
                      style: {
                        padding: "5px 9px",
                        borderRadius: "4px",
                        border: `1px solid ${PALETTE.redBorder}`,
                        background: PALETTE.redBg,
                        color: PALETTE.red,
                        fontFamily: MONO,
                        fontSize: "10px",
                        fontWeight: 700,
                        cursor: "pointer",
                      },
                    },
                    "CLEAR"
                  )
              ),
              h(
                "div",
                { style: { fontFamily: SANS, fontSize: "11px", color: PALETTE.inkMuted, lineHeight: 1.45 } },
                "P2S 屏幕操作：设置 → 局域网模式 → 打开「局域网实时画面 / LAN Only Liveview」（无需关闭云端），抄下 IP 和 8 位访问码填入上方。若 Mac 与打印机不在同一局域网，需在打印机局域网放置任意支持 Tailscale 的节点（如 GL.iNet 便携路由 / 树莓派 Zero 2W）开启子网路由。"
              )
            ),
          camSaveNotice &&
            h("div", { style: { fontFamily: MONO, fontSize: "10px", color: PALETTE.green } }, `✓ ${camSaveNotice}`),
          camStreamErr &&
            h(
              "div",
              {
                style: {
                  fontFamily: MONO,
                  fontSize: "10px",
                  color: PALETTE.red,
                  background: PALETTE.redBg,
                  border: `1px solid ${PALETTE.redBorder}`,
                  borderRadius: "4px",
                  padding: "6px 8px",
                },
              },
              `CAMERA NOTICE: ${camStreamErr}`
            )
        ),
        // Live AMS 4-Slot Filament Swatch Strip
        amsSlots.length > 0 &&
          h(
            "div",
            {
              style: {
                background: PALETTE.well,
                border: `1px solid ${PALETTE.borderSoft}`,
                borderRadius: "6px",
                padding: "8px 10px",
                display: "flex",
                flexDirection: "column",
                gap: "7px",
              },
            },
            h(
              "div",
              {
                style: {
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  fontFamily: MONO,
                  fontSize: "9.5px",
                  color: PALETTE.inkMuted,
                  letterSpacing: "0.08em",
                },
              },
              h("span", null, t(`AMS 耗材槽位 (${amsSlots.length})`, `AMS FILAMENT SLOTS (${amsSlots.length})`)),
              amsHumidity && h("span", { style: { color: "#38BDF8" } }, `${t("干燥箱湿度", "DRY BOX RH")} ${amsHumidity}`)
            ),
            h(
              "div",
              {
                style: {
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(110px, 1fr))",
                  gap: "6px",
                },
              },
              ...amsSlots.map((slot, idx) => {
                const swatch = parseAmsSwatchHex(slot.color);
                const remain = typeof slot.remain_pct === "number" && Number.isFinite(slot.remain_pct)
                  ? Math.max(0, Math.min(100, slot.remain_pct))
                  : null;
                return h(
                  "div",
                  {
                    key: `ams-${slot.id ?? idx}`,
                    style: {
                      background: PALETTE.surface,
                      border: `1px solid ${PALETTE.border}`,
                      borderRadius: "5px",
                      padding: "6px 8px",
                      display: "flex",
                      flexDirection: "column",
                      gap: "5px",
                    },
                  },
                  h(
                    "div",
                    { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "6px" } },
                    h(
                      "span",
                      { style: { display: "inline-flex", alignItems: "center", gap: "6px", fontFamily: MONO, fontSize: "10.5px", fontWeight: 700, color: PALETTE.ink } },
                      h("span", {
                        "aria-hidden": "true",
                        style: {
                          width: "11px",
                          height: "11px",
                          borderRadius: "3px",
                          background: swatch,
                          border: "1px solid rgba(255,255,255,0.28)",
                          flexShrink: 0,
                        },
                      }),
                      `A${idx + 1} · ${slot.material || "PLA"}`
                    ),
                    h("span", { style: { fontFamily: MONO, fontSize: "10px", color: PALETTE.inkSecondary } }, remain != null ? `${remain}%` : "--")
                  ),
                  h(
                    "div",
                    {
                      style: {
                        width: "100%",
                        height: "4px",
                        borderRadius: "2px",
                        background: "rgba(244,241,234,0.08)",
                        overflow: "hidden",
                      },
                    },
                    h("div", {
                      style: {
                        width: `${remain != null ? remain : 0}%`,
                        height: "100%",
                        background: swatch,
                        borderRadius: "2px",
                      },
                    })
                  )
                );
              })
            )
          ),
        // Rolling Thermal Sparkline (SVG)
        thermalHistory.length > 0 && h(ThermalSparkline, { samples: thermalHistory }),
        // Action Controls & Headless CLI Slicer Bar
        h(
          "div",
          { style: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: "6px", marginTop: "2px" } },
          h(
            "button",
            {
              type: "button",
              disabled: busyAction !== null,
              onClick: () => runCommand("chamber_light_toggle"),
              "data-rwc-action": "printer-led-toggle",
              style: {
                padding: "6px 10px",
                borderRadius: "5px",
                border: `1px solid ${PALETTE.orangeBorder}`,
                background: PALETTE.orangeBg,
                color: PALETTE.ink,
                fontFamily: MONO,
                fontSize: "10px",
                fontWeight: 700,
                cursor: busyAction ? "wait" : "pointer",
              },
            },
            busyAction === "chamber_light_toggle" ? t("发送 MQTT 中...", "SENDING MQTT...") : t("开关机箱灯（零加热）", "TOGGLE CHAMBER LED (0-HEAT)")
          ),
          h(
            "select",
            {
              "aria-label": t("无头切片预设件", "Headless slice preset"),
              value: slicePreset,
              onChange: ev => setSlicePreset(ev.target.value),
              style: {
                padding: "5px 8px",
                borderRadius: "5px",
                border: `1px solid ${PALETTE.border}`,
                background: PALETTE.well,
                color: PALETTE.ink,
                fontFamily: MONO,
                fontSize: "10px",
              },
            },
            h("option", { value: "node0_enclosure" }, t("RWC Node-0 外壳", "RWC Node-0 Enclosure")),
            h("option", { value: "so101_fit_coupon" }, t("SO-101 配合测试件", "SO-101 Fit Coupon"))
          ),
          h(
            "select",
            {
              "aria-label": t("无头切片耗材", "Headless slice material"),
              value: sliceMaterial,
              onChange: ev => setSliceMaterial(ev.target.value),
              style: {
                padding: "5px 8px",
                borderRadius: "5px",
                border: `1px solid ${PALETTE.border}`,
                background: PALETTE.well,
                color: PALETTE.ink,
                fontFamily: MONO,
                fontSize: "10px",
              },
            },
            h("option", { value: "PLA" }, "PLA"),
            h("option", { value: "PETG" }, "PETG")
          ),
          h(
            "button",
            {
              type: "button",
              disabled: busyAction !== null,
              onClick: runSlicePreflight,
              "data-rwc-action": "printer-slice-preflight",
              style: {
                padding: "6px 10px",
                borderRadius: "5px",
                border: `1px solid ${PALETTE.border}`,
                background: PALETTE.well,
                color: PALETTE.ink,
                fontFamily: MONO,
                fontSize: "10px",
                fontWeight: 700,
                cursor: busyAction ? "wait" : "pointer",
              },
            },
            busyAction === "slice" ? t("切片中...", "SLICING...") : t("无头预切片校验", "SLICE PREFLIGHT (CLI)")
          ),
          h(
            "button",
            {
              type: "button",
              "data-rwc-action": "open-true3d-inspector",
              onClick: () => {
                if (typeof onOpenTrue3d === "function") {
                  onOpenTrue3d(slicePreset === "so101_fit_coupon" ? "dovetail_block" : "node0_enclosure");
                }
              },
              style: {
                padding: "6px 10px",
                borderRadius: "5px",
                border: "1px solid rgba(56, 189, 248, 0.45)",
                background: "rgba(56, 189, 248, 0.12)",
                color: "#7DD3FC",
                fontFamily: MONO,
                fontSize: "10px",
                fontWeight: 700,
                cursor: "pointer",
              },
            },
            t("真 3D 实物 (STL)", "TRUE 3D (STL)")
          ),
          h(
            "button",
            {
              type: "button",
              disabled: busyAction !== null,
              onClick: () => runCommand("stop"),
              "data-rwc-action": "printer-stop",
              style: {
                padding: "6px 10px",
                borderRadius: "5px",
                border: `1px solid ${PALETTE.redBorder}`,
                background: PALETTE.redBg,
                color: "#FCA5A5",
                fontFamily: MONO,
                fontSize: "10px",
                fontWeight: 700,
                cursor: busyAction ? "wait" : "pointer",
              },
            },
            busyAction === "stop" ? t("急停中...", "STOPPING...") : t("打印机急停", "PRINTER STOP")
          )
        ),
        statusState.error &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10.5px",
                color: "#FCA5A5",
                background: PALETTE.redBg,
                border: `1px solid ${PALETTE.redBorder}`,
                borderRadius: "6px",
                padding: "7px 10px",
              },
            },
            `PRINTER POLL ERROR: ${statusState.error}`
          ),
        cmdError &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10.5px",
                color: "#FCA5A5",
                background: PALETTE.redBg,
                border: `1px solid ${PALETTE.redBorder}`,
                borderRadius: "6px",
                padding: "7px 10px",
              },
            },
            `COMMAND ERROR: ${cmdError}`
          ),
        cmdReceipt &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10.5px",
                color: cmdReceipt.ok ? "#86EFAC" : "#FDE68A",
                background: cmdReceipt.ok ? PALETTE.greenBg : PALETTE.amberBg,
                border: `1px solid ${cmdReceipt.ok ? PALETTE.greenBorder : PALETTE.amberBorder}`,
                borderRadius: "6px",
                padding: "8px 10px",
                lineHeight: 1.45,
              },
            },
            `${cmdReceipt.ok ? "✓" : "!"} ${String(cmdReceipt.action || "command").toUpperCase()} · ${cmdReceipt.executed_live ? "LIVE MQTT" : "DRY-RUN"} · LED ${String(cmdReceipt.chamber_light_before || "--").toUpperCase()} -> ${String(cmdReceipt.chamber_light_after || "--").toUpperCase()}${cmdReceipt.firmware_rejected ? ` · FIRMWARE REJECTED (err_code=${cmdReceipt.err_code})` : ""}`
          ),
        sliceReceipt &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10.5px",
                color: "#86EFAC",
                background: PALETTE.greenBg,
                border: `1px solid ${PALETTE.greenBorder}`,
                borderRadius: "6px",
                padding: "8px 10px",
                lineHeight: 1.5,
              },
            },
            `✓ SLICED ${sliceReceipt.preset} (${sliceReceipt.slicer} · ${sliceReceipt.material || sliceMaterial}) · ${sliceReceipt.filament_mass_g}g · ${sliceReceipt.print_time_min} min${sliceReceipt.total_layers ? ` · ${sliceReceipt.total_layers} LAYERS` : ""} · NOZ ${sliceReceipt.nozzle_temp_c}°C / BED ${sliceReceipt.bed_temp_c}°C · SUPPORTS=${sliceReceipt.support_blocks} · WATERTIGHT=${sliceReceipt.stl && sliceReceipt.stl.is_watertight ? "YES" : "NO"}`
          )
      );
    }

    const ROUTER_JOB_PRESETS = [
      {
        id: "route_pcb_smt",
        labelZh: "PCB + SMT",
        labelEn: "PCB + SMT",
        payload: {
          process: "pcb_smt",
          layers: 2,
          width_mm: 54,
          height_mm: 38,
          quantity: 5,
          destination_country: "US",
          bom: [
            { designator: "U1", comment: "ESP32-S3", lcsc_part: "C2913202" },
            { designator: "U2", comment: "INA219", lcsc_part: "C87469" },
            { designator: "U3", comment: "AS5600", lcsc_part: "C131797" },
            { designator: "U4", comment: "CH224K", lcsc_part: "C970725" },
          ],
        },
      },
      {
        id: "route_3dp_fdm",
        labelZh: "P2S 外壳打印",
        labelEn: "P2S Shell (FDM)",
        payload: {
          process: "3dp_fdm",
          dimensions_mm: [64, 46, 28],
          material: "PLA",
          estimated_mass_g: 24.5,
          quantity: 1,
          destination_country: "US",
        },
      },
      {
        id: "route_cnc_alu",
        labelZh: "6061 铝合金 CNC",
        labelEn: "6061 Aluminum CNC",
        payload: {
          process: "cnc_alu",
          dimensions_mm: [64, 46, 28],
          material: "6061-T6",
          quantity: 2,
          destination_country: "US",
        },
      },
      {
        id: "route_parts_bom",
        labelZh: "BOM 芯片集运",
        labelEn: "BOM & IC Hub",
        payload: {
          process: "parts_bom",
          destination_country: "US",
          parts: [
            { mpn: "ESP32-S3-WROOM-1-N16R8", quantity: 2, has_rf: true, hs_code: "8542.31" },
            { mpn: "INA219AIDCNR", quantity: 2, hs_code: "8542.39" },
            { mpn: "AS5600-ASOM", quantity: 2, hs_code: "8542.39" },
          ],
        },
      },
    ];

    const FAB_WORKBENCH_PRESETS = [
      {
        id: "node0_pcb",
        labelZh: "报价：Node-0 主板 (嘉立创)",
        labelEn: "Quote: Node-0 PCB (JLC)",
        payload: {
          adapter: "jlc_ecosystem",
          process: "pcb_smt",
          layers: 2,
          width_mm: 54,
          height_mm: 38,
          min_trace_mm: 0.15,
          min_drill_mm: 0.3,
          quantity: 5,
          bom: [
            { designator: "U1", comment: "ESP32-S3", lcsc_part: "C2913202" },
            { designator: "U2", comment: "INA219", lcsc_part: "C87469" },
            { designator: "U3", comment: "AS5600", lcsc_part: "C131797" },
            { designator: "U4", comment: "CH224K", lcsc_part: "C970725" },
            { designator: "U5", comment: "MP1584EN", lcsc_part: "C14259" },
            { designator: "U6", comment: "SN74LVC1G125", lcsc_part: "C7828" },
          ],
        },
      },
      {
        id: "node0_shell",
        labelZh: "报价：Node-0 外壳 (P2S)",
        labelEn: "Quote: Node-0 Shell (P2S)",
        payload: {
          adapter: "bambu_local",
          printer_model: "Bambu Lab P2S",
          material: "PLA",
          dimensions_mm: [64, 46, 28],
          estimated_mass_g: 24.5,
          quantity: 1,
        },
      },
      {
        id: "node0_parts_live",
        labelZh: "实时查价：Node-0 芯片 (Mouser/DigiKey)",
        labelEn: "Live Parts: Node-0 ICs (Mouser/DigiKey)",
        payload: {
          adapter: "digikey_mouser",
          provider: "auto",
          parts: [
            { mpn: "ESP32-S3-WROOM-1-N16R8", quantity: 2, has_rf: true, hs_code: "8542.31" },
            { mpn: "INA219AIDCNR", quantity: 2, hs_code: "8542.39" },
            { mpn: "AS5600-ASOM", quantity: 2, hs_code: "8542.39" },
          ],
        },
      },
      {
        id: "china_us_kit",
        labelZh: "规划：中国→海外集运",
        labelEn: "Plan: CN→Global Hub",
        payload: {
          adapter: "consolidation_hub",
          hub_provider: "cn_consolidation_hub",
          destination_country: "US",
          sub_orders: [
            { name: "Node-0 PCB+SMT (5pcs)", supplier: "jlc_ecosystem", mass_g: 95, has_rf: true, hs_code: "8534.00" },
            { name: "Node-0 SLA Shell", supplier: "jlc_ecosystem", mass_g: 45, hs_code: "3926.90" },
            { name: "STS3215 Bus Servo", supplier: "1688_fa", mass_g: 78, has_magnet: true, hs_code: "8501.10" },
            { name: "M2.5 Inserts + 608 Bearing", supplier: "jlcfa", mass_g: 65, hs_code: "7318.15" },
            { name: "2S Bench LiPo", supplier: "1688_battery", mass_g: 55, has_battery: true, hs_code: "8507.60" },
          ],
        },
      },
    ];

    function EdgeAndFabWorkbenchSection({ compact, onOpenTrue3d }) {
      const { t } = useRwcI18n();
      const [edgeState, setEdgeState] = react.useState({ loading: false, data: null, error: null });
      const [adapters, setAdapters] = react.useState([]);
      const [quoteBusy, setQuoteBusy] = react.useState(null);
      const [quoteRes, setQuoteRes] = react.useState(null);
      const [quoteErr, setQuoteErr] = react.useState(null);
      const [camBusy, setCamBusy] = react.useState(false);
      const [camPack, setCamPack] = react.useState(null);
      const [camErr, setCamErr] = react.useState(null);
      const [camSide, setCamSide] = react.useState("top");
      const [camNonce, setCamNonce] = react.useState(0);
      const [credState, setCredState] = react.useState({ mouser_configured: false, digikey_configured: false, live_ready: false });
      const [credOpen, setCredOpen] = react.useState(false);
      const [mouserKeyInput, setMouserKeyInput] = react.useState("");
      const [dkIdInput, setDkIdInput] = react.useState("");
      const [dkSecInput, setDkSecInput] = react.useState("");
      const [credBusy, setCredBusy] = react.useState(false);
      const [credMsg, setCredMsg] = react.useState(null);
      const [routerProviders, setRouterProviders] = react.useState([]);
      const [routerStrategy, setRouterStrategy] = react.useState("balanced");
      const [routerBusy, setRouterBusy] = react.useState(null);
      const [routerRes, setRouterRes] = react.useState(null);
      const [routerErr, setRouterErr] = react.useState(null);
      const [assemblyBusy, setAssemblyBusy] = react.useState(false);
      const [assemblyRes, setAssemblyRes] = react.useState(null);
      const [assemblyErr, setAssemblyErr] = react.useState(null);
      const [routerCredInputs, setRouterCredInputs] = react.useState({});
      const [routerCredStatus, setRouterCredStatus] = react.useState({ live_providers_configured: 0, providers: {} });
      const [hoveredProviderId, setHoveredProviderId] = react.useState(null);
      const [mapMode, setMapMode] = react.useState("world");
      const [trackedOrders, setTrackedOrders] = react.useState([]);
      const [orderMilestones, setOrderMilestones] = react.useState([]);
      const [orderBusy, setOrderBusy] = react.useState(false);
      const [orderErr, setOrderErr] = react.useState(null);
      const [selectedOrderId, setSelectedOrderId] = react.useState(null);
      const [orderInspectOpen, setOrderInspectOpen] = react.useState(false);

      const loadTrackedOrders = react.useCallback(() => {
        fetch(RWC_ROUTER_ORDERS_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(r => (r.ok ? r.json() : null))
          .then(data => {
            if (data && data.ok) {
              if (Array.isArray(data.orders)) setTrackedOrders(data.orders);
              if (Array.isArray(data.milestones)) setOrderMilestones(data.milestones);
            }
          })
          .catch(() => {});
      }, []);

      async function createOrderFromAssembly() {
        if (!assemblyRes || !assemblyRes.ok) return;
        setOrderBusy(true);
        setOrderErr(null);
        try {
          const res = await postJsonAction(RWC_ROUTER_ORDERS_ROUTE, { assembly: assemblyRes });
          if (res && res.ok) {
            if (Array.isArray(res.milestones)) setOrderMilestones(res.milestones);
            if (res.order && res.order.order_id) {
              setSelectedOrderId(res.order.order_id);
              setTrackedOrders(prev => [res.order, ...prev.filter(o => o && o.order_id !== res.order.order_id)]);
            }
            loadTrackedOrders();
          }
        } catch (err) {
          setOrderErr(err && err.message ? String(err.message) : t("建单失败", "Failed to create order"));
        } finally {
          setOrderBusy(false);
        }
      }

      async function cancelTrackedOrder(orderId) {
        if (!orderId) return;
        setOrderBusy(true);
        setOrderErr(null);
        try {
          const res = await postJsonAction(RWC_ROUTER_ORDERS_ADVANCE_ROUTE, {
            order_id: orderId,
            next_state: "CANCELLED",
            note: "Cancelled from RWC Console",
          });
          if (res && res.ok) {
            if (Array.isArray(res.milestones)) setOrderMilestones(res.milestones);
            setOrderInspectOpen(false);
            loadTrackedOrders();
          }
        } catch (err) {
          setOrderErr(err && err.message ? String(err.message) : t("取消订单失败", "Failed to cancel order"));
        } finally {
          setOrderBusy(false);
        }
      }

      const loadEdgeAndAdapters = react.useCallback(() => {
        setEdgeState(prev => Object.assign({}, prev, { loading: true, error: null }));
        fetch(RWC_EDGE_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(r => r.json())
          .then(data => setEdgeState({ loading: false, data, error: null }))
          .catch(err => setEdgeState({ loading: false, data: null, error: (err && err.message) ? String(err.message) : "Edge check failed" }));

        fetch(RWC_FAB_ADAPTERS_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(r => r.json())
          .then(data => {
            if (data && Array.isArray(data.adapters)) setAdapters(data.adapters);
          })
          .catch(() => {});

        fetch(RWC_FAB_CREDENTIALS_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(r => r.json())
          .then(data => {
            if (data && data.ok) setCredState(data);
          })
          .catch(() => {});

        fetch(RWC_ROUTER_PROVIDERS_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(r => r.json())
          .then(data => {
            if (data && data.ok && Array.isArray(data.providers)) {
              setRouterProviders(data.providers);
            }
          })
          .catch(() => {});

        fetch(RWC_ROUTER_CREDENTIALS_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(r => r.json())
          .then(data => {
            if (data && data.ok) setRouterCredStatus(data);
          })
          .catch(() => {});

        loadTrackedOrders();
      }, [loadTrackedOrders]);

      async function runRouterPreset(preset) {
        setRouterBusy(preset.id);
        setRouterErr(null);
        try {
          const res = await postJsonAction(RWC_ROUTER_ROUTE_ROUTE, Object.assign({}, preset.payload, { strategy: routerStrategy }));
          setRouterRes({ label: t(preset.labelZh, preset.labelEn), data: res });
        } catch (err) {
          setRouterErr(err && err.message ? String(err.message) : "Routing failed");
        } finally {
          setRouterBusy(null);
        }
      }

      async function runRouterAssembly() {
        setAssemblyBusy(true);
        setAssemblyErr(null);
        try {
          const res = await postJsonAction(RWC_ROUTER_ASSEMBLY_ROUTE, {
            preset: "node0_full_kit",
            strategy: routerStrategy,
          });
          setAssemblyRes(res);
        } catch (err) {
          setAssemblyErr(err && err.message ? String(err.message) : "Assembly routing failed");
        } finally {
          setAssemblyBusy(false);
        }
      }

      async function saveFabCredentials(e) {
        if (e && e.preventDefault) e.preventDefault();
        setCredBusy(true);
        setCredMsg(null);
        try {
          const payload = {};
          if (mouserKeyInput.trim()) payload.mouser_api_key = mouserKeyInput.trim();
          if (dkIdInput.trim()) payload.digikey_client_id = dkIdInput.trim();
          if (dkSecInput.trim()) payload.digikey_client_secret = dkSecInput.trim();
          for (const [k, v] of Object.entries(routerCredInputs)) {
            if (typeof v === "string" && v.trim()) payload[k] = v.trim();
          }
          const res = await postJsonAction(RWC_ROUTER_CREDENTIALS_ROUTE, payload);
          setRouterCredStatus(res);
          if (payload.mouser_api_key || payload.digikey_client_id || payload.digikey_client_secret) {
            const fabRes = await postJsonAction(RWC_FAB_CREDENTIALS_ROUTE, {
              mouser_api_key: payload.mouser_api_key,
              digikey_client_id: payload.digikey_client_id,
              digikey_client_secret: payload.digikey_client_secret,
            }).catch(() => null);
            if (fabRes && fabRes.ok) setCredState(fabRes);
          }
          setMouserKeyInput("");
          setDkIdInput("");
          setDkSecInput("");
          setRouterCredInputs({});
          setCredMsg(t("已加密写入 ~/.rwc-router.env (0600)，所有已配 Key 的服务商已切换为实时 API。", "Saved to ~/.rwc-router.env (0600). Keyed providers are now live."));
          setCredOpen(false);
          loadEdgeAndAdapters();
        } catch (err) {
          setCredMsg(err && err.message ? String(err.message) : "Save failed");
        } finally {
          setCredBusy(false);
        }
      }

      async function clearFabCredentials() {
        setCredBusy(true);
        setCredMsg(null);
        try {
          await postJsonAction(RWC_ROUTER_CREDENTIALS_ROUTE, { action: "clear" });
          const res = await postJsonAction(RWC_FAB_CREDENTIALS_ROUTE, { action: "clear" });
          setCredState(res);
          setCredMsg(t("已清除本地 RealWorld Router API Key", "Cleared local RealWorld Router API keys."));
          loadEdgeAndAdapters();
        } catch (err) {
          setCredMsg(err && err.message ? String(err.message) : "Clear failed");
        } finally {
          setCredBusy(false);
        }
      }

      react.useEffect(() => {
        loadEdgeAndAdapters();
      }, [loadEdgeAndAdapters]);

      async function runPreset(preset) {
        setQuoteBusy(preset.id);
        setQuoteErr(null);
        try {
          const res = await postJsonAction(RWC_FAB_QUOTE_ROUTE, preset.payload);
          setQuoteRes({ preset: t(preset.labelZh, preset.labelEn), data: res });
        } catch (err) {
          setQuoteErr(err && err.message ? String(err.message) : "Quote failed");
        } finally {
          setQuoteBusy(null);
        }
      }

      async function buildNode0CamPack() {
        setCamBusy(true);
        setCamErr(null);
        try {
          const res = await postJsonAction(RWC_FAB_ORDER_PACK_ROUTE, { preset: "node0_pcb" });
          setCamPack(res);
          setCamNonce(Date.now());
        } catch (err) {
          setCamErr(err && err.message ? String(err.message) : "CAM compile failed");
        } finally {
          setCamBusy(false);
        }
      }

      return h(
        SectionCard,
        {
          eyebrow: mapMode === "world"
            ? t("2.5D 全球制造地图 · REALWORLD ROUTER", "2.5D GLOBAL ATLAS · REALWORLD ROUTER")
            : t("2.5D 小人工坊 · REALWORLD ROUTER", "2.5D LIVING WORKSHOP · REALWORLD ROUTER"),
          title: t("AI 衍生具身制造沙盘", "Evolving AI Workshop & Router"),
          compact,
          right: h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
            h(
              "div",
              {
                style: {
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "3px",
                  padding: "2px",
                  borderRadius: "5px",
                  background: PALETTE.canvas,
                  border: `1px solid ${PALETTE.border}`,
                },
              },
              ...[
                ["world", t("2.5D 世界地图", "2.5D World Map")],
                ["workshop", t("2.5D 工坊沙盘", "2.5D Workshop")],
              ].map(([mKey, mLbl]) =>
                h(
                  "button",
                  {
                    key: mKey,
                    type: "button",
                    className: "rwc-iso-btn",
                    "data-rwc-map-mode": mKey,
                    "aria-pressed": mapMode === mKey,
                    onClick: () => setMapMode(mKey),
                    style: {
                      padding: "2px 8px",
                      borderRadius: "4px",
                      border: `1px solid ${mapMode === mKey ? PALETTE.greenBorder : "transparent"}`,
                      background: mapMode === mKey ? PALETTE.greenBg : "transparent",
                      color: mapMode === mKey ? PALETTE.ink : PALETTE.inkMuted,
                      fontFamily: SANS,
                      fontSize: "10px",
                      fontWeight: mapMode === mKey ? 700 : 600,
                      cursor: "pointer",
                    },
                  },
                  mLbl
                )
              )
            ),
            h(
              "div",
              { style: { display: "inline-flex", alignItems: "center", gap: "4px", flexWrap: "wrap" } },
              ...[
                ["balanced", t("综合最优", "Balanced")],
                ["cheapest", t("最低总价", "Cheapest")],
                ["fastest", t("最快交付", "Fastest")],
                ["local_first", t("本地优先", "Local")],
              ].map(([sKey, sLbl]) =>
                h(
                  "button",
                  {
                    key: sKey,
                    type: "button",
                    className: "rwc-iso-btn",
                    "data-rwc-router-strategy": sKey,
                    onClick: () => setRouterStrategy(sKey),
                    style: {
                      padding: "2px 7px",
                      borderRadius: "4px",
                      border: `1px solid ${routerStrategy === sKey ? PALETTE.orangeBorder : PALETTE.border}`,
                      background: routerStrategy === sKey ? PALETTE.orangeBg : PALETTE.surface,
                      color: routerStrategy === sKey ? PALETTE.ink : PALETTE.inkMuted,
                      fontFamily: SANS,
                      fontSize: "10px",
                      fontWeight: 600,
                      cursor: "pointer",
                    },
                  },
                  sLbl
                )
              )
            )
          ),
        },
        // Visual-First 2.5D Zoomable Global World Map (default) | 2.5D Living Little-Builder Workshop
        h(
          "div",
          {
            "data-rwc-router-panel": "true",
            style: {
              display: "flex",
              flexDirection: "column",
              gap: "8px",
            },
          },
          mapMode === "world"
            ? h(WorldMapRouterStage, {
                providers: routerProviders,
                strategy: routerStrategy,
                routerRes,
                assemblyRes,
                activeOrders: trackedOrders,
                orderMilestones,
                routerBusy,
                assemblyBusy,
                hoveredProviderId,
                onHoverProvider: setHoveredProviderId,
                onTriggerPresetId: presetId => {
                  const found = ROUTER_JOB_PRESETS.find(p => p.id === presetId);
                  if (found && routerBusy === null) void runRouterPreset(found);
                },
                compact,
              })
            : h(IsometricRouterStage, {
                providers: routerProviders,
                strategy: routerStrategy,
                routerRes,
                routerBusy,
                hoveredProviderId,
                onHoverProvider: setHoveredProviderId,
                onTriggerPresetId: presetId => {
                  const found = ROUTER_JOB_PRESETS.find(p => p.id === presetId);
                  if (found && routerBusy === null) void runRouterPreset(found);
                },
                compact,
              }),
          // Single streamlined action bar: 4 route presets + Build CAM Pack + API Keys
          h(
            "div",
            { style: { display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "6px" } },
            h(
              "div",
              { style: { display: "flex", flexWrap: "wrap", gap: "5px" } },
              ...ROUTER_JOB_PRESETS.map(preset =>
                h(
                  "button",
                  {
                    key: preset.id,
                    type: "button",
                    className: "rwc-iso-btn",
                    disabled: routerBusy !== null,
                    "data-rwc-router-preset": preset.id,
                    onClick: () => { void runRouterPreset(preset); },
                    style: {
                      padding: "4px 9px",
                      borderRadius: "5px",
                      border: `1px solid ${PALETTE.orangeBorder}`,
                      background: routerBusy === preset.id ? PALETTE.orange : PALETTE.orangeBg,
                      color: PALETTE.ink,
                      fontFamily: SANS,
                      fontSize: "10.5px",
                      fontWeight: 600,
                      cursor: routerBusy !== null ? "wait" : "pointer",
                    },
                  },
                  routerBusy === preset.id ? t("比价中...", "Routing...") : t(preset.labelZh, preset.labelEn)
                )
              )
            ),
            h(
              "div",
              { style: { display: "inline-flex", flexWrap: "wrap", gap: "5px" } },
              h(
                "button",
                {
                  type: "button",
                  className: "rwc-iso-btn",
                  disabled: assemblyBusy,
                  "data-rwc-router-assembly": "true",
                  onClick: () => { void runRouterAssembly(); },
                  style: {
                    padding: "4px 9px",
                    borderRadius: "5px",
                    border: `1px solid ${PALETTE.amberBorder}`,
                    background: assemblyBusy ? PALETTE.amber : PALETTE.amberBg,
                    color: PALETTE.ink,
                    fontFamily: SANS,
                    fontSize: "10.5px",
                    fontWeight: 600,
                    cursor: assemblyBusy ? "wait" : "pointer",
                  },
                },
                assemblyBusy ? t("合单规划中...", "Planning...") : t("整机合单路由", "Full Assembly")
              ),
              h(
                "button",
                {
                  type: "button",
                  className: "rwc-iso-btn",
                  "data-rwc-action": "open-true3d-inspector",
                  onClick: () => {
                    if (typeof onOpenTrue3d === "function") onOpenTrue3d("node0_enclosure");
                  },
                  style: {
                    padding: "4px 9px",
                    borderRadius: "5px",
                    border: "1px solid rgba(56, 189, 248, 0.45)",
                    background: "rgba(56, 189, 248, 0.12)",
                    color: "#7DD3FC",
                    fontFamily: SANS,
                    fontSize: "10.5px",
                    fontWeight: 600,
                    cursor: "pointer",
                  },
                },
                t("真 3D 实物 (STL)", "True 3D (STL)")
              ),
              h(
                "button",
                {
                  type: "button",
                  className: "rwc-iso-btn",
                  disabled: camBusy,
                  "data-rwc-action": "build-node0-cam-pack",
                  onClick: () => { void buildNode0CamPack(); },
                  style: {
                    padding: "4px 9px",
                    borderRadius: "5px",
                    border: `1px solid ${PALETTE.greenBorder}`,
                    background: camBusy ? PALETTE.green : PALETTE.greenBg,
                    color: PALETTE.ink,
                    fontFamily: SANS,
                    fontSize: "10.5px",
                    fontWeight: 600,
                    cursor: camBusy ? "wait" : "pointer",
                  },
                },
                camBusy ? t("编译中...", "Building...") : t("生成制造包", "CAM Pack")
              ),
              h(
                "button",
                {
                  type: "button",
                  className: "rwc-iso-btn",
                  "data-rwc-action": "toggle-fab-credentials",
                  onClick: () => setCredOpen(v => !v),
                  style: {
                    padding: "4px 9px",
                    borderRadius: "5px",
                    border: `1px solid ${credState.live_ready || (routerCredStatus.live_providers_configured || 0) > 0 ? PALETTE.greenBorder : PALETTE.border}`,
                    background: credState.live_ready || (routerCredStatus.live_providers_configured || 0) > 0 ? PALETTE.greenBg : PALETTE.well,
                    color: PALETTE.inkSecondary,
                    fontFamily: SANS,
                    fontSize: "10.5px",
                    fontWeight: 600,
                    cursor: "pointer",
                  },
                },
                `${t("API 密钥", "API Keys")} (${routerCredStatus.live_providers_configured || 0}/8)`
              )
            )
          ),
          // Sleek 1-line Active Tracked-Order Status Bar (rwrp.order.v1 + SHA-256 audit chain)
          (() => {
            const topOrders = trackedOrders.filter(o => o && o.order_kind !== "sub_order" && o.state !== "CANCELLED");
            if (topOrders.length === 0 && !orderErr) return null;
            const activeOrd = topOrders.find(o => o.order_id === selectedOrderId) || topOrders[0] || null;
            const canCancel = Boolean(activeOrd && Array.isArray(activeOrd.allowed_next_states) && activeOrd.allowed_next_states.includes("CANCELLED"));
            const childCount = activeOrd && Array.isArray(activeOrd.children) ? activeOrd.children.length : 0;
            return h(
              "div",
              {
                "data-rwc-order-tracker": "true",
                "data-rwc-order-id": activeOrd ? activeOrd.order_id : "",
                style: {
                  background: PALETTE.canvas,
                  border: `1px solid ${activeOrd && activeOrd.audit_chain_valid ? PALETTE.amberBorder : PALETTE.redBorder}`,
                  borderRadius: "6px",
                  padding: "6px 9px",
                  display: "flex",
                  flexDirection: "column",
                  gap: "6px",
                },
              },
              orderErr &&
                h("div", { style: { fontFamily: MONO, fontSize: "10px", color: "#FCA5A5" } }, orderErr),
              activeOrd &&
                h(
                  "div",
                  {
                    style: {
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: "8px",
                      flexWrap: "wrap",
                      fontFamily: MONO,
                      fontSize: "10px",
                    },
                  },
                  h(
                    "div",
                    { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
                    h("span", { style: { color: PALETTE.amber, fontWeight: 700 } }, `📦 ${activeOrd.order_id}`),
                    h(
                      "span",
                      {
                        "data-rwc-order-state": activeOrd.state,
                        style: {
                          padding: "1px 6px",
                          borderRadius: "4px",
                          background: PALETTE.amberBg,
                          border: `1px solid ${PALETTE.amberBorder}`,
                          color: "#FCD34D",
                          fontWeight: 700,
                        },
                      },
                      activeOrd.state
                    ),
                    h(
                      "span",
                      {
                        "data-rwc-order-audit": activeOrd.audit_chain_valid ? "valid" : "invalid",
                        title: activeOrd.head_hash ? `SHA-256 ${activeOrd.head_hash}` : undefined,
                        style: {
                          padding: "1px 6px",
                          borderRadius: "4px",
                          background: activeOrd.audit_chain_valid ? PALETTE.greenBg : PALETTE.redBg,
                          border: `1px solid ${activeOrd.audit_chain_valid ? PALETTE.greenBorder : PALETTE.redBorder}`,
                          color: activeOrd.audit_chain_valid ? PALETTE.green : "#FCA5A5",
                          fontWeight: 700,
                        },
                      },
                      activeOrd.audit_chain_valid ? "✓ SHA-256" : "✕ CHAIN"
                    ),
                    h(
                      "span",
                      { style: { color: PALETTE.inkSecondary } },
                      `$${activeOrd.estimated_landed_usd}${childCount > 0 ? ` · ${childCount} ${t("子单", "parts")}` : ""}`
                    )
                  ),
                  h(
                    "div",
                    { style: { display: "inline-flex", alignItems: "center", gap: "5px" } },
                    topOrders.length > 1 &&
                      h(
                        "select",
                        {
                          value: activeOrd.order_id,
                          onChange: e => setSelectedOrderId(e.target.value),
                          style: {
                            padding: "2px 5px",
                            borderRadius: "4px",
                            border: `1px solid ${PALETTE.border}`,
                            background: PALETTE.well,
                            color: PALETTE.inkSecondary,
                            fontFamily: MONO,
                            fontSize: "9.5px",
                          },
                        },
                        ...topOrders.map(o => h("option", { key: o.order_id, value: o.order_id }, `${o.order_id} (${o.state})`))
                      ),
                    h(
                      "button",
                      {
                        type: "button",
                        "data-rwc-action": "toggle-order-inspect",
                        onClick: () => setOrderInspectOpen(v => !v),
                        style: {
                          padding: "2px 7px",
                          borderRadius: "4px",
                          border: `1px solid ${PALETTE.border}`,
                          background: PALETTE.well,
                          color: PALETTE.inkSecondary,
                          fontFamily: SANS,
                          fontSize: "10px",
                          fontWeight: 600,
                          cursor: "pointer",
                        },
                      },
                      orderInspectOpen ? t("收起", "Hide") : t("详情", "Inspect")
                    ),
                    canCancel &&
                      h(
                        "button",
                        {
                          type: "button",
                          disabled: orderBusy,
                          "data-rwc-action": "cancel-tracked-order",
                          onClick: () => { void cancelTrackedOrder(activeOrd.order_id); },
                          style: {
                            padding: "2px 7px",
                            borderRadius: "4px",
                            border: `1px solid ${PALETTE.redBorder}`,
                            background: PALETTE.redBg,
                            color: "#FCA5A5",
                            fontFamily: SANS,
                            fontSize: "10px",
                            fontWeight: 600,
                            cursor: orderBusy ? "wait" : "pointer",
                          },
                        },
                        t("取消", "Cancel")
                      )
                  )
                ),
              activeOrd && orderInspectOpen &&
                h(
                  "div",
                  {
                    style: {
                      display: "flex",
                      flexWrap: "wrap",
                      gap: "5px",
                      paddingTop: "4px",
                      borderTop: `1px solid ${PALETTE.borderSoft}`,
                      fontFamily: MONO,
                      fontSize: "9.5px",
                      color: PALETTE.inkMuted,
                    },
                  },
                  h("span", null, `HEAD ${(activeOrd.head_hash || "").slice(0, 14)} · ${(activeOrd.events || []).length} ev`),
                  ...(Array.isArray(activeOrd.children) ? activeOrd.children : []).map(ch =>
                    h(
                      "span",
                      {
                        key: ch.order_id,
                        style: {
                          padding: "1px 6px",
                          borderRadius: "4px",
                          background: PALETTE.well,
                          border: `1px solid ${PALETTE.borderSoft}`,
                          color: PALETTE.inkSecondary,
                        },
                      },
                      `${ch.provider_id} $${ch.estimated_landed_usd} [${ch.state}]`
                    )
                  )
                )
            );
          })(),
          assemblyErr &&
            h("div", { style: { fontFamily: MONO, fontSize: "10.5px", color: PALETTE.red } }, assemblyErr),
          assemblyRes && assemblyRes.ok &&
            (() => {
              const cons = assemblyRes.consolidation || null;
              const cnIds = new Set((cons && Array.isArray(cons.eligible_cn_part_ids)) ? cons.eligible_cn_part_ids : []);
              const savingsNum = parseFloat(assemblyRes.consolidation_savings_usd || (cons && cons.consolidation_savings_usd) || "0") || 0;
              const recTotal = assemblyRes.recommended_total_usd || assemblyRes.consolidated_total_usd || assemblyRes.direct_total_usd || "0.00";
              const critDays = assemblyRes.critical_path_lead_days != null ? assemblyRes.critical_path_lead_days : "--";
              return h(
                "div",
                {
                  "data-rwc-router-assembly-result": assemblyRes.assembly_id || "node0_full_kit",
                  style: {
                    background: PALETTE.canvas,
                    border: `1px solid ${PALETTE.amberBorder}`,
                    borderRadius: "7px",
                    padding: "8px 10px",
                    display: "flex",
                    flexDirection: "column",
                    gap: "5px",
                  },
                },
                h(
                  "div",
                  { style: { display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap", fontSize: "11px", fontWeight: 700 } },
                  h(
                    "span",
                    { style: { color: PALETTE.amber } },
                    `✓ ${assemblyRes.title || "Node-0 Full Kit"} (${assemblyRes.strategy} → ${assemblyRes.destination_country || "US"})`
                  ),
                  h(
                    "div",
                    { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap", fontFamily: MONO, fontSize: "10px" } },
                    h("span", { style: { color: PALETTE.ink } }, `$${recTotal}`),
                    savingsNum > 0 &&
                      h(
                        "span",
                        {
                          style: {
                            padding: "1px 6px",
                            borderRadius: "4px",
                            background: PALETTE.greenBg,
                            border: `1px solid ${PALETTE.greenBorder}`,
                            color: PALETTE.green,
                          },
                        },
                        t(`CN合单省 $${Number(savingsNum).toFixed(2)}`, `CN SAVE $${Number(savingsNum).toFixed(2)}`)
                      ),
                    h(
                      "span",
                      {
                        style: {
                          padding: "1px 6px",
                          borderRadius: "4px",
                          background: PALETTE.orangeBg,
                          border: `1px solid ${PALETTE.orangeBorder}`,
                          color: PALETTE.orangeGlow,
                        },
                      },
                      t(`关键路径 ${critDays}d`, `CRIT PATH ${critDays}d`)
                    ),
                    h(
                      "button",
                      {
                        type: "button",
                        className: "rwc-iso-btn",
                        disabled: orderBusy,
                        "data-rwc-action": "create-order-from-assembly",
                        onClick: () => { void createOrderFromAssembly(); },
                        style: {
                          padding: "2px 8px",
                          borderRadius: "4px",
                          border: `1px solid ${PALETTE.amberBorder}`,
                          background: orderBusy ? PALETTE.amber : PALETTE.amberBg,
                          color: "#FCD34D",
                          fontFamily: SANS,
                          fontSize: "10px",
                          fontWeight: 700,
                          cursor: orderBusy ? "wait" : "pointer",
                        },
                      },
                      orderBusy ? t("建单中...", "Creating...") : t("建单追踪", "Track Order")
                    )
                  )
                ),
                ...(assemblyRes.parts || []).map(part => {
                  const sel = part.selected || null;
                  const srcTag = sel
                    ? (sel.quote_source === "live_api" ? "LIVE" : sel.quote_source === "local_edge" ? "LOCAL" : "EST")
                    : "NONE";
                  const isCnBundled = cnIds.has(part.part_id);
                  return h(
                    "div",
                    {
                      key: part.part_id,
                      "data-rwc-assembly-part": part.part_id,
                      style: {
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: "8px",
                        flexWrap: "wrap",
                        padding: "4px 7px",
                        borderRadius: "5px",
                        background: PALETTE.well,
                        border: `1px solid ${assemblyRes.critical_path_part_id === part.part_id ? PALETTE.orangeBorder : PALETTE.borderSoft}`,
                        fontFamily: MONO,
                        fontSize: "10px",
                      },
                    },
                    h(
                      "span",
                      { style: { color: PALETTE.ink, fontWeight: 600 } },
                      `${part.process.toUpperCase()} · ${part.name}${sel ? ` → ${sel.display_name} [${sel.region}]` : ""}`
                    ),
                    h(
                      "span",
                      { style: { color: PALETTE.inkSecondary } },
                      sel
                        ? `$${sel.estimated_landed_usd} · ${sel.total_lead_days}d · ${srcTag}${isCnBundled ? " · CN合单" : ""}`
                        : t("无可用渠道", "NO ROUTE")
                    )
                  );
                }),
                cons && cons.cn_part_count >= 2 &&
                  h(
                    "div",
                    { style: { fontFamily: MONO, fontSize: "9.5px", color: PALETTE.inkMuted, display: "flex", justifyContent: "space-between", gap: "8px", flexWrap: "wrap" } },
                    h("span", null, `${t("直邮总价", "Direct")} $${assemblyRes.direct_total_usd} vs ${t("合单总价", "Consolidated")} $${assemblyRes.consolidated_total_usd} (${cons.hub_provider_id})`),
                    h("span", null, `${cons.cn_part_count} ${t("件 CN 集运", "CN parts")} · +${cons.extra_transit_days}d`)
                  )
              );
            })(),
          routerErr &&
            h("div", { style: { fontFamily: MONO, fontSize: "10.5px", color: PALETTE.red } }, routerErr),
          routerRes && routerRes.data &&
            h(
              "div",
              {
                "data-rwc-router-result": routerRes.data.process,
                style: {
                  background: PALETTE.canvas,
                  border: `1px solid ${PALETTE.greenBorder}`,
                  borderRadius: "7px",
                  padding: "8px 10px",
                  display: "flex",
                  flexDirection: "column",
                  gap: "5px",
                },
              },
              h(
                "div",
                { style: { display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap", fontSize: "11.5px", fontWeight: 700, color: PALETTE.green } },
                h("span", null, `✓ ${routerRes.label} (${routerRes.data.strategy})`),
                routerRes.data.selected &&
                  h(
                    "span",
                    { style: { fontFamily: MONO, color: PALETTE.orangeGlow } },
                    `#1 ${routerRes.data.selected.provider_id} · $${routerRes.data.selected.estimated_landed_usd} · ${routerRes.data.selected.total_lead_days}d`
                  )
              ),
              ...(routerRes.data.ranked_candidates || []).map((cand, idx) =>
                h(
                  "div",
                  {
                    key: cand.provider_id,
                    className: "rwc-iso-row-enter",
                    onMouseEnter: () => setHoveredProviderId(cand.provider_id),
                    onMouseLeave: () => setHoveredProviderId(null),
                    style: {
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: "8px",
                      flexWrap: "wrap",
                      padding: "5px 7px",
                      borderRadius: "5px",
                      background: idx === 0 ? "rgba(34,197,94,0.08)" : PALETTE.well,
                      border: `1px solid ${idx === 0 ? PALETTE.greenBorder : PALETTE.borderSoft}`,
                      fontFamily: MONO,
                      fontSize: "10px",
                      animationDelay: `${idx * 55}ms`,
                    },
                  },
                  h(
                    "span",
                    { style: { color: PALETTE.ink, fontWeight: idx === 0 ? 700 : 500 } },
                    `#${idx + 1} ${cand.display_name} [${cand.region}]`
                  ),
                  h(
                    "span",
                    { style: { color: PALETTE.inkSecondary } },
                    `$${cand.estimated_landed_usd} · ${cand.total_lead_days}d · ${cand.quote_source === "live_api" ? "LIVE" : cand.quote_source === "local_edge" ? "LOCAL" : "EST"} · ${cand.route_score}pts`
                  )
                )
              ),
              Array.isArray(routerRes.data.skipped_candidates) && routerRes.data.skipped_candidates.length > 0 &&
                h(
                  "div",
                  { style: { fontFamily: MONO, fontSize: "9.5px", color: "#FCA5A5" } },
                  `✕ ${t("熔断", "SKIPPED")}: ${routerRes.data.skipped_candidates.map(s => `${s.provider_id} (${(s.dfm_issues && s.dfm_issues[0]) || s.reason})`).join(" · ")}`
                )
            )
        ),

        credMsg &&
          h(
            "div",
            { style: { fontSize: "11px", color: PALETTE.green, padding: "4px 2px" } },
            credMsg
          ),

        credOpen &&
          h(
            "form",
            {
              onSubmit: saveFabCredentials,
              style: {
                background: PALETTE.well,
                border: `1px solid ${PALETTE.border}`,
                borderRadius: "8px",
                padding: "10px 12px",
                display: "flex",
                flexDirection: "column",
                gap: "8px",
              },
            },
            h("input", {
              type: "password",
              placeholder: credState.mouser_configured ? t("MOUSER_API_KEY（已保存）", "MOUSER_API_KEY (saved)") : "MOUSER_API_KEY",
              value: mouserKeyInput,
              onChange: e => setMouserKeyInput(e.target.value),
              style: { padding: "6px 9px", borderRadius: "5px", border: `1px solid ${PALETTE.border}`, background: PALETTE.canvas, color: PALETTE.ink, fontFamily: MONO, fontSize: "11px" },
            }),
            h(
              "div",
              { style: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: "6px" } },
              h("input", {
                type: "password",
                placeholder: credState.digikey_configured ? "DIGIKEY_CLIENT_ID (saved)" : "DIGIKEY_CLIENT_ID",
                value: dkIdInput,
                onChange: e => setDkIdInput(e.target.value),
                style: { padding: "6px 9px", borderRadius: "5px", border: `1px solid ${PALETTE.border}`, background: PALETTE.canvas, color: PALETTE.ink, fontFamily: MONO, fontSize: "11px" },
              }),
              h("input", {
                type: "password",
                placeholder: credState.digikey_configured ? "DIGIKEY_CLIENT_SECRET (saved)" : "DIGIKEY_CLIENT_SECRET",
                value: dkSecInput,
                onChange: e => setDkSecInput(e.target.value),
                style: { padding: "6px 9px", borderRadius: "5px", border: `1px solid ${PALETTE.border}`, background: PALETTE.canvas, color: PALETTE.ink, fontFamily: MONO, fontSize: "11px" },
              })
            ),
            h(
              "div",
              { style: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: "6px" } },
              ...[
                ["nexar_client_id", "NEXAR_CLIENT_ID (Octopart)"],
                ["nexar_client_secret", "NEXAR_CLIENT_SECRET"],
                ["pcbway_api_key", "PCBWAY_API_KEY"],
                ["macrofab_api_key", "MACROFAB_API_KEY"],
                ["craftcloud_api_key", "CRAFTCLOUD_API_KEY"],
                ["xometry_api_key", "XOMETRY_API_KEY"],
                ["lcsc_app_key", "LCSC_APP_KEY"],
                ["lcsc_app_secret", "LCSC_APP_SECRET"],
              ].map(([field, ph]) =>
                h("input", {
                  key: field,
                  type: "password",
                  placeholder: ph,
                  value: routerCredInputs[field] || "",
                  onChange: e => setRouterCredInputs(prev => Object.assign({}, prev, { [field]: e.target.value })),
                  style: { padding: "6px 9px", borderRadius: "5px", border: `1px solid ${PALETTE.border}`, background: PALETTE.canvas, color: PALETTE.ink, fontFamily: MONO, fontSize: "11px" },
                })
              )
            ),
            h(
              "div",
              { style: { display: "flex", gap: "6px", flexWrap: "wrap" } },
              h(
                "button",
                {
                  type: "submit",
                  disabled: credBusy,
                  style: { padding: "5px 11px", borderRadius: "5px", border: `1px solid ${PALETTE.orangeBorder}`, background: PALETTE.orangeBg, color: PALETTE.ink, fontFamily: SANS, fontSize: "11px", fontWeight: 600, cursor: "pointer" },
                },
                credBusy ? t("保存中...", "Saving...") : t("保存至本地 0600", "Save Locally")
              ),
              (credState.live_ready || (routerCredStatus.live_providers_configured || 0) > 0) &&
                h(
                  "button",
                  {
                    type: "button",
                    disabled: credBusy,
                    onClick: () => { void clearFabCredentials(); },
                    style: { padding: "5px 10px", borderRadius: "5px", border: `1px solid ${PALETTE.redBorder}`, background: PALETTE.redBg, color: PALETTE.ink, fontFamily: SANS, fontSize: "11px", cursor: "pointer" },
                  },
                  t("清除 Key", "Clear")
                )
            )
          ),

        camErr &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10.5px",
                color: PALETTE.red,
                background: PALETTE.redBg,
                border: `1px solid ${PALETTE.redBorder}`,
                borderRadius: "6px",
                padding: "7px 9px",
              },
            },
            `${t("制造包编译失败", "CAM ERROR")}: ${camErr}`
          ),

        camPack && camPack.report &&
          h(
            "div",
            {
              "data-rwc-cam-pack": camPack.order_id,
              style: {
                background: PALETTE.canvas,
                border: `1px solid ${PALETTE.greenBorder}`,
                borderRadius: "8px",
                padding: "10px 12px",
                display: "flex",
                flexDirection: "column",
                gap: "8px",
              },
            },
            h(
              "div",
              { style: { display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" } },
              h(
                "span",
                { style: { fontFamily: SANS, fontSize: "12px", fontWeight: 700, color: PALETTE.green } },
                `✓ Node-0 CAM (${camPack.report.dfm.component_count} parts · ${camPack.report.dfm.gerber_layers.length} layers)`
              ),
              h(
                "div",
                { style: { display: "inline-flex", gap: "5px" } },
                ...[["top", t("顶层 F.Cu", "Top F.Cu")], ["bottom", t("底层 B.Cu", "Bottom B.Cu")]].map(([sideKey, label]) =>
                  h(
                    "button",
                    {
                      key: sideKey,
                      type: "button",
                      onClick: () => setCamSide(sideKey),
                      style: {
                        padding: "2px 8px",
                        borderRadius: "4px",
                        border: `1px solid ${camSide === sideKey ? PALETTE.orangeBorder : PALETTE.border}`,
                        background: camSide === sideKey ? PALETTE.orangeBg : PALETTE.well,
                        color: PALETTE.ink,
                        fontFamily: SANS,
                        fontSize: "10.5px",
                        fontWeight: 600,
                        cursor: "pointer",
                      },
                    },
                    label
                  )
                )
              )
            ),
            h("img", {
              src: `${RWC_FAB_ORDER_PACK_FILE_ROUTE}?order_id=${encodeURIComponent(camPack.order_id)}&file=${camSide === "top" ? "preview_top.svg" : "preview_bottom.svg"}&t=${camNonce}`,
              alt: `Node-0 PCB ${camSide}`,
              style: {
                width: "100%",
                maxHeight: "340px",
                objectFit: "contain",
                borderRadius: "6px",
                border: `1px solid ${PALETTE.border}`,
                background: "#0E1114",
              },
            }),
            h(
              "div",
              { style: { display: "flex", flexWrap: "wrap", gap: "6px" } },
              ...[
                ["gerbers_jlc.zip", "gerbers_jlc.zip"],
                ["bom_jlc.csv", "bom_jlc.csv"],
                ["cpl_jlc.csv", "cpl_jlc.csv"],
                ["rwc_node0.kicad_pcb", "rwc_node0.kicad_pcb"],
              ].map(([fname, lbl]) =>
                h(
                  "a",
                  {
                    key: fname,
                    href: `${RWC_FAB_ORDER_PACK_FILE_ROUTE}?order_id=${encodeURIComponent(camPack.order_id)}&file=${encodeURIComponent(fname)}`,
                    download: fname,
                    style: {
                      padding: "4px 9px",
                      borderRadius: "5px",
                      border: `1px solid ${PALETTE.border}`,
                      background: PALETTE.well,
                      color: PALETTE.ink,
                      fontFamily: MONO,
                      fontSize: "10px",
                      fontWeight: 600,
                      textDecoration: "none",
                    },
                  },
                  lbl
                )
              )
            )
          )
      );
    }

    function EdgeAuditSubpanel({ compact }) {
      const { t } = useRwcI18n();
      const [edgeState, setEdgeState] = react.useState({ loading: false, data: null, error: null });
      const [adapters, setAdapters] = react.useState([]);

      const refreshAudit = react.useCallback(() => {
        setEdgeState(prev => Object.assign({}, prev, { loading: true, error: null }));
        fetch(RWC_EDGE_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(r => r.json())
          .then(data => setEdgeState({ loading: false, data, error: null }))
          .catch(err => setEdgeState({ loading: false, data: null, error: (err && err.message) ? String(err.message) : "Edge check failed" }));
        fetch(RWC_FAB_ADAPTERS_ROUTE, { method: "GET", credentials: "same-origin", cache: "no-store", headers: { accept: "application/json" } })
          .then(r => r.json())
          .then(data => {
            if (data && Array.isArray(data.adapters)) setAdapters(data.adapters);
          })
          .catch(() => {});
      }, []);

      react.useEffect(() => {
        refreshAudit();
      }, [refreshAudit]);

      const edgeConfigured = Boolean(edgeState.data && edgeState.data.configured);
      const edgeSnap = edgeConfigured && edgeState.data.edge ? edgeState.data.edge : null;

      return h(
        SectionCard,
        {
          eyebrow: t("边缘中继与执行适配器", "EDGE UNS & ADAPTERS"),
          title: t("RWC-EDGE 与制造工具链", "RWC-EDGE & Fab Tooling"),
          compact,
          right: h(
            "div",
            { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
            h(
              "a",
              {
                href: RWC_ARUCO_MAT_ROUTE,
                target: "_blank",
                rel: "noreferrer",
                "data-rwc-action": "print-aruco-mat",
                style: {
                  padding: "3px 8px",
                  borderRadius: "4px",
                  border: `1px solid ${PALETTE.orangeBorder}`,
                  background: PALETTE.orangeBg,
                  color: PALETTE.ink,
                  fontFamily: MONO,
                  fontSize: "9.5px",
                  fontWeight: 700,
                  textDecoration: "none",
                },
              },
              t("A4 标定垫", "A4 MAT")
            ),
            h(
              "button",
              {
                type: "button",
                onClick: refreshAudit,
                style: {
                  padding: "3px 8px",
                  borderRadius: "4px",
                  border: `1px solid ${PALETTE.border}`,
                  background: PALETTE.well,
                  color: PALETTE.inkSecondary,
                  fontFamily: MONO,
                  fontSize: "9.5px",
                  fontWeight: 700,
                  cursor: "pointer",
                },
              },
              edgeState.loading ? t("同步中...", "SYNC...") : t("刷新", "REFRESH")
            )
          ),
        },
        h(
          "div",
          {
            "data-rwc-edge-strip": "true",
            style: {
              background: PALETTE.well,
              border: `1px solid ${edgeConfigured ? (edgeSnap && edgeSnap.any_stale ? PALETTE.amberBorder : PALETTE.greenBorder) : PALETTE.borderSoft}`,
              borderRadius: "7px",
              padding: "8px 10px",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
            },
          },
          h(
            "span",
            { style: { fontFamily: MONO, fontSize: "10.5px", color: PALETTE.inkSecondary } },
            edgeSnap
              ? `${edgeSnap.prefix} · ${edgeSnap.topic_count} TOPICS · ${(edgeSnap.devices || []).join(", ") || "NONE"}`
              : (edgeState.error ? `EDGE ERROR: ${edgeState.error}` : t("RWC-EDGE 本地待命", "RWC-EDGE Local Standby"))
          ),
          h(Pill, {
            text: edgeSnap ? (edgeSnap.any_stale ? t("超时", "STALE") : t("在线", "LIVE")) : t("待命", "STANDBY"),
            color: edgeSnap ? (edgeSnap.any_stale ? PALETTE.amber : PALETTE.green) : PALETTE.inkSecondary,
            bg: edgeSnap ? (edgeSnap.any_stale ? PALETTE.amberBg : PALETTE.greenBg) : PALETTE.surface,
            border: edgeSnap ? (edgeSnap.any_stale ? PALETTE.amberBorder : PALETTE.greenBorder) : PALETTE.border,
          })
        ),
        adapters.length > 0 &&
          h(
            "div",
            {
              "data-rwc-fab-adapters": "true",
              style: { display: "flex", flexWrap: "wrap", gap: "6px" },
            },
            ...adapters.map(ad =>
              h(Pill, {
                key: ad.id,
                text: `${ad.id} · ${ad.mode}`,
                color: ad.mode === "LOCAL_EDGE" ? PALETTE.green : PALETTE.orangeGlow,
                bg: PALETTE.well,
                border: PALETTE.borderSoft,
              })
            )
          )
      );
    }

    function RwcControlSurface({ mode = "full" }) {
      const { t } = useRwcI18n();
      const compact = mode === "compact";
      const snap = useRwcStatus();
      const [activeTab, setActiveTab] = react.useState("ops");
      const [showConstitution, setShowConstitution] = react.useState(false);
      const [estopReceipt, setEstopReceipt] = react.useState(null);
      const [estopError, setEstopError] = react.useState(null);
      const [metrologyReceipts, setMetrologyReceipts] = react.useState({});
      const [true3dModal, setTrue3dModal] = react.useState({ open: false, partId: "node0_enclosure" });

      const openTrue3dInspector = react.useCallback(partId => {
        ensureStlViewer3dLoaded();
        setTrue3dModal({ open: true, partId: partId || "node0_enclosure" });
      }, []);

      const closeTrue3dInspector = react.useCallback(() => {
        setTrue3dModal(prev => Object.assign({}, prev, { open: false }));
      }, []);

      const data = snap.data;
      const access = data && data.access
        ? data.access
        : {
            role: "owner",
            effective_role: "owner",
            scopes: ["public_status", "operations", "printer_control", "camera", "work_orders", "estop", "kernel_audit"],
          };
      const scopes = Array.isArray(access.scopes) ? access.scopes : [];
      const realRole = access.role || "owner";
      const effectiveRole = access.effective_role || realRole;
      const isPreviewingRole = realRole === "owner" && effectiveRole !== "owner";
      const canOperate = scopes.includes("operations");
      const canEstop = scopes.includes("estop");
      const canKernelAudit = scopes.includes("kernel_audit");

      react.useEffect(() => {
        if (!canKernelAudit && activeTab === "kernel") {
          setActiveTab("ops");
        }
      }, [canKernelAudit, activeTab]);

      const runtime = data && data.runtime ? data.runtime : null;
      const soul = data && data.soul ? data.soul : null;
      const pulse = data && data.pulse ? data.pulse : null;
      const goals = data && data.goals ? data.goals : null;
      const safety = data && data.safety ? data.safety : null;
      const workOrders = data && data.workOrders ? data.workOrders : null;
      const calibration = data && data.calibration ? data.calibration : null;
      const provenMemory = data && data.provenMemory ? data.provenMemory : null;
      const alertTone = computeAlertTone(data);

      const estopActive = Boolean(safety && safety.estopActive);
      const policy = (safety && safety.actuationPolicy) || "read_only";
      const budget = (safety && safety.budget) || {
        accountBound: false,
        currency: "USD",
        singleTxLimit: "0.00",
        dailyLimit: "0.00",
        dailySpent: "0.00",
        reservedCount: 0,
      };
      const watchdog = (safety && safety.watchdog) || {
        consecutiveFailures: 0,
        stagnantSteps: 0,
        escalated: false,
      };

      const nozzleCap = safety && safety.maxNozzleTempC != null ? `${safety.maxNozzleTempC}°C` : "260°C";
      const bedCap = safety && safety.maxBedTempC != null ? `${safety.maxBedTempC}°C` : "100°C";
      const obsTemps = safety && safety.telemetryVerified
        ? `${t("实测", "OBS")} ${safety.observedNozzleTempC ?? "--"}°C / ${safety.observedBedTempC ?? "--"}°C`
        : `${t("遥测待命", "TELEMETRY STANDBY")} · TTL ${(safety && safety.telemetryTtlS) || 300}s`;
      const evidencePhotos = workOrders && Array.isArray(workOrders.evidencePhotos)
        ? workOrders.evidencePhotos
        : [];
      const calProfiles = calibration && Array.isArray(calibration.profiles) ? calibration.profiles : [];
      const awaitingCount = workOrders ? Number(workOrders.awaitingMetrologyCount || 0) : 0;
      const publicRedlines = soul && Array.isArray(soul.m0Redlines)
        ? soul.m0Redlines.filter(r => !isInternalAuditPrinciple(r && r.title))
        : [];

      const roleLabelMap = {
        owner: t("所有者", "OWNER"),
        operator: t("操作员", "OPERATOR"),
        viewer: t("只读访客", "VIEWER"),
      };
      const effectiveRoleLabel = roleLabelMap[effectiveRole] || effectiveRole.toUpperCase();

      const statusBadgeText = estopActive
        ? t("急停中", "E-STOP")
        : awaitingCount > 0
          ? t(`${awaitingCount} 项待验收`, `${awaitingCount} TO CHECK`)
          : runtime && runtime.initialized
            ? t("运行正常", "READY")
            : t("待初始化", "SETUP");

      const tabBtnStyle = active => ({
        flex: 1,
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        gap: "6px",
        padding: compact ? "7px 10px" : "8px 14px",
        borderRadius: "7px",
        border: `1px solid ${active ? PALETTE.orangeBorder : "transparent"}`,
        background: active ? PALETTE.orangeBg : "transparent",
        color: active ? PALETTE.ink : PALETTE.inkSecondary,
        fontFamily: SANS,
        fontSize: compact ? "12px" : "12.5px",
        fontWeight: active ? 650 : 500,
        cursor: "pointer",
        transition: "background 120ms ease, color 120ms ease",
        whiteSpace: "nowrap",
      });

      const workOrdersCard = h(
        SectionCard,
        {
          eyebrow: t("任务与验收", "WORK ORDERS"),
          title: t("进行中的物理工单", "Active Work Orders"),
          compact,
          accentBorder: awaitingCount > 0 ? PALETTE.amberBorder : undefined,
          right: h(Pill, {
            text: workOrders
              ? t(`${workOrders.activeCount} 进行中 / 共 ${workOrders.total}`, `${workOrders.activeCount} ACTIVE / ${workOrders.total} TOTAL`)
              : t("0 进行中", "0 ACTIVE"),
            color: awaitingCount > 0 ? PALETTE.amber : PALETTE.inkSecondary,
            bg: awaitingCount > 0 ? PALETTE.amberBg : PALETTE.well,
            border: awaitingCount > 0 ? PALETTE.amberBorder : PALETTE.border,
          }),
        },
        workOrders && workOrders.items && workOrders.items.length > 0
          ? h(
              "div",
              { style: { display: "flex", flexDirection: "column", gap: "8px" } },
              ...workOrders.items.map(wo =>
                h(WorkOrderCard, {
                  key: wo.id,
                  wo,
                  evidencePhotos,
                  compact,
                  receipt: metrologyReceipts[wo.id] || null,
                  onSettled: receipt => {
                    setMetrologyReceipts(prev => Object.assign({}, prev, { [wo.id]: receipt }));
                  },
                  onDismissReceipt: () => {
                    setMetrologyReceipts(prev => {
                      const next = Object.assign({}, prev);
                      delete next[wo.id];
                      return next;
                    });
                  },
                })
              )
            )
          : h(
              "div",
              {
                style: {
                  background: PALETTE.well,
                  border: `1px solid ${PALETTE.borderSoft}`,
                  borderRadius: "8px",
                  padding: "14px 12px",
                  fontSize: "12px",
                  color: PALETTE.inkMuted,
                  lineHeight: 1.5,
                },
              },
              t(
                "当前无待处理工单。下发的打印任务与卡尺实测验收会显示在这里。",
                "No open work orders. Dispatched prints and caliper metrology checks appear here."
              )
            ),
        calProfiles.length > 0 &&
          h(
            "div",
            {
              style: {
                display: "flex",
                flexDirection: "column",
                gap: "5px",
                paddingTop: "8px",
                borderTop: `1px solid ${PALETTE.borderSoft}`,
              },
            },
            h(
              "span",
              {
                style: {
                  fontFamily: MONO,
                  fontSize: "9.5px",
                  letterSpacing: "0.09em",
                  color: PALETTE.inkMuted,
                  textTransform: "uppercase",
                },
              },
              t("已校准打印公差补偿", "CALIBRATED CAD OFFSETS")
            ),
            ...calProfiles.map(prof =>
              h(
                "div",
                {
                  key: prof.profileKey,
                  style: {
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    gap: "5px",
                    fontFamily: MONO,
                    fontSize: "10px",
                    color: PALETTE.inkSecondary,
                  },
                },
                h("span", { style: { color: PALETTE.ink, fontWeight: 600 } }, `${prof.profileKey} (N=${prof.sampleCount}):`),
                ...Object.entries(prof.recommendedCadOffsetMm || {}).map(([axis, val]) =>
                  h(Pill, {
                    key: axis,
                    text: `${axis} ${formatSignedMm(val)}`,
                    color: PALETTE.orangeGlow,
                    bg: PALETTE.well,
                    border: PALETTE.orangeBorder,
                  })
                )
              )
            )
          )
      );

      return h(
        "div",
        {
          "data-rwc-role": effectiveRole,
          "data-rwc-tab": canOperate ? (canKernelAudit ? activeTab : "ops") : "viewer",
          style: {
            width: "100%",
            height: "100%",
            overflowY: "auto",
            overflowX: "hidden",
            boxSizing: "border-box",
            background: PALETTE.canvas,
            backgroundImage:
              "radial-gradient(circle at 18% 0%, rgba(255, 84, 22, 0.08), transparent 44%), linear-gradient(to right, rgba(255,255,255,0.018) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.018) 1px, transparent 1px)",
            backgroundSize: "100% 100%, 28px 28px, 28px 28px",
            color: PALETTE.ink,
            fontFamily: SANS,
            padding: compact
              ? "12px"
              : "max(24px, var(--dsh-frame-top-clearance, 0px)) 24px 32px 24px",
          },
        },
        h(
          "div",
          {
            style: {
              maxWidth: compact ? "100%" : "1080px",
              margin: "0 auto",
              display: "flex",
              flexDirection: "column",
              gap: compact ? "11px" : "14px",
              minWidth: 0,
            },
          },
          // Clean compact header
          h(
            "header",
            {
              style: {
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "10px",
                flexWrap: "wrap",
                background: PALETTE.surface,
                border: `1px solid ${estopActive ? PALETTE.redBorder : PALETTE.border}`,
                borderRadius: "10px",
                padding: compact ? "10px 12px" : "12px 16px",
              },
            },
            h(
              "div",
              { style: { display: "flex", alignItems: "center", gap: "10px", minWidth: 0 } },
              h(RwcEmblem, { size: compact ? 30 : 36 }),
              h(
                "div",
                { style: { display: "flex", flexDirection: "column", gap: "2px", minWidth: 0 } },
                h(
                  "div",
                  { style: { display: "flex", alignItems: "center", gap: "7px", flexWrap: "wrap" } },
                  h(
                    "span",
                    {
                      style: {
                        fontFamily: SANS,
                        fontSize: compact ? "13.5px" : "15px",
                        fontWeight: 700,
                        letterSpacing: "0.02em",
                        color: PALETTE.ink,
                      },
                    },
                    t("RWC 控制台", "RWC Control")
                  ),
                  h(Pill, {
                    text: statusBadgeText,
                    color: alertTone.color,
                    bg: alertTone.level === "critical"
                      ? PALETTE.redBg
                      : alertTone.level === "attention" || alertTone.level === "warn"
                        ? PALETTE.amberBg
                        : PALETTE.greenBg,
                    border: alertTone.level === "critical"
                      ? PALETTE.redBorder
                      : alertTone.level === "attention" || alertTone.level === "warn"
                        ? PALETTE.amberBorder
                        : PALETTE.greenBorder,
                  }),
                  effectiveRole !== "owner" &&
                    h(Pill, {
                      text: effectiveRoleLabel,
                      color: PALETTE.inkSecondary,
                      bg: PALETTE.well,
                      border: PALETTE.border,
                    })
                ),
                h(
                  "span",
                  {
                    style: {
                      fontFamily: MONO,
                      fontSize: "10px",
                      color: PALETTE.inkMuted,
                    },
                  },
                  `${t("同步于", "Synced")} ${formatClock(snap.lastSyncMs)}`
                )
              )
            ),
            h(
              "div",
              { style: { display: "inline-flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } },
              canEstop &&
                h(GlobalEstopControl, {
                  compact,
                  onReceipt: receipt => {
                    setEstopError(null);
                    setEstopReceipt(receipt);
                  },
                  onError: message => {
                    setEstopReceipt(null);
                    setEstopError(message);
                  },
                })
            )
          ),

          // Owner role-preview exit strip (only visible while owner previews operator/viewer)
          isPreviewingRole &&
            h(
              "div",
              {
                "data-rwc-role-preview-banner": effectiveRole,
                style: {
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "10px",
                  flexWrap: "wrap",
                  background: PALETTE.amberBg,
                  border: `1px solid ${PALETTE.amberBorder}`,
                  borderRadius: "8px",
                  padding: "8px 12px",
                  fontSize: "11.5px",
                  color: PALETTE.ink,
                },
              },
              h(
                "span",
                null,
                t(
                  `正在以「${effectiveRoleLabel}」权限视角预览（服务端已按该角色裁剪数据与接口权限）`,
                  `Previewing as ${effectiveRoleLabel} (server-side trimmed payload & scopes)`
                )
              ),
              h(
                "button",
                {
                  type: "button",
                  "data-rwc-action": "exit-role-preview",
                  onClick: () => {
                    void statusStore.setViewAs("");
                  },
                  style: {
                    padding: "4px 10px",
                    borderRadius: "5px",
                    border: `1px solid ${PALETTE.orangeBorder}`,
                    background: PALETTE.surface,
                    color: PALETTE.ink,
                    fontFamily: SANS,
                    fontSize: "11px",
                    fontWeight: 600,
                    cursor: "pointer",
                  },
                },
                t("返回所有者视图", "Back to Owner")
              )
            ),

          // 2-Tab segmented navigation (rendered only for owner who has both ops + kernel_audit scopes)
          canOperate && canKernelAudit &&
            h(
              "nav",
              {
                role: "tablist",
                "aria-label": t("RWC 控制台分区", "RWC Control sections"),
                style: {
                  display: "flex",
                  gap: "6px",
                  padding: "4px",
                  borderRadius: "9px",
                  background: PALETTE.surface,
                  border: `1px solid ${PALETTE.border}`,
                },
              },
              h(
                "button",
                {
                  type: "button",
                  role: "tab",
                  "data-rwc-tab-btn": "ops",
                  "aria-selected": activeTab === "ops",
                  onClick: () => setActiveTab("ops"),
                  style: tabBtnStyle(activeTab === "ops"),
                },
                h("span", null, t("设备与任务", "Devices & Tasks")),
                awaitingCount > 0 &&
                  h(
                    "span",
                    {
                      style: {
                        fontFamily: MONO,
                        fontSize: "10px",
                        fontWeight: 700,
                        padding: "0 5px",
                        borderRadius: "999px",
                        color: PALETTE.amber,
                        background: PALETTE.amberBg,
                        border: `1px solid ${PALETTE.amberBorder}`,
                        lineHeight: "16px",
                      },
                    },
                    String(awaitingCount)
                  )
              ),
              h(
                "button",
                {
                  type: "button",
                  role: "tab",
                  "data-rwc-tab-btn": "kernel",
                  "aria-selected": activeTab === "kernel",
                  onClick: () => setActiveTab("kernel"),
                  style: tabBtnStyle(activeTab === "kernel"),
                },
                h("span", null, t("制造与路由", "Fab & Routing"))
              )
            ),

          // Live E-STOP receipt banner
          h(EstopReceiptBanner, {
            receipt: estopReceipt,
            error: estopError,
            onDismiss: () => {
              setEstopReceipt(null);
              setEstopError(null);
            },
          }),

          // Error notice
          snap.error &&
            h(
              "div",
              {
                role: "alert",
                style: {
                  background: PALETTE.redBg,
                  border: `1px solid ${PALETTE.redBorder}`,
                  borderRadius: "8px",
                  padding: "10px 12px",
                  fontFamily: MONO,
                  fontSize: "11px",
                  color: PALETTE.ink,
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: "8px",
                  flexWrap: "wrap",
                },
              },
              h("span", null, `${t("状态同步异常", "Status error")}: ${snap.error}`),
              h(
                "button",
                {
                  type: "button",
                  onClick: () => {
                    void statusStore.refresh();
                  },
                  style: {
                    padding: "3px 8px",
                    borderRadius: "4px",
                    border: `1px solid ${PALETTE.redBorder}`,
                    background: "rgba(18, 21, 24, 0.65)",
                    color: PALETTE.ink,
                    fontFamily: MONO,
                    fontSize: "10px",
                    cursor: "pointer",
                  },
                },
                t("重试", "RETRY")
              )
            ),

          runtime && !runtime.initialized &&
            h(
              "div",
              {
                style: {
                  background: PALETTE.amberBg,
                  border: `1px solid ${PALETTE.amberBorder}`,
                  borderRadius: "8px",
                  padding: "11px 13px",
                  display: "flex",
                  flexDirection: "column",
                  gap: "5px",
                },
              },
              h(
                "div",
                {
                  style: {
                    fontFamily: MONO,
                    fontSize: "11px",
                    fontWeight: 700,
                    color: PALETTE.amber,
                    letterSpacing: "0.06em",
                  },
                },
                t("运行时待初始化", "RUNTIME READY FOR BOOTSTRAP")
              ),
              h(
                "div",
                { style: { fontSize: "12px", color: PALETTE.inkSecondary, lineHeight: 1.45 } },
                runtime.hint || t("运行 rwc_soul.py bootstrap 完成初始化。", "Run rwc_soul.py bootstrap to activate live runtime state.")
              )
            ),

          // VIEW A: Tab 1 (Devices & Tasks — default for owner, sole view for operator)
          canOperate && (!canKernelAudit || activeTab === "ops") &&
            h(
              react.Fragment,
              null,
              h(NativePrinterControlSection, { compact, onOpenTrue3d: openTrue3dInspector }),
              workOrdersCard
            ),

          // VIEW B: Tab 2 (Visual-First 2.5D Living Workshop & Router + single collapsed Advanced & Audit drawer)
          canKernelAudit && activeTab === "kernel" &&
            h(
              react.Fragment,
              null,
              // Visual Centerpiece: 2.5D Living Little-Builder Workshop & RealWorld Router
              h(EdgeAndFabWorkbenchSection, { compact, onOpenTrue3d: openTrue3dInspector }),

              // Single Collapsed "Advanced & Audit" Drawer (closed by default — zero walls of text on everyday console!)
              h(
                "details",
                {
                  "data-rwc-section": "kernel-advanced-audit",
                  style: {
                    background: PALETTE.surface,
                    border: `1px solid ${PALETTE.border}`,
                    borderRadius: "10px",
                    padding: compact ? "10px 12px" : "12px 16px",
                  },
                },
                h(
                  "summary",
                  {
                    style: {
                      cursor: "pointer",
                      fontFamily: SANS,
                      fontSize: "12px",
                      fontWeight: 650,
                      color: PALETTE.inkSecondary,
                      listStyle: "none",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: "8px",
                    },
                  },
                  h(
                    "span",
                    null,
                    t(
                      `高级与审计 · 目标 ${goals ? `${goals.completed}/${goals.total}` : "0/0"} · M2 记忆 ${provenMemory ? provenMemory.activeCount : 0}`,
                      `Advanced & Audit · Goals ${goals ? `${goals.completed}/${goals.total}` : "0/0"} · M2 ${provenMemory ? provenMemory.activeCount : 0}`
                    )
                  ),
                  h("span", { style: { fontFamily: MONO, fontSize: "9.5px", color: PALETTE.inkMuted } }, t("展开", "EXPAND"))
                ),
                h(
                  "div",
                  { style: { display: "flex", flexDirection: "column", gap: "12px", marginTop: "12px" } },
                  realRole === "owner" &&
                    h(
                      "div",
                      {
                        style: {
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: "8px",
                          flexWrap: "wrap",
                          padding: "8px 10px",
                          borderRadius: "7px",
                          background: PALETTE.well,
                          border: `1px solid ${PALETTE.borderSoft}`,
                        },
                      },
                      h("span", { style: { fontFamily: SANS, fontSize: "11px", color: PALETTE.inkSecondary } }, t("权限视角调试", "Permission View Debug")),
                      h(
                        "div",
                        { role: "group", "aria-label": t("视角切换", "Role preview"), style: { display: "inline-flex", gap: "4px" } },
                        ...[
                          ["", t("默认", "Default")],
                          ["operator", t("操作员", "Operator")],
                          ["viewer", t("访客", "Viewer")],
                        ].map(([targetRole, label]) => {
                          const isSelected = (targetRole === "" && effectiveRole === "owner") || targetRole === effectiveRole;
                          return h(
                            "button",
                            {
                              key: targetRole || "owner",
                              type: "button",
                              "data-rwc-preview-role": targetRole || "owner",
                              onClick: () => {
                                void statusStore.setViewAs(targetRole);
                              },
                              style: {
                                padding: "3px 8px",
                                borderRadius: "4px",
                                border: `1px solid ${isSelected ? PALETTE.orangeBorder : PALETTE.border}`,
                                background: isSelected ? PALETTE.orangeBg : PALETTE.surface,
                                color: isSelected ? PALETTE.ink : PALETTE.inkMuted,
                                fontFamily: SANS,
                                fontSize: "10.5px",
                                fontWeight: isSelected ? 650 : 500,
                                cursor: "pointer",
                              },
                            },
                            label
                          );
                        })
                      )
                    ),
                  // Milestones & Runtime Integrity
                  h(
                    SectionCard,
                    {
                      eyebrow: t("目标与本体", "MILESTONES & RUNTIME"),
                      title: t("阶段目标与内核状态", "Milestones & Runtime Integrity"),
                      compact,
                      right: provenMemory &&
                        h(Pill, {
                          text: t(`${provenMemory.activeCount} 条实证记忆`, `${provenMemory.activeCount} MEMORIES`),
                          color: PALETTE.inkSecondary,
                          bg: PALETTE.well,
                          border: PALETTE.border,
                        }),
                    },
                    h(
                      "div",
                      { style: { display: "flex", flexWrap: "wrap", gap: "6px", alignItems: "center" } },
                      ...[
                        [t("核心宪章 M0", "Constitution M0"), Boolean(soul && soul.layers && soul.layers.m0)],
                        [t("世界状态 M1", "World State M1"), Boolean(soul && soul.layers && soul.layers.m1)],
                        [t("实证记忆 M2", "Proven Memory M2"), Boolean(soul && soul.layers && soul.layers.m2)],
                      ].map(([label, ok]) =>
                        h(Pill, {
                          key: label,
                          text: `${ok ? "●" : "○"} ${label}`,
                          color: ok ? PALETTE.green : PALETTE.inkMuted,
                          bg: ok ? PALETTE.greenBg : "rgba(244,241,234,0.04)",
                          border: ok ? PALETTE.greenBorder : PALETTE.borderSoft,
                        })
                      )
                    ),
                    soul && soul.northStar &&
                      h(
                        "div",
                        {
                          style: {
                            borderLeft: `2px solid ${PALETTE.orange}`,
                            paddingLeft: "10px",
                            fontSize: compact ? "11.5px" : "12.5px",
                            lineHeight: 1.45,
                            color: PALETTE.inkSecondary,
                          },
                        },
                        soul.northStar
                      ),
                    h(
                      "div",
                      { style: { display: "flex", flexDirection: "column", gap: "7px" } },
                      h(
                        "div",
                        {
                          style: {
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "space-between",
                            fontFamily: MONO,
                            fontSize: "10px",
                            letterSpacing: "0.09em",
                            color: PALETTE.inkMuted,
                            textTransform: "uppercase",
                          },
                        },
                        h("span", null, t("阶段目标", "MILESTONES")),
                        h("span", null, goals ? t(`${goals.completed}/${goals.total} 已完成`, `${goals.completed}/${goals.total} COMPLETED`) : "0/0")
                      ),
                      goals && goals.items && goals.items.length > 0
                        ? goals.items.map(goal => h(GoalRow, { key: goal.id, goal, compact }))
                        : h(
                            "div",
                            {
                              style: {
                                background: PALETTE.well,
                                border: `1px solid ${PALETTE.borderSoft}`,
                                borderRadius: "8px",
                                padding: "10px 12px",
                                fontSize: "11.5px",
                                color: PALETTE.inkMuted,
                              },
                            },
                            snap.phase === "loading" ? t("正在读取目标...", "Loading goals...") : t("暂无阶段目标。", "No goals configured.")
                          )
                    ),
                    publicRedlines.length > 0 &&
                      h(
                        "div",
                        {
                          style: {
                            display: "flex",
                            flexDirection: "column",
                            gap: "7px",
                            paddingTop: "6px",
                            borderTop: `1px solid ${PALETTE.borderSoft}`,
                          },
                        },
                        h(
                          "div",
                          { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px" } },
                          h(
                            "span",
                            { style: { fontSize: "11px", color: PALETTE.inkMuted } },
                            t(`核心安全与验证原则（${publicRedlines.length} 项）`, `Core Safety & Verification Principles (${publicRedlines.length})`)
                          ),
                          h(
                            "button",
                            {
                              type: "button",
                              onClick: () => setShowConstitution(v => !v),
                              style: {
                                background: "transparent",
                                border: `1px solid ${PALETTE.border}`,
                                borderRadius: "4px",
                                padding: "2px 8px",
                                color: PALETTE.inkSecondary,
                                fontFamily: SANS,
                                fontSize: "10.5px",
                                cursor: "pointer",
                              },
                            },
                            showConstitution ? t("收起条款", "Hide") : t("查看宪章条款", "Inspect Constitution")
                          )
                        ),
                        showConstitution &&
                          h(
                            "div",
                            { style: { display: "flex", flexDirection: "column", gap: "5px" } },
                            ...publicRedlines.map((r, i) =>
                              h(
                                "div",
                                {
                                  key: `${r.title}-${i}`,
                                  style: {
                                    background: PALETTE.well,
                                    border: `1px solid ${PALETTE.borderSoft}`,
                                    borderRadius: "6px",
                                    padding: "7px 9px",
                                    fontSize: "11.5px",
                                    lineHeight: 1.4,
                                    color: PALETTE.inkSecondary,
                                  },
                                },
                                h("strong", { style: { color: PALETTE.ink, fontWeight: 600 } }, r.title),
                                r.summary ? `: ${r.summary}` : ""
                              )
                            ),
                            soul && soul.m0Digest &&
                              h(
                                "div",
                                { style: { fontFamily: MONO, fontSize: "10px", color: PALETTE.inkMuted, paddingTop: "2px" } },
                                `${t("宪章指纹", "Digest")}: ${soul.m0Digest}`
                              )
                          )
                      )
                  ),

                  // Safety Interlocks & Budget Caps
                  h(
                    SectionCard,
                    {
                      eyebrow: t("安全包络与预算", "SAFETY & BUDGET"),
                      title: t("硬件联锁与支出上限", "Safety Interlocks & Budget Caps"),
                      compact,
                      accentBorder: estopActive || watchdog.escalated ? PALETTE.redBorder : undefined,
                      right: h(Pill, {
                        text: estopActive ? t("急停已锁定", "E-STOP LATCHED") : t("护栏运行中", "GUARDS ACTIVE"),
                        color: estopActive ? PALETTE.red : PALETTE.green,
                        bg: estopActive ? PALETTE.redBg : PALETTE.greenBg,
                        border: estopActive ? PALETTE.redBorder : PALETTE.greenBorder,
                      }),
                    },
                    h(
                      "div",
                      {
                        style: {
                          display: "grid",
                          gridTemplateColumns: compact ? "1fr" : "repeat(2, minmax(0, 1fr))",
                          gap: "8px",
                        },
                      },
                      h(InterlockTile, {
                        compact,
                        label: t("急停状态", "E-STOP STATE"),
                        value: estopActive ? t("已激活 · 停机", "ACTIVE · HALTED") : t("待命 · 就绪", "STANDBY · READY"),
                        detail: safety && safety.requireHumanForPhysicalActuation
                          ? t("物理动作需创始人确认", "Owner approval gates actuation")
                          : t("安全护栏运行中", "Safety guards active"),
                        statusColor: estopActive ? PALETTE.red : PALETTE.green,
                        statusBg: estopActive ? PALETTE.redBg : PALETTE.greenBg,
                        statusBorder: estopActive ? PALETTE.redBorder : PALETTE.borderSoft,
                      }),
                      h(InterlockTile, {
                        compact,
                        label: t("执行策略", "ACTUATION POLICY"),
                        value: policy === "read_only" ? t("只读 (READ_ONLY)", "READ_ONLY") : policy.toUpperCase(),
                        detail: safety
                          ? `${safety.fabricatorModel}${safety.nozzleMm ? ` · ${safety.nozzleMm}mm` : ""} · ${safety.connectionMode}`
                          : t("待命", "Standby"),
                        statusColor: policy === "read_only" ? PALETTE.orangeGlow : PALETTE.amber,
                        statusBg: policy === "read_only" ? PALETTE.orangeBg : PALETTE.amberBg,
                        statusBorder: PALETTE.borderSoft,
                      }),
                      h(InterlockTile, {
                        compact,
                        label: t("预算上限", "BUDGET CAP"),
                        value: `${formatCurrency(budget.dailySpent, budget.currency)} / ${formatCurrency(budget.dailyLimit, budget.currency)}`,
                        detail: `${t("单笔上限", "1-TX CAP")} ${formatCurrency(budget.singleTxLimit, budget.currency)} · ${budget.accountBound ? t("已绑账户", "BOUND") : t("受保护", "GUARDED")}`,
                        statusColor: budget.accountBound ? PALETTE.amber : PALETTE.green,
                        statusBg: budget.accountBound ? PALETTE.amberBg : PALETTE.greenBg,
                        statusBorder: PALETTE.borderSoft,
                      }),
                      h(InterlockTile, {
                        compact,
                        label: t("温度上限", "THERMAL CAPS"),
                        value: `${t("喷头", "NOZ")} ≤${nozzleCap} · ${t("热床", "BED")} ≤${bedCap}`,
                        detail: obsTemps,
                        statusColor: safety && safety.telemetryVerified ? PALETTE.green : PALETTE.inkSecondary,
                        statusBg: safety && safety.telemetryVerified ? PALETTE.greenBg : "rgba(244,241,234,0.05)",
                        statusBorder: PALETTE.borderSoft,
                      })
                    ),
                    h(
                      "div",
                      {
                        style: {
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: "8px",
                          flexWrap: "wrap",
                          paddingTop: "6px",
                          borderTop: `1px solid ${PALETTE.borderSoft}`,
                          fontFamily: MONO,
                          fontSize: "10.5px",
                          color: watchdog.escalated ? PALETTE.red : PALETTE.inkMuted,
                        },
                      },
                      h(
                        "span",
                        null,
                        watchdog.escalated
                          ? t("看门狗：异常停滞 · 需人工介入", "WATCHDOG: ESCALATED · AUDIT NEEDED")
                          : t(`看门狗：正常 · 失败 ${watchdog.consecutiveFailures} · 停滞 ${watchdog.stagnantSteps}`, `WATCHDOG: OK · FAILURES ${watchdog.consecutiveFailures} · STAGNANT ${watchdog.stagnantSteps}`)
                      ),
                      h(
                        "span",
                        null,
                        safety && safety.hardwareBuilt ? t("硬件已实证", "HARDWARE VERIFIED") : t("设计与仿真阶段", "DESIGN & SIM")
                      )
                    )
                  ),

                  // Active Proven Memory M2 ledger
                  h(MemoryLedgerSection, {
                    provenMemory,
                    lastSyncMs: snap.lastSyncMs,
                    compact,
                  }),

                  // Edge UNS & Fab Adapters audit subpanel
                  h(EdgeAuditSubpanel, { compact }),

                  // Pulse Diagnostics
                  h(
                    "div",
                    { "data-rwc-section": "kernel-pulse-details" },
                    h(PulseDirectiveBanner, {
                      pulse,
                      compact,
                      refreshing: snap.refreshing,
                      phase: snap.phase,
                      onRefresh: () => {
                        void statusStore.refresh();
                      },
                    })
                  )
                )
              )
            ),

          // VIEW C: Tier 1 Viewer (Strict Read-Only Public Overview)
          !canOperate &&
            h(
              SectionCard,
              {
                eyebrow: t("公开概览", "PUBLIC OVERVIEW"),
                title: t("只读运行状态", "Read-Only Status"),
                compact,
                right: h(Pill, {
                  text: t("只读访客", "VIEWER"),
                  color: PALETTE.inkSecondary,
                  bg: PALETTE.well,
                  border: PALETTE.border,
                }),
              },
              h(
                "div",
                {
                  style: {
                    display: "grid",
                    gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                    gap: "8px",
                  },
                },
                h(InterlockTile, {
                  compact,
                  label: t("安全状态", "SAFETY"),
                  value: estopActive ? t("急停已激活", "E-STOP ACTIVE") : t("护栏运行中", "GUARDS ACTIVE"),
                  detail: t("硬件操作受权限保护", "Actuation access restricted"),
                  statusColor: estopActive ? PALETTE.red : PALETTE.green,
                  statusBg: estopActive ? PALETTE.redBg : PALETTE.greenBg,
                  statusBorder: PALETTE.borderSoft,
                }),
                h(InterlockTile, {
                  compact,
                  label: t("工单统计", "WORK ORDERS"),
                  value: workOrders ? t(`${workOrders.activeCount} 进行中`, `${workOrders.activeCount} ACTIVE`) : "0",
                  detail: workOrders ? t(`共 ${workOrders.total} 项（详情已脱敏）`, `${workOrders.total} total (details hidden)`) : "",
                  statusColor: awaitingCount > 0 ? PALETTE.amber : PALETTE.green,
                  statusBg: awaitingCount > 0 ? PALETTE.amberBg : PALETTE.greenBg,
                  statusBorder: PALETTE.borderSoft,
                })
              ),
              goals && goals.items && goals.items.length > 0 &&
                h(
                  "div",
                  { style: { display: "flex", flexDirection: "column", gap: "7px", paddingTop: "4px" } },
                  h(
                    "div",
                    {
                      style: {
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        fontFamily: MONO,
                        fontSize: "10px",
                        color: PALETTE.inkMuted,
                      },
                    },
                    h("span", null, t("项目阶段进度", "MILESTONES")),
                    h("span", null, `${goals.completed}/${goals.total}`)
                  ),
                  ...goals.items.map(goal => h(GoalRow, { key: goal.id, goal, compact }))
                ),
              h(
                "div",
                {
                  style: {
                    fontSize: "11px",
                    lineHeight: 1.5,
                    color: PALETTE.inkMuted,
                    paddingTop: "6px",
                    borderTop: `1px solid ${PALETTE.borderSoft}`,
                  },
                },
                t(
                  "当前为只读访客视图：打印机控制、腔内摄像头、工单详情、预算与内核审计数据已由服务端屏蔽。",
                  "Read-only viewer mode: printer controls, chamber camera, work-order details, budget, and kernel audit data are withheld server-side."
                )
              )
            )
        ),
        canOperate &&
          h(True3dPhysicalInspectorModal, {
            open: true3dModal.open,
            initialPartId: true3dModal.partId,
            onClose: closeTrue3dInspector,
          })
      );
    }

    function RwcControlMainPage() {
      const { t } = useRwcI18n();
      react.useEffect(() => {
        if (typeof document !== "undefined") {
          document.title = t("RWC — 控制台", "RWC — Control");
        }
      }, [t]);
      return h(RwcControlSurface, { mode: "full" });
    }

    function RwcControlSidebarTab({ useTabInfo }) {
      const info = typeof useTabInfo === "function" ? useTabInfo() : null;
      const tabActions = info && info.tab ? info.tab.actions : null;

      react.useEffect(() => {
        if (!tabActions || typeof tabActions.bindCommands !== "function") return undefined;
        return tabActions.bindCommands({
          refresh: () => {
            void statusStore.refresh();
          },
        });
      }, [tabActions]);

      return h(RwcControlSurface, { mode: "compact" });
    }

    function RwcTabTitle({ useTabInfo }) {
      const { t } = useRwcI18n();
      const info = typeof useTabInfo === "function" ? useTabInfo() : null;
      const label = (info && info.tab && info.tab.title) || t("RWC 控制台", "RWC Control");

      return h(
        react.Fragment,
        null,
        h(RwcEmblem, { size: 15 }),
        h("span", { style: { marginLeft: "6px" } }, label)
      );
    }

    let selectMainPanel = null;
    let openRightTabForSession = null;

    function RwcHeaderUtilityButton({ sessionId }) {
      const { t } = useRwcI18n();
      const snap = useRwcStatus();
      const tone = computeAlertTone(snap.data);
      const pillText = tone.level === "critical" || tone.level === "attention"
        ? `RWC · ${tone.tag}`
        : "RWC";

      return h(
        "button",
        {
          type: "button",
          "aria-label": t("在右侧栏打开 RWC 控制台", "Open RWC Control panel in right sidebar"),
          title: t("打开 RWC 控制台", "Open RWC Control panel"),
          onClick: () => {
            if (openRightTabForSession) {
              openRightTabForSession(sessionId);
            } else if (selectMainPanel) {
              selectMainPanel(RWC_PANEL_ID);
            }
          },
          style: {
            display: "inline-flex",
            alignItems: "center",
            gap: "6px",
            height: "28px",
            padding: "0 9px",
            borderRadius: "7px",
            border: `1px solid ${tone.level === "critical" ? PALETTE.redBorder : PALETTE.orangeBorder}`,
            background: "rgba(18, 21, 24, 0.85)",
            color: PALETTE.ink,
            fontFamily: MONO,
            fontSize: "10.5px",
            fontWeight: 700,
            letterSpacing: "0.06em",
            cursor: "pointer",
            whiteSpace: "nowrap",
          },
        },
        h("span", {
          "aria-hidden": "true",
          style: {
            width: "7px",
            height: "7px",
            borderRadius: "50%",
            background: tone.color,
            boxShadow: tone.level === "idle" ? "none" : `0 0 6px ${tone.color}`,
            flexShrink: 0,
          },
        }),
        h("span", null, pillText)
      );
    }

    function RwcHeroFrame({ hero, children }) {
      const { t } = useRwcI18n();
      const snap = useRwcStatus();
      const isoChars = useIsoCharacters();
      const [backdropFailed, setBackdropFailed] = react.useState(false);
      react.useEffect(() => {
        installRwcChromeMetadata();
      }, []);

      const data = snap.data;
      const tone = computeAlertTone(data);
      const awaitingCount = data && data.workOrders ? Number(data.workOrders.awaitingMetrologyCount || 0) : 0;
      const heroStage = data ? computeAutoAiStage(data) : 3;
      const heroMood = data && data.safety && data.safety.estopActive ? "alert" : "idle";
      const heroStatusText = data && data.safety && data.safety.estopActive
        ? t("急停已激活 · 点击查看", "E-STOP Active · Open Control")
        : awaitingCount > 0
          ? t(`${awaitingCount} 项待验收 · 打开控制台`, `${awaitingCount} Ready for Check · Open Control`)
          : data && data.runtime && data.runtime.initialized
            ? t("硬件就绪 · 安全护栏运行中", "Hardware Ready · Guards Active")
            : t("打开 RWC 控制台", "Open RWC Control");

      return h(
        "div",
        { "data-rwc-hero": hero ? "true" : undefined, style: { display: "contents" } },
        hero &&
          h(
            "div",
            {
              "aria-hidden": "true",
              style: {
                position: "absolute",
                inset: 0,
                zIndex: -1,
                pointerEvents: "none",
                overflow: "hidden",
                backgroundColor: PALETTE.canvas,
                backgroundImage:
                  "radial-gradient(circle at 50% 34%, rgba(255, 84, 22, 0.14), transparent 52%), linear-gradient(to right, rgba(255,255,255,0.03) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.03) 1px, transparent 1px)",
                backgroundSize: "100% 100%, 28px 28px, 28px 28px",
              },
            },
            !backdropFailed &&
              h("img", {
                src: RWC_ASSET_BACKDROP_ROUTE,
                alt: "",
                draggable: false,
                "data-rwc-asset": "backdrop",
                onError: () => setBackdropFailed(true),
                style: {
                  position: "absolute",
                  inset: 0,
                  width: "100%",
                  height: "100%",
                  objectFit: "cover",
                  objectPosition: "center center",
                  opacity: 0.9,
                  display: "block",
                },
              }),
            h("div", {
              className: "rwc-hero-iso-floor",
              "aria-hidden": "true",
            }),
            // Tasteful low-opacity 2.5D Claw-Bot + miniature builders framing the lower edges
            isoChars &&
              h(
                "div",
                {
                  "aria-hidden": "true",
                  "data-rwc-hero-iso-right": "true",
                  style: {
                    position: "absolute",
                    right: "22px",
                    bottom: "14px",
                    opacity: 0.44,
                    pointerEvents: "none",
                    filter: "drop-shadow(0 8px 22px rgba(0, 0, 0, 0.6))",
                  },
                },
                isoChars.renderHeroWorkshopVignette(h, {
                  stage: heroStage,
                  mood: heroMood,
                  width: "248",
                  height: "165",
                  style: { display: "block", overflow: "visible", pointerEvents: "none" },
                })
              ),
            isoChars &&
              h(
                "div",
                {
                  "aria-hidden": "true",
                  "data-rwc-hero-iso-left": "true",
                  style: {
                    position: "absolute",
                    left: "24px",
                    bottom: "14px",
                    opacity: 0.34,
                    pointerEvents: "none",
                  },
                },
                (() => {
                  const leftProj = isoChars.createIsoProjector(96, 86, 18);
                  return h(
                    "svg",
                    {
                      viewBox: "0 0 190 124",
                      width: "178",
                      height: "116",
                      "aria-hidden": "true",
                      style: { display: "block", overflow: "visible", pointerEvents: "none" },
                    },
                    isoChars.renderBuilderCharacter(h, leftProj, {
                      id: "machinist",
                      x: -1.1,
                      y: 0.8,
                      z: 0,
                      facing: "se",
                      mode: "working",
                      scale: 0.88,
                    }),
                    isoChars.renderBuilderCharacter(h, leftProj, {
                      id: "courier_metro",
                      x: 1.5,
                      y: 0.6,
                      z: 0,
                      facing: "sw",
                      mode: "carrying",
                      carrying: "crate",
                      scale: 0.86,
                    })
                  );
                })()
              ),
            h("div", {
              style: {
                position: "absolute",
                inset: 0,
                background:
                  "radial-gradient(ellipse 68% 58% at 50% 48%, rgba(14, 17, 20, 0.62) 0%, rgba(14, 17, 20, 0.34) 64%, rgba(14, 17, 20, 0.72) 100%)",
              },
            })
          ),
        hero &&
          h(
            "button",
            {
              type: "button",
              "aria-label": t("打开 RWC 控制台", "Open RWC Control"),
              title: t("打开 RWC 控制台", "Open RWC Control"),
              onClick: () => {
                if (selectMainPanel) selectMainPanel(RWC_PANEL_ID);
              },
              style: {
                position: "absolute",
                top: "18px",
                left: "50%",
                transform: "translateX(-50%)",
                zIndex: 2,
                display: "inline-flex",
                alignItems: "center",
                gap: "10px",
                padding: "6px 14px",
                borderRadius: "999px",
                border: `1px solid ${tone.level === "critical" ? PALETTE.redBorder : PALETTE.orangeBorder}`,
                background: "rgba(14, 17, 20, 0.86)",
                boxShadow: "0 6px 20px rgba(0, 0, 0, 0.38)",
                backdropFilter: "blur(8px)",
                fontSize: "11px",
                fontFamily: MONO,
                letterSpacing: "0.06em",
                color: "rgba(244, 241, 234, 0.92)",
                whiteSpace: "nowrap",
                maxWidth: "calc(100% - 32px)",
                overflow: "hidden",
                textOverflow: "ellipsis",
                cursor: "pointer",
              },
            },
            h("span", {
              "aria-hidden": "true",
              style: {
                width: "7px",
                height: "7px",
                borderRadius: "50%",
                background: tone.color,
                boxShadow: tone.level === "idle" ? "none" : `0 0 8px ${tone.color}`,
              },
            }),
            h("span", { style: { fontWeight: 700 } }, "RWC"),
            h("span", { style: { opacity: 0.35 } }, "·"),
            h(
              "span",
              {
                style: {
                  fontFamily: SANS,
                  color: tone.level === "critical"
                    ? PALETTE.red
                    : tone.level === "attention"
                      ? PALETTE.amber
                      : "rgba(244, 241, 234, 0.88)",
                },
              },
              heroStatusText
            )
          ),
        children
      );
    }

    function installRwcChromeMetadata() {
      if (typeof document === "undefined") return;
      document.title = "RWC";
      const head = document.head;
      if (!head) return;
      const faviconHref = "/favicon.svg?v=rwc";
      const iconLinks = head.querySelectorAll('link[rel="icon"], link[rel="shortcut icon"], link[rel="apple-touch-icon"]');
      if (iconLinks.length > 0) {
        for (const el of iconLinks) {
          el.setAttribute("href", faviconHref);
          if (el.getAttribute("rel") !== "apple-touch-icon") {
            el.setAttribute("type", "image/svg+xml");
          }
          el.removeAttribute("media");
        }
      } else {
        const link = document.createElement("link");
        link.setAttribute("rel", "icon");
        link.setAttribute("type", "image/svg+xml");
        link.setAttribute("href", faviconHref);
        head.appendChild(link);
      }
      const appTitleMeta = head.querySelector('meta[name="apple-mobile-web-app-title"]');
      if (appTitleMeta) {
        appTitleMeta.setAttribute("content", "RWC");
      }
    }

    function rewriteRwcBrandCopy(ns, lang, dict) {
      if (!dict || typeof dict !== "object") return dict;
      let changed = false;
      const next = Object.assign({}, dict);
      const isZh = String(lang || "").toLowerCase().startsWith("zh");
      const isEn = String(lang || "").toLowerCase().startsWith("en");

      if (ns === "conversation") {
        if (typeof next["hero.headline"] === "string") {
          next["hero.headline"] = isZh ? "物理世界构建" : "Build Physical Systems";
          changed = true;
        }
        if (typeof next["hero.preview"] === "string") {
          next["hero.preview"] = "RWC";
          changed = true;
        }
      }

      for (const key of Object.keys(next)) {
        const val = next[key];
        if (typeof val !== "string") continue;
        // Preserve explicit BYOK provider option labels (e.g. DeepSeek API / DeepSeek Account).
        if (key.startsWith("provider.") || key.includes("deepseekOfficial") || key.includes("deepseekAccount")) {
          continue;
        }
        let updated = val
          .replace(/DeepSeek Harness/gi, "RWC")
          .replace(/powered by dsh/gi, "powered by RWC")
          .replace(/\bDSH\b/g, "RWC")
          .replace(/探索未至之境/g, isZh ? "物理世界构建" : "Build Physical Systems");
        if (isEn && key === "hero.preview") {
          updated = "RWC";
        }
        if (updated !== val) {
          next[key] = updated;
          changed = true;
        }
      }
      return changed ? next : dict;
    }

    const inject = [`slots`];

    function apply(ctx) {
      installRwcChromeMetadata();
      ensureIsoCharactersLoaded();

      // Rebrand upstream locale dictionaries cleanly and bind RWC Control i18n reactively to Harness active language.
      ctx.inject([`locale`], localeCtx => {
        localeCtx.effect(() => {
          const locale = localeCtx.locale;
          const syncActive = () => {
            try {
              const snap = locale && typeof locale.getLocale === "function" ? locale.getLocale() : null;
              if (snap && snap.active) {
                rwcLocaleStore.set(snap.active);
              } else if (typeof document !== "undefined" && document.documentElement && document.documentElement.lang) {
                rwcLocaleStore.set(document.documentElement.lang);
              }
            } catch {}
          };
          syncActive();
          const offEvent = typeof localeCtx.on === "function"
            ? localeCtx.on("locale/change", snap => {
                if (snap && snap.active) rwcLocaleStore.set(snap.active);
              })
            : null;
          const offSub = locale && typeof locale.subscribe === "function"
            ? locale.subscribe(syncActive)
            : null;
          let mo = null;
          if (typeof MutationObserver === "function" && typeof document !== "undefined" && document.documentElement) {
            mo = new MutationObserver(() => {
              if (document.documentElement.lang) rwcLocaleStore.set(document.documentElement.lang);
            });
            mo.observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
          }
          return () => {
            if (typeof offEvent === "function") offEvent();
            if (typeof offSub === "function") offSub();
            if (mo) mo.disconnect();
          };
        }, `rwc: reactive locale sync`);

        localeCtx.effect(() => {
          const locale = localeCtx.locale;
          if (!locale || !(locale.dicts instanceof Map)) return;
          const originals = [];

          const patchAllLoaded = () => {
            let anyPatched = false;
            for (const [ns, langMap] of locale.dicts.entries()) {
              if (!(langMap instanceof Map)) continue;
              for (const [lang, dict] of langMap.entries()) {
                const patched = rewriteRwcBrandCopy(ns, lang, dict);
                if (patched !== dict) {
                  originals.push([langMap, lang, dict]);
                  langMap.set(lang, patched);
                  anyPatched = true;
                }
              }
            }
            if (anyPatched && typeof locale.publish === "function" && locale.snapshot) {
              try {
                locale.publish(locale.snapshot.active, false);
              } catch {
                // Ignore refresh failures during early mount
              }
            }
          };

          patchAllLoaded();

          const origRegister = typeof locale.register === "function" ? locale.register.bind(locale) : null;
          if (origRegister) {
            locale.register = (ns, localeOrDicts, dict) => {
              if (typeof localeOrDicts === "string") {
                return origRegister(ns, localeOrDicts, rewriteRwcBrandCopy(ns, localeOrDicts, dict));
              }
              if (localeOrDicts && typeof localeOrDicts === "object") {
                const wrapped = {};
                for (const [lang, entries] of Object.entries(localeOrDicts)) {
                  wrapped[lang] = rewriteRwcBrandCopy(ns, lang, entries);
                }
                return origRegister(ns, wrapped);
              }
              return origRegister(ns, localeOrDicts, dict);
            };
          }

          return () => {
            if (origRegister) {
              locale.register = origRegister;
            }
            for (const [langMap, lang, prevDict] of originals) {
              langMap.set(lang, prevDict);
            }
            if (typeof locale.publish === "function" && locale.snapshot) {
              try {
                locale.publish(locale.snapshot.active, false);
              } catch {
                // Ignore teardown failures
              }
            }
          };
        }, `rwc: locale brand takeover`);
      });

      // Brand & Hero takeover slots
      ctx.slots.inject(`conversation.hero.frame`, () =>
        ctx.slots.register({ name: `conversation.hero.frame`, id: `rwc-hero-frame` }, RwcHeroFrame)
      );
      ctx.slots.inject(`conversation.hero.brand.mark`, () =>
        ctx.slots.register({ name: `conversation.hero.brand.mark`, id: `rwc-hero-mark` }, RwcHeroMark)
      );
      ctx.slots.inject(`sidebar.brand.mark`, () =>
        ctx.slots.inject(`sidebar.brand.name`, function* () {
          yield ctx.slots.register({ name: `sidebar.brand.mark`, id: `rwc-sidebar-mark` }, RwcEmblem);
          yield ctx.slots.register({ name: `sidebar.brand.name`, id: `rwc-sidebar-name` }, RwcSidebarName);
        })
      );

      // Left-sidebar global navigation entry + live trailing indicator + full main panel
      ctx.slots.inject(`main`, () =>
        ctx.slots.register({ name: `main`, key: RWC_PANEL_ID }, RwcControlMainPage)
      );
      ctx.slots.inject(`sidebar.panellist`, () =>
        ctx.slots.register(
          { name: `sidebar.panellist`, id: RWC_PANEL_ID, order: -10, label: () => rwcT(`RWC 控制台`, `RWC Control`) },
          RwcNavIcon
        )
      );
      ctx.slots.inject(`sidebar.panellist.trailing`, () =>
        ctx.slots.register(
          { name: `sidebar.panellist.trailing`, id: RWC_PANEL_ID },
          RwcNavTrailing
        )
      );

      // Optional layout navigation controller (for hero telemetry pill click)
      ctx.inject([`layout`], layoutCtx => {
        layoutCtx.effect(() => {
          selectMainPanel = id => {
            try {
              layoutCtx.layout.selectPanel(id);
            } catch {
              // Ignore if panel is unavailable
            }
          };
          return () => {
            selectMainPanel = null;
          };
        }, `rwc: layout navigation hook`);
      });

      // Optional right-sidebar dockable tab (side-by-side with active conversation)
      ctx.inject([`sidebarRightTabs`], tabsCtx => {
        tabsCtx.effect(
          () =>
            tabsCtx.sidebarRightTabs.register({
              id: RWC_TAB_ID,
              kind: RWC_TAB_KIND,
              priority: `extension`,
              title: () => rwcT(`RWC 控制台`, `RWC Control`),
              guide: [
                {
                  id: RWC_PANEL_ID,
                  order: 5,
                  title: () => rwcT(`RWC 控制台`, `RWC Control`),
                  description: () => rwcT(`设备监控、腔内画面、工单验收与内核审计`, `Device monitor, chamber vision, work orders & audit`),
                  icon: RwcEmblem,
                },
              ],
            }),
          `rwc: sidebar-right tab definition`
        );
        tabsCtx.slots.inject(`sidebar.right.pane.tab`, () =>
          tabsCtx.slots.register(
            { name: `sidebar.right.pane.tab`, key: RWC_TAB_ID },
            RwcControlSidebarTab
          )
        );
        tabsCtx.slots.inject(`sidebar.right.pane.tab.title`, () =>
          tabsCtx.slots.register(
            { name: `sidebar.right.pane.tab.title`, key: RWC_TAB_ID },
            RwcTabTitle
          )
        );
      });

      // Optional session-header utility chip to open the right-sidebar tab in one click
      ctx.inject([`sidebarRight`], rightCtx => {
        rightCtx.effect(() => {
          openRightTabForSession = sessionId => {
            try {
              if (sessionId && typeof rightCtx.sidebarRight.openTabIn === "function") {
                rightCtx.sidebarRight.openTabIn(sessionId, RWC_TAB_KIND);
              } else {
                rightCtx.sidebarRight.openTab(RWC_TAB_KIND);
              }
            } catch {
              if (selectMainPanel) selectMainPanel(RWC_PANEL_ID);
            }
          };
          return () => {
            openRightTabForSession = null;
          };
        }, `rwc: sidebar-right opener`);

        rightCtx.slots.inject(`conversation.session.header.utilities`, () =>
          rightCtx.slots.register(
            { name: `conversation.session.header.utilities`, id: `rwc-control-toggle`, order: -12 },
            RwcHeaderUtilityButton
          )
        );
      });
    }

    exports.apply = apply;
    exports.inject = inject;
    return module.exports;
  },
  meta: () => ({
    stylesheets: {
      "rwc-brand-overrides.css": {
        text: () => `
:root,
body,
body[data-ds-dark-theme],
body[data-ds-light-theme],
[data-theme="dark"],
[data-theme="light"] {
  --dsw-static-deepseek-400: #FF6B35 !important;
  --dsw-static-deepseek-450: #FF5416 !important;
  --dsw-static-deepseek-500: #E5480F !important;
  --dsw-static-deepseek-550: #CC3D0A !important;
  --dsw-alias-brand-primary-new-colorprimary-new-color: #FF5416 !important;
  --dsw-alias-button-info-fill: #FF5416 !important;
  --dsw-alias-button-info-hover: #FF6B35 !important;
  --dsw-alias-state-business-primary: #FF5416 !important;
  --dsw-alias-state-business-tertiary: rgba(255, 84, 22, 0.16) !important;
  --dsw-alias-label-primary-bluish: #FF6B35 !important;
  --dsw-alias-link: #FF6B35 !important;
}
[data-rwc-hero="true"] h1,
[data-rwc-hero="true"] h2,
[data-rwc-hero="true"] [class*="headline"],
[data-rwc-hero="true"] [class*="Headline"],
[data-rwc-hero="true"] [class*="hero"] {
  --dsw-alias-label-primary: #F4F1EA !important;
  --dsw-alias-label-secondary: #B8BEC8 !important;
  color: #F4F1EA !important;
}

/* ---- RWC 2.5D Isometric Depth & Tactile Hardware Motion System ---- */
.rwc-iso-card {
  box-shadow:
    inset 0 1px 0 rgba(244, 241, 234, 0.07),
    0 4px 0 #080A0D,
    0 12px 26px rgba(0, 0, 0, 0.38);
  transition: transform 240ms cubic-bezier(0.16, 1, 0.3, 1), box-shadow 240ms cubic-bezier(0.16, 1, 0.3, 1), border-color 200ms ease;
}
.rwc-iso-card:hover {
  transform: translateY(-2px);
  box-shadow:
    inset 0 1px 0 rgba(244, 241, 234, 0.11),
    0 6px 0 #080A0D,
    0 18px 34px rgba(0, 0, 0, 0.48);
}

.rwc-iso-btn {
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.09),
    0 2.5px 0 rgba(6, 8, 11, 0.85);
  transition: transform 140ms cubic-bezier(0.34, 1.56, 0.64, 1), box-shadow 140ms ease, background-color 140ms ease;
}
.rwc-iso-btn:hover:not(:disabled) {
  transform: translateY(-1.5px);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.16),
    0 4px 0 rgba(6, 8, 11, 0.9),
    0 6px 14px rgba(255, 84, 22, 0.18);
}
.rwc-iso-btn:active:not(:disabled) {
  transform: translateY(1.5px);
  box-shadow:
    inset 0 1px 0 rgba(0, 0, 0, 0.25),
    0 1px 0 rgba(6, 8, 11, 0.9);
}

.rwc-iso-stage-shell {
  box-shadow:
    inset 0 1px 0 rgba(244, 241, 234, 0.08),
    inset 0 -18px 32px rgba(0, 0, 0, 0.36);
}
.rwc-iso-tilt-plane {
  transform-style: preserve-3d;
  transition: transform 280ms cubic-bezier(0.16, 1, 0.3, 1);
  will-change: transform;
}

.rwc-iso-island-rest {
  transform: translateY(0px);
  transition: transform 280ms cubic-bezier(0.34, 1.56, 0.64, 1);
}
.rwc-iso-island-hover {
  transform: translateY(-8px);
  transition: transform 260ms cubic-bezier(0.34, 1.56, 0.64, 1);
}
.rwc-iso-winner-float {
  animation: rwcIsoWinnerBob 3.2s ease-in-out infinite;
}
.rwc-iso-float {
  animation: rwcIsoFloat 4.2s ease-in-out infinite;
}
.rwc-iso-float-fast {
  animation: rwcIsoFloatSmall 2.4s ease-in-out infinite;
}
.rwc-iso-packet-fast {
  animation: rwcIsoPacketFlow 1.15s linear infinite;
}
.rwc-iso-packet-slow {
  animation: rwcIsoPacketFlow 3.4s linear infinite;
}
.rwc-iso-radar-ring {
  transform-origin: 410px 206px;
  animation: rwcIsoRadar 3.6s cubic-bezier(0.16, 1, 0.3, 1) infinite;
}
.rwc-iso-dot-pulse {
  animation: rwcIsoPulse 2.1s ease-in-out infinite;
}
.rwc-iso-gantry-active {
  animation: rwcIsoGantryPath 3.6s ease-in-out infinite;
}
.rwc-iso-gantry-idle {
  animation: rwcIsoFloatSmall 5.5s ease-in-out infinite;
}
.rwc-iso-part-glow {
  animation: rwcIsoPartPulse 2.2s ease-in-out infinite;
}
.rwc-iso-arc-break {
  animation: rwcIsoArcBreak 1.8s ease-in-out infinite;
}
.rwc-iso-row-enter {
  animation: rwcIsoRowEnter 320ms cubic-bezier(0.16, 1, 0.3, 1) both;
}

/* ---- 2.5D Articulated Mini-Builder & AI Avatar Keyframes ---- */
.rwc-iso-blink {
  animation: rwcIsoBlink 4.4s ease-in-out infinite;
}
.rwc-iso-arm-work {
  animation: rwcIsoArmWork 1.15s ease-in-out infinite;
}
.rwc-iso-arm-carry {
  animation: rwcIsoArmCarry 0.9s ease-in-out infinite;
}
.rwc-iso-step {
  animation: rwcIsoStep 0.56s ease-in-out infinite;
}
.rwc-iso-weld-spark {
  animation: rwcIsoWeldSpark 0.85s ease-in-out infinite;
}
.rwc-iso-claw-wave {
  animation: rwcIsoClawWave 2.8s ease-in-out infinite;
}
.rwc-iso-builder-fast .rwc-iso-arm-work {
  animation-duration: 0.55s;
}
.rwc-iso-builder-fast .rwc-iso-float-fast {
  animation-duration: 1.1s;
}
.rwc-iso-courier-a {
  animation: rwcIsoCourierShuttle 5.4s ease-in-out infinite;
  will-change: transform;
}
.rwc-iso-courier-b {
  animation: rwcIsoCourierShuttle 6.0s ease-in-out -1.4s infinite;
  will-change: transform;
}
.rwc-iso-courier-c {
  animation: rwcIsoCourierShuttle 5.8s ease-in-out -2.6s infinite;
  will-change: transform;
}
.rwc-iso-courier-d {
  animation: rwcIsoCourierShuttle 6.4s ease-in-out -3.8s infinite;
  will-change: transform;
}

.rwc-hero-iso-floor {
  position: absolute;
  left: -25%;
  right: -25%;
  bottom: -18%;
  height: 62%;
  background-image:
    linear-gradient(to right, rgba(255, 107, 53, 0.12) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(255, 107, 53, 0.11) 1px, transparent 1px);
  background-size: 46px 46px;
  transform: perspective(640px) rotateX(68deg);
  transform-origin: center bottom;
  mask-image: radial-gradient(ellipse 68% 72% at 50% 62%, rgba(0,0,0,0.85) 0%, transparent 82%);
  -webkit-mask-image: radial-gradient(ellipse 68% 72% at 50% 62%, rgba(0,0,0,0.85) 0%, transparent 82%);
  animation: rwcIsoFloorDrift 16s linear infinite;
  pointer-events: none;
}

@keyframes rwcIsoFloat {
  0%, 100% { translate: 0px 0px; }
  50% { translate: 0px -6px; }
}
@keyframes rwcIsoFloatSmall {
  0%, 100% { translate: 0px 0px; }
  50% { translate: 0px -3px; }
}
@keyframes rwcIsoWinnerBob {
  0%, 100% { translate: 0px -6px; }
  50% { translate: 0px -12px; }
}
@keyframes rwcIsoPacketFlow {
  from { stroke-dashoffset: 28; }
  to { stroke-dashoffset: 0; }
}
@keyframes rwcIsoRadar {
  0% { transform: scale(0.72); opacity: 0.65; }
  100% { transform: scale(1.48); opacity: 0; }
}
@keyframes rwcIsoPulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.42; }
}
@keyframes rwcIsoGantryPath {
  0%   { translate: 0px 0px; }
  25%  { translate: 11px 6.4px; }
  50%  { translate: -2px 12.5px; }
  75%  { translate: -12px 5.5px; }
  100% { translate: 0px 0px; }
}
@keyframes rwcIsoPartPulse {
  0%, 100% { filter: drop-shadow(0 0 0px rgba(255, 84, 22, 0)); }
  50% { filter: drop-shadow(0 0 8px rgba(255, 84, 22, 0.55)); }
}
@keyframes rwcIsoArcBreak {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.68; }
}
@keyframes rwcIsoRowEnter {
  from { opacity: 0; transform: translateY(7px) scale(0.985); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}
@keyframes rwcIsoFloorDrift {
  from { background-position: 0 0; }
  to { background-position: 0 46px; }
}
@keyframes rwcIsoBlink {
  0%, 92%, 100% { scale: 1 1; }
  96% { scale: 1 0.12; }
}
@keyframes rwcIsoArmWork {
  0%, 100% { rotate: 8deg; }
  50% { rotate: -16deg; }
}
@keyframes rwcIsoArmCarry {
  0%, 100% { translate: 0px 0px; }
  50% { translate: 0px -1.8px; }
}
@keyframes rwcIsoStep {
  0%, 100% { rotate: -5deg; translate: 0px 0px; }
  50% { rotate: 5deg; translate: 0px -1.6px; }
}
@keyframes rwcIsoWeldSpark {
  0%, 100% { scale: 0.45; opacity: 0.18; }
  35% { scale: 1.22; opacity: 1; }
  65% { scale: 0.78; opacity: 0.56; }
}
@keyframes rwcIsoClawWave {
  0%, 100% { rotate: 0deg; }
  35% { rotate: -9deg; }
  70% { rotate: 5deg; }
}
@keyframes rwcIsoCourierShuttle {
  0%   { translate: calc(var(--rwc-courier-dx, 24px) * -1) calc(var(--rwc-courier-dy, 12px) * -1); }
  48%  { translate: var(--rwc-courier-dx, 24px) var(--rwc-courier-dy, 12px); }
  52%  { translate: var(--rwc-courier-dx, 24px) var(--rwc-courier-dy, 12px); }
  100% { translate: calc(var(--rwc-courier-dx, 24px) * -1) calc(var(--rwc-courier-dy, 12px) * -1); }
}

@media (prefers-reduced-motion: reduce) {
  .rwc-iso-card,
  .rwc-iso-btn,
  .rwc-iso-tilt-plane,
  .rwc-iso-island-rest,
  .rwc-iso-island-hover,
  .rwc-iso-winner-float,
  .rwc-iso-float,
  .rwc-iso-float-fast,
  .rwc-iso-packet-fast,
  .rwc-iso-packet-slow,
  .rwc-iso-radar-ring,
  .rwc-iso-dot-pulse,
  .rwc-iso-gantry-active,
  .rwc-iso-gantry-idle,
  .rwc-iso-part-glow,
  .rwc-iso-arc-break,
  .rwc-iso-row-enter,
  .rwc-iso-blink,
  .rwc-iso-arm-work,
  .rwc-iso-arm-carry,
  .rwc-iso-step,
  .rwc-iso-weld-spark,
  .rwc-iso-claw-wave,
  .rwc-iso-courier-a,
  .rwc-iso-courier-b,
  .rwc-iso-courier-c,
  .rwc-iso-courier-d,
  .rwc-hero-iso-floor {
    animation: none !important;
    transition: none !important;
  }
}
`,
      },
    },
  }),
});
