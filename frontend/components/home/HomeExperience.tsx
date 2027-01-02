"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import Image from "next/image";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUpRight,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Minus,
} from "lucide-react";
import { H1A_SPECS } from "@/lib/h1a-specs";
import {
  AGENTS_MD_URL,
  ANTIGRAVITY_PLUGIN_URL,
  CORE_BOARD_V2_URL,
  DISCUSSIONS_URL,
  H1A_BOM_URL,
  H1A_CALC_URL,
  H1A_DESCRIPTION_URL,
  H1A_DRAWINGS_URL,
  H1A_ELECTRONICS_URL,
  H1A_HARDWARE_URL,
  H1A_HARNESS_URL,
  H1A_MANIFEST_URL,
  H1A_POWER_URL,
  H1A_PROTOCOL_URL,
  H1A_RELEASE_URL,
  H1A_SOFTWARE_URL,
  H1A_STAGE0A_PACK_URL,
  H1A_STATUS_URL,
  H1A_TRADEOFF_URL,
  ID_CMF_SPEC_URL,
  LICENSING_URL,
  LLMS_FULL_TXT_PATH,
  LLMS_TXT_PATH,
  MODULE_STANDARD_V2_URL,
  ORGAN_COMPILER_GLB_URL,
  ORGAN_COMPILER_URL,
  ORGAN_LOOP_URL,
  RELEASES_URL,
  REPO_URL,
  RUST_PILOT_RELEASE_V030_URL,
  RUST_PILOT_RELEASE_WORKFLOW_URL,
  RUST_PILOT_URL,
  SIM_ENVS_URL,
  SMELL_TASTE_RESEARCH_URL,
  SOFTWARE_BRIDGES_URL,
  TASTE_CAD_README_URL,
  TASTE_MODULE_URL,
  X_URL,
} from "@/lib/site-links";
import { BrandMark } from "./BrandMark";
import { HOME_COPY, type Locale } from "./home-copy";
import { TopologyDiagram } from "./TopologyDiagram";

export function HomeExperience() {
  const [locale, setLocale] = useState<Locale>("en");
  const [activeHeroPlateIdx, setActiveHeroPlateIdx] = useState(0);
  const [activeViewIdx, setActiveViewIdx] = useState(0);
  const [copiedKey, setCopiedKey] = useState<"pilot" | "organ" | "python" | null>(null);
  const heroTabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const copy = HOME_COPY[locale];
  const heroPlates = copy.hero.plates;
  const activeHeroPlate = heroPlates[activeHeroPlateIdx] ?? heroPlates[0];
  const views = copy.showcase.views;
  const activeView = views[activeViewIdx] ?? views[0];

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

  function handleHeroPlateKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let target: number | null = null;
    if (event.key === "ArrowRight") target = (index + 1) % heroPlates.length;
    else if (event.key === "ArrowLeft") target = (index - 1 + heroPlates.length) % heroPlates.length;
    else if (event.key === "Home") target = 0;
    else if (event.key === "End") target = heroPlates.length - 1;

    if (target !== null) {
      event.preventDefault();
      setActiveHeroPlateIdx(target);
      heroTabRefs.current[target]?.focus();
    }
  }

  function selectView(index: number) {
    const next = (index + views.length) % views.length;
    setActiveViewIdx(next);
  }

  function handleTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let target: number | null = null;
    if (event.key === "ArrowRight") target = (index + 1) % views.length;
    else if (event.key === "ArrowLeft") target = (index - 1 + views.length) % views.length;
    else if (event.key === "Home") target = 0;
    else if (event.key === "End") target = views.length - 1;

    if (target !== null) {
      event.preventDefault();
      setActiveViewIdx(target);
      tabRefs.current[target]?.focus();
    }
  }

  async function handleCopyCommand(key: "pilot" | "organ" | "python", command: string) {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(command);
      } else {
        const area = document.createElement("textarea");
        area.value = command;
        area.setAttribute("readonly", "");
        area.style.position = "absolute";
        area.style.left = "-9999px";
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        document.body.removeChild(area);
      }
      setCopiedKey(key);
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      copyTimerRef.current = setTimeout(() => setCopiedKey(null), 2000);
    } catch {
      setCopiedKey(null);
    }
  }

  const dimsText = `${H1A_SPECS.dimensionsMm.height} × ${H1A_SPECS.dimensionsMm.width} × ${H1A_SPECS.dimensionsMm.depth} mm`;

  return (
    <div className="min-h-screen bg-[var(--paper)] text-[var(--ink)] selection:bg-[#cbe5e3] selection:text-[#16171a]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-[3px] focus:bg-[var(--ink)] focus:px-3.5 focus:py-2 focus:text-sm focus:font-medium focus:text-[var(--paper-raised)] focus:no-underline"
      >
        {copy.skipToContent}
      </a>

      {/* Sticky top navigation */}
      <header className="sticky top-0 z-40 border-b border-[var(--rwc-carbon-rule)] bg-[#0e1114]/95 text-[var(--rwc-titanium)] backdrop-blur-md">
        <div className="mx-auto flex h-[58px] max-w-[1320px] items-center justify-between gap-2 px-4 sm:gap-4 sm:px-8 lg:h-[62px] lg:px-12">
          <Link
            href="/"
            className="inline-flex shrink-0 items-center gap-2.5 font-display text-[14.5px] font-semibold tracking-[-0.015em] text-[var(--rwc-titanium)] no-underline transition-opacity hover:opacity-90 sm:gap-3 sm:text-[15.5px]"
          >
            <BrandMark priority className="h-[26px] w-[26px] sm:h-[28px] sm:w-[28px]" />
            <span>RealWorldClaw</span>
            <span className="hidden rounded-[2px] border border-[#ff5416]/40 bg-[#ff5416]/12 px-1.5 py-0.5 font-mono text-[10.5px] font-medium tracking-[0.06em] text-[#ff875c] sm:inline-block">
              RWC
            </span>
          </Link>

          <nav aria-label={copy.navAria} className="hidden items-center gap-7 md:flex">
            <a
              href="#rwc-h1a"
              className="text-[14px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:text-[var(--rwc-titanium)]"
            >
              {copy.nav.h1a}
            </a>
            <a
              href="#modules"
              className="text-[14px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:text-[var(--rwc-titanium)]"
            >
              {copy.nav.modules}
            </a>
            <a
              href="#pilot"
              className="text-[14px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:text-[var(--rwc-titanium)]"
            >
              {copy.nav.pilot}
            </a>
            <Link
              href="/execution-api"
              className="text-[14px] font-medium text-[#ff875c] no-underline transition-colors hover:text-[var(--rwc-titanium)]"
            >
              {copy.nav.executionApi}
            </Link>
            <a
              href="#stack"
              className="text-[14px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:text-[var(--rwc-titanium)]"
            >
              {copy.nav.stack}
            </a>
            <a
              href="#status"
              className="text-[14px] font-medium text-[var(--rwc-titanium-2)] no-underline transition-colors hover:text-[var(--rwc-titanium)]"
            >
              {copy.nav.status}
            </a>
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
          {/* Etched carbon calibration grid + warm safety-orange ambient edge glow */}
          <div className="pointer-events-none absolute inset-0 select-none" aria-hidden="true">
            <Image
              src="/images/rwc/rwc-harness-backdrop.webp"
              alt=""
              fill
              priority
              unoptimized
              sizes="100vw"
              className="object-cover object-center opacity-55"
            />
            <div className="absolute inset-0 bg-gradient-to-b from-[#0e1114]/75 via-[#0e1114]/55 to-[#0e1114]/94" />
            <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[#ff5416]/50 to-transparent" />
          </div>

          <div className="relative mx-auto max-w-[1320px] px-4 pt-6 pb-7 sm:px-8 lg:px-12 lg:pt-8 lg:pb-10 xl:pt-11 xl:pb-12">
            <div className="grid items-stretch gap-6 sm:gap-7 lg:grid-cols-12 lg:gap-10">
              <div className="flex min-w-0 flex-col justify-between lg:col-span-5 lg:py-2 xl:py-3">
                <div className="rwc-enter">
                  <p className="inline-flex items-center gap-2 rounded-[2px] border border-[var(--rwc-carbon-rule)] bg-[#15191f]/90 px-2.5 py-1 font-mono text-[11px] font-medium tracking-[0.04em] text-[var(--rwc-titanium-2)]">
                    <span className="h-[6px] w-[6px] shrink-0 rounded-[1px] bg-[var(--rwc-orange)]" aria-hidden="true" />
                    <span>{copy.hero.eyebrow}</span>
                  </p>

                  <h1
                    className={`mt-4 font-display font-semibold text-[var(--rwc-titanium)] ${
                      locale === "zh"
                        ? "text-[2.15rem] leading-[1.12] tracking-[-0.02em] sm:text-[2.85rem] lg:text-[2.55rem] xl:text-[3.3rem]"
                        : "text-[2.45rem] leading-[1.0] tracking-[-0.032em] sm:text-[3.35rem] lg:text-[3.1rem] xl:text-[4.05rem]"
                    }`}
                  >
                    <span className="block">{copy.hero.headlineLines[0]}</span>
                    <span className="block">{copy.hero.headlineLines[1]}</span>
                  </h1>

                  <p className="mt-4 max-w-[46ch] text-[14.5px] leading-[1.58] text-[#c7cdd6] text-pretty sm:mt-4 sm:text-[16px] lg:mt-5 lg:text-[16.5px] xl:text-[17px]">
                    {copy.hero.lead}
                    {copy.hero.leadTail && (
                      <span className="mt-0.5 block text-[var(--rwc-titanium)] sm:whitespace-nowrap">
                        {copy.hero.leadTail}
                      </span>
                    )}
                  </p>

                  <div className="mt-6 flex flex-wrap items-center gap-2.5 sm:mt-7 sm:gap-3 lg:mt-8 xl:mt-9">
                    <a
                      href={REPO_URL}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-[3px] border border-[var(--rwc-orange)] bg-[var(--rwc-orange)] px-3.5 py-2 text-[13.5px] font-semibold text-[var(--rwc-carbon)] no-underline transition-colors hover:border-[var(--rwc-orange-hover)] hover:bg-[var(--rwc-orange-hover)] sm:px-5 sm:py-2.5 sm:text-[14px]"
                    >
                      <span>{copy.hero.ctaGithub}</span>
                      <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                    </a>

                    <a
                      href="#rwc-h1a"
                      className="inline-flex items-center gap-1.5 rounded-[3px] border border-[#3a4350] bg-[#15191f]/85 px-3.5 py-2 text-[13.5px] font-medium text-[var(--rwc-titanium)] no-underline transition-colors hover:border-[var(--rwc-titanium)] hover:bg-[#1c222b] sm:px-5 sm:py-2.5 sm:text-[14px]"
                    >
                      <span>{copy.hero.ctaExplore}</span>
                      <ArrowDown className="h-4 w-4" aria-hidden="true" />
                    </a>

                    <Link
                      href={locale === "zh" ? "/lab?lang=zh" : "/lab"}
                      className="inline-flex items-center gap-1.5 py-2 text-[14px] font-medium text-[var(--rwc-titanium)] hover:text-[var(--rwc-orange)]"
                    >
                      {locale === "zh" ? "体验三板实验室" : "Board lab"} <ArrowUpRight size={15} aria-hidden="true" />
                    </Link>

                    <a
                      href={DISCUSSIONS_URL}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="hidden items-center gap-1 px-1.5 py-2 text-[14px] font-medium text-[var(--rwc-titanium-2)] underline decoration-[#3a4350] underline-offset-4 transition-colors hover:text-[var(--rwc-titanium)] hover:decoration-[var(--rwc-orange)] xl:inline-flex"
                    >
                      <span>{copy.hero.ctaDiscussions}</span>
                    </a>
                  </div>
                </div>

                <div className="rwc-enter rwc-enter-delay mt-5 sm:mt-6 lg:mt-8 xl:mt-10">
                  <p className="inline-flex items-center gap-2 rounded-[3px] border border-[#ff5416]/35 bg-[#ff5416]/12 px-2.5 py-1.5 text-[11.5px] font-medium leading-[1.35] text-[#ffb99e] sm:px-3 sm:text-[12.5px]">
                    <span className="h-[6px] w-[6px] shrink-0 rounded-full bg-[var(--rwc-orange)]" aria-hidden="true" />
                    <span>{copy.hero.statusPill}</span>
                  </p>
                  <p className="mt-2 hidden text-[12.5px] leading-[1.5] text-[var(--rwc-titanium-3)] sm:block">
                    {copy.hero.statusNote}
                  </p>
                </div>
              </div>

              {/* Hero Studio Plate (Seedream 5.5 RWC Workbench + instant toggle to RWC-H1A CAD) */}
              <figure className="m-0 flex min-w-0 flex-col overflow-hidden rounded-[4px] border border-[#2a313c] bg-[#0e1114] shadow-[0_24px_64px_rgba(0,0,0,0.48)] lg:col-span-7">
                <div
                  id={`hero-panel-${activeHeroPlate.id}`}
                  role="tabpanel"
                  aria-labelledby={`hero-tab-${activeHeroPlate.id}`}
                  className="relative aspect-[16/10] w-full flex-1 overflow-hidden bg-[#111419] lg:aspect-auto lg:min-h-[420px] xl:min-h-[520px]"
                >
                  {heroPlates.map((plate, idx) => (
                    <Image
                      key={plate.id}
                      src={plate.src}
                      alt={plate.alt}
                      fill
                      priority={idx === 0}
                      loading={idx === 0 ? undefined : "eager"}
                      unoptimized
                      sizes="(min-width: 1024px) 58vw, 100vw"
                      aria-hidden={idx !== activeHeroPlateIdx}
                      className={`rwc-plate-img object-cover ${plate.objectPosition ?? "object-center"} ${
                        idx === activeHeroPlateIdx
                          ? "rwc-plate-enter opacity-100 scale-100"
                          : "pointer-events-none opacity-0 scale-[1.012]"
                      }`}
                    />
                  ))}
                  <div className="pointer-events-none absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-[#0e1114]/65 to-transparent" aria-hidden="true" />
                  <span className="absolute top-3 left-3 inline-flex items-center gap-1.5 rounded-[2px] border border-white/15 bg-[#0e1114]/85 px-2.5 py-1 font-mono text-[11px] font-medium text-[var(--rwc-titanium)] backdrop-blur-sm">
                    <span className="h-[5px] w-[5px] shrink-0 rounded-full bg-[var(--rwc-orange)]" aria-hidden="true" />
                    <span>{activeHeroPlate.badge}</span>
                  </span>
                  {activeHeroPlate.id === "h1a" && (
                    <span className="absolute top-3 right-3 hidden rounded-[2px] border border-white/15 bg-[#0e1114]/80 px-2 py-1 font-mono text-[11px] tabular-nums text-[var(--rwc-titanium-2)] backdrop-blur-sm sm:inline-block">
                      {dimsText}
                    </span>
                  )}
                </div>

                <figcaption className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-t border-[var(--rwc-carbon-rule)] bg-[#12161c] px-3.5 py-2.5 text-[12px] text-[var(--rwc-titanium-3)] sm:px-4">
                  <span className="inline-flex min-w-0 items-center gap-2">
                    <BrandMark className="h-[20px] w-[20px]" />
                    <span className="shrink-0 font-mono font-medium text-[var(--rwc-titanium)]">
                      {activeHeroPlate.label}
                    </span>
                    <span aria-hidden="true">·</span>
                    <span className="truncate text-[var(--rwc-titanium-2)]">{activeHeroPlate.note}</span>
                  </span>

                  <div
                    role="tablist"
                    aria-label={copy.hero.plateSwitchAria}
                    className="inline-flex shrink-0 items-center rounded-[3px] border border-[var(--rwc-carbon-rule)] bg-[#0e1114] p-[2px]"
                  >
                    {heroPlates.map((plate, idx) => {
                      const selected = idx === activeHeroPlateIdx;
                      return (
                        <button
                          key={plate.id}
                          ref={(el) => {
                            heroTabRefs.current[idx] = el;
                          }}
                          id={`hero-tab-${plate.id}`}
                          type="button"
                          role="tab"
                          aria-selected={selected}
                          aria-controls={`hero-panel-${plate.id}`}
                          tabIndex={selected ? 0 : -1}
                          onClick={() => setActiveHeroPlateIdx(idx)}
                          onKeyDown={(event) => handleHeroPlateKeyDown(event, idx)}
                          className={`rounded-[2px] px-2 py-1 font-mono text-[11px] font-medium leading-none transition-colors ${
                            selected
                              ? "bg-[var(--rwc-orange)] text-[var(--rwc-carbon)]"
                              : "text-[var(--rwc-titanium-3)] hover:text-[var(--rwc-titanium)]"
                          }`}
                        >
                          {plate.tabLabel}
                        </button>
                      );
                    })}
                  </div>
                </figcaption>
              </figure>
            </div>

            {/* Hero Bottom Spec Strip */}
            <dl className="mt-7 grid grid-cols-2 border-t border-[var(--rwc-carbon-rule)] pt-1 lg:mt-8 lg:grid-cols-4">
              {copy.hero.ledger.map((item, idx) => (
                <div
                  key={item.label}
                  className={`py-3.5 sm:py-4 ${
                    idx % 2 === 1 ? "border-l border-[var(--rwc-carbon-rule)] pl-4 sm:pl-6" : "pr-4 sm:pr-6"
                  } ${
                    idx >= 2
                      ? "border-t border-[var(--rwc-carbon-rule)] lg:border-t-0 lg:border-l lg:pl-6"
                      : ""
                  } ${idx === 1 ? "lg:pr-6" : ""} ${idx === 2 ? "lg:pr-6" : ""} ${idx === 3 ? "lg:pr-0" : ""}`}
                >
                  <dt className="flex items-center gap-1.5 text-[12px] font-medium text-[var(--rwc-titanium-3)]">
                    <span className="h-[4px] w-[4px] shrink-0 rounded-[1px] bg-[var(--rwc-orange)]/80" aria-hidden="true" />
                    <span>{item.label}</span>
                  </dt>
                  <dd className="mt-1 font-mono text-[17px] font-medium tracking-[-0.015em] tabular-nums text-[var(--rwc-titanium)] sm:text-[19px]">
                    {item.value}
                  </dd>
                  <dd className="mt-0.5 text-[12px] leading-[1.4] text-[var(--rwc-titanium-2)]">{item.note}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        {/* RWC-H1A Interactive Showcase & Specs */}
        <section
          id="rwc-h1a"
          className="mx-auto max-w-[1320px] scroll-mt-20 px-4 pt-12 pb-6 sm:px-8 lg:px-12 lg:pt-20"
        >
          <div className="grid gap-4 border-t-2 border-[var(--ink)] pt-7 lg:grid-cols-12 lg:items-end lg:gap-10">
            <h2 className="font-display text-[2rem] font-semibold leading-[1.06] tracking-[-0.026em] text-[var(--ink)] sm:text-[2.5rem] lg:col-span-4">
              {copy.showcase.heading}
            </h2>
            <p className="max-w-[66ch] text-[15.5px] leading-[1.6] text-[var(--ink-2)] lg:col-span-8">
              {copy.showcase.intro}
            </p>
          </div>

          <div className="mt-8 grid items-stretch gap-6 lg:grid-cols-12 lg:gap-8">
            {/* Main studio viewer + thumbnail rail */}
            <div className="min-w-0 lg:col-span-9">
              <div
                id={`panel-${activeView.id}`}
                role="tabpanel"
                aria-labelledby={`tab-${activeView.id}`}
                className="overflow-hidden rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)]"
              >
                <div className="relative aspect-[3/2] w-full bg-gradient-to-b from-[#2f2d30] via-[#403e41] to-[#6b696c]">
                  {views.map((view, idx) => (
                    <Image
                      key={view.id}
                      src={view.src}
                      alt={view.alt}
                      fill
                      unoptimized
                      loading={idx === 0 ? undefined : "eager"}
                      priority={idx === 0}
                      sizes="(min-width: 1024px) 72vw, 100vw"
                      aria-hidden={idx !== activeViewIdx}
                      className={`rwc-plate-img object-cover object-center ${
                        idx === activeViewIdx ? "opacity-100 scale-100" : "pointer-events-none opacity-0 scale-[1.012]"
                      }`}
                    />
                  ))}
                </div>
                <p className="border-t border-[var(--rule)] px-4 py-2.5 text-[13px] leading-[1.5] text-[var(--ink-2)]">
                  {activeView.caption}
                </p>
              </div>

              {/* Thumbnail selector strip */}
              <div
                role="tablist"
                aria-label={copy.showcase.tablistAria}
                className="mt-3 grid grid-cols-3 gap-2 sm:grid-cols-6 sm:gap-2.5"
              >
                {views.map((view, idx) => {
                  const selected = idx === activeViewIdx;
                  return (
                    <button
                      key={view.id}
                      ref={(el) => {
                        tabRefs.current[idx] = el;
                      }}
                      id={`tab-${view.id}`}
                      type="button"
                      role="tab"
                      aria-selected={selected}
                      aria-controls={`panel-${view.id}`}
                      tabIndex={selected ? 0 : -1}
                      onClick={() => selectView(idx)}
                      onKeyDown={(event) => handleTabKeyDown(event, idx)}
                      className={`group flex flex-col overflow-hidden rounded-[3px] border text-left transition-colors ${
                        selected
                          ? "border-[var(--rwc-accent)] bg-[var(--paper-raised)]"
                          : "border-[var(--rule)] bg-[var(--paper-sunk)]/70 hover:border-[#9e9a8e] hover:bg-[var(--paper-raised)]"
                      }`}
                    >
                      <div className="relative aspect-[3/2] w-full bg-[#3a383b]">
                        <Image
                          src={view.src}
                          alt=""
                          fill
                          unoptimized
                          loading="eager"
                          sizes="(min-width: 640px) 160px, 33vw"
                          className={`object-cover object-center transition-opacity ${
                            selected ? "opacity-100" : "opacity-80 group-hover:opacity-100"
                          }`}
                        />
                        {selected && (
                          <span className="absolute inset-x-0 bottom-0 h-[3px] bg-[var(--accent-bright)]" aria-hidden="true" />
                        )}
                      </div>
                      <span
                        className={`block w-full truncate px-2 py-1.5 text-[12px] font-medium ${
                          selected ? "text-[var(--rwc-accent)]" : "text-[var(--ink-2)] group-hover:text-[var(--ink)]"
                        }`}
                      >
                        {view.label}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Active view inspection rail */}
            <aside className="flex min-w-0 flex-col justify-start gap-6 border-t border-[var(--rule)] pt-5 lg:col-span-3 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-7">
              <div>
                <div className="flex items-center justify-between gap-3">
                  <span className="font-mono text-[13px] tabular-nums text-[var(--ink-3)]">
                    {activeViewIdx + 1} / {views.length}
                  </span>
                  <div className="inline-flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => selectView(activeViewIdx - 1)}
                      aria-label={copy.showcase.prevAria}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] text-[var(--ink)] transition-colors hover:border-[var(--ink)]"
                    >
                      <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      onClick={() => selectView(activeViewIdx + 1)}
                      aria-label={copy.showcase.nextAria}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] text-[var(--ink)] transition-colors hover:border-[var(--ink)]"
                    >
                      <ChevronRight className="h-4 w-4" aria-hidden="true" />
                    </button>
                  </div>
                </div>

                <h3 className="mt-4 font-display text-[1.2rem] font-semibold leading-[1.25] tracking-[-0.015em] text-[var(--ink)]">
                  {activeView.title}
                </h3>

                <ul className="mt-4 space-y-3 border-t border-[var(--rule)] pt-4 text-[14px] leading-[1.58] text-[var(--ink-2)]">
                  {activeView.notes.map((note) => (
                    <li key={note} className="flex items-start gap-2.5">
                      <span className="mt-[9px] h-[4px] w-[4px] shrink-0 rounded-full bg-[var(--rwc-accent)]" aria-hidden="true" />
                      <span>{note}</span>
                    </li>
                  ))}
                </ul>

                <p className="mt-5 text-[12.5px] leading-[1.5] text-[var(--ink-3)]">
                  {copy.showcase.renderDisclaimer}
                </p>
              </div>

              <div className="border-t border-[var(--rule)] pt-4">
                <p className="text-[12.5px] font-medium text-[var(--ink)]">{copy.showcase.downloadHeading}</p>
                <div className="mt-2.5 flex flex-col gap-2 text-[13.5px]">
                  <a
                    href={H1A_RELEASE_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-start justify-between gap-2 text-[var(--rwc-accent)] underline decoration-[#9cc4c6] underline-offset-4 transition-colors hover:text-[var(--ink)] hover:decoration-[var(--ink)]"
                  >
                    <span>{copy.showcase.downloadRelease}</span>
                    <ArrowUpRight className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  </a>
                  <a
                    href={H1A_DRAWINGS_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-start justify-between gap-2 text-[var(--rwc-accent)] underline decoration-[#9cc4c6] underline-offset-4 transition-colors hover:text-[var(--ink)] hover:decoration-[var(--ink)]"
                  >
                    <span>{copy.showcase.downloadDrawings}</span>
                    <ArrowUpRight className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  </a>
                  <a
                    href={H1A_ELECTRONICS_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-start justify-between gap-2 text-[var(--rwc-accent)] underline decoration-[#9cc4c6] underline-offset-4 transition-colors hover:text-[var(--ink)] hover:decoration-[var(--ink)]"
                  >
                    <span>{copy.showcase.downloadElectronics}</span>
                    <ArrowUpRight className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  </a>
                  <a
                    href={H1A_HARNESS_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-start justify-between gap-2 text-[var(--rwc-accent)] underline decoration-[#9cc4c6] underline-offset-4 transition-colors hover:text-[var(--ink)] hover:decoration-[var(--ink)]"
                  >
                    <span>{copy.showcase.downloadHarness}</span>
                    <ArrowUpRight className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  </a>
                  <a
                    href={H1A_MANIFEST_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-start justify-between gap-2 text-[var(--rwc-accent)] underline decoration-[#9cc4c6] underline-offset-4 transition-colors hover:text-[var(--ink)] hover:decoration-[var(--ink)]"
                  >
                    <span>{copy.showcase.downloadManifest}</span>
                    <ArrowUpRight className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  </a>
                </div>
              </div>
            </aside>
          </div>

          {/* Specification ledger */}
          <div className="mt-14 lg:mt-16">
            <div className="flex flex-wrap items-baseline justify-between gap-3 border-b border-[var(--ink)] pb-3">
              <h3 className="font-display text-[1.25rem] font-semibold tracking-[-0.015em] text-[var(--ink)]">
                {copy.showcase.specsHeading}
              </h3>
              <span className="inline-flex items-center rounded-[3px] border border-[var(--rule)] bg-[var(--paper-sunk)] px-2.5 py-1 text-[12px] font-medium text-[var(--ink-2)]">
                {copy.showcase.specsQualifier}
              </span>
            </div>

            <dl className="grid md:grid-cols-2 md:gap-x-12">
              {copy.showcase.specs.map((spec) => (
                <div
                  key={spec.label}
                  className="flex flex-col justify-between gap-1 border-b border-[var(--rule)] py-3.5 sm:flex-row sm:items-baseline sm:gap-6"
                >
                  <dt className="shrink-0 text-[14px] font-medium text-[var(--ink-2)]">{spec.label}</dt>
                  <dd className="sm:text-right">
                    <span className="block font-mono text-[14.5px] font-medium tabular-nums text-[var(--ink)]">
                      {spec.value}
                    </span>
                    <span className="mt-0.5 block text-[12.5px] leading-[1.45] text-[var(--ink-3)]">
                      {spec.detail}
                    </span>
                  </dd>
                </div>
              ))}
            </dl>

            <p className="mt-3.5 text-[12.5px] leading-[1.55] text-[var(--ink-3)]">
              {copy.showcase.specsFootnote}{" "}
              <a href={H1A_BOM_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] hover:text-[var(--ink)]">
                bom.md
              </a>{" "}
              ·{" "}
              <a href={H1A_CALC_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] hover:text-[var(--ink)]">
                calc-report.md
              </a>{" "}
              ·{" "}
              <a href={H1A_TRADEOFF_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] hover:text-[var(--ink)]">
                TRADEOFF-001
              </a>{" "}
              ·{" "}
              <a href={H1A_POWER_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] hover:text-[var(--ink)]">
                POWER-001
              </a>
            </p>
          </div>
        </section>

        {/* Swappable Modules & Optional Kits */}
        <section
          id="modules"
          className="mx-auto max-w-[1320px] scroll-mt-20 px-4 pt-16 pb-6 sm:px-8 lg:px-12 lg:pt-24"
        >
          <div className="grid gap-4 border-t-2 border-[var(--ink)] pt-7 lg:grid-cols-12 lg:items-end lg:gap-10">
            <h2 className="font-display text-[2rem] font-semibold leading-[1.06] tracking-[-0.026em] text-[var(--ink)] sm:text-[2.5rem] lg:col-span-5">
              {copy.modules.heading}
            </h2>
            <p className="max-w-[66ch] text-[15.5px] leading-[1.6] text-[var(--ink-2)] lg:col-span-7">
              {copy.modules.intro}
            </p>
          </div>

          {/* Faces */}
          <div className="mt-10 grid items-center gap-7 lg:grid-cols-12 lg:gap-10">
            <figure className="m-0 overflow-hidden rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] lg:col-span-7">
              <div className="relative aspect-[3/2] w-full bg-[#3a383b]">
                <Image
                  src="/h1a/fh_01_faces.jpg"
                  alt={copy.modules.facesAlt}
                  fill
                  unoptimized
                  loading="eager"
                  sizes="(min-width: 1024px) 58vw, 100vw"
                  className="object-cover object-center"
                />
              </div>
              <figcaption className="border-t border-[var(--rule)] px-4 py-2 text-[12.5px] text-[var(--ink-3)]">
                {copy.modules.facesCaption}
              </figcaption>
            </figure>

            <div className="lg:col-span-5">
              <h3 className="font-display text-[1.35rem] font-semibold tracking-[-0.018em] text-[var(--ink)]">
                {copy.modules.facesHeading}
              </h3>
              <p className="mt-1.5 text-[14px] leading-[1.55] text-[var(--ink-3)]">{copy.modules.facesNote}</p>

              <ul className="mt-5 border-t border-[var(--ink)]">
                {copy.modules.faces.map((item) => (
                  <li key={item.code} className="border-b border-[var(--rule)] py-3">
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="inline-flex items-baseline gap-2.5">
                        <span className="font-mono text-[13px] font-medium text-[var(--rwc-accent)]">{item.code}</span>
                        <span className="text-[14.5px] font-semibold text-[var(--ink)]">{item.name}</span>
                      </span>
                      <span className="shrink-0 font-mono text-[12.5px] tabular-nums text-[var(--ink-2)]">
                        {item.cost}
                      </span>
                    </div>
                    <p className="mt-1 text-[13.5px] leading-[1.5] text-[var(--ink-2)]">{item.summary}</p>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* Hands (reversed) */}
          <div className="mt-14 grid items-center gap-7 lg:mt-20 lg:grid-cols-12 lg:gap-10">
            <div className="order-2 lg:order-1 lg:col-span-5">
              <h3 className="font-display text-[1.35rem] font-semibold tracking-[-0.018em] text-[var(--ink)]">
                {copy.modules.handsHeading}
              </h3>
              <p className="mt-1.5 text-[14px] leading-[1.55] text-[var(--ink-3)]">{copy.modules.handsNote}</p>

              <ul className="mt-5 border-t border-[var(--ink)]">
                {copy.modules.hands.map((item) => (
                  <li key={item.code} className="border-b border-[var(--rule)] py-3">
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="inline-flex items-baseline gap-2.5">
                        <span className="font-mono text-[13px] font-medium text-[var(--rwc-accent)]">{item.code}</span>
                        <span className="text-[14.5px] font-semibold text-[var(--ink)]">{item.name}</span>
                      </span>
                      <span className="shrink-0 font-mono text-[12.5px] tabular-nums text-[var(--ink-2)]">
                        {item.cost}
                      </span>
                    </div>
                    <p className="mt-1 text-[13.5px] leading-[1.5] text-[var(--ink-2)]">{item.summary}</p>
                  </li>
                ))}
              </ul>
            </div>

            <figure className="order-1 m-0 overflow-hidden rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] lg:order-2 lg:col-span-7">
              <div className="relative aspect-[3/2] w-full bg-[#3a383b]">
                <Image
                  src="/h1a/fh_02_hands.jpg"
                  alt={copy.modules.handsAlt}
                  fill
                  unoptimized
                  loading="eager"
                  sizes="(min-width: 1024px) 58vw, 100vw"
                  className="object-cover object-center"
                />
              </div>
              <figcaption className="border-t border-[var(--rule)] px-4 py-2 text-[12.5px] text-[var(--ink-3)]">
                {copy.modules.handsCaption}
              </figcaption>
            </figure>
          </div>

          {/* Mixed combo + Optional printable kits (G1, J1 beside combo; K1, W-SHIM, M1 in balanced 3-col row) */}
          <div className="mt-14 grid items-stretch gap-7 lg:mt-20 lg:grid-cols-12 lg:gap-10">
            <figure className="m-0 flex min-w-0 flex-col overflow-hidden rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] lg:col-span-6">
              <div className="relative aspect-[3/2] w-full flex-1 bg-[#3a383b]">
                <Image
                  src="/h1a/fh_03_combo.jpg"
                  alt={copy.modules.comboAlt}
                  fill
                  unoptimized
                  loading="eager"
                  sizes="(min-width: 1024px) 50vw, 100vw"
                  className="object-cover object-center"
                />
              </div>
              <figcaption className="border-t border-[var(--rule)] px-4 py-3">
                <span className="block text-[13px] font-medium text-[var(--ink)]">{copy.modules.comboCaption}</span>
                <span className="mt-1 block text-[13px] leading-[1.5] text-[var(--ink-2)]">{copy.modules.comboNote}</span>
              </figcaption>
            </figure>

            <div className="flex min-w-0 flex-col justify-between gap-4 lg:col-span-6">
              <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[var(--ink)] pb-2.5">
                <h3 className="font-display text-[1.25rem] font-semibold tracking-[-0.015em] text-[var(--ink)]">
                  {copy.modules.kitsHeading}
                </h3>
                <span className="text-[12px] text-[var(--ink-3)]">{copy.modules.kitsQualifier}</span>
              </div>

              <div className="grid flex-1 gap-4">
                {copy.modules.kits.slice(0, 2).map((kit) => (
                  <article
                    key={kit.code}
                    className="flex min-w-0 flex-col justify-between rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] p-5"
                  >
                    <div>
                      <div className="flex items-baseline gap-2.5">
                        <span className="shrink-0 rounded-[2px] border border-[#b3d4d1] bg-[var(--accent-tint)] px-1.5 py-0.5 font-mono text-[12px] font-medium text-[#095a5f]">
                          {kit.code}
                        </span>
                        <h4 className="font-display text-[1.1rem] font-semibold tracking-[-0.01em] text-[var(--ink)]">
                          {kit.name}
                        </h4>
                      </div>
                      <p className="mt-2.5 text-[14px] leading-[1.58] text-[var(--ink-2)]">{kit.description}</p>
                    </div>

                    <dl className="mt-4 grid grid-cols-1 gap-2 border-t border-[var(--rule)] pt-3 sm:grid-cols-[minmax(4.5rem,auto)_minmax(0,1fr)_auto] sm:gap-x-5 sm:gap-y-2">
                      {kit.metrics.map((metric) => (
                        <div key={metric.label} className="min-w-0">
                          <dt className="text-[11.5px] text-[var(--ink-3)] sm:whitespace-nowrap">{metric.label}</dt>
                          <dd className="mt-0.5 font-mono text-[12.5px] font-medium tabular-nums text-[var(--ink)] sm:whitespace-nowrap">
                            {metric.value}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </article>
                ))}
              </div>
            </div>
          </div>

          <div className="mt-4 grid gap-4 md:grid-cols-2">
            {copy.modules.kits.slice(2).map((kit) => (
              <article
                key={kit.code}
                className="flex min-w-0 flex-col justify-between rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] p-5"
              >
                <div>
                  <div className="flex items-baseline gap-2.5">
                    <span className="shrink-0 rounded-[2px] border border-[#b3d4d1] bg-[var(--accent-tint)] px-1.5 py-0.5 font-mono text-[12px] font-medium text-[#095a5f]">
                      {kit.code}
                    </span>
                    <h4 className="font-display text-[1.05rem] font-semibold tracking-[-0.01em] text-[var(--ink)]">
                      {kit.name}
                    </h4>
                  </div>
                  <p className="mt-2.5 text-[13.5px] leading-[1.58] text-[var(--ink-2)]">{kit.description}</p>
                </div>

                <dl className="mt-4 grid grid-cols-1 gap-2 border-t border-[var(--rule)] pt-3 sm:grid-cols-[minmax(4.5rem,auto)_minmax(0,1fr)_auto] sm:gap-x-5 sm:gap-y-2">
                  {kit.metrics.map((metric) => (
                    <div key={metric.label} className="min-w-0">
                      <dt className="text-[11px] text-[var(--ink-3)] sm:whitespace-nowrap">{metric.label}</dt>
                      <dd className="mt-0.5 font-mono text-[12px] font-medium tabular-nums text-[var(--ink)] sm:whitespace-nowrap">
                        {metric.value}
                      </dd>
                    </div>
                  ))}
                </dl>
              </article>
            ))}
          </div>

          {/* Magnetic plug-in reference modules (env-sense-1u + taste-module CAD) */}
          <div className="mt-10 lg:mt-12">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[var(--ink)] pb-2.5">
              <h3 className="font-display text-[1.2rem] font-semibold tracking-[-0.015em] text-[var(--ink)]">
                {copy.modules.pluginHeading}
              </h3>
              <span className="text-[12px] text-[var(--ink-3)]">{copy.modules.pluginQualifier}</span>
            </div>

            <div className="mt-4 grid gap-4 md:grid-cols-3">
              {copy.modules.plugins.map((mod) => (
                <article
                  key={mod.code}
                  className="flex min-w-0 flex-col justify-between rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] p-5"
                >
                  <div>
                    <span className="inline-block rounded-[2px] border border-[#b3d4d1] bg-[var(--accent-tint)] px-1.5 py-0.5 font-mono text-[11.5px] font-medium text-[#095a5f]">
                      {mod.code}
                    </span>
                    <h4 className="mt-2 font-display text-[1rem] font-semibold tracking-[-0.01em] text-[var(--ink)]">
                      {mod.name}
                    </h4>
                    <p className="mt-2 text-[13.5px] leading-[1.58] text-[var(--ink-2)]">{mod.description}</p>
                  </div>

                  <div>
                    <dl className="mt-4 grid grid-cols-3 gap-x-3 gap-y-2 border-t border-[var(--rule)] pt-3">
                      {mod.metrics.map((metric) => (
                        <div key={metric.label} className="min-w-0">
                          <dt className="text-[11px] text-[var(--ink-3)]">{metric.label}</dt>
                          <dd className="mt-0.5 font-mono text-[12px] font-medium tabular-nums text-[var(--ink)]">
                            {metric.value}
                          </dd>
                        </div>
                      ))}
                    </dl>
                    <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-[var(--rule)] pt-3 text-[12.5px] font-medium">
                      {mod.links.map((item) => (
                        <a
                          key={item.label}
                          href={item.href}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] no-underline hover:text-[var(--ink)] hover:underline"
                        >
                          <span>{item.label}</span>
                          <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                        </a>
                      ))}
                    </div>
                  </div>
                </article>
              ))}
            </div>
          </div>

          {/* Earlier v2 3-port core board A-rev archival reference */}
          <aside className="mt-12 grid items-center gap-6 rounded-[3px] border border-[var(--rule)] bg-[var(--paper-sunk)] p-5 sm:p-7 lg:mt-16 lg:grid-cols-12 lg:gap-10">
            <figure className="m-0 overflow-hidden rounded-[3px] border border-[var(--rule)] bg-[#2a2b2d] lg:col-span-4">
              <Image
                src="/core-board-draft-a.jpg"
                alt={copy.modules.legacy.imageAlt}
                width={1400}
                height={1237}
                unoptimized
                loading="eager"
                className="block h-auto w-full"
              />
              <figcaption className="border-t border-[var(--rule)] bg-[var(--paper-raised)] px-3 py-2 text-[11.5px] leading-[1.45] text-[var(--ink-3)]">
                {copy.modules.legacy.imageCaption}
              </figcaption>
            </figure>

            <div className="lg:col-span-8">
              <div className="flex flex-wrap items-center gap-2.5">
                <h3 className="font-display text-[1.2rem] font-semibold tracking-[-0.015em] text-[var(--ink)]">
                  {copy.modules.legacy.heading}
                </h3>
                <span className="inline-flex items-center rounded-[3px] border border-[#d4bfa0] bg-[var(--caution-tint)] px-2 py-0.5 text-[11.5px] font-medium text-[var(--caution)]">
                  {copy.modules.legacy.tag}
                </span>
              </div>
              <p className="mt-3 max-w-[66ch] text-[14.5px] leading-[1.6] text-[var(--ink-2)]">
                {copy.modules.legacy.body}
              </p>
              <p className="mt-2.5 max-w-[66ch] text-[13.5px] leading-[1.55] text-[var(--ink-3)]">
                {copy.modules.legacy.captureNote}
              </p>
              <div className="mt-4 flex flex-wrap items-center gap-5 text-[13.5px] font-medium">
                <a
                  href={CORE_BOARD_V2_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-mono text-[13px] text-[var(--rwc-accent)] hover:text-[var(--ink)]"
                >
                  <span>{copy.modules.legacy.linkBoard}</span>
                  <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                </a>
                <a
                  href={MODULE_STANDARD_V2_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[var(--rwc-accent)] hover:text-[var(--ink)]"
                >
                  <span>{copy.modules.legacy.linkStandard}</span>
                  <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                </a>
              </div>
            </div>
          </aside>
        </section>

        {/* Zero-Hardware Rust Pilot & Progressive Entry Ladder */}
        <section
          id="pilot"
          className="mx-auto max-w-[1320px] scroll-mt-20 px-4 pt-16 pb-6 sm:px-8 lg:px-12 lg:pt-24"
        >
          <div className="grid gap-4 border-t-2 border-[var(--ink)] pt-7 lg:grid-cols-12 lg:items-end lg:gap-10">
            <h2 className="font-display text-[2rem] font-semibold leading-[1.06] tracking-[-0.026em] text-[var(--ink)] sm:text-[2.5rem] lg:col-span-5">
              {copy.pilot.heading}
            </h2>
            <p className="max-w-[66ch] text-[15.5px] leading-[1.6] text-[var(--ink-2)] lg:col-span-7">
              {copy.pilot.intro}
            </p>
          </div>

          {/* Rust Pilot zero-hardware showcase card */}
          <div className="mt-8 rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] p-5 sm:p-7 lg:mt-10">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="font-display text-[1.35rem] font-semibold tracking-[-0.018em] text-[var(--ink)]">
                {copy.pilot.cardTitle}
              </h3>
              <span className="inline-flex flex-wrap items-center gap-x-1.5 rounded-[3px] border border-[#b3d4d1] bg-[var(--accent-tint)] px-2.5 py-1 font-mono text-[11.5px] font-medium text-[#095a5f]">
                {copy.pilot.cardBadge.split(" · ").map((seg, segIdx, segs) => (
                  <span key={seg} className="whitespace-nowrap">
                    {seg}
                    {segIdx < segs.length - 1 ? " ·" : ""}
                  </span>
                ))}
              </span>
            </div>

            <p className="mt-3 max-w-[82ch] text-[14.5px] leading-[1.6] text-[var(--ink-2)]">
              {copy.pilot.cardLead}
            </p>

            {/* 4-column Rust Pilot key metrics */}
            <dl className="mt-5 grid grid-cols-1 border-y border-[var(--rule)] sm:grid-cols-2 lg:grid-cols-4">
              {copy.pilot.specs.map((spec, idx) => (
                <div
                  key={spec.label}
                  className={`min-w-0 py-2.5 sm:py-3 ${idx > 0 ? "border-t border-[var(--rule)]" : ""} ${
                    idx === 1 ? "sm:border-t-0" : ""
                  } ${idx % 2 === 1 ? "sm:border-l sm:pl-5" : "sm:pr-5"} ${
                    idx >= 2 ? "lg:border-t-0 lg:border-l lg:pl-5" : ""
                  } ${idx === 1 || idx === 2 ? "lg:pr-5" : ""} ${idx === 3 ? "lg:pr-0" : ""}`}
                >
                  <dt className="text-[11.5px] font-medium text-[var(--ink-3)]">{spec.label}</dt>
                  <dd className="mt-0.5 font-mono text-[13px] font-medium text-[var(--ink)] sm:text-[13.5px]">
                    {spec.value}
                  </dd>
                </div>
              ))}
            </dl>

            {/* Copyable 30-second command — carbon optical deck */}
            <div className="relative mt-5 overflow-hidden rounded-[4px] border border-[var(--rwc-carbon-rule)] bg-[var(--rwc-carbon)] p-3.5 text-[var(--rwc-titanium)] sm:p-4">
              <div className="pointer-events-none absolute inset-0 select-none" aria-hidden="true">
                <Image
                  src="/images/rwc/rwc-harness-backdrop.webp"
                  alt=""
                  fill
                  unoptimized
                  sizes="(min-width: 1024px) 1200px, 100vw"
                  className="object-cover object-center opacity-35"
                />
                <div className="absolute inset-0 bg-[#0e1114]/70" />
              </div>

              <div className="relative">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="inline-flex items-center gap-2 text-[12px] font-medium text-[var(--rwc-titanium-2)]">
                    <BrandMark className="h-[18px] w-[18px]" />
                    <span>{copy.pilot.commandLabel}</span>
                  </p>
                  <span className="inline-flex items-center gap-1.5 font-mono text-[11px] font-medium text-[#ff875c]">
                    <span className="h-[5px] w-[5px] rounded-full bg-[var(--rwc-orange)]" aria-hidden="true" />
                    <span>{copy.pilot.consoleTag}</span>
                  </span>
                </div>

                <div className="mt-2.5 flex min-w-0 items-center justify-between gap-2.5 rounded-[3px] border border-[#2a313c] bg-[#0e1114]/90 px-3 py-2.5 sm:gap-3 sm:px-3.5">
                  <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap font-mono text-[11.5px] text-[var(--rwc-titanium)] sm:text-[12.5px]">
                    {H1A_SPECS.software.rustPilotSimCommand}
                  </code>
                  <button
                    type="button"
                    onClick={() => handleCopyCommand("pilot", H1A_SPECS.software.rustPilotSimCommand)}
                    className="inline-flex shrink-0 items-center gap-1 rounded-[2px] border border-[#3a4350] bg-[#15191f] px-2.5 py-1 text-[12px] font-medium text-[var(--rwc-titanium)] transition-colors hover:border-[var(--rwc-orange)] hover:text-[#ff875c]"
                  >
                    {copiedKey === "pilot" ? (
                      <>
                        <Check className="h-3.5 w-3.5 text-[var(--rwc-orange)]" aria-hidden="true" />
                        <span>{copy.stack.copiedLabel}</span>
                      </>
                    ) : (
                      <>
                        <Copy className="h-3.5 w-3.5 text-[var(--rwc-titanium-2)]" aria-hidden="true" />
                        <span>{copy.stack.copyLabel}</span>
                      </>
                    )}
                  </button>
                </div>
              </div>
            </div>

            {/* 6-item capability grid */}
            <div className="mt-6 grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-3">
              {copy.pilot.features.map((feat) => (
                <div key={feat.title} className="min-w-0 border-t border-[var(--rule)] pt-3.5">
                  <h4 className="font-display text-[15px] font-semibold tracking-[-0.01em] text-[var(--ink)]">
                    {feat.title}
                  </h4>
                  <p className="mt-1.5 text-[13.5px] leading-[1.58] text-[var(--ink-2)]">{feat.detail}</p>
                </div>
              ))}
            </div>

            <div className="mt-6 flex flex-wrap items-center gap-x-5 gap-y-2.5 border-t border-[var(--rule)] pt-4 text-[13px] font-medium">
              <a
                href={RUST_PILOT_RELEASE_V030_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-[3px] border border-[var(--ink)] bg-[var(--ink)] px-3 py-1.5 font-mono text-[12.5px] font-medium text-[var(--paper-raised)] no-underline transition-colors hover:border-[#2a2c31] hover:bg-[#2a2c31]"
              >
                <span>{copy.pilot.linkPreRelease}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <a
                href={RUST_PILOT_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.linkRepo}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <a
                href={SOFTWARE_BRIDGES_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.linkBridges}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <a
                href={SIM_ENVS_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.linkSimEnvs}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <a
                href={H1A_DESCRIPTION_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.linkModels}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <a
                href={RUST_PILOT_RELEASE_WORKFLOW_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.linkRelease}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
            </div>
          </div>

          {/* AI Physical-Organ Evolution Loop companion card */}
          <div className="mt-5 rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] p-5 sm:p-7">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="font-display text-[1.25rem] font-semibold tracking-[-0.016em] text-[var(--ink)]">
                {copy.pilot.organLoop.title}
              </h3>
              <span className="inline-flex flex-wrap items-center gap-x-1.5 rounded-[3px] border border-[#b3d4d1] bg-[var(--accent-tint)] px-2.5 py-1 font-mono text-[11.5px] font-medium text-[#095a5f]">
                {copy.pilot.organLoop.badge.split(" · ").map((seg, segIdx, segs) => (
                  <span key={seg} className="whitespace-nowrap">
                    {seg}
                    {segIdx < segs.length - 1 ? " ·" : ""}
                  </span>
                ))}
              </span>
            </div>

            <p className="mt-3 max-w-[86ch] text-[14.5px] leading-[1.6] text-[var(--ink-2)]">
              {copy.pilot.organLoop.lead}
            </p>

            {/* Smooth sculptural PR #156 Organ Compiler CAD Renders (Unprinted) */}
            <div className="mt-5 grid gap-4 md:grid-cols-3">
              {copy.pilot.organLoop.renders.map((renderItem) => (
                <figure
                  key={renderItem.src}
                  className="flex flex-col overflow-hidden rounded-[3px] border border-[var(--rule)] bg-[#14171c]"
                >
                  <div className="relative aspect-[16/10] w-full overflow-hidden bg-[#14171c]">
                    <Image
                      src={renderItem.src}
                      alt={renderItem.alt}
                      fill
                      unoptimized
                      sizes="(min-width: 1024px) 380px, (min-width: 768px) 32vw, 100vw"
                      className="object-cover"
                    />
                    <span className="absolute top-2.5 left-2.5 rounded-[2px] border border-white/15 bg-[#0e1014]/85 px-2 py-0.5 font-mono text-[10.5px] font-medium text-[#e6e1d8]">
                      {copy.pilot.organLoop.renderBadge}
                    </span>
                  </div>
                  <figcaption className="flex-1 border-t border-white/10 bg-[var(--paper-sunk)] px-3.5 py-2.5">
                    <p className="font-display text-[13.5px] font-semibold leading-[1.3] text-[var(--ink)]">
                      {renderItem.label}
                    </p>
                    <p className="mt-1 font-mono text-[11.5px] leading-[1.45] text-[var(--ink-2)]">
                      {renderItem.caption}
                    </p>
                  </figcaption>
                </figure>
              ))}
            </div>

            <div className="mt-5 grid gap-4 md:grid-cols-3">
              {copy.pilot.organLoop.stages.map((stage) => (
                <div
                  key={stage.step}
                  className="min-w-0 rounded-[3px] border border-[var(--rule)] bg-[var(--paper-sunk)] p-4"
                >
                  <span className="font-mono text-[11.5px] font-medium text-[var(--rwc-accent)]">{stage.step}</span>
                  <h4 className="mt-1 font-display text-[14.5px] font-semibold tracking-[-0.01em] text-[var(--ink)]">
                    {stage.title}
                  </h4>
                  <p className="mt-1.5 text-[13px] leading-[1.55] text-[var(--ink-2)]">{stage.detail}</p>
                </div>
              ))}
            </div>

            <div className="mt-5">
              <p className="text-[12px] font-medium text-[var(--ink-3)]">{copy.pilot.organLoop.commandLabel}</p>
              <div className="mt-2 flex min-w-0 items-center justify-between gap-2.5 rounded-[3px] border border-[var(--rule)] bg-[var(--paper-sunk)] px-3 py-2.5 sm:gap-3 sm:px-3.5">
                <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap font-mono text-[11.5px] text-[var(--ink)] sm:text-[12.5px]">
                  {H1A_SPECS.software.organEvolutionCommand}
                </code>
                <button
                  type="button"
                  onClick={() => handleCopyCommand("organ", H1A_SPECS.software.organEvolutionCommand)}
                  className="inline-flex shrink-0 items-center gap-1 rounded-[2px] border border-[var(--rule)] bg-[var(--paper-raised)] px-2.5 py-1 text-[12px] font-medium text-[var(--ink)] transition-colors hover:border-[var(--ink)]"
                >
                  {copiedKey === "organ" ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-[var(--rwc-accent)]" aria-hidden="true" />
                      <span>{copy.stack.copiedLabel}</span>
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5 text-[var(--ink-2)]" aria-hidden="true" />
                      <span>{copy.stack.copyLabel}</span>
                    </>
                  )}
                </button>
              </div>
            </div>

            <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-[var(--rule)] pt-4 text-[13px] font-medium">
              <a
                href={ORGAN_COMPILER_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.organLoop.linkCompiler}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <a
                href={ORGAN_LOOP_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.organLoop.linkLoop}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <a
                href={RUST_PILOT_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.organLoop.linkPilot}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <a
                href={ORGAN_COMPILER_GLB_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.organLoop.linkGlb}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <a
                href={ID_CMF_SPEC_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.organLoop.linkCmf}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <a
                href={H1A_STAGE0A_PACK_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
              >
                <span>{copy.pilot.organLoop.linkStage0a}</span>
                <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
            </div>
          </div>

          {/* Progressive Entry Ladder */}
          <div className="mt-12 lg:mt-14">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[var(--ink)] pb-2.5">
              <h3 className="font-display text-[1.25rem] font-semibold tracking-[-0.015em] text-[var(--ink)]">
                {copy.pilot.ladderHeading}
              </h3>
              <span className="text-[12px] text-[var(--ink-3)]">{copy.pilot.ladderQualifier}</span>
            </div>

            <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {copy.pilot.steps.map((step) => (
                <article
                  key={step.stage}
                  className="flex min-w-0 flex-col justify-between rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] p-5"
                >
                  <div>
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="rounded-[2px] border border-[#b3d4d1] bg-[var(--accent-tint)] px-1.5 py-0.5 font-mono text-[11.5px] font-medium text-[#095a5f]">
                        {step.stage}
                      </span>
                      <span className="font-mono text-[15px] font-semibold tabular-nums text-[var(--ink)]">
                        {step.budget}
                      </span>
                    </div>
                    <h4 className="mt-3 font-display text-[1.05rem] font-semibold leading-[1.3] tracking-[-0.012em] text-[var(--ink)]">
                      {step.title}
                    </h4>
                    <p className="mt-1 font-mono text-[11.5px] text-[var(--ink-3)]">{step.meta}</p>
                    <p className="mt-2.5 text-[13.5px] leading-[1.58] text-[var(--ink-2)]">{step.summary}</p>
                  </div>

                  <div className="mt-4 border-t border-[var(--rule)] pt-3">
                    <a
                      href={step.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-mono text-[12.5px] font-medium text-[var(--rwc-accent)] no-underline hover:text-[var(--ink)] hover:underline"
                    >
                      <span>{step.linkLabel}</span>
                      <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </a>
                  </div>
                </article>
              ))}
            </div>

            {/* Parallel cross-disciplinary Smell & Taste research strip */}
            <aside className="mt-5 flex flex-col justify-between gap-4 rounded-[3px] border border-[var(--rule)] bg-[var(--paper-sunk)] px-5 py-4 lg:flex-row lg:items-center lg:gap-8">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2.5">
                  <h4 className="font-display text-[15px] font-semibold tracking-[-0.01em] text-[var(--ink)]">
                    {copy.pilot.research.heading}
                  </h4>
                  <span className="rounded-[2px] border border-[#d4bfa0] bg-[var(--caution-tint)] px-2 py-0.5 text-[11px] font-medium text-[var(--caution)]">
                    {copy.pilot.research.tag}
                  </span>
                </div>
                <p className="mt-1.5 max-w-[78ch] text-[13.5px] leading-[1.55] text-[var(--ink-2)]">
                  {copy.pilot.research.body}
                </p>
              </div>
              <div className="flex shrink-0 flex-wrap items-center gap-x-5 gap-y-2 text-[12.5px] font-medium">
                <a
                  href={SMELL_TASTE_RESEARCH_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
                >
                  <span>{copy.pilot.research.linkPaper}</span>
                  <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                </a>
                <a
                  href={TASTE_CAD_README_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
                >
                  <span>{copy.pilot.research.linkCad}</span>
                  <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                </a>
                <a
                  href={TASTE_MODULE_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
                >
                  <span>{copy.pilot.research.linkModule}</span>
                  <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                </a>
              </div>
            </aside>
          </div>
        </section>

        {/* Open Stack & Interfaces */}
        <section
          id="stack"
          className="mx-auto max-w-[1320px] scroll-mt-20 px-4 pt-16 pb-6 sm:px-8 lg:px-12 lg:pt-24"
        >
          <div className="grid items-start gap-8 border-t-2 border-[var(--ink)] pt-7 lg:grid-cols-12 lg:gap-10">
            <div className="lg:col-span-5">
              <h2 className="font-display text-[2rem] font-semibold leading-[1.06] tracking-[-0.026em] text-[var(--ink)] sm:text-[2.5rem]">
                {copy.stack.heading}
              </h2>
              <p className="mt-4 max-w-[46ch] text-[15.5px] leading-[1.6] text-[var(--ink-2)]">
                {copy.stack.intro}
              </p>
            </div>

            <figure className="m-0 min-w-0 lg:col-span-7">
              <div className="hidden sm:block">
                <TopologyDiagram locale={locale} />
              </div>
              <div className="rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] p-4 sm:hidden">
                <div className="rounded-[2px] border border-[var(--ink)] bg-[var(--paper)] px-3 py-2">
                  <p className="text-[13px] font-semibold text-[var(--ink)]">
                    {locale === "zh" ? "树莓派 5（上位机）" : "Raspberry Pi 5 (Host)"}
                  </p>
                  <p className="font-mono text-[11px] text-[var(--ink-3)]">rwc-robotd · CLI · MCP · LAN</p>
                </div>
                <div className="ml-4 h-3 w-px bg-[var(--ink)]" aria-hidden="true" />
                <div className="rounded-[2px] border-t-2 border-t-[var(--accent-bright)] bg-[var(--ink)] px-3 py-2 text-[var(--paper-raised)]">
                  <p className="text-[13px] font-semibold">
                    {locale === "zh" ? "核心板 H 版" : "Core Board H"}
                  </p>
                  <p className="font-mono text-[11px] text-[#c9ccc7]">ESP32-S3 · 4 H-ports · 1-Wire ID · eFuse</p>
                </div>
                <ul className="mt-2.5 space-y-1.5 border-l border-[var(--ink)] pl-3.5 text-[12px]">
                  <li className="flex items-baseline justify-between gap-2">
                    <span className="font-mono text-[var(--rwc-accent)]">P0</span>
                    <span className="flex-1 text-[var(--ink)]">{locale === "zh" ? "颈口 → 头部 · 2.8″ 屏" : "Neck → Head · 2.8″ LCD"}</span>
                  </li>
                  <li className="flex items-baseline justify-between gap-2">
                    <span className="font-mono text-[var(--rwc-accent)]">P1</span>
                    <span className="flex-1 text-[var(--ink)]">{locale === "zh" ? "右肩 → 右臂 → P4 右腕" : "R-Shoulder → Arm → P4 Wrist"}</span>
                  </li>
                  <li className="flex items-baseline justify-between gap-2">
                    <span className="font-mono text-[var(--rwc-accent)]">P2</span>
                    <span className="flex-1 text-[var(--ink)]">{locale === "zh" ? "左肩 → 左臂 → P5 左腕" : "L-Shoulder → Arm → P5 Wrist"}</span>
                  </li>
                  <li className="flex items-baseline justify-between gap-2">
                    <span className="font-mono text-[var(--rwc-accent)]">P3</span>
                    <span className="flex-1 text-[var(--ink)]">{locale === "zh" ? "腰口 → 四轮全向底盘" : "Waist → 4-wheel X-omni base"}</span>
                  </li>
                </ul>
              </div>
              <figcaption className="mt-2.5 text-[12.5px] leading-[1.5] text-[var(--ink-3)]">
                {copy.stack.diagramCaption}
              </figcaption>
            </figure>
          </div>

          <div className="mt-10 border-t border-[var(--ink)] lg:mt-12">
            {copy.stack.layers.map((layer) => (
              <div
                key={layer.name}
                className="grid gap-3 border-b border-[var(--rule)] py-5 md:grid-cols-12 md:items-start md:gap-6"
              >
                <div className="min-w-0 md:col-span-4 lg:col-span-3">
                  <h3 className="font-display text-[1.05rem] font-semibold tracking-[-0.01em] text-[var(--ink)]">
                    {layer.name}
                  </h3>
                  <p className="mt-1 break-all font-mono text-[12px] text-[var(--ink-3)]">{layer.path}</p>
                </div>

                <div className="min-w-0 md:col-span-6 lg:col-span-7">
                  <p className="max-w-[68ch] text-[14.5px] leading-[1.6] text-[var(--ink-2)]">{layer.description}</p>
                  {layer.showCommand && (
                    <div className="mt-3.5 flex min-w-0 items-center justify-between gap-2.5 rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] px-3 py-2.5 sm:gap-3 sm:px-3.5">
                      <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap font-mono text-[11.5px] text-[var(--ink)] sm:text-[12.5px]">
                        {H1A_SPECS.software.simCommand}
                      </code>
                      <button
                        type="button"
                        onClick={() => handleCopyCommand("python", H1A_SPECS.software.simCommand)}
                        className="inline-flex shrink-0 items-center gap-1 rounded-[2px] border border-[var(--rule)] bg-[var(--paper)] px-2.5 py-1 text-[12px] font-medium text-[var(--ink)] transition-colors hover:border-[var(--ink)]"
                      >
                        {copiedKey === "python" ? (
                          <>
                            <Check className="h-3.5 w-3.5 text-[var(--rwc-accent)]" aria-hidden="true" />
                            <span>{copy.stack.copiedLabel}</span>
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5 text-[var(--ink-2)]" aria-hidden="true" />
                            <span>{copy.stack.copyLabel}</span>
                          </>
                        )}
                      </button>
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 md:col-span-2 md:flex-col md:items-end md:gap-1.5 md:text-right">
                  <span className="inline-flex flex-wrap gap-x-1 font-mono text-[11.5px] leading-[1.45] text-[var(--ink-3)] md:justify-end">
                    {layer.license.split(" / ").map((token, tokenIdx, tokens) => (
                      <span key={token} className="whitespace-nowrap">
                        {token}
                        {tokenIdx < tokens.length - 1 ? " /" : ""}
                      </span>
                    ))}
                  </span>
                  <div className="flex flex-wrap items-center gap-3 md:flex-col md:items-end md:gap-1">
                    <a
                      href={layer.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-[13.5px] font-medium text-[var(--rwc-accent)] no-underline hover:text-[var(--ink)]"
                    >
                      <span>{copy.stack.inspectLabel}</span>
                      <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </a>
                    {layer.secondaryLinks?.map((sec) => (
                      <a
                        key={sec.label}
                        href={sec.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 font-mono text-[12px] text-[var(--rwc-accent)] no-underline hover:text-[var(--ink)]"
                      >
                        <span>{sec.label}</span>
                        <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                      </a>
                    ))}
                  </div>
                </div>
              </div>
            ))}
          </div>

          <p className="mt-3.5 text-[12.5px] text-[var(--ink-3)]">{copy.stack.licenseFootnote}</p>
        </section>

        {/* Honest Engineering Status */}
        <section
          id="status"
          className="mx-auto max-w-[1320px] scroll-mt-20 px-4 pt-16 pb-8 sm:px-8 lg:px-12 lg:pt-24"
        >
          <div className="border-t-2 border-[var(--ink)] pt-7">
            <h2 className="font-display text-[2rem] font-semibold leading-[1.06] tracking-[-0.026em] text-[var(--ink)] sm:text-[2.5rem]">
              {copy.status.heading}
            </h2>

            <div className="mt-6 flex items-start gap-3.5 rounded-[3px] border border-[#d4bfa0] bg-[var(--caution-tint)] p-4 sm:p-5">
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-[var(--caution-dot)]" aria-hidden="true" />
              <div>
                <p className="text-[14.5px] font-semibold text-[var(--caution)]">{copy.status.bannerTitle}</p>
                <p className="mt-1 max-w-[104ch] text-[14px] leading-[1.6] text-[#5e3810] text-pretty">{copy.status.bannerBody}</p>
              </div>
            </div>

            <div className="mt-6" aria-label={copy.status.docsHeading}>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {copy.status.docs.map((doc) => (
                  <a
                    key={doc.code}
                    href={doc.href}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="group flex min-w-0 flex-col justify-between rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] p-4 no-underline transition-colors hover:border-[var(--ink)]"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[12px] font-medium text-[var(--rwc-accent)] group-hover:text-[var(--ink)]">
                          {doc.code}
                        </span>
                        <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-[var(--ink-3)] transition-colors group-hover:text-[var(--ink)]" aria-hidden="true" />
                      </div>
                      <h3 className="mt-1.5 font-display text-[15px] font-semibold tracking-[-0.01em] text-[var(--ink)]">
                        {doc.title}
                      </h3>
                      <p className="mt-1 text-[13px] leading-[1.52] text-[var(--ink-2)]">{doc.summary}</p>
                    </div>
                  </a>
                ))}
              </div>
            </div>

            <div className="mt-10 grid gap-10 md:grid-cols-2 lg:gap-14">
              <div className="border-t-2 border-[var(--rwc-accent)] pt-4">
                <h3 className="font-display text-[1.15rem] font-semibold tracking-[-0.012em] text-[var(--ink)]">
                  {copy.status.availableHeading}
                </h3>
                <ul className="mt-4 divide-y divide-[var(--rule)] border-b border-[var(--rule)]">
                  {copy.status.available.map((item) => (
                    <li key={item} className="flex items-start gap-3 py-3 text-[14.5px] leading-[1.58] text-[var(--ink-2)]">
                      <Check className="mt-1 h-4 w-4 shrink-0 text-[var(--rwc-accent)]" aria-hidden="true" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="border-t-2 border-[var(--caution-dot)] pt-4">
                <h3 className="font-display text-[1.15rem] font-semibold tracking-[-0.012em] text-[var(--ink)]">
                  {copy.status.missingHeading}
                </h3>
                <ul className="mt-4 divide-y divide-[var(--rule)] border-b border-[var(--rule)]">
                  {copy.status.missing.map((item) => (
                    <li key={item} className="flex items-start gap-3 py-3 text-[14.5px] leading-[1.58] text-[var(--ink-2)]">
                      <Minus className="mt-1 h-4 w-4 shrink-0 text-[var(--caution-dot)]" aria-hidden="true" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            {/* Hardware Builders & Agent-Native Contributor Entry */}
            <aside className="mt-10 rounded-[3px] border border-[var(--rule)] bg-[var(--paper-raised)] p-5 sm:p-6">
              <div className="flex flex-wrap items-center justify-between gap-2.5">
                <h3 className="font-display text-[1.1rem] font-semibold tracking-[-0.012em] text-[var(--ink)]">
                  {copy.status.contribute.heading}
                </h3>
                <span className="rounded-[2px] border border-[#b3d4d1] bg-[var(--accent-tint)] px-2 py-0.5 font-mono text-[11.5px] font-medium text-[#095a5f]">
                  {copy.status.contribute.tag}
                </span>
              </div>
              <p className="mt-2 max-w-[84ch] text-[14px] leading-[1.58] text-[var(--ink-2)]">
                {copy.status.contribute.body}
              </p>

              <p className="mt-4 text-[12px] font-medium text-[var(--ink-3)]">
                {copy.status.contribute.rampsHeading}
              </p>
              <div className="mt-2 grid gap-3 md:grid-cols-3">
                {copy.status.contribute.ramps.map((ramp) => (
                  <div
                    key={ramp.title}
                    className="flex min-w-0 flex-col justify-between rounded-[3px] border border-[var(--rule)] bg-[var(--paper-sunk)] p-3.5"
                  >
                    <div>
                      <span className="font-mono text-[11.5px] font-medium text-[var(--rwc-accent)]">
                        {ramp.budget}
                      </span>
                      <h4 className="mt-1 font-display text-[14.5px] font-semibold tracking-[-0.01em] text-[var(--ink)]">
                        {ramp.title}
                      </h4>
                      <p className="mt-1 text-[13px] leading-[1.52] text-[var(--ink-2)]">{ramp.detail}</p>
                    </div>
                    <a
                      href={ramp.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-2.5 inline-flex items-center gap-1 font-mono text-[12px] font-medium text-[var(--rwc-accent)] no-underline hover:text-[var(--ink)] hover:underline"
                    >
                      <span>{ramp.linkLabel}</span>
                      <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                    </a>
                  </div>
                ))}
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-[var(--rule)] pt-3.5 text-[12.5px] font-medium">
                {copy.status.contribute.links.map((item) => (
                  <a
                    key={item.label}
                    href={item.href}
                    {...(item.internal ? {} : { target: "_blank", rel: "noopener noreferrer" })}
                    className="inline-flex items-center gap-1 font-mono text-[var(--rwc-accent)] hover:text-[var(--ink)]"
                  >
                    <span>{item.label}</span>
                    {!item.internal && <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />}
                  </a>
                ))}
              </div>
            </aside>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="mt-16 border-t border-[var(--rule)] bg-[var(--paper-sunk)]/75 lg:mt-24">
        <div className="mx-auto grid max-w-[1320px] gap-10 px-4 py-12 sm:px-8 lg:grid-cols-12 lg:px-12 lg:py-14">
          <div className="lg:col-span-5">
            <div className="inline-flex items-center gap-2.5 font-display text-[15.5px] font-semibold tracking-[-0.015em] text-[var(--ink)]">
              <BrandMark className="h-[24px] w-[24px]" />
              <span>RealWorldClaw</span>
            </div>
            <p className="mt-3 text-[14px] font-medium text-[var(--ink)]">{copy.footer.mission}</p>
            <p className="mt-2 font-mono text-[12px] leading-[1.5] text-[var(--ink-2)]">{copy.footer.licenses}</p>
            <p className="mt-4 max-w-[46ch] text-[12.5px] leading-[1.55] text-[var(--ink-3)]">
              {copy.footer.archiveNote}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-8 text-[13.5px] sm:grid-cols-3 lg:col-span-7">
            <div>
              <h3 className="font-display text-[13px] font-semibold text-[var(--ink)]">{copy.footer.cols.repo}</h3>
              <ul className="mt-3 space-y-2.5">
                <li>
                  <a href={REPO_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.repo}
                  </a>
                </li>
                <li>
                  <a href={DISCUSSIONS_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.discussions}
                  </a>
                </li>
                <li>
                  <a href={RELEASES_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.releases}
                  </a>
                </li>
                <li>
                  <a href={RUST_PILOT_RELEASE_V030_URL} target="_blank" rel="noopener noreferrer" className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.pilotRelease}
                  </a>
                </li>
                <li>
                  <a href={AGENTS_MD_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.agents}
                  </a>
                </li>
                <li>
                  <a href={ANTIGRAVITY_PLUGIN_URL} target="_blank" rel="noopener noreferrer" className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.plugin}
                  </a>
                </li>
                <li>
                  <a href={LICENSING_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.licensing}
                  </a>
                </li>
              </ul>
            </div>

            <div>
              <h3 className="font-display text-[13px] font-semibold text-[var(--ink)]">{copy.footer.cols.h1a}</h3>
              <ul className="mt-3 space-y-2.5">
                <li>
                  <a href={H1A_HARDWARE_URL} target="_blank" rel="noopener noreferrer" className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.hardware}
                  </a>
                </li>
                <li>
                  <a href={H1A_ELECTRONICS_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.electronics}
                  </a>
                </li>
                <li>
                  <a href={H1A_HARNESS_URL} target="_blank" rel="noopener noreferrer" className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.harness}
                  </a>
                </li>
                <li>
                  <a href={H1A_STATUS_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.safetyDocs}
                  </a>
                </li>
                <li>
                  <a href={H1A_STAGE0A_PACK_URL} target="_blank" rel="noopener noreferrer" className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.stage0}
                  </a>
                </li>
                <li>
                  <a href={RUST_PILOT_URL} target="_blank" rel="noopener noreferrer" className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.rustPilot}
                  </a>
                </li>
                <li>
                  <a href={ORGAN_COMPILER_URL} target="_blank" rel="noopener noreferrer" className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.organCompiler}
                  </a>
                </li>
                <li>
                  <a href={ORGAN_LOOP_URL} target="_blank" rel="noopener noreferrer" className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.organLoop}
                  </a>
                </li>
                <li>
                  <a href={SOFTWARE_BRIDGES_URL} target="_blank" rel="noopener noreferrer" className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.bridges}
                  </a>
                </li>
                <li>
                  <a href={H1A_SOFTWARE_URL} target="_blank" rel="noopener noreferrer" className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.software}
                  </a>
                </li>
                <li>
                  <a href={H1A_PROTOCOL_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.protocol}
                  </a>
                </li>
                <li>
                  <a href={SMELL_TASTE_RESEARCH_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.smellTaste}
                  </a>
                </li>
              </ul>
            </div>

            <div>
              <h3 className="font-display text-[13px] font-semibold text-[var(--ink)]">{copy.footer.cols.site}</h3>
              <ul className="mt-3 space-y-2.5">
                <li>
                  <Link href="/docs" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.docs}
                  </Link>
                </li>
                <li>
                  <a href={LLMS_TXT_PATH} className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.llms}
                  </a>
                </li>
                <li>
                  <a href={LLMS_FULL_TXT_PATH} className="font-mono text-[12.5px] text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.llmsFull}
                  </a>
                </li>
                <li>
                  <Link href="/privacy" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.privacy}
                  </Link>
                </li>
                <li>
                  <Link href="/terms" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    {copy.footer.links.terms}
                  </Link>
                </li>
                <li>
                  <a href={X_URL} target="_blank" rel="noopener noreferrer" className="text-[var(--ink-2)] no-underline hover:text-[var(--ink)] hover:underline">
                    X @BrianBrianzhibo
                  </a>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
}
