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
    const RWC_ASSET_EMBLEM_ROUTE = "rwc/assets/emblem.webp";
    const RWC_ASSET_BACKDROP_ROUTE = "rwc/assets/backdrop.webp";
    const POLL_INTERVAL_MS = 30000;
    const FETCH_TIMEOUT_MS = 8000;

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

    function createStatusStore() {
      let state = {
        phase: "idle",
        data: null,
        error: null,
        refreshing: false,
        lastSyncMs: null,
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
        if (inflight) return inflight;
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

        inflight = (async () => {
          try {
            const response = await fetch(RWC_STATUS_ROUTE, {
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
            setState({
              phase: "ready",
              data: payload,
              error: null,
              refreshing: false,
              lastSyncMs: Date.now(),
            });
          } catch (err) {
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
            inflight = null;
          }
        })();
        return inflight;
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
          return fetchStatus({ silent: false });
        },
      };
    }

    const statusStore = createStatusStore();

    function useRwcStatus() {
      return react.useSyncExternalStore(statusStore.subscribe, statusStore.getSnapshot, statusStore.getSnapshot);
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
        return { color: PALETTE.amber, level: "warn", tag: "INIT" };
      }
      if (data.workOrders && data.workOrders.awaitingMetrologyCount > 0) {
        return {
          color: PALETTE.amber,
          level: "attention",
          tag: `${data.workOrders.awaitingMetrologyCount} WO`,
        };
      }
      return { color: PALETTE.green, level: "nominal", tag: "OK" };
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
            label: priority || "OFFLINE",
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
              ? "RWC work order awaiting metrology"
              : tone.level === "warn"
                ? "RWC runtime uninitialized"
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
            "SOVEREIGN CONTROL"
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

    function WorkOrderCard({ wo, compact }) {
      const isCertified = wo.certified === true;
      const showNotCertified = wo.printedNotCertified || wo.awaitingMetrology || !isCertified;

      return h(
        "div",
        {
          style: {
            background: PALETTE.well,
            border: `1px solid ${showNotCertified ? PALETTE.amberBorder : PALETTE.greenBorder}`,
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
          h(Pill, {
            text: isCertified ? "CERTIFIED PASS" : String(wo.status || "IN_PROGRESS").replace(/_/g, " "),
            color: isCertified ? PALETTE.green : PALETTE.orangeGlow,
            bg: isCertified ? PALETTE.greenBg : PALETTE.orangeBg,
            border: isCertified ? PALETTE.greenBorder : PALETTE.orangeBorder,
          })
        ),
        showNotCertified &&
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
                fontFamily: MONO,
                fontSize: "10.5px",
                fontWeight: 700,
                color: PALETTE.amber,
                letterSpacing: "0.04em",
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
            h(
              "span",
              null,
              wo.awaitingMetrology
                ? "printed != certified · AWAITING PHYSICAL METROLOGY"
                : "printed != certified · VERDICT PENDING"
            )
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
          wo.printerModel && h("span", null, `FAB: ${wo.printerModel}`),
          wo.material && h("span", null, `MAT: ${wo.material}`),
          wo.criteriaCount > 0 && h("span", null, `CRITERIA: ${wo.criteriaCount}`),
          h("span", null, `VERDICT: ${wo.verdict || "PENDING"}`)
        ),
        wo.printStage &&
          h(
            "div",
            {
              style: {
                fontFamily: MONO,
                fontSize: "10px",
                color: PALETTE.orangeGlow,
                letterSpacing: "0.04em",
                overflowWrap: "anywhere",
              },
            },
            `STAGE: ${formatPrintStage(wo.printStage)}`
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
          )
      );
    }

    function PulseDirectiveBanner({ pulse, compact, refreshing, phase, onRefresh }) {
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
              "AUTONOMOUS PULSE DIRECTIVE"
            ),
            h(Pill, {
              text: pulse ? tone.label : phase === "loading" ? "PULSING" : "UNAVAILABLE",
              color: tone.color,
              bg: tone.bg,
              border: tone.border,
            }),
            pulse &&
              h(Pill, {
                text: pulse.requires_human ? "HUMAN GATE" : "AUTONOMOUS",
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
              "aria-label": "Run autonomous pulse and refresh RWC status",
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
            refreshing ? "PULSING..." : "PULSE / REFRESH"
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
                  ["ACTION", pulse.action_kind || "none", PALETTE.ink],
                  ["TARGET", pulse.target_id || "NONE", pulse.target_id ? tone.color : PALETTE.inkMuted],
                  ["LINEAGE", pulse.lineage_id || "UNBOUND", PALETTE.orangeGlow],
                  [
                    "GOAL GAP",
                    `${pulse.open_units ?? 0}/${pulse.total_units ?? 0} OPEN${gapPct !== null ? ` · ${gapPct}%` : ""}`,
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
                    "RECOMMENDED TOOLS"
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
                : "Soul pulse unavailable — initialize M0–M2 runtime state or click PULSE / REFRESH."
            )
      );
    }

    function RwcControlSurface({ mode = "full" }) {
      const compact = mode === "compact";
      const snap = useRwcStatus();
      const [showRedlines, setShowRedlines] = react.useState(false);

      const data = snap.data;
      const runtime = data && data.runtime ? data.runtime : null;
      const soul = data && data.soul ? data.soul : null;
      const pulse = data && data.pulse ? data.pulse : null;
      const goals = data && data.goals ? data.goals : null;
      const safety = data && data.safety ? data.safety : null;
      const workOrders = data && data.workOrders ? data.workOrders : null;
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
        ? `OBS ${safety.observedNozzleTempC ?? "--"}°C / ${safety.observedBedTempC ?? "--"}°C`
        : `UNVERIFIED · TTL ${(safety && safety.telemetryTtlS) || 300}s`;

      const memoryKindEntries = provenMemory && provenMemory.byKind
        ? Object.entries(provenMemory.byKind)
        : [];

      return h(
        "div",
        {
          style: {
            width: "100%",
            height: "100%",
            overflowY: "auto",
            overflowX: "hidden",
            boxSizing: "border-box",
            background: PALETTE.canvas,
            backgroundImage:
              "radial-gradient(circle at 18% 0%, rgba(255, 84, 22, 0.09), transparent 44%), linear-gradient(to right, rgba(255,255,255,0.02) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.02) 1px, transparent 1px)",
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
              gap: compact ? "12px" : "16px",
              minWidth: 0,
            },
          },
          // Top control header
          h(
            "header",
            {
              style: {
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "12px",
                flexWrap: "wrap",
                background: PALETTE.surface,
                border: `1px solid ${estopActive ? PALETTE.redBorder : PALETTE.border}`,
                borderRadius: "10px",
                padding: compact ? "11px 12px" : "14px 18px",
              },
            },
            h(
              "div",
              { style: { display: "flex", alignItems: "center", gap: "11px", minWidth: 0 } },
              h(RwcEmblem, { size: compact ? 32 : 40 }),
              h(
                "div",
                { style: { display: "flex", flexDirection: "column", gap: "2px", minWidth: 0 } },
                h(
                  "div",
                  { style: { display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } },
                  h(
                    "span",
                    {
                      style: {
                        fontFamily: MONO,
                        fontSize: compact ? "13px" : "15px",
                        fontWeight: 700,
                        letterSpacing: "0.1em",
                        color: PALETTE.ink,
                      },
                    },
                    "RWC CONTROL"
                  ),
                  h(Pill, {
                    text: runtime && runtime.instanceId
                      ? runtime.instanceId
                      : snap.phase === "loading"
                        ? "SYNCING"
                        : "UNINITIALIZED",
                    color: runtime && runtime.initialized ? PALETTE.green : PALETTE.amber,
                    bg: runtime && runtime.initialized ? PALETTE.greenBg : PALETTE.amberBg,
                    border: runtime && runtime.initialized ? PALETTE.greenBorder : PALETTE.amberBorder,
                  })
                ),
                h(
                  "span",
                  {
                    style: {
                      fontFamily: MONO,
                      fontSize: "10px",
                      color: PALETTE.inkMuted,
                      letterSpacing: "0.06em",
                    },
                  },
                  `SOVEREIGN RUNTIME TELEMETRY · READ-ONLY · SYNC ${formatClock(snap.lastSyncMs)}`
                )
              )
            ),
            h(
              "div",
              { style: { display: "inline-flex", alignItems: "center", gap: "8px", flexWrap: "wrap" } },
              h("span", {
                "aria-hidden": "true",
                style: {
                  width: "8px",
                  height: "8px",
                  borderRadius: "50%",
                  background: alertTone.color,
                  boxShadow: alertTone.level === "idle" ? "none" : `0 0 8px ${alertTone.color}`,
                },
              }),
              h(Pill, {
                text: alertTone.tag ? `STATE · ${alertTone.tag}` : "STATE · IDLE",
                color: alertTone.color,
                bg: alertTone.level === "critical"
                  ? PALETTE.redBg
                  : alertTone.level === "attention" || alertTone.level === "warn"
                    ? PALETTE.amberBg
                    : alertTone.level === "nominal"
                      ? PALETTE.greenBg
                      : "rgba(244,241,234,0.05)",
                border: alertTone.level === "critical"
                  ? PALETTE.redBorder
                  : alertTone.level === "attention" || alertTone.level === "warn"
                    ? PALETTE.amberBorder
                    : alertTone.level === "nominal"
                      ? PALETTE.greenBorder
                      : PALETTE.border,
              })
            )
          ),

          // Error or uninitialized notice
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
              h("span", null, `HOST STATUS ERROR: ${snap.error}`),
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
                "RETRY"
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
                `RUNTIME NOT INITIALIZED (${runtime.label})`
              ),
              h(
                "div",
                { style: { fontSize: "12px", color: PALETTE.inkSecondary, lineHeight: 1.45 } },
                runtime.hint || "Initialize M0-M2 runtime state via the rwc-soul skill to activate live Soul telemetry."
              ),
              runtime.missingFiles && runtime.missingFiles.length > 0 &&
                h(
                  "div",
                  { style: { fontFamily: MONO, fontSize: "10.5px", color: PALETTE.inkMuted } },
                  `MISSING: ${runtime.missingFiles.join(", ")}`
                )
            ),

          // Autonomous Pulse Directive banner (top of RWC Control in full + right-sidebar compact views)
          h(PulseDirectiveBanner, {
            pulse,
            compact,
            refreshing: snap.refreshing,
            phase: snap.phase,
            onRefresh: () => {
              void statusStore.refresh();
            },
          }),

          // Section 1: Identity & Soul M0-M2 + Goals
          h(
            SectionCard,
            {
              eyebrow: "IDENTITY & PERSISTENT ONTOLOGY",
              title: "Soul M0–M2 Digest & Active Goals",
              compact,
              right: h(
                "div",
                { style: { display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" } },
                h(Pill, {
                  text: `M0 ${soul ? soul.m0RedlineCount : 0} REDLINES`,
                  color: soul && soul.m0Present ? PALETTE.orangeGlow : PALETTE.inkMuted,
                  bg: soul && soul.m0Present ? PALETTE.orangeBg : "rgba(244,241,234,0.05)",
                  border: soul && soul.m0Present ? PALETTE.orangeBorder : PALETTE.border,
                }),
                soul && soul.m0Digest &&
                  h(Pill, {
                    text: `SHA ${soul.m0Digest}`,
                    color: PALETTE.inkSecondary,
                    bg: PALETTE.well,
                    border: PALETTE.border,
                  })
              ),
            },
            // M0-M2 layer status strip
            h(
              "div",
              { style: { display: "flex", flexWrap: "wrap", gap: "6px", alignItems: "center" } },
              ...[
                ["M0 CONSTITUTION", Boolean(soul && soul.layers && soul.layers.m0)],
                ["M1 WORLD & GOALS", Boolean(soul && soul.layers && soul.layers.m1)],
                ["M2 PROVEN MEMORY", Boolean(soul && soul.layers && soul.layers.m2)],
              ].map(([label, ok]) =>
                h(Pill, {
                  key: label,
                  text: `${ok ? "●" : "○"} ${label}`,
                  color: ok ? PALETTE.green : PALETTE.inkMuted,
                  bg: ok ? PALETTE.greenBg : "rgba(244,241,234,0.04)",
                  border: ok ? PALETTE.greenBorder : PALETTE.borderSoft,
                })
              ),
              provenMemory &&
                h(Pill, {
                  text: `${provenMemory.activeCount} ACTIVE / ${provenMemory.supersededCount} SUPERSEDED`,
                  color: PALETTE.inkSecondary,
                  bg: PALETTE.well,
                  border: PALETTE.border,
                })
            ),
            // North Star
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
            // M0 Redlines preview + toggle
            soul && soul.m0Redlines && soul.m0Redlines.length > 0 &&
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
                      gap: "8px",
                    },
                  },
                  h(
                    "span",
                    {
                      style: {
                        fontFamily: MONO,
                        fontSize: "10px",
                        letterSpacing: "0.09em",
                        color: PALETTE.inkMuted,
                        textTransform: "uppercase",
                      },
                    },
                    `IMMUTABLE M0 REDLINES (${soul.m0RedlineCount})`
                  ),
                  h(
                    "button",
                    {
                      type: "button",
                      onClick: () => setShowRedlines(v => !v),
                      style: {
                        background: "transparent",
                        border: `1px solid ${PALETTE.border}`,
                        borderRadius: "4px",
                        padding: "2px 7px",
                        color: PALETTE.inkSecondary,
                        fontFamily: MONO,
                        fontSize: "10px",
                        cursor: "pointer",
                      },
                    },
                    showRedlines ? "COLLAPSE" : "INSPECT"
                  )
                ),
                !showRedlines
                  ? h(
                      "div",
                      { style: { display: "flex", flexWrap: "wrap", gap: "5px" } },
                      ...soul.m0Redlines.map((r, i) =>
                        h(
                          "span",
                          {
                            key: `${r.title}-${i}`,
                            style: {
                              fontFamily: MONO,
                              fontSize: "10px",
                              color: PALETTE.inkSecondary,
                              background: PALETTE.well,
                              border: `1px solid ${PALETTE.borderSoft}`,
                              borderRadius: "4px",
                              padding: "2px 7px",
                            },
                          },
                          r.title
                        )
                      )
                    )
                  : h(
                      "div",
                      { style: { display: "flex", flexDirection: "column", gap: "5px" } },
                      ...soul.m0Redlines.map((r, i) =>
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
                      )
                    )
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
                h("span", null, "GOAL PROGRESS"),
                h("span", null, goals ? `${goals.completed}/${goals.total} COMPLETED` : "0/0")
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
                        fontFamily: MONO,
                        fontSize: "11px",
                        color: PALETTE.inkMuted,
                      },
                    },
                    snap.phase === "loading" ? "Loading GOALS.json..." : "No goals loaded from GOALS.json."
                  )
            )
          ),

          // Middle responsive grid: Safety Interlocks + Active Work Orders
          h(
            "div",
            {
              style: {
                display: "grid",
                gridTemplateColumns: compact ? "1fr" : "repeat(auto-fit, minmax(360px, 1fr))",
                gap: compact ? "12px" : "16px",
                minWidth: 0,
              },
            },
            // Section 2: Safety Interlocks
            h(
              SectionCard,
              {
                eyebrow: "HARDENED FAIL-CLOSED GUARDS",
                title: "Safety Interlocks",
                compact,
                accentBorder: estopActive || watchdog.escalated ? PALETTE.redBorder : undefined,
                right: h(Pill, {
                  text: estopActive ? "E-STOP LATCHED" : "FAIL-CLOSED ARMED",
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
                  label: "E-STOP STATE",
                  value: estopActive ? "ACTIVE · HALTED" : "DISENGAGED",
                  detail: safety && safety.requireHumanForPhysicalActuation
                    ? "Human approval mandatory for actuation"
                    : "Guard check active",
                  statusColor: estopActive ? PALETTE.red : PALETTE.green,
                  statusBg: estopActive ? PALETTE.redBg : PALETTE.greenBg,
                  statusBorder: estopActive ? PALETTE.redBorder : PALETTE.borderSoft,
                }),
                h(InterlockTile, {
                  compact,
                  label: "ACTUATION POLICY",
                  value: policy.toUpperCase(),
                  detail: safety
                    ? `${safety.fabricatorModel}${safety.nozzleMm ? ` · ${safety.nozzleMm}mm` : ""} · ${safety.connectionMode}`
                    : "Unbound · offline",
                  statusColor: policy === "read_only" ? PALETTE.orangeGlow : PALETTE.amber,
                  statusBg: policy === "read_only" ? PALETTE.orangeBg : PALETTE.amberBg,
                  statusBorder: PALETTE.borderSoft,
                }),
                h(InterlockTile, {
                  compact,
                  label: "BUDGET CAP",
                  value: `${formatCurrency(budget.dailySpent, budget.currency)} / ${formatCurrency(budget.dailyLimit, budget.currency)}`,
                  detail: `1-TX CAP ${formatCurrency(budget.singleTxLimit, budget.currency)} · ${budget.accountBound ? "BOUND" : "UNBOUND"} · ${budget.reservedCount} RSV`,
                  statusColor: budget.accountBound ? PALETTE.amber : PALETTE.green,
                  statusBg: budget.accountBound ? PALETTE.amberBg : PALETTE.greenBg,
                  statusBorder: PALETTE.borderSoft,
                }),
                h(InterlockTile, {
                  compact,
                  label: "THERMAL CAPS",
                  value: `NOZ ≤${nozzleCap} · BED ≤${bedCap}`,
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
                    ? "WATCHDOG: ESCALATED (3RD-PARTY AUDIT REQUIRED)"
                    : `WATCHDOG: NOMINAL · FAILURES ${watchdog.consecutiveFailures} · STAGNANT ${watchdog.stagnantSteps}`
                ),
                h(
                  "span",
                  null,
                  safety && safety.hardwareBuilt ? "HW: VERIFIED" : "HW: UNCERTIFIED"
                )
              )
            ),

            // Section 3: Active Work Orders
            h(
              SectionCard,
              {
                eyebrow: "BITS -> ATOMS -> METROLOGY",
                title: "Active Work Orders",
                compact,
                accentBorder: workOrders && workOrders.awaitingMetrologyCount > 0 ? PALETTE.amberBorder : undefined,
                right: h(Pill, {
                  text: workOrders
                    ? `${workOrders.activeCount} ACTIVE / ${workOrders.total} TOTAL`
                    : "0 ACTIVE",
                  color: workOrders && workOrders.awaitingMetrologyCount > 0 ? PALETTE.amber : PALETTE.inkSecondary,
                  bg: workOrders && workOrders.awaitingMetrologyCount > 0 ? PALETTE.amberBg : PALETTE.well,
                  border: workOrders && workOrders.awaitingMetrologyCount > 0 ? PALETTE.amberBorder : PALETTE.border,
                }),
              },
              workOrders && workOrders.items && workOrders.items.length > 0
                ? h(
                    "div",
                    { style: { display: "flex", flexDirection: "column", gap: "8px" } },
                    ...workOrders.items.map(wo => h(WorkOrderCard, { key: wo.id, wo, compact }))
                  )
                : h(
                    "div",
                    {
                      style: {
                        background: PALETTE.well,
                        border: `1px solid ${PALETTE.borderSoft}`,
                        borderRadius: "8px",
                        padding: "14px 12px",
                        fontFamily: MONO,
                        fontSize: "11px",
                        color: PALETTE.inkMuted,
                        lineHeight: 1.5,
                      },
                    },
                    "No work orders found in WORK_ORDERS/. Physical print and hardware tasks appear here with explicit printed != certified metrology tracking."
                  )
            )
          ),

          // Section 4: Proven Memory M2 ledger
          h(
            SectionCard,
            {
              eyebrow: "EVIDENCE-GATED M2 LEDGER",
              title: "Recent Active Proven Memory",
              compact,
              right: h(
                "div",
                { style: { display: "inline-flex", alignItems: "center", gap: "5px", flexWrap: "wrap" } },
                h(Pill, {
                  text: `${provenMemory ? provenMemory.activeCount : 0} ACTIVE`,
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
            provenMemory && provenMemory.recentActive && provenMemory.recentActive.length > 0
              ? h(
                  "div",
                  { style: { display: "flex", flexDirection: "column", gap: "6px" } },
                  ...provenMemory.recentActive.map(mem =>
                    h(
                      "div",
                      {
                        key: mem.id || mem.claim,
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
                          { style: { display: "inline-flex", alignItems: "center", gap: "6px" } },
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
                            color: mem.kind === "pitfall" ? PALETTE.amber : PALETTE.inkSecondary,
                            bg: mem.kind === "pitfall" ? PALETTE.amberBg : "rgba(244,241,234,0.05)",
                            border: mem.kind === "pitfall" ? PALETTE.amberBorder : PALETTE.borderSoft,
                          })
                        ),
                        mem.verifiedAt &&
                          h(
                            "span",
                            { style: { fontFamily: MONO, fontSize: "9.5px", color: PALETTE.inkMuted } },
                            mem.verifiedAt.slice(0, 10)
                          )
                      ),
                      h(
                        "div",
                        {
                          style: {
                            fontSize: compact ? "11.5px" : "12px",
                            lineHeight: 1.4,
                            color: PALETTE.inkSecondary,
                            overflowWrap: "anywhere",
                          },
                        },
                        mem.claim
                      )
                    )
                  )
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
                  "No active proven memory entries recorded yet."
                )
          )
        )
      );
    }

    function RwcControlMainPage() {
      react.useEffect(() => {
        if (typeof document !== "undefined") {
          document.title = "RWC — Control";
        }
      }, []);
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
      const info = typeof useTabInfo === "function" ? useTabInfo() : null;
      const label = (info && info.tab && info.tab.title) || "RWC Control";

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
      const snap = useRwcStatus();
      const tone = computeAlertTone(snap.data);
      const pillText = tone.level === "critical"
        ? `RWC · ${tone.tag}`
        : tone.level === "attention"
          ? `RWC · ${tone.tag}`
          : "RWC";

      return h(
        "button",
        {
          type: "button",
          "aria-label": "Open RWC Control panel in right sidebar",
          title: "Open RWC Control panel",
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
      const snap = useRwcStatus();
      const [backdropFailed, setBackdropFailed] = react.useState(false);
      react.useEffect(() => {
        if (typeof document !== "undefined") {
          document.title = "RWC";
        }
      }, []);

      const data = snap.data;
      const pulse = data && data.pulse ? data.pulse : null;
      const tone = computeAlertTone(data);
      const soulSegment = data && data.runtime && data.runtime.initialized
        ? `SOUL M0–M2 · ${data.soul.m0RedlineCount} REDLINES`
        : data && data.runtime && !data.runtime.initialized
          ? "RUNTIME UNINITIALIZED"
          : "SOUL M0–M2 ACTIVE";
      const rightSegment = data && data.safety
        ? data.safety.estopActive
          ? "E-STOP ACTIVE"
          : pulse && pulse.priority
            ? `${pulse.priority} · ${pulse.target_id || pulse.action_kind}`
            : data.workOrders && data.workOrders.awaitingMetrologyCount > 0
              ? `${data.workOrders.awaitingMetrologyCount} WO · PRINTED != CERTIFIED`
              : `${String(data.safety.actuationPolicy || "read_only").toUpperCase()} · ${formatCurrency(data.safety.budget && data.safety.budget.dailyLimit, data.safety.budget && data.safety.budget.currency)}`
        : "READ-ONLY · $0.00";

      return h(
        "div",
        { style: { display: "contents" } },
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
              "aria-label": "Open RWC Sovereign Control Surface",
              title: "Open RWC Control Surface",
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
            h("span", { style: { opacity: 0.35 } }, "|"),
            h("span", { style: { color: PALETTE.orangeGlow } }, soulSegment),
            h("span", { style: { opacity: 0.35 } }, "|"),
            h(
              "span",
              {
                style: {
                  color: tone.level === "critical"
                    ? PALETTE.red
                    : tone.level === "attention"
                      ? PALETTE.amber
                      : "rgba(244, 241, 234, 0.86)",
                },
              },
              rightSegment
            )
          ),
        children
      );
    }

    const inject = [`slots`];

    function apply(ctx) {
      if (typeof document !== "undefined") {
        document.title = "RWC";
      }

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
          { name: `sidebar.panellist`, id: RWC_PANEL_ID, order: -10, label: `RWC Control` },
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
              title: () => `RWC Control`,
              guide: [
                {
                  id: RWC_PANEL_ID,
                  order: 5,
                  title: () => `RWC Control`,
                  description: () => `Live Soul M0–M2, safety locks & active work orders`,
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
});
