window.__ModuleLoader__.load({
  id: `@realworldclaw/dsh-plugin-rwc`,
  factory: require => {
    var module = { exports: {} };
    var exports = module.exports;
    Object.defineProperty(exports, Symbol.toStringTag, { value: `Module` });
    const react = require("react");
    const h = react.createElement;

    function RwcEmblem({ size = 24 }) {
      const px = typeof size === "number" ? size : 24;
      return h(
        "svg",
        {
          width: px,
          height: px,
          viewBox: "0 0 36 36",
          fill: "none",
          xmlns: "http://www.w3.org/2000/svg",
          "aria-label": "RealWorldClaw",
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

    function RwcSidebarName() {
      return h(
        "span",
        {
          style: {
            display: "inline-flex",
            alignItems: "center",
            gap: "6px",
            fontWeight: 700,
            fontSize: "14px",
            letterSpacing: "0.02em",
            whiteSpace: "nowrap",
          },
        },
        h("span", null, "RealWorldClaw"),
        h(
          "span",
          {
            style: {
              fontSize: "10px",
              fontWeight: 600,
              letterSpacing: "0.08em",
              padding: "1px 5px",
              borderRadius: "4px",
              background: "rgba(255, 84, 22, 0.16)",
              color: "#FF6B35",
              border: "1px solid rgba(255, 84, 22, 0.35)",
            },
          },
          "RWC"
        )
      );
    }

    function RwcHeroMark({ size = 36 }) {
      return h(
        "span",
        {
          style: {
            display: "inline-flex",
            alignItems: "center",
            gap: "10px",
          },
        },
        h(RwcEmblem, { size }),
        h(
          "span",
          {
            style: {
              fontSize: "11px",
              fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
              letterSpacing: "0.14em",
              textTransform: "uppercase",
              color: "#FF6B35",
              fontWeight: 600,
            },
          },
          "REALWORLDCLAW"
        )
      );
    }

    function RwcHeroFrame({ hero, children }) {
      react.useEffect(() => {
        document.title = "RealWorldClaw Harness";
      }, []);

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
                backgroundImage:
                  "radial-gradient(circle at 50% 34%, rgba(255, 84, 22, 0.10), transparent 52%), linear-gradient(to right, rgba(255,255,255,0.03) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.03) 1px, transparent 1px)",
                backgroundSize: "100% 100%, 28px 28px, 28px 28px",
              },
            },
            h(
              "div",
              {
                style: {
                  position: "absolute",
                  top: "18px",
                  left: "50%",
                  transform: "translateX(-50%)",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "10px",
                  padding: "6px 14px",
                  borderRadius: "999px",
                  border: "1px solid rgba(255, 84, 22, 0.30)",
                  background: "rgba(18, 21, 24, 0.78)",
                  backdropFilter: "blur(8px)",
                  fontSize: "11px",
                  fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
                  letterSpacing: "0.06em",
                  color: "rgba(244, 241, 234, 0.88)",
                  whiteSpace: "nowrap",
                },
              },
              h("span", {
                style: {
                  width: "7px",
                  height: "7px",
                  borderRadius: "50%",
                  background: "#22C55E",
                  boxShadow: "0 0 8px #22C55E",
                },
              }),
              h("span", null, "REALWORLDCLAW // RepRap × OpenClaw"),
              h("span", { style: { opacity: 0.4 } }, "|"),
              h("span", { style: { color: "#FF6B35" } }, "SOUL M0–M2 ACTIVE"),
              h("span", { style: { opacity: 0.4 } }, "|"),
              h("span", null, "4 MCPs · 23 TOOLS")
            )
          ),
        children
      );
    }

    const inject = [`slots`];

    function apply(ctx) {
      if (typeof document !== "undefined") {
        document.title = "RealWorldClaw Harness";
      }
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
    }

    exports.apply = apply;
    exports.inject = inject;
    return module.exports;
  },
});
