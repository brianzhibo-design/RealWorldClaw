"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  ChevronRight,
  Pause,
  PencilLine,
  Play,
  RotateCcw,
  X,
} from "lucide-react";
import { BrandMark } from "@/components/home/BrandMark";
import { REPO_URL } from "@/lib/site-links";
import { boards, scenes } from "./scenes";
import styles from "./lab.module.css";

const src = REPO_URL + "/tree/main/hardware/evt3";

export default function BoardLab() {
  const [cn, setCn] = useState(false);
  const [index, setIndex] = useState(0);
  const [scene, setScene] = useState(0);
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [edit, setEdit] = useState(false);
  const [view, setView] = useState<"live" | "pcb" | "film">("live");
  const stage = useRef<HTMLIFrameElement>(null);
  const editorButton = useRef<HTMLButtonElement>(null);
  const exit = useRef<HTMLButtonElement>(null);
  const board = boards[index];
  const sequence = scenes[scene].frames;
  const frame = sequence[step];
  const last = step === sequence.length - 1;
  const lang = cn ? 1 : 0;
  const text = (en: string, zh: string) => (cn ? zh : en);
  const showStage = edit || (view === "live" && index !== 2);

  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    setCn(q.get("lang") === "zh");
    const id = boards.findIndex((b) => b.id === q.get("board"));
    if (id >= 0) {
      setIndex(id);
      setScene(id);
      setView(id ? "pcb" : "live");
    }
  }, []);
  useEffect(() => {
    const previous = document.documentElement.lang;
    document.documentElement.lang = cn ? "zh-CN" : "en";
    return () => {
      document.documentElement.lang = previous;
    };
  }, [cn]);
  useEffect(() => {
    if (!playing) return;
    if (last) {
      setPlaying(false);
      return;
    }
    const timer = window.setTimeout(() => setStep(step + 1), 1550);
    return () => window.clearTimeout(timer);
  }, [playing, step, last]);

  function sendPose() {
    stage.current?.contentWindow?.postMessage(
      { type: "rwc-preview", edit, pose: frame[4] },
      location.origin,
    );
  }
  useEffect(() => {
    stage.current?.contentWindow?.postMessage(
      { type: "rwc-preview", edit, pose: frame[4] },
      location.origin,
    );
  }, [edit, frame, view]);
  useEffect(() => {
    if (!edit) return;
    const opener = editorButton.current;
    const background = document.querySelectorAll<HTMLElement>(
      "[data-bench-control]",
    );
    background.forEach((element) => {
      element.inert = true;
    });
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    exit.current?.focus();
    const close = () => setEdit(false);
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    const message = (e: MessageEvent) => {
      if (
        e.origin === location.origin &&
        e.source === stage.current?.contentWindow &&
        e.data?.type === "close-editor"
      )
        close();
    };
    window.addEventListener("keydown", key);
    window.addEventListener("message", message);
    return () => {
      document.body.style.overflow = oldOverflow;
      window.removeEventListener("keydown", key);
      window.removeEventListener("message", message);
      background.forEach((element) => {
        element.inert = false;
      });
      opener?.focus();
    };
  }, [edit]);

  function reset(next = scene) {
    setScene(next);
    setStep(0);
    setPlaying(false);
  }
  function selectBoard(i: number) {
    setIndex(i);
    reset(i);
    setView(i ? "pcb" : "live");
    const url = new URL(location.href);
    url.searchParams.set("board", boards[i].id);
    window.history.replaceState(null, "", url);
  }
  function changeLang() {
    const url = new URL(location.href);
    url.searchParams.set("lang", cn ? "en" : "zh");
    window.history.replaceState(null, "", url);
    setCn(!cn);
  }

  return (
    <main id="main-content" className={styles.lab}>
      <header className={styles.top} data-bench-control="">
        <Link href="/">
          <BrandMark priority /> RealWorldClaw
        </Link>
        <span className={styles.slash}>/</span>
        <span>{text("Board lab", "三板实验室")}</span>
        <button onClick={changeLang}>{cn ? "EN" : "中文"}</button>
        <a href={src}>
          GitHub <ArrowUpRight size={15} />
        </a>
      </header>
      <div className={styles.wrap}>
        <div className={styles.selector} data-bench-control="">
          <div
            className={styles.boards}
            role="group"
            aria-label={text("Board", "板型")}
          >
            {boards.map((b, i) => (
              <button
                key={b.id}
                onClick={() => selectBoard(i)}
                aria-pressed={index === i}
              >
                <small>0{i + 1}</small>
                {b.name}
              </button>
            ))}
          </div>
          <span className={styles.notice}>
            EVT3 &nbsp; / &nbsp; {text("SIMULATION ONLY", "仅模拟 · 未实测")}
          </span>
        </div>

        <div className={styles.bench}>
          <div className={styles.plate}>
            <div className={styles.modes} data-bench-control="">
              {index !== 2 && (
                <button
                  aria-pressed={view === "live"}
                  onClick={() => setView("live")}
                >
                  {index === 1
                    ? text("Tap preview", "敲击预览")
                    : text("Glass", "玻璃预览")}
                </button>
              )}
              <button
                aria-pressed={view === "pcb"}
                onClick={() => setView("pcb")}
              >
                {text("Circuit board", "电路板")}
              </button>
              {index === 0 && (
                <button
                  aria-pressed={view === "film"}
                  onClick={() => {
                    setView("film");
                    reset();
                  }}
                >
                  {text("Ray trace", "光学仿真")}
                </button>
              )}
            </div>
            {view === "pcb" && (
              <Image
                className={styles.pcb}
                src={`/evt3/${board.id}.png`}
                alt={board.name + " · KiCad"}
                width={1240}
                height={1010}
              />
            )}
            {view === "film" && (
              <video
                className={styles.film}
                src="/evt3/glass.mp4"
                muted
                playsInline
                controls
                aria-label={text("Ideal reflection model", "理想反射光路模拟")}
              />
            )}
            <div
              className={edit ? styles.full : styles.glass}
              hidden={!showStage}
              role={edit ? "dialog" : undefined}
              aria-modal={edit || undefined}
              aria-label={text("Glass Studio", "玻璃工坊")}
            >
              {edit && (
                <div className={styles.exit}>
                  <button ref={exit} onClick={() => setEdit(false)}>
                    <ArrowLeft size={16} />
                    {text("Use in preview", "返回预览")}
                  </button>
                  <span>
                    {text(
                      "Save a GIF or JSON before leaving the page.",
                      "离开页面前请导出 GIF 或 JSON 保存作品。",
                    )}
                  </span>
                  <button
                    aria-label={text("Close editor", "关闭编辑器")}
                    onClick={() => setEdit(false)}
                  >
                    <X size={18} />
                  </button>
                </div>
              )}
              <iframe
                ref={stage}
                title={text("Glass Studio · Chinese editor", "玻璃工坊")}
                src="/evt3/studio.html"
                onLoad={sendPose}
              />
            </div>
            <div className={styles.caption} data-bench-control="">
              <span>
                {view === "pcb"
                  ? text(
                      "CAD render · partial component models",
                      "CAD 渲染 · 部分器件无模型",
                    )
                  : view === "film"
                    ? text("Ideal optics · 8 s", "理想光路 · 8 秒")
                    : index === 1
                      ? text("Optional optical assembly", "可选光学组件示意")
                      : text(
                          "Tap the cube to record a rhythm",
                          "轻敲玻璃，录入回应节奏",
                        )}
              </span>
              {view === "pcb" && scene === 2 && (
                <span
                  className={styles.output}
                  data-enabled={frame[1] === "DO1 · ON"}
                >
                  DO1
                </span>
              )}
              {view !== "film" && <b>{frame[1]}</b>}
            </div>
          </div>

          <div className={styles.details} data-bench-control="">
            <div className={styles.kicker}>{board.title[lang]}</div>
            <h1>{board.name}</h1>
            <p>{board.detail[lang]}</p>
            <div className={styles.specs}>
              {board.size} <span>/</span> {board.layers}{" "}
              {text("layers", "层板")} <span>/</span> ESP32-S3
            </div>
            <div className={styles.actions}>
              <button
                ref={editorButton}
                onClick={() => {
                  if (index === 2) selectBoard(0);
                  else {
                    setView("live");
                    reset();
                  }
                  setEdit(true);
                }}
              >
                <PencilLine size={16} />
                {text("Draw an avatar", "设计自己的形象")}
              </button>
              <a href={src + "/" + board.id}>
                {text("Design files", "工程源码")}
                <ArrowUpRight size={15} />
              </a>
            </div>
            <div className={styles.experiments}>
              <div className={styles.label}>
                {text("Scenario replay", "场景回放")}
              </div>
              <div className={styles.tabs}>
                {[index, 3].map((i) => (
                  <button
                    key={i}
                    onClick={() => {
                      reset(i);
                      if (view === "film") setView("live");
                    }}
                    aria-pressed={scene === i}
                  >
                    {scenes[i].title[lang]}
                  </button>
                ))}
              </div>
              <div className={styles.reading} aria-live="polite">
                <b>{frame[0]} ms</b>
                <span>{frame[cn ? 3 : 2]}</span>
              </div>
              <div className={styles.transport}>
                <button
                  aria-label={
                    playing ? text("Pause", "暂停") : text("Play", "播放")
                  }
                  onClick={() => {
                    if (view === "film") setView("live");
                    if (last) setStep(0);
                    setPlaying(!playing);
                  }}
                >
                  {playing ? <Pause size={17} /> : <Play size={17} />}
                </button>
                <div className={styles.steps}>
                  {sequence.map((f, i) => (
                    <button
                      key={f[0]}
                      aria-label={f[cn ? 3 : 2]}
                      aria-pressed={step === i}
                      data-on={i <= step}
                      onClick={() => {
                        setPlaying(false);
                        setStep(i);
                        if (view === "film") setView("live");
                      }}
                    />
                  ))}
                </div>
                <button
                  aria-label={text("Next step", "下一步")}
                  onClick={() => {
                    setPlaying(false);
                    setStep(last ? 0 : step + 1);
                    if (view === "film") setView("live");
                  }}
                >
                  {last ? <RotateCcw size={17} /> : <ChevronRight size={19} />}
                </button>
              </div>
              <small>
                {text(
                  "Illustrative timing. No live model, serial port or device.",
                  "按步骤演示，时间标注为模拟值。未连接模型、串口或设备。",
                )}
              </small>
            </div>
          </div>
        </div>
        <footer className={styles.bottom} data-bench-control="">
          <p>
            {text(
              "Engineering preview. No boards have been built or tested on the bench.",
              "工程预览。三块板都还没有打样或实测，请勿按量产资料使用。",
            )}
          </p>
          <a href={src + "/sim"}>
            {text("Reproduce the simulations", "复现仿真")}
            <ArrowUpRight size={15} />
          </a>
          <a href={src + "/device/Studio.md"}>
            {text("Connect Codex locally", "本地连接 Codex")}
            <ArrowUpRight size={15} />
          </a>
        </footer>
      </div>
    </main>
  );
}
