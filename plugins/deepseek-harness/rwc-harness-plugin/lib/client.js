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
    const RWC_ROUTER_PROVIDERS_ROUTE = "rwc/router/providers";
    const RWC_ROUTER_ROUTE_ROUTE = "rwc/router/route";
    const RWC_ROUTER_CREDENTIALS_ROUTE = "rwc/router/credentials";
    const RWC_PRINTER_STATUS_ROUTE = "rwc/printer/status";
    const RWC_PRINTER_COMMAND_ROUTE = "rwc/printer/command";
    const RWC_PRINTER_SLICE_ROUTE = "rwc/printer/slice";
    const RWC_PRINTER_CAMERA_CONFIG_ROUTE = "rwc/printer/camera/config";
    const RWC_PRINTER_CAMERA_STREAM_ROUTE = "rwc/printer/camera/stream";
    const RWC_PRINTER_CAMERA_SNAPSHOT_ROUTE = "rwc/printer/camera/snapshot";
    const RWC_ARUCO_MAT_ROUTE = "/rwc/aruco-mat.svg";
    const RWC_ASSET_EMBLEM_ROUTE = "rwc/assets/emblem.webp";
    const RWC_ASSET_BACKDROP_ROUTE = "rwc/assets/backdrop.webp";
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

    function NativePrinterControlSection({ compact }) {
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
        h(
          "div",
          {
            style: {
              display: "grid",
              gridTemplateColumns: compact ? "repeat(2, minmax(0, 1fr))" : "repeat(4, minmax(0, 1fr))",
              gap: "8px",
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
                  ? `${t("直播中", "LIVE STREAM")} · ${camCfg.data?.target_display || "RTSPS :322"}`
                  : (camCfg.data && camCfg.data.configured
                    ? `${t("已就绪", "READY")} · ${camCfg.data.target_display || t("已配置", "CONFIGURED")}`
                    : t("未配置 · 需填入 P2S 局域网 IP 与访问码", "UNCONFIGURED · NEED P2S LAN IP + ACCESS CODE")))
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
        !liveConnected &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10px",
                color: PALETTE.inkMuted,
                background: PALETTE.well,
                border: `1px solid ${PALETTE.borderSoft}`,
                borderRadius: "6px",
                padding: "7px 10px",
                lineHeight: 1.5,
              },
            },
            "Native setup: run `python3 software/organ-loop/bambu_cloud_login.py --region cn` for cross-LAN Bambu Cloud TLS MQTT, or configure `~/.rwc-printer.env` for LAN+Dev Mode."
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
        labelZh: "路由比价：Node-0 PCB+SMT (5片)",
        labelEn: "Route: Node-0 PCB+SMT (5pcs)",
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
        labelZh: "路由比价：Node-0 外壳 (FDM)",
        labelEn: "Route: Node-0 Shell (FDM)",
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
        labelZh: "路由比价：6061 铝合金 CNC",
        labelEn: "Route: 6061 Aluminum CNC",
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
        labelZh: "路由比价：Node-0 芯片 BOM",
        labelEn: "Route: Node-0 IC BOM",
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

    function EdgeAndFabWorkbenchSection({ compact }) {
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
      const [routerCredInputs, setRouterCredInputs] = react.useState({});
      const [routerCredStatus, setRouterCredStatus] = react.useState({ live_providers_configured: 0, providers: {} });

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
      }, []);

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

      const edgeConfigured = Boolean(edgeState.data && edgeState.data.configured);
      const edgeSnap = edgeConfigured && edgeState.data.edge ? edgeState.data.edge : null;

      return h(
        SectionCard,
        {
          eyebrow: t("REALWORLD ROUTER · 15 家全球硬件服务商", "REALWORLD ROUTER · 15 HARDWARE PROVIDERS"),
          title: t("RealWorld Router 制造路由与边缘中继", "RealWorld Router & Edge UNS Workbench"),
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
              t("打印 A4 标定垫", "PRINT A4 MAT")
            ),
            h(
              "button",
              {
                type: "button",
                onClick: loadEdgeAndAdapters,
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
              edgeState.loading ? t("同步中...", "SYNCING...") : t("刷新", "REFRESH")
            )
          ),
        },
        // Cross-LAN rwc-edge UNS strip
        h(
          "div",
          {
            "data-rwc-edge-strip": "true",
            style: {
              background: PALETTE.well,
              border: `1px solid ${edgeConfigured ? (edgeSnap && edgeSnap.any_stale ? PALETTE.amberBorder : PALETTE.greenBorder) : PALETTE.borderSoft}`,
              borderRadius: "8px",
              padding: "9px 11px",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "8px",
              flexWrap: "wrap",
            },
          },
          h(
            "div",
            { style: { display: "flex", flexDirection: "column", gap: "3px", minWidth: 0 } },
            h(
              "span",
              { style: { fontFamily: MONO, fontSize: "9.5px", color: PALETTE.inkMuted, letterSpacing: "0.09em" } },
              t("RWC-EDGE 边缘中继", "RWC-EDGE UNS RELAY")
            ),
            h(
              "span",
              { style: { fontFamily: MONO, fontSize: "11px", color: PALETTE.ink, fontWeight: 600, overflowWrap: "anywhere" } },
              edgeSnap
                ? `${edgeSnap.prefix} · ${edgeSnap.topic_count} TOPICS · DEVICES: ${(edgeSnap.devices || []).join(", ") || "NONE"}`
                : edgeState.error
                  ? `${t("边缘节点异常", "EDGE ERROR")}: ${edgeState.error}`
                  : t("待命 · 配置 RWC_EDGE_URL + RWC_EDGE_TOKEN 可开启跨网遥测中继", "STANDBY · SET RWC_EDGE_URL + RWC_EDGE_TOKEN FOR CROSS-LAN PRINTER TELEMETRY")
            )
          ),
          h(Pill, {
            text: edgeSnap ? (edgeSnap.any_stale ? t("遥测超时", "STALE TTL") : t("在线 UNS", "LIVE UNS")) : t("本地 / 待命", "LOCAL / STANDBY"),
            color: edgeSnap ? (edgeSnap.any_stale ? PALETTE.amber : PALETTE.green) : PALETTE.inkSecondary,
            bg: edgeSnap ? (edgeSnap.any_stale ? PALETTE.amberBg : PALETTE.greenBg) : PALETTE.surface,
            border: edgeSnap ? (edgeSnap.any_stale ? PALETTE.amberBorder : PALETTE.greenBorder) : PALETTE.border,
          })
        ),

        // RealWorld Router 15-provider multi-vendor comparison & smart routing engine
        routerProviders.length > 0 &&
          h(
            "div",
            {
              "data-rwc-router-panel": "true",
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
            h(
              "div",
              { style: { display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" } },
              h(
                "span",
                { style: { fontFamily: SANS, fontSize: "12px", fontWeight: 700, color: PALETTE.ink } },
                t(
                  `RealWorld Router · 已接入 ${routerProviders.length} 家硬件服务商（实时 Key: ${routerCredStatus.live_providers_configured || 0}/8）`,
                  `RealWorld Router · ${routerProviders.length} Providers (${routerCredStatus.live_providers_configured || 0}/8 Live API Keys)`
                )
              ),
              h(
                "div",
                { style: { display: "inline-flex", gap: "4px", flexWrap: "wrap" } },
                ...[
                  ["balanced", t("综合最优", "Balanced")],
                  ["cheapest", t("最低总价", "Cheapest")],
                  ["fastest", t("最快交付", "Fastest")],
                  ["local_first", t("本地优先", "Local First")],
                ].map(([sKey, sLbl]) =>
                  h(
                    "button",
                    {
                      key: sKey,
                      type: "button",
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
            h(
              "div",
              { style: { display: "flex", flexWrap: "wrap", gap: "5px" } },
              ...routerProviders.map(p =>
                h(Pill, {
                  key: p.id,
                  text: `${p.id} · ${p.region}${p.live_ready ? " ●" : ""}`,
                  color: p.live_ready ? PALETTE.green : PALETTE.inkSecondary,
                  bg: p.live_ready ? PALETTE.greenBg : PALETTE.surface,
                  border: p.live_ready ? PALETTE.greenBorder : PALETTE.borderSoft,
                })
              )
            ),
            h(
              "div",
              { style: { display: "flex", flexWrap: "wrap", gap: "6px" } },
              ...ROUTER_JOB_PRESETS.map(preset =>
                h(
                  "button",
                  {
                    key: preset.id,
                    type: "button",
                    disabled: routerBusy !== null,
                    "data-rwc-router-preset": preset.id,
                    onClick: () => { void runRouterPreset(preset); },
                    style: {
                      padding: "5px 9px",
                      borderRadius: "5px",
                      border: `1px solid ${PALETTE.orangeBorder}`,
                      background: routerBusy === preset.id ? PALETTE.orange : PALETTE.orangeBg,
                      color: PALETTE.ink,
                      fontFamily: SANS,
                      fontSize: "11px",
                      fontWeight: 600,
                      cursor: routerBusy !== null ? "wait" : "pointer",
                    },
                  },
                  routerBusy === preset.id ? t("路由比价中...", "Routing...") : t(preset.labelZh, preset.labelEn)
                )
              )
            ),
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
                      `${t("推荐", "TOP")}: ${routerRes.data.selected.provider_id} · $${routerRes.data.selected.estimated_landed_usd} · ${routerRes.data.selected.total_lead_days}d`
                    )
                ),
                ...(routerRes.data.ranked_candidates || []).map((cand, idx) =>
                  h(
                    "div",
                    {
                      key: cand.provider_id,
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
                      `$${cand.estimated_landed_usd} ($${cand.subtotal_usd}+$${cand.shipping_usd}) · ${cand.total_lead_days}d · ${cand.quote_source === "live_api" ? "LIVE" : cand.quote_source === "local_edge" ? "LOCAL" : "EST"} · ${cand.route_score}pts`
                    )
                  )
                ),
                Array.isArray(routerRes.data.skipped_candidates) && routerRes.data.skipped_candidates.length > 0 &&
                  h(
                    "div",
                    { style: { fontFamily: MONO, fontSize: "9.5px", color: PALETTE.inkMuted } },
                    `${t("自动跳过/熔断", "SKIPPED")}: ${routerRes.data.skipped_candidates.map(s => `${s.provider_id} (${(s.dfm_issues && s.dfm_issues[0]) || s.reason})`).join(" · ")}`
                  )
              )
          ),

        // 5-mode execution adapters grid
        adapters.length > 0 &&
          h(
            "div",
            {
              "data-rwc-fab-adapters": "true",
              style: {
                display: "grid",
                gridTemplateColumns: compact ? "1fr" : "repeat(auto-fit, minmax(220px, 1fr))",
                gap: "8px",
              },
            },
            ...adapters.map(ad =>
              h(
                "div",
                {
                  key: ad.id,
                  style: {
                    background: PALETTE.well,
                    border: `1px solid ${PALETTE.borderSoft}`,
                    borderRadius: "7px",
                    padding: "8px 10px",
                    display: "flex",
                    flexDirection: "column",
                    gap: "5px",
                    minWidth: 0,
                    overflow: "hidden",
                  },
                },
                h(
                  "div",
                  { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: "6px", flexWrap: "wrap" } },
                  h(
                    "span",
                    { style: { fontFamily: MONO, fontSize: "11px", fontWeight: 700, color: PALETTE.ink } },
                    ad.id
                  ),
                  h(Pill, {
                    text: ad.mode,
                    color: ad.mode === "LOCAL_EDGE" ? PALETTE.green : PALETTE.orangeGlow,
                    bg: ad.mode === "LOCAL_EDGE" ? PALETTE.greenBg : PALETTE.orangeBg,
                    border: ad.mode === "LOCAL_EDGE" ? PALETTE.greenBorder : PALETTE.orangeBorder,
                  })
                ),
                h(
                  "span",
                  { style: { fontFamily: MONO, fontSize: "9.5px", color: PALETTE.inkMuted } },
                  `${ad.executor_tier} · ${Array.isArray(ad.capabilities) ? ad.capabilities.length : 0} ${t("项能力", "CAPS")}`
                )
              )
            )
          ),

        // Interactive zero-spend quote & Node-0 CAM pack bar
        h(
          "div",
          { style: { display: "flex", flexWrap: "wrap", gap: "6px", alignItems: "center" } },
          h(
            "button",
            {
              type: "button",
              disabled: camBusy,
              "data-rwc-action": "build-node0-cam-pack",
              onClick: () => { void buildNode0CamPack(); },
              style: {
                padding: "5px 10px",
                borderRadius: "5px",
                border: `1px solid ${PALETTE.greenBorder}`,
                background: camBusy ? PALETTE.green : PALETTE.greenBg,
                color: PALETTE.ink,
                fontFamily: SANS,
                fontSize: "11px",
                fontWeight: 650,
                cursor: camBusy ? "wait" : "pointer",
              },
            },
            camBusy ? t("编译 Gerber 中...", "Compiling Gerbers...") : t("生成 Node-0 嘉立创制造包", "Build Node-0 JLC CAM Pack")
          ),
          ...FAB_WORKBENCH_PRESETS.map(preset =>
            h(
              "button",
              {
                key: preset.id,
                type: "button",
                disabled: quoteBusy !== null,
                "data-rwc-fab-preset": preset.id,
                onClick: () => { void runPreset(preset); },
                style: {
                  padding: "5px 9px",
                  borderRadius: "5px",
                  border: `1px solid ${PALETTE.orangeBorder}`,
                  background: quoteBusy === preset.id ? PALETTE.orange : PALETTE.orangeBg,
                  color: PALETTE.ink,
                  fontFamily: SANS,
                  fontSize: "11px",
                  fontWeight: 600,
                  cursor: quoteBusy !== null ? "wait" : "pointer",
                },
              },
              quoteBusy === preset.id ? t("计算中...", "Running...") : t(preset.labelZh, preset.labelEn)
            )
          ),
          h(
            "button",
            {
              type: "button",
              "data-rwc-action": "toggle-fab-credentials",
              onClick: () => setCredOpen(v => !v),
              style: {
                padding: "5px 9px",
                borderRadius: "5px",
                border: `1px solid ${credState.live_ready ? PALETTE.greenBorder : PALETTE.border}`,
                background: credState.live_ready ? PALETTE.greenBg : PALETTE.well,
                color: PALETTE.ink,
                fontFamily: SANS,
                fontSize: "11px",
                fontWeight: 600,
                cursor: "pointer",
              },
            },
            credState.live_ready
              ? t("元器件查价 Key：已就绪", "Parts API Key: Ready")
              : t("配置 Mouser/DigiKey Key", "Set Mouser/DigiKey Key")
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
            h(
              "div",
              { style: { fontSize: "11.5px", color: PALETTE.inkSecondary, lineHeight: 1.5 } },
              t(
                "填入免费自助申请的 Mouser Search API Key（推荐，mouser.com/api-hub）或 DigiKey OAuth2 凭据，仅存本机 ~/.rwc-fab.env（0600），绝不回显或上传。",
                "Enter your free self-serve Mouser Search API Key (mouser.com/api-hub) or DigiKey OAuth2 keys. Saved locally in ~/.rwc-fab.env (0600) only."
              )
            ),
            h("input", {
              type: "password",
              placeholder: credState.mouser_configured ? t("MOUSER_API_KEY（已保存，输入新值可覆盖）", "MOUSER_API_KEY (saved; enter to replace)") : "MOUSER_API_KEY",
              value: mouserKeyInput,
              onChange: e => setMouserKeyInput(e.target.value),
              style: { padding: "6px 9px", borderRadius: "5px", border: `1px solid ${PALETTE.border}`, background: PALETTE.canvas, color: PALETTE.ink, fontFamily: MONO, fontSize: "11px" },
            }),
            h(
              "div",
              { style: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: "6px" } },
              h("input", {
                type: "password",
                placeholder: credState.digikey_configured ? "DIGIKEY_CLIENT_ID (saved)" : "DIGIKEY_CLIENT_ID (optional)",
                value: dkIdInput,
                onChange: e => setDkIdInput(e.target.value),
                style: { padding: "6px 9px", borderRadius: "5px", border: `1px solid ${PALETTE.border}`, background: PALETTE.canvas, color: PALETTE.ink, fontFamily: MONO, fontSize: "11px" },
              }),
              h("input", {
                type: "password",
                placeholder: credState.digikey_configured ? "DIGIKEY_CLIENT_SECRET (saved)" : "DIGIKEY_CLIENT_SECRET (optional)",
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
              credState.live_ready &&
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
            `${t("制造包编译失败", "CAM COMPILE ERROR")}: ${camErr}`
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
                t(
                  `✓ Node-0 嘉立创制造包就绪（${camPack.report.dfm.component_count} 器件 · ${camPack.report.dfm.gerber_layers.length} 层 · ${camPack.report.dfm.jlc_economic_pcba_eligible ? "单面经济贴片就绪" : "双面贴片"}）`,
                  `✓ Node-0 JLC CAM Ready (${camPack.report.dfm.component_count} parts · ${camPack.report.dfm.gerber_layers.length} layers · ${camPack.report.dfm.jlc_economic_pcba_eligible ? "Economic Top-Only PCBA" : "2-Sided PCBA"})`
                )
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
            h(
              "div",
              { style: { fontSize: "11px", color: PALETTE.amber } },
              t(
                "状态：实验原型包（BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED）—— 正式付费打样前请先用 KiCad 复核原理图电气连接。",
                "Status: BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED — review schematic ERC in KiCad before paid production."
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
                ["gerbers_jlc.zip", t("下载 gerbers_jlc.zip", "Download gerbers_jlc.zip")],
                ["bom_jlc.csv", t("下载 bom_jlc.csv", "Download bom_jlc.csv")],
                ["cpl_jlc.csv", t("下载 cpl_jlc.csv", "Download cpl_jlc.csv")],
                ["rwc_node0.kicad_pcb", t("下载 KiCad PCB", "Download .kicad_pcb")],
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
          ),

        quoteErr &&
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
            `QUOTE ERROR: ${quoteErr}`
          ),

        quoteRes &&
          h(
            "div",
            {
              "data-rwc-fab-quote-result": "true",
              style: {
                background: PALETTE.canvas,
                border: `1px solid ${PALETTE.greenBorder}`,
                borderRadius: "8px",
                padding: "9px 11px",
                display: "flex",
                flexDirection: "column",
                gap: "5px",
                fontFamily: MONO,
                fontSize: "10.5px",
                color: PALETTE.inkSecondary,
              },
            },
            h(
              "div",
              { style: { display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" } },
              h("span", { style: { color: PALETTE.green, fontWeight: 700 } }, `✓ ${quoteRes.preset}`),
              h(
                "span",
                { style: { color: PALETTE.orangeGlow, fontWeight: 700 } },
                quoteRes.data.estimated_total_usd
                  ? `EST $${quoteRes.data.estimated_total_usd} USD`
                  : quoteRes.data.estimated_cost_usd
                    ? `MAT $${quoteRes.data.estimated_cost_usd} USD (EXTERNAL $0.00)`
                    : quoteRes.data.cost_summary_usd
                      ? `TOTAL $${quoteRes.data.cost_summary_usd.total_consolidated} · SAVES $${quoteRes.data.cost_summary_usd.estimated_savings}`
                      : "OK"
              )
            ),
            quoteRes.data.parcel_splits &&
              h(
                "div",
                { style: { color: PALETTE.inkMuted, fontSize: "10px" } },
                `HAZMAT LANES (${quoteRes.data.parcel_splits.length}): ${quoteRes.data.parcel_splits.map(p => p.shipping_channel).join(" · ")}`
              ),
            typeof quoteRes.data.dfm_passed === "boolean" &&
              h(
                "div",
                { style: { color: quoteRes.data.dfm_passed ? PALETTE.green : PALETTE.amber, fontSize: "10px" } },
                `MODE: ${quoteRes.data.mode} · DFM: ${quoteRes.data.dfm_passed ? "PASS" : "ISSUES"} · ${quoteRes.data.portal_url || quoteRes.data.printer_model || ""}`
              ),
            quoteRes.data.adapter === "digikey_mouser" &&
              h(
                "div",
                { style: { display: "flex", flexDirection: "column", gap: "4px", fontSize: "10.5px" } },
                h(
                  "div",
                  { style: { color: quoteRes.data.live_queried ? PALETTE.green : PALETTE.amber } },
                  quoteRes.data.live_queried
                    ? t(`实时接口：${quoteRes.data.provider}（真实库存与单价）`, `LIVE API: ${quoteRes.data.provider} (real-time stock & pricing)`)
                    : t("当前为离线 BOM 校验（点击「配置 Mouser/DigiKey Key」后立刻切换真实实时查价）", "Offline BOM check only — click 'Set Mouser/DigiKey Key' for real-time pricing & stock.")
                ),
                Array.isArray(quoteRes.data.results) &&
                  quoteRes.data.results.map(item =>
                    h(
                      "div",
                      { key: item.mpn, style: { color: PALETTE.inkSecondary } },
                      `${item.mpn} ×${item.quantity} · ${item.matched ? `SKU ${item.vendor_sku || "--"} · ${t("库存", "Stock")} ${item.in_stock} · $${item.unit_price_usd || "--"}/ea` : t("未匹配", "No match")}`
                    )
                  )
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
                h("span", null, t("内核与审计", "Kernel & Audit")),
                h(
                  "span",
                  {
                    style: {
                      fontFamily: MONO,
                      fontSize: "9px",
                      fontWeight: 600,
                      padding: "0 5px",
                      borderRadius: "4px",
                      color: PALETTE.inkMuted,
                      background: PALETTE.well,
                      border: `1px solid ${PALETTE.borderSoft}`,
                      lineHeight: "15px",
                    },
                  },
                  t("所有者", "OWNER")
                )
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
              h(NativePrinterControlSection, { compact }),
              workOrdersCard
            ),

          // VIEW B: Tab 2 (Kernel & Audit — STRICTLY owner-only when kernel_audit scope is present)
          canKernelAudit && activeTab === "kernel" &&
            h(
              react.Fragment,
              null,
              // RBAC Role Partition & Interactive Preview card
              h(
                SectionCard,
                {
                  eyebrow: t("权限分层", "ACCESS CONTROL"),
                  title: t("4 级权限模型与视角预览", "4-Tier RBAC & Role Preview"),
                  compact,
                  right: h(Pill, {
                    text: t("当前：所有者", "ROLE: OWNER"),
                    color: PALETTE.orangeGlow,
                    bg: PALETTE.orangeBg,
                    border: PALETTE.orangeBorder,
                  }),
                },
                h(
                  "div",
                  { style: { fontSize: "11.5px", lineHeight: 1.5, color: PALETTE.inkSecondary } },
                  t(
                    "服务端按身份角色强制裁剪字段与接口：访客仅见脱敏进度；操作员可操作打印机/摄像头/工单但不可访问内核与预算；外包人员仅持单次工单链接；所有者拥有完整审计权限。",
                    "Server-side role scoping enforces strict visibility: viewers see sanitized progress only; operators control printer/camera/work orders without kernel or budget access; workers receive single-use links; owners hold full audit rights."
                  )
                ),
                h(
                  "div",
                  { style: { display: "flex", flexWrap: "wrap", gap: "6px" } },
                  ...[
                    ["", t("所有者（全部）", "Owner (Full)")],
                    ["operator", t("预览：操作员", "Preview: Operator")],
                    ["viewer", t("预览：只读访客", "Preview: Viewer")],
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
                          padding: "5px 10px",
                          borderRadius: "6px",
                          border: `1px solid ${isSelected ? PALETTE.orangeBorder : PALETTE.border}`,
                          background: isSelected ? PALETTE.orangeBg : PALETTE.well,
                          color: isSelected ? PALETTE.ink : PALETTE.inkSecondary,
                          fontFamily: SANS,
                          fontSize: "11px",
                          fontWeight: isSelected ? 650 : 500,
                          cursor: "pointer",
                        },
                      },
                      label
                    );
                  })
                )
              ),

              // Milestones & Runtime Integrity (clean, zero Pink Elephants)
              h(
                SectionCard,
                {
                  eyebrow: t("目标与本体", "MILESTONES & RUNTIME"),
                  title: t("阶段目标与内核状态", "Milestones & Runtime Integrity"),
                  compact,
                  right: h(
                    "div",
                    { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
                    provenMemory &&
                      h(Pill, {
                        text: t(`${provenMemory.activeCount} 条实证记忆`, `${provenMemory.activeCount} MEMORIES`),
                        color: PALETTE.inkSecondary,
                        bg: PALETTE.well,
                        border: PALETTE.border,
                      })
                  ),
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
                // Goal progress list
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
                // M0 Constitution details tucked cleanly behind explicit toggle (zero Pink Elephant chip wall)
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

              // Cross-LAN rwc-edge UNS Relay & 5-Mode Fab Workbench
              h(EdgeAndFabWorkbenchSection, { compact }),

              // Collapsible developer pulse diagnostics (closed by default)
              h(
                "details",
                {
                  "data-rwc-section": "kernel-pulse-details",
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
                      fontWeight: 600,
                      color: PALETTE.inkSecondary,
                      listStyle: "none",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                    },
                  },
                  h("span", null, t("底层自驱脉冲诊断（开发者调试）", "Kernel Pulse Diagnostics (Debug)")),
                  h("span", { style: { fontFamily: MONO, fontSize: "10px", color: PALETTE.inkMuted } }, t("点击展开", "EXPAND"))
                ),
                h(
                  "div",
                  { style: { marginTop: "10px" } },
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
        )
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
      const [backdropFailed, setBackdropFailed] = react.useState(false);
      react.useEffect(() => {
        installRwcChromeMetadata();
      }, []);

      const data = snap.data;
      const tone = computeAlertTone(data);
      const awaitingCount = data && data.workOrders ? Number(data.workOrders.awaitingMetrologyCount || 0) : 0;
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
`,
      },
    },
  }),
});
