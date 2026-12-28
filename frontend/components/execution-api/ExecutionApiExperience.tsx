"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import Link from "next/link";
import {
  ArrowRight,
  ArrowUpRight,
  Check,
  Copy,
  Cpu,
  Layers,
  Lock,
  Radio,
  ShieldCheck,
  Terminal,
  Wrench,
} from "lucide-react";
import { BrandMark } from "@/components/home/BrandMark";
import type { Locale } from "@/components/home/home-copy";
import {
  EDGE_DAEMON_URL,
  EXECUTION_API_SPEC_URL,
  FAB_API_URL,
  NODE0_URL,
  REPO_URL,
  SOUL_RUNTIME_URL,
} from "@/lib/site-links";
import { EXECUTION_API_COPY } from "./execution-api-copy";

export function ExecutionApiExperience() {
  const [locale, setLocale] = useState<Locale>("en");
  const [activeModeIdx, setActiveModeIdx] = useState(0);
  const [payloadView, setPayloadView] = useState<"request" | "response">("request");
  const [activeStageIdx, setActiveStageIdx] = useState(3);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const modeTabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const copy = EXECUTION_API_COPY[locale];
  const modes = copy.modesSection.modes;
  const activeMode = modes[activeModeIdx] ?? modes[0];
  const stages = copy.lifecycleSection.stages;
  const activeStage = stages[activeStageIdx] ?? stages[0];

  useEffect(() => {
    document.documentElement.lang = locale === "zh" ? "zh-CN" : "en";
  }, [locale]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) {
        clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  function handleModeKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let target: number | null = null;
    if (event.key === "ArrowRight") target = (index + 1) % modes.length;
    else if (event.key === "ArrowLeft") target = (index - 1 + modes.length) % modes.length;
    else if (event.key === "Home") target = 0;
    else if (event.key === "End") target = modes.length - 1;

    if (target !== null) {
      event.preventDefault();
      setActiveModeIdx(target);
      modeTabRefs.current[target]?.focus();
    }
  }

  async function handleCopy(id: string, text: string) {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const area = document.createElement("textarea");
        area.value = text;
        area.setAttribute("readonly", "");
        area.style.position = "absolute";
        area.style.left = "-9999px";
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        document.body.removeChild(area);
      }
      setCopiedId(id);
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      copyTimerRef.current = setTimeout(() => setCopiedId(null), 1800);
    } catch {
      setCopiedId(null);
    }
  }

  const displayedJson = payloadView === "request" ? activeMode.requestJson : activeMode.responseJson;

  return (
    <div className="min-h-screen bg-[var(--paper)] text-[var(--ink)] selection:bg-[#cbe5e3] selection:text-[#16171a]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-[3px] focus:bg-[var(--ink)] focus:px-3.5 focus:py-2 focus:text-sm focus:font-medium focus:text-[var(--paper-raised)] focus:no-underline"
      >
        {copy.skipToContent}
      </a>

      {/* Sticky Carbon Header */}
      <header className="sticky top-0 z-40 border-b border-[var(--rwc-carbon-rule)] bg-[#0e1114]/95 text-[var(--rwc-titanium)] backdrop-blur-md">
        <div className="mx-auto flex h-[58px] max-w-[1320px] items-center justify-between gap-2 px-4 sm:gap-4 sm:px-8 lg:h-[62px] lg:px-12">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="inline-flex shrink-0 items-center gap-2.5 font-display text-[14.5px] font-semibold tracking-[-0.015em] text-[var(--rwc-titanium)] no-underline transition-opacity hover:opacity-90 sm:gap-3 sm:text-[15.5px]"
            >
              <BrandMark priority className="h-[26px] w-[26px] sm:h-[28px] sm:w-[28px]" />
              <span>RealWorldClaw</span>
            </Link>
            <span className="hidden rounded-[2px] border border-[#ff5416]/45 bg-[#ff5416]/14 px-1.5 py-0.5 font-mono text-[10.5px] font-medium tracking-[0.06em] text-[#ff875c] sm:inline-block">
              EXECUTION API
            </span>
          </div>

          <nav aria-label={copy.navAria} className="hidden items-center gap-6 lg:flex">
            <a href="#modes" className="text-[13.5px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:text-[var(--rwc-titanium)]">
              {copy.nav.modes}
            </a>
            <a href="#lifecycle" className="text-[13.5px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:text-[var(--rwc-titanium)]">
              {copy.nav.lifecycle}
            </a>
            <a href="#gates" className="text-[13.5px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:text-[var(--rwc-titanium)]">
              {copy.nav.gates}
            </a>
            <a href="#stack" className="text-[13.5px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:text-[var(--rwc-titanium)]">
              {copy.nav.stack}
            </a>
            <a href="#open-core" className="text-[13.5px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:text-[var(--rwc-titanium)]">
              {copy.nav.openCore}
            </a>
            <Link href="/" className="text-[13.5px] font-medium text-[var(--rwc-titanium-3)] no-underline transition-colors hover:text-[var(--rwc-titanium)]">
              {copy.nav.home}
            </Link>
          </nav>

          <div className="flex shrink-0 items-center gap-2.5 sm:gap-3">
            <div
              role="group"
              aria-label={copy.langAria}
              className="inline-flex items-center rounded-[3px] border border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon-elevated)] p-[2px]"
            >
              <button
                type="button"
                onClick={() => setLocale("en")}
                aria-pressed={locale === "en"}
                className={`rounded-[2px] px-2 py-1 font-mono text-[12px] font-medium leading-none transition-colors ${
                  locale === "en"
                    ? "bg-[var(--rwc-titanium)] text-[var(--rwc-carbon)] shadow-[0_1px_2px_rgba(0,0,0,0.35)]"
                    : "text-[var(--rwc-titanium-3)] hover:text-[var(--rwc-titanium)]"
                }`}
              >
                EN
              </button>
              <button
                type="button"
                onClick={() => setLocale("zh")}
                aria-pressed={locale === "zh"}
                className={`rounded-[2px] px-2 py-1 text-[12px] font-medium leading-none transition-colors ${
                  locale === "zh"
                    ? "bg-[var(--rwc-titanium)] text-[var(--rwc-carbon)] shadow-[0_1px_2px_rgba(0,0,0,0.35)]"
                    : "text-[var(--rwc-titanium-3)] hover:text-[var(--rwc-titanium)]"
                }`}
              >
                中文
              </button>
            </div>

            <a
              href={REPO_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 rounded-[3px] border border-[var(--rwc-orange)] bg-[var(--rwc-orange)] px-2.5 py-1.5 text-[12px] font-semibold text-[var(--rwc-carbon)] no-underline transition-colors hover:border-[var(--rwc-orange-hover)] hover:bg-[var(--rwc-orange-hover)] sm:px-3 sm:text-[13px]"
            >
              <span>{copy.nav.github}</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          </div>
        </div>
      </header>

      <main id="main-content">
        {/* Hero — Swiss Precision Carbon Stage */}
        <section className="relative overflow-hidden border-b border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon)] text-[var(--rwc-titanium)]">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 opacity-[0.22]"
            style={{
              backgroundImage:
                "linear-gradient(to right, rgba(242,241,236,0.07) 1px, transparent 1px), linear-gradient(to bottom, rgba(242,241,236,0.07) 1px, transparent 1px)",
              backgroundSize: "48px 48px",
            }}
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-32 right-0 h-[420px] w-[520px] rounded-full opacity-20 blur-[110px]"
            style={{ background: "radial-gradient(circle, #ff5416 0%, transparent 72%)" }}
          />

          <div className="relative mx-auto max-w-[1320px] px-4 py-14 sm:px-8 sm:py-20 lg:px-12 lg:py-24">
            <div className="rwc-enter max-w-[900px]">
              <p className="inline-flex items-center gap-2 font-mono text-[11.5px] font-medium uppercase tracking-[0.14em] text-[#ff875c]">
                <Terminal className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{copy.hero.eyebrow}</span>
              </p>

              <h1 className="mt-4 font-display text-[36px] font-semibold leading-[1.05] tracking-[-0.03em] text-[var(--rwc-titanium)] sm:text-[52px] lg:text-[62px]">
                {copy.hero.headlineLines[0]}
                <br />
                <span className="text-[#ff6a33]">{copy.hero.headlineLines[1]}</span>
              </h1>

              <p className="mt-6 max-w-[740px] text-[16px] leading-[1.68] text-[var(--rwc-titanium-2)] sm:text-[18px]">
                {copy.hero.lead}
              </p>

              <div className="mt-8 flex flex-wrap items-center gap-3">
                <a
                  href="#modes"
                  className="inline-flex items-center gap-2 rounded-[3px] border border-[var(--rwc-orange)] bg-[var(--rwc-orange)] px-4 py-2.5 text-[14px] font-semibold text-[var(--rwc-carbon)] no-underline transition-colors hover:border-[var(--rwc-orange-hover)] hover:bg-[var(--rwc-orange-hover)]"
                >
                  <span>{copy.hero.ctaExploreModes}</span>
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </a>

                <a
                  href={EXECUTION_API_SPEC_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-[3px] border border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon-elevated)] px-4 py-2.5 text-[14px] font-medium text-[var(--rwc-titanium)] no-underline transition-colors hover:border-[#ff5416]/60"
                >
                  <span>{copy.hero.ctaSpec}</span>
                  <ArrowUpRight className="h-4 w-4 text-[#ff875c]" aria-hidden="true" />
                </a>

                <Link
                  href="/"
                  className="inline-flex items-center gap-1.5 rounded-[3px] border border-[var(--rwc-carbon-rule)] px-4 py-2.5 text-[14px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:border-[var(--rwc-titanium-3)] hover:text-[var(--rwc-titanium)]"
                >
                  <span>{copy.hero.ctaHome}</span>
                </Link>
              </div>

              <div className="mt-7 rounded-[3px] border border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon-elevated)]/90 px-4 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-block h-2 w-2 rounded-full bg-[#ff5416]" aria-hidden="true" />
                  <span className="font-mono text-[12px] font-medium text-[var(--rwc-titanium)]">
                    {copy.hero.statusPill}
                  </span>
                </div>
                <p className="mt-1.5 text-[13.5px] leading-[1.55] text-[var(--rwc-titanium-3)]">
                  {copy.hero.statusNote}
                </p>
              </div>
            </div>

            {/* 4-cell precision telemetry strip */}
            <dl className="rwc-enter rwc-enter-delay mt-10 grid grid-cols-1 gap-px border border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon-rule)] sm:grid-cols-2 lg:grid-cols-4">
              {copy.hero.metrics.map((metric) => (
                <div key={metric.label} className="bg-[var(--rwc-carbon-elevated)] px-5 py-4">
                  <dt className="font-mono text-[11px] uppercase tracking-[0.1em] text-[var(--rwc-titanium-3)]">
                    {metric.label}
                  </dt>
                  <dd className="mt-1.5 font-display text-[24px] font-semibold tracking-[-0.02em] text-[var(--rwc-titanium)]">
                    {metric.value}
                  </dd>
                  <p className="mt-1 text-[12.5px] text-[var(--rwc-titanium-2)]">{metric.note}</p>
                </div>
              ))}
            </dl>
          </div>
        </section>

        {/* Section 1: Interactive 5-Mode Execution Workbench */}
        <section id="modes" className="border-b border-[var(--rule)] bg-[var(--paper)] py-16 sm:py-20">
          <div className="mx-auto max-w-[1320px] px-4 sm:px-8 lg:px-12">
            <div className="max-w-[780px]">
              <p className="font-mono text-[11.5px] font-semibold uppercase tracking-[0.14em] text-[var(--rwc-accent)]">
                {copy.modesSection.eyebrow}
              </p>
              <h2 className="mt-2 font-display text-[30px] font-semibold tracking-[-0.025em] text-[var(--ink)] sm:text-[38px]">
                {copy.modesSection.heading}
              </h2>
              <p className="mt-3 text-[16px] leading-[1.68] text-[var(--ink-2)]">
                {copy.modesSection.intro}
              </p>
            </div>

            {/* 5-Mode Tab Bar */}
            <div
              role="tablist"
              aria-label={copy.modesSection.tablistAria}
              className="mt-8 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5"
            >
              {modes.map((m, idx) => {
                const selected = idx === activeModeIdx;
                return (
                  <button
                    key={m.id}
                    ref={(el) => {
                      modeTabRefs.current[idx] = el;
                    }}
                    type="button"
                    role="tab"
                    id={`mode-tab-${m.id}`}
                    aria-selected={selected}
                    aria-controls={`mode-panel-${m.id}`}
                    onClick={() => setActiveModeIdx(idx)}
                    onKeyDown={(ev) => handleModeKeyDown(ev, idx)}
                    className={`rounded-[3px] border px-3.5 py-3 text-left transition-all ${
                      selected
                        ? "border-[#ff5416] bg-[#0e1114] text-[#f2f1ec] shadow-[0_6px_20px_rgba(14,17,20,0.14)]"
                        : "border-[var(--rule)] bg-[var(--paper-raised)] text-[var(--ink)] hover:border-[var(--ink-3)]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`font-mono text-[11px] font-semibold tracking-[0.06em] ${
                          selected ? "text-[#ff875c]" : "text-[var(--rwc-accent)]"
                        }`}
                      >
                        0{idx + 1} · {m.mode}
                      </span>
                    </div>
                    <div className="mt-1.5 text-[14px] font-semibold leading-snug">{m.label}</div>
                    <div
                      className={`mt-0.5 font-mono text-[11.5px] ${
                        selected ? "text-[#b8bec8]" : "text-[var(--ink-3)]"
                      }`}
                    >
                      {m.adapter}
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Active Mode Detail Panel */}
            <div
              id={`mode-panel-${activeMode.id}`}
              role="tabpanel"
              aria-labelledby={`mode-tab-${activeMode.id}`}
              className="mt-5 grid grid-cols-1 gap-6 lg:grid-cols-12"
            >
              {/* Left engineering spec sheet */}
              <div className="rounded-[4px] border border-[var(--rule)] bg-[var(--paper-raised)] p-6 lg:col-span-6">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--rule)] pb-4">
                  <div>
                    <span className="rounded-[2px] bg-[#0e1114] px-2 py-0.5 font-mono text-[11px] font-semibold text-[#ff875c]">
                      {activeMode.mode}
                    </span>
                    <h3 className="mt-2 font-display text-[22px] font-semibold tracking-[-0.02em] text-[var(--ink)]">
                      {activeMode.label}
                    </h3>
                  </div>
                  <span className="font-mono text-[12px] text-[var(--ink-3)]">{activeMode.mcpTool}()</span>
                </div>

                <p className="mt-4 text-[14.5px] font-medium text-[var(--ink)]">{activeMode.tagline}</p>
                <p className="mt-2 text-[14.5px] leading-[1.65] text-[var(--ink-2)]">{activeMode.summary}</p>

                <dl className="mt-5 space-y-3 border-t border-[var(--rule)] pt-4 text-[13.5px]">
                  <div className="grid grid-cols-1 gap-1 sm:grid-cols-12">
                    <dt className="font-mono text-[11.5px] uppercase tracking-[0.08em] text-[var(--ink-3)] sm:col-span-4">
                      {copy.modesSection.adapterLabel}
                    </dt>
                    <dd className="font-mono text-[13px] font-medium text-[var(--ink)] sm:col-span-8">
                      {activeMode.adapter}
                    </dd>
                  </div>
                  <div className="grid grid-cols-1 gap-1 sm:grid-cols-12">
                    <dt className="font-mono text-[11.5px] uppercase tracking-[0.08em] text-[var(--ink-3)] sm:col-span-4">
                      {copy.modesSection.spendLabel}
                    </dt>
                    <dd className="text-[var(--ink-2)] sm:col-span-8">{activeMode.spendPosture}</dd>
                  </div>
                  <div className="grid grid-cols-1 gap-1 sm:grid-cols-12">
                    <dt className="font-mono text-[11.5px] uppercase tracking-[0.08em] text-[var(--ink-3)] sm:col-span-4">
                      {copy.modesSection.pathLabel}
                    </dt>
                    <dd className="font-mono text-[12px] text-[var(--ink-2)] sm:col-span-8">
                      {activeMode.executionPath}
                    </dd>
                  </div>
                </dl>

                <div className="mt-5 border-t border-[var(--rule)] pt-4">
                  <div className="font-mono text-[11.5px] font-semibold uppercase tracking-[0.08em] text-[var(--rwc-accent)]">
                    {copy.modesSection.guardsLabel}
                  </div>
                  <ul className="mt-2.5 space-y-2">
                    {activeMode.guards.map((g) => (
                      <li key={g} className="flex items-start gap-2 text-[13.5px] leading-snug text-[var(--ink-2)]">
                        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[var(--rwc-accent)]" aria-hidden="true" />
                        <span>{g}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>

              {/* Right Machined JSON Contract Inspector */}
              <div className="flex flex-col overflow-hidden rounded-[4px] border border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon)] text-[var(--rwc-titanium)] lg:col-span-6">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon-elevated)] px-4 py-3">
                  <div className="inline-flex items-center gap-1 rounded-[3px] border border-[var(--rwc-carbon-rule)] bg-[#0e1114] p-0.5">
                    <button
                      type="button"
                      onClick={() => setPayloadView("request")}
                      aria-pressed={payloadView === "request"}
                      className={`rounded-[2px] px-2.5 py-1 font-mono text-[11.5px] font-medium transition-colors ${
                        payloadView === "request"
                          ? "bg-[#ff5416] text-[#0e1114]"
                          : "text-[var(--rwc-titanium-3)] hover:text-[var(--rwc-titanium)]"
                      }`}
                    >
                      {copy.modesSection.requestTab}
                    </button>
                    <button
                      type="button"
                      onClick={() => setPayloadView("response")}
                      aria-pressed={payloadView === "response"}
                      className={`rounded-[2px] px-2.5 py-1 font-mono text-[11.5px] font-medium transition-colors ${
                        payloadView === "response"
                          ? "bg-[#ff5416] text-[#0e1114]"
                          : "text-[var(--rwc-titanium-3)] hover:text-[var(--rwc-titanium)]"
                      }`}
                    >
                      {copy.modesSection.responseTab}
                    </button>
                  </div>

                  <button
                    type="button"
                    onClick={() => handleCopy(`mode-${activeMode.id}-${payloadView}`, displayedJson)}
                    className="inline-flex items-center gap-1.5 rounded-[2px] border border-[var(--rwc-carbon-rule)] px-2.5 py-1 font-mono text-[11.5px] text-[var(--rwc-titanium-2)] transition-colors hover:border-[#ff5416]/60 hover:text-[var(--rwc-titanium)]"
                  >
                    {copiedId === `mode-${activeMode.id}-${payloadView}` ? (
                      <>
                        <Check className="h-3.5 w-3.5 text-[#4ade80]" aria-hidden="true" />
                        <span>{copy.modesSection.copiedLabel}</span>
                      </>
                    ) : (
                      <>
                        <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>{copy.modesSection.copyLabel}</span>
                      </>
                    )}
                  </button>
                </div>

                <pre className="flex-1 overflow-x-auto p-5 font-mono text-[12.5px] leading-[1.65] text-[#e6e9ef]">
                  <code>{displayedJson}</code>
                </pre>

                <div className="border-t border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon-elevated)] px-4 py-2.5 font-mono text-[11px] text-[var(--rwc-titanium-3)]">
                  <span>MCP server: rwc_fab · tool: {activeMode.mcpTool} · stdlib JSON-RPC 2.0</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Section 2: 7-Stage Async State Machine */}
        <section id="lifecycle" className="border-b border-[var(--rule)] bg-[var(--paper-raised)] py-16 sm:py-20">
          <div className="mx-auto max-w-[1320px] px-4 sm:px-8 lg:px-12">
            <div className="max-w-[780px]">
              <p className="font-mono text-[11.5px] font-semibold uppercase tracking-[0.14em] text-[var(--rwc-accent)]">
                {copy.lifecycleSection.eyebrow}
              </p>
              <h2 className="mt-2 font-display text-[30px] font-semibold tracking-[-0.025em] text-[var(--ink)] sm:text-[38px]">
                {copy.lifecycleSection.heading}
              </h2>
              <p className="mt-3 text-[16px] leading-[1.68] text-[var(--ink-2)]">
                {copy.lifecycleSection.intro}
              </p>
            </div>

            {/* 7-Stage interactive bar */}
            <div className="mt-8 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-7">
              {stages.map((st, idx) => {
                const selected = idx === activeStageIdx;
                return (
                  <button
                    key={st.state}
                    type="button"
                    onClick={() => setActiveStageIdx(idx)}
                    aria-pressed={selected}
                    className={`rounded-[3px] border p-3.5 text-left transition-colors ${
                      selected
                        ? "border-[#ff5416] bg-[#0e1114] text-[#f2f1ec]"
                        : "border-[var(--rule)] bg-[var(--paper)] text-[var(--ink)] hover:border-[var(--ink-3)]"
                    }`}
                  >
                    <div className="flex items-center justify-between font-mono text-[11px]">
                      <span className={selected ? "text-[#ff875c]" : "text-[var(--ink-3)]"}>{st.step}</span>
                      <span className={selected ? "text-[#b8bec8]" : "text-[var(--rwc-accent)]"}>{st.state}</span>
                    </div>
                    <div className="mt-2 text-[13px] font-semibold leading-snug">{st.title}</div>
                  </button>
                );
              })}
            </div>

            {/* Selected stage inspector */}
            <div className="mt-4 rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-5 sm:p-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="rounded-[2px] bg-[#ff5416] px-2 py-0.5 font-mono text-[11px] font-bold text-[#0e1114]">
                    {activeStage.step} · {activeStage.state}
                  </span>
                  <h3 className="font-display text-[19px] font-semibold text-[var(--ink)]">{activeStage.title}</h3>
                </div>
                <span className="font-mono text-[12px] text-[var(--ink-3)]">
                  {activeStage.actor} · {activeStage.artifact}
                </span>
              </div>
              <p className="mt-3 text-[15px] leading-[1.65] text-[var(--ink-2)]">{activeStage.detail}</p>
            </div>

            {/* Recovery paths */}
            <div className="mt-8">
              <h3 className="font-mono text-[12px] font-semibold uppercase tracking-[0.12em] text-[var(--caution)]">
                {copy.lifecycleSection.recoveryHeading}
              </h3>
              <div className="mt-3 grid grid-cols-1 gap-4 md:grid-cols-3">
                {copy.lifecycleSection.recoveryPaths.map((rp) => (
                  <div
                    key={rp.code}
                    className="rounded-[3px] border border-[var(--rule)] bg-[var(--paper)] p-4"
                  >
                    <span className="inline-block rounded-[2px] border border-[#b8610e]/35 bg-[var(--caution-tint)] px-2 py-0.5 font-mono text-[11px] font-semibold text-[var(--caution)]">
                      {rp.code}
                    </span>
                    <h4 className="mt-2.5 text-[14.5px] font-semibold text-[var(--ink)]">{rp.title}</h4>
                    <p className="mt-1.5 text-[13.5px] leading-[1.6] text-[var(--ink-2)]">{rp.detail}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* Section 3: Deterministic Audit-Hardened Safety Gates (Carbon Band) */}
        <section id="gates" className="border-b border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon)] py-16 text-[var(--rwc-titanium)] sm:py-20">
          <div className="mx-auto max-w-[1320px] px-4 sm:px-8 lg:px-12">
            <div className="max-w-[780px]">
              <p className="inline-flex items-center gap-2 font-mono text-[11.5px] font-semibold uppercase tracking-[0.14em] text-[#ff875c]">
                <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{copy.gatesSection.eyebrow}</span>
              </p>
              <h2 className="mt-2 font-display text-[30px] font-semibold tracking-[-0.025em] text-[var(--rwc-titanium)] sm:text-[38px]">
                {copy.gatesSection.heading}
              </h2>
              <p className="mt-3 text-[16px] leading-[1.68] text-[var(--rwc-titanium-2)]">
                {copy.gatesSection.intro}
              </p>
            </div>

            <div className="mt-10 grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {copy.gatesSection.gates.map((gate) => (
                <article
                  key={gate.code}
                  className="rounded-[4px] border border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon-elevated)] p-5"
                >
                  <div className="font-mono text-[11px] font-semibold tracking-[0.08em] text-[#ff875c]">
                    {gate.code}
                  </div>
                  <h3 className="mt-2 font-display text-[18px] font-semibold text-[var(--rwc-titanium)]">
                    {gate.title}
                  </h3>
                  <div className="mt-1.5 font-mono text-[11.5px] text-[#88c8c3]">{gate.enforcement}</div>
                  <p className="mt-3 text-[14px] leading-[1.62] text-[var(--rwc-titanium-2)]">{gate.detail}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* Section 4: 5 Managed MCP Servers (35 Tools) + rwc-edge + Node-0 */}
        <section id="stack" className="border-b border-[var(--rule)] bg-[var(--paper)] py-16 sm:py-20">
          <div className="mx-auto max-w-[1320px] px-4 sm:px-8 lg:px-12">
            <div className="max-w-[780px]">
              <p className="font-mono text-[11.5px] font-semibold uppercase tracking-[0.14em] text-[var(--rwc-accent)]">
                {copy.stackSection.eyebrow}
              </p>
              <h2 className="mt-2 font-display text-[30px] font-semibold tracking-[-0.025em] text-[var(--ink)] sm:text-[38px]">
                {copy.stackSection.heading}
              </h2>
              <p className="mt-3 text-[16px] leading-[1.68] text-[var(--ink-2)]">
                {copy.stackSection.intro}
              </p>
            </div>

            {/* 5 MCP Servers Table */}
            <div className="mt-8 overflow-hidden rounded-[4px] border border-[var(--rule)] bg-[var(--paper-raised)]">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--rule)] bg-[var(--paper-sunk)] px-5 py-3.5">
                <div className="inline-flex items-center gap-2 font-display text-[16px] font-semibold text-[var(--ink)]">
                  <Layers className="h-4 w-4 text-[var(--rwc-accent)]" aria-hidden="true" />
                  <span>{copy.stackSection.mcpHeading}</span>
                </div>
                <span className="rounded-[2px] bg-[#0e1114] px-2.5 py-0.5 font-mono text-[11.5px] font-semibold text-[#ff875c]">
                  {copy.stackSection.mcpTotalBadge}
                </span>
              </div>

              <div className="divide-y divide-[var(--rule)]">
                {copy.stackSection.servers.map((srv) => (
                  <div
                    key={srv.server}
                    className="grid grid-cols-1 gap-3 px-5 py-4 lg:grid-cols-12 lg:items-center"
                  >
                    <div className="lg:col-span-3">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[14px] font-semibold text-[var(--ink)]">
                          {srv.server}
                        </span>
                        <span className="rounded-[2px] border border-[var(--rule)] bg-[var(--paper)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--rwc-accent)]">
                          {srv.toolsCount} tools
                        </span>
                      </div>
                      <div className="mt-0.5 font-mono text-[11px] text-[var(--ink-3)]">{srv.transport}</div>
                    </div>
                    <p className="text-[14px] leading-[1.55] text-[var(--ink-2)] lg:col-span-5">{srv.role}</p>
                    <div className="flex flex-wrap gap-1.5 lg:col-span-4 lg:justify-end">
                      {srv.keyTools.map((tool) => (
                        <code
                          key={tool}
                          className="rounded-[2px] border border-[var(--rule)] bg-[var(--paper)] px-2 py-0.5 font-mono text-[11.5px] text-[var(--ink)]"
                        >
                          {tool}
                        </code>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Side-by-side rwc-edge UNS + RWC Node-0 cards */}
            <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
              {/* rwc-edge */}
              <div className="flex flex-col justify-between rounded-[4px] border border-[var(--rule)] bg-[var(--paper-raised)] p-6">
                <div>
                  <div className="inline-flex items-center gap-1.5 font-mono text-[11px] font-semibold uppercase tracking-[0.1em] text-[var(--rwc-accent)]">
                    <Radio className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{copy.stackSection.edgeCard.badge}</span>
                  </div>
                  <h3 className="mt-2 font-display text-[21px] font-semibold text-[var(--ink)]">
                    {copy.stackSection.edgeCard.title}
                  </h3>
                  <p className="mt-2.5 text-[14.5px] leading-[1.65] text-[var(--ink-2)]">
                    {copy.stackSection.edgeCard.summary}
                  </p>
                  <ul className="mt-4 space-y-1.5">
                    {copy.stackSection.edgeCard.topics.map((topic) => (
                      <li
                        key={topic}
                        className="rounded-[2px] border border-[var(--rule)] bg-[var(--paper)] px-3 py-1.5 font-mono text-[12px] text-[var(--ink)]"
                      >
                        {topic}
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="mt-5 rounded-[3px] border border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon)] p-3.5 text-[var(--rwc-titanium)]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] text-[var(--rwc-titanium-3)]">
                      {copy.stackSection.edgeCard.commandLabel}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleCopy("edge-cmd", copy.stackSection.edgeCard.command)}
                      className="inline-flex items-center gap-1 font-mono text-[11px] text-[#ff875c] hover:text-[var(--rwc-titanium)]"
                    >
                      {copiedId === "edge-cmd" ? (
                        <Check className="h-3.5 w-3.5 text-[#4ade80]" aria-hidden="true" />
                      ) : (
                        <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                      <span>{copiedId === "edge-cmd" ? copy.modesSection.copiedLabel : "Copy"}</span>
                    </button>
                  </div>
                  <code className="mt-1.5 block overflow-x-auto font-mono text-[12px] text-[#f2f1ec]">
                    {copy.stackSection.edgeCard.command}
                  </code>
                </div>
              </div>

              {/* RWC Node-0 */}
              <div className="flex flex-col justify-between rounded-[4px] border border-[var(--rule)] bg-[var(--paper-raised)] p-6">
                <div>
                  <div className="inline-flex items-center gap-1.5 font-mono text-[11px] font-semibold uppercase tracking-[0.1em] text-[#b84414]">
                    <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{copy.stackSection.node0Card.badge}</span>
                  </div>
                  <h3 className="mt-2 font-display text-[21px] font-semibold text-[var(--ink)]">
                    {copy.stackSection.node0Card.title}
                  </h3>
                  <p className="mt-2.5 text-[14.5px] leading-[1.65] text-[var(--ink-2)]">
                    {copy.stackSection.node0Card.summary}
                  </p>
                  <dl className="mt-4 grid grid-cols-2 gap-2.5">
                    {copy.stackSection.node0Card.metrics.map((m) => (
                      <div key={m.label} className="rounded-[2px] border border-[var(--rule)] bg-[var(--paper)] p-3">
                        <dt className="font-mono text-[10.5px] uppercase tracking-[0.06em] text-[var(--ink-3)]">
                          {m.label}
                        </dt>
                        <dd className="mt-1 font-mono text-[12.5px] font-semibold text-[var(--ink)]">{m.value}</dd>
                      </div>
                    ))}
                  </dl>
                </div>

                <div className="mt-5 rounded-[3px] border border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon)] p-3.5 text-[var(--rwc-titanium)]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] text-[var(--rwc-titanium-3)]">
                      {copy.stackSection.node0Card.commandLabel}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleCopy("node0-cmd", copy.stackSection.node0Card.command)}
                      className="inline-flex items-center gap-1 font-mono text-[11px] text-[#ff875c] hover:text-[var(--rwc-titanium)]"
                    >
                      {copiedId === "node0-cmd" ? (
                        <Check className="h-3.5 w-3.5 text-[#4ade80]" aria-hidden="true" />
                      ) : (
                        <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                      <span>{copiedId === "node0-cmd" ? copy.modesSection.copiedLabel : "Copy"}</span>
                    </button>
                  </div>
                  <code className="mt-1.5 block overflow-x-auto font-mono text-[12px] text-[#f2f1ec]">
                    {copy.stackSection.node0Card.command}
                  </code>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Section 5: Clean Open-Core Boundary */}
        <section id="open-core" className="border-b border-[var(--rule)] bg-[var(--paper-raised)] py-16 sm:py-20">
          <div className="mx-auto max-w-[1320px] px-4 sm:px-8 lg:px-12">
            <div className="max-w-[780px]">
              <p className="inline-flex items-center gap-1.5 font-mono text-[11.5px] font-semibold uppercase tracking-[0.14em] text-[var(--rwc-accent)]">
                <Wrench className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{copy.openCoreSection.eyebrow}</span>
              </p>
              <h2 className="mt-2 font-display text-[30px] font-semibold tracking-[-0.025em] text-[var(--ink)] sm:text-[38px]">
                {copy.openCoreSection.heading}
              </h2>
              <p className="mt-3 text-[16px] leading-[1.68] text-[var(--ink-2)]">
                {copy.openCoreSection.intro}
              </p>
            </div>

            <div className="mt-9 grid grid-cols-1 gap-6 lg:grid-cols-2">
              {copy.openCoreSection.tiers.map((tier, idx) => {
                const isCore = idx === 0;
                return (
                  <div
                    key={tier.title}
                    className={`flex flex-col justify-between rounded-[4px] border p-6 sm:p-7 ${
                      isCore
                        ? "border-[#0e1114] bg-[#0e1114] text-[#f2f1ec]"
                        : "border-[var(--rule)] bg-[var(--paper)] text-[var(--ink)]"
                    }`}
                  >
                    <div>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span
                          className={`rounded-[2px] px-2 py-0.5 font-mono text-[11px] font-semibold tracking-[0.06em] ${
                            isCore
                              ? "bg-[#ff5416] text-[#0e1114]"
                              : "border border-[var(--rule)] bg-[var(--paper-raised)] text-[var(--rwc-accent)]"
                          }`}
                        >
                          {tier.badge}
                        </span>
                        <span
                          className={`font-mono text-[11.5px] ${
                            isCore ? "text-[#b8bec8]" : "text-[var(--ink-3)]"
                          }`}
                        >
                          {tier.licenseOrStatus}
                        </span>
                      </div>

                      <h3 className="mt-4 font-display text-[24px] font-semibold tracking-[-0.02em]">
                        {tier.title}
                      </h3>
                      <p
                        className={`mt-2.5 text-[14.5px] leading-[1.65] ${
                          isCore ? "text-[#b8bec8]" : "text-[var(--ink-2)]"
                        }`}
                      >
                        {tier.summary}
                      </p>

                      <ul className="mt-5 space-y-2.5">
                        {tier.bullets.map((b) => (
                          <li key={b} className="flex items-start gap-2.5 text-[14px] leading-snug">
                            <Check
                              className={`mt-0.5 h-4 w-4 shrink-0 ${
                                isCore ? "text-[#ff875c]" : "text-[var(--rwc-accent)]"
                              }`}
                              aria-hidden="true"
                            />
                            <span className={isCore ? "text-[#e6e9ef]" : "text-[var(--ink-2)]"}>{b}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    <div className="mt-7 pt-4">
                      <a
                        href={tier.ctaHref}
                        target={tier.external ? "_blank" : undefined}
                        rel={tier.external ? "noopener noreferrer" : undefined}
                        className={`inline-flex items-center gap-1.5 rounded-[3px] px-4 py-2.5 text-[13.5px] font-semibold no-underline transition-colors ${
                          isCore
                            ? "border border-[#ff5416] bg-[#ff5416] text-[#0e1114] hover:bg-[#ff6a33]"
                            : "border border-[var(--ink)] bg-transparent text-[var(--ink)] hover:bg-[var(--ink)] hover:text-[var(--paper-raised)]"
                        }`}
                      >
                        <span>{tier.ctaLabel}</span>
                        <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                      </a>
                    </div>
                  </div>
                );
              })}
            </div>

            <p className="mt-6 rounded-[3px] border border-[var(--rule)] bg-[var(--paper)] px-4 py-3 font-mono text-[12px] leading-[1.6] text-[var(--ink-2)]">
              {copy.openCoreSection.neutralityNote}
            </p>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="bg-[#0e1114] py-12 text-[var(--rwc-titanium-2)]">
        <div className="mx-auto max-w-[1320px] px-4 sm:px-8 lg:px-12">
          <div className="flex flex-col justify-between gap-6 border-b border-[var(--rwc-carbon-rule)] pb-8 md:flex-row md:items-center">
            <div className="max-w-[620px]">
              <div className="flex items-center gap-2.5 font-display text-[15px] font-semibold text-[var(--rwc-titanium)]">
                <BrandMark className="h-6 w-6" />
                <span>{copy.footer.mission}</span>
              </div>
              <p className="mt-2 text-[13px] leading-[1.6] text-[var(--rwc-titanium-3)]">
                {copy.footer.honesty}
              </p>
            </div>

            <nav aria-label="Footer" className="flex flex-wrap gap-x-5 gap-y-2 text-[13px]">
              <Link href="/" className="text-[var(--rwc-titanium-2)] no-underline hover:text-[#ff875c]">
                {copy.footer.links.home}
              </Link>
              <a href={EXECUTION_API_SPEC_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--rwc-titanium-2)] no-underline hover:text-[#ff875c]">
                {copy.footer.links.spec}
              </a>
              <a href={FAB_API_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--rwc-titanium-2)] no-underline hover:text-[#ff875c]">
                {copy.footer.links.fabApi}
              </a>
              <a href={EDGE_DAEMON_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--rwc-titanium-2)] no-underline hover:text-[#ff875c]">
                {copy.footer.links.edgeDaemon}
              </a>
              <a href={NODE0_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--rwc-titanium-2)] no-underline hover:text-[#ff875c]">
                {copy.footer.links.node0}
              </a>
              <a href={SOUL_RUNTIME_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--rwc-titanium-2)] no-underline hover:text-[#ff875c]">
                {copy.footer.links.soulRuntime}
              </a>
              <a href={REPO_URL} target="_blank" rel="noopener noreferrer" className="text-[#ff875c] no-underline hover:text-[var(--rwc-titanium)]">
                {copy.footer.links.github}
              </a>
            </nav>
          </div>
        </div>
      </footer>
    </div>
  );
}
