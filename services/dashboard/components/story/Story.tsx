"use client";

import Link from "next/link";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useCallback, useEffect, useState } from "react";
import AnimatedNumber from "@/components/AnimatedNumber";
import { SvgLogo, TechChip } from "@/components/LogoMark";
import type { LogoName } from "@/lib/logos";

/* -----------------------------------------------------------------------------------------------
 * Animated walkthrough. One diagram stays on screen; each step moves the camera (the SVG viewBox)
 * to one stage, dims the others and opens that stage's detail in the reserved band underneath
 * (y 470-590), so details never cover another stage. Every viewBox has the stage's 2.5:1 ratio.
 * Colors: blue = raw events, aqua = per-minute stats, orange = risk scores, indigo = live updates.
 * --------------------------------------------------------------------------------------------- */

const BLUE = "#257de0";
const AQUA = "#00b894";
const ORANGE = "#f47230";
const INDIGO = "#4f46e5";
const LINE = "#d5dceb";
const MUTED = "#5b6478";
const INK = "#0f172a";
const STEP_MS = 7000;
const W = 1100;
const H = 440;
const OVERVIEW = "40 -168 2140 856";
const cam = (cx: number) => `${cx - W / 2} 160 ${W} ${H}`;

type Scene = {
  key: string;
  vb: string;
  title: string;
  line: string;
  metrics: [number, (v: number) => string, string][];
  tech: [LogoName, string?][];
  nodes: string[];
  edges: string[];
};

const ALL_NODES = ["phone", "collector", "kafka", "stats", "scoring", "clickhouse", "signals", "dash"];
const ALL_EDGES = ["e1", "e2", "e3", "e4", "e5", "e6", "e7", "e8", "e9"];
const int = (v: number) => Math.round(v).toLocaleString("en-US");
const fx = (d: number, suffix = "") => (v: number) => `${v.toFixed(d)}${suffix}`;

const SCENES: Scene[] = [
  {
    key: "Overview", vb: OVERVIEW,
    title: "How a swipe becomes a live insight",
    line: "Events from a short-video app pass through seven stages and reach the dashboard in about a second.",
    metrics: [[14632, int, "events/s peak ingest"], [0.7, fx(1, " s"), "p95 ingest at 5k events/s"]],
    tech: [["go"], ["kafka"], ["spark"], ["clickhouse"], ["fastapi"], ["nextjs"]],
    nodes: ALL_NODES, edges: ALL_EDGES,
  },
  {
    key: "Viewers", vb: cam(420),
    title: "Real viewers, replayed",
    line: "Sessions from KuaiRec, a public dataset of real Kuaishou viewing logs, replayed in order as live events.",
    metrics: [[2500, int, "events/s in this demo"], [14632, int, "events/s in the load test"]],
    tech: [["kuaishou", "KuaiRec dataset"], ["go", "Go simulator"]],
    nodes: ["phone"], edges: ["e1"],
  },
  {
    key: "Collector", vb: cam(470),
    title: "Accept fast, lose nothing",
    line: "A Go service batches events into Kafka. Retries can't create duplicates, and bad events are set aside.",
    metrics: [[0.35, fx(2, " s"), "p50 ingest at 5k events/s"], [0.7, fx(1, " s"), "p95 ingest at 5k events/s"]],
    tech: [["go", "Go · franz-go"], ["prometheus"]],
    nodes: ["collector"], edges: ["e1", "e2"],
  },
  {
    key: "Kafka", vb: cam(780),
    title: "One log, many readers",
    line: "Kafka keeps events in order across 12 partitions. Each reader tracks its own position, so none blocks another.",
    metrics: [[12, int, "partitions, keyed by video"], [3, int, "independent readers"]],
    tech: [["kafka", "Kafka 3.9 · KRaft"]],
    nodes: ["kafka"], edges: ["e2", "e3", "e4", "e5"],
  },
  {
    key: "Spark · stats", vb: cam(1100),
    title: "Per-minute stats, late data handled",
    line: "Spark counts views, swipe-aways and watch time per video per minute, and waits 30 s for late events.",
    metrics: [[1, fx(0, " s"), "micro-batch trigger"], [30, fx(0, " s"), "watermark for late events"]],
    tech: [["spark", "Spark Structured Streaming"]],
    nodes: ["stats"], edges: ["e3", "e6"],
  },
  {
    key: "Spark · model", vb: cam(1100),
    title: "Predicting the swipe",
    line: "The moment a view starts, a model estimates the chance the viewer leaves within 3 seconds.",
    metrics: [[0.803, fx(3), "test AUC"], [0.79, fx(2), "live AUC, real outcomes"]],
    tech: [["spark", "Spark MLlib"], ["airflow"], ["mlflow"]],
    nodes: ["scoring"], edges: ["e4", "e7"],
  },
  {
    key: "ClickHouse", vb: cam(1440),
    title: "Fresh data, fast queries",
    line: "ClickHouse reads Kafka directly and keeps events, stats, scores and real outcomes side by side.",
    metrics: [[4952, int, "events/s, every view scored"], [4, fx(1, " s"), "p95 scoring at 5k events/s"]],
    tech: [["clickhouse"]],
    nodes: ["clickhouse"], edges: ["e5", "e6", "e7", "e8"],
  },
  {
    key: "Signals", vb: cam(1760),
    title: "What's trending, what's wrong",
    line: "Every 5 seconds videos are re-ranked by momentum, and sudden surges raise statistically tested alerts.",
    metrics: [[5, fx(0, " s"), "re-rank interval"], [30, fx(0, " s"), "minimum gap between alerts"]],
    tech: [["python"], ["redis"]],
    nodes: ["signals"], edges: ["e8", "e9"],
  },
  {
    key: "Dashboard", vb: cam(1960),
    title: "Pushed live to the browser",
    line: "FastAPI pushes each update over a WebSocket and the Next.js dashboard renders it.",
    metrics: [[5, fx(0, " s"), "trending refresh, pushed live"]],
    tech: [["fastapi"], ["nextjs"]],
    nodes: ["dash"], edges: ["e9"],
  },
  {
    key: "Results", vb: OVERVIEW,
    title: "Built and measured like production",
    line: "One docker compose command runs it all, with monitoring and an end-to-end test in CI.",
    metrics: [[14632, int, "events/s peak ingest"], [0.8, fx(2), "AUC, swipe model"], [9, (v) => `${Math.round(v)}/9`, "end-to-end CI checks"]],
    tech: [["docker"], ["prometheus"], ["grafana"], ["actions", "GitHub Actions"]],
    nodes: ALL_NODES, edges: ALL_EDGES,
  },
];

const EDGES: Record<string, { d: string; color: string; label?: [number, number, string] }> = {
  e1: { d: "M214,300 L353,300", color: BLUE },
  e2: { d: "M547,300 L653,300", color: BLUE },
  e3: { d: "M867,282 C920,282 925,292 978,292", color: BLUE },
  e4: { d: "M867,322 C920,322 925,374 978,374", color: BLUE },
  e5: { d: "M760,198 C760,70 1440,70 1440,208", color: BLUE, label: [1100, 96, "raw events · ClickHouse Kafka engine"] },
  e6: { d: "M1222,292 C1285,292 1285,282 1343,282", color: AQUA },
  e7: { d: "M1222,374 C1285,374 1285,322 1343,322", color: ORANGE },
  e8: { d: "M1537,300 L1643,300", color: INDIGO },
  e9: { d: "M1837,300 L1936,300", color: INDIGO, label: [1886, 286, "WebSocket"] },
};

const PREDICTIONS = [0.12, 0.72, 0.31, 0.86, 0.07, 0.44];
const THRESHOLD = 0.5;
const ROWS = ["#6551", "#1136", "#5066", "#8145"];
const ORDERS = [[0, 1, 2, 3], [1, 0, 2, 3], [1, 2, 0, 3], [0, 1, 3, 2]];
const TABLES: [string, number, string][] = [
  ["events", 2400, BLUE],
  ["minute_stats", 90, AQUA],
  ["view_predictions", 480, ORANGE],
  ["view_outcomes", 470, INDIGO],
];

/* ------------------------------------------------------------------------------- small pieces */

function Dim({ on, children }: { on: boolean; children: React.ReactNode }) {
  return (
    <motion.g initial={false} animate={{ opacity: on ? 1 : 0.16 }} transition={{ duration: 0.6 }}>
      {children}
    </motion.g>
  );
}

function Halo({ x, y, w, h, show, r = 20 }: { x: number; y: number; w: number; h: number; show: boolean; r?: number }) {
  if (!show) return null;
  return (
    <motion.rect x={x} y={y} width={w} height={h} rx={r} fill="none" stroke={INDIGO} strokeWidth={3}
      initial={{ opacity: 0.6, scale: 1 }} animate={{ opacity: [0.6, 0], scale: [1, 1.07] }}
      transition={{ duration: 1.8, repeat: Infinity, ease: "easeOut" }} style={{ originX: 0.5, originY: 0.5 }} />
  );
}

function NodeBox({ x, y, w, h, active, title, sub, showSub, logos, ty }: {
  x: number; y: number; w: number; h: number; active: boolean; title: string; sub?: string; showSub: boolean;
  logos: LogoName[]; ty?: number;
}) {
  const cx = x + w / 2;
  const top = ty ?? y + 40;
  return (
    <>
      <Halo x={x} y={y} w={w} h={h} show={active} />
      <rect x={x} y={y} width={w} height={h} rx={20} fill="#fff" stroke={active ? INDIGO : LINE} strokeWidth={active ? 2.5 : 1.5} filter="url(#st-shadow)" />
      {logos.map((l, k) => (
        <SvgLogo key={l} name={l} x={cx + (k - (logos.length - 1) / 2) * 44} y={top} size={30} />
      ))}
      <text x={cx} y={top + 48} textAnchor="middle" style={{ font: "750 21px var(--font)", fill: INK, letterSpacing: "-0.01em" }}>{title}</text>
      {sub && (
        <motion.text x={cx} y={top + 70} textAnchor="middle" initial={false} animate={{ opacity: showSub ? 1 : 0 }} transition={{ duration: 0.4 }}
          style={{ font: "500 12.5px var(--mono)", fill: MUTED }}>{sub}</motion.text>
      )}
    </>
  );
}

function Badge({ x, y, n, show }: { x: number; y: number; n: number; show: boolean }) {
  return (
    <motion.g initial={false} animate={{ opacity: show ? 1 : 0, scale: show ? 1 : 0.6 }} transition={{ duration: 0.4, delay: show ? 0.2 + n * 0.06 : 0 }}
      style={{ originX: `${x}px`, originY: `${y}px` }}>
      <circle cx={x} cy={y} r={17} fill="url(#st-grad)" />
      <text x={x} y={y + 6} textAnchor="middle" style={{ font: "700 16px var(--mono)", fill: "#fff" }}>{n}</text>
    </motion.g>
  );
}

/** Detail band under the active stage. */
function Detail({ show, children }: { show: boolean; children: React.ReactNode }) {
  return (
    <AnimatePresence>
      {show && (
        <motion.g initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 8, transition: { duration: 0.2 } }}
          transition={{ delay: 0.9, duration: 0.5, ease: [0.2, 0.7, 0.2, 1] }}>
          {children}
        </motion.g>
      )}
    </AnimatePresence>
  );
}

function Card({ x, y, w, h, stroke = LINE, children }: { x: number; y: number; w: number; h: number; stroke?: string; children?: React.ReactNode }) {
  return (
    <g>
      <rect x={x} y={y} width={w} height={h} rx={14} fill="#fff" stroke={stroke} strokeWidth={1.5} filter="url(#st-shadow)" />
      {children}
    </g>
  );
}

const T = ({ x, y, children, size = 14, weight = 600, color = INK, anchor = "start", mono = false }: {
  x: number; y: number; children: React.ReactNode; size?: number; weight?: number; color?: string; anchor?: "start" | "middle" | "end"; mono?: boolean;
}) => (
  <text x={x} y={y} textAnchor={anchor} style={{ font: `${weight} ${size}px ${mono ? "var(--mono)" : "var(--font)"}`, fill: color }}>{children}</text>
);

/* ------------------------------------------------------------------------------- the stage */

export default function Story() {
  const [i, setI] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [tick, setTick] = useState(0);
  const reduce = useReducedMotion();
  const s = SCENES[i];
  const zoomed = s.vb !== OVERVIEW;
  const on = (n: string) => s.nodes.includes(n);
  const focus = (n: string) => zoomed && on(n);
  const last = SCENES.length - 1;

  const go = useCallback((n: number) => setI(Math.max(0, Math.min(SCENES.length - 1, n))), []);
  const step = useCallback((n: number) => { setPlaying(false); go(n); }, [go]);
  const advance = useCallback(() => setI((v) => (v >= SCENES.length - 1 ? (setPlaying(false), v) : v + 1)), []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") step(i + 1);
      else if (e.key === "ArrowLeft") step(i - 1);
      else if (e.key === " ") { e.preventDefault(); setPlaying((p) => !p); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [i, step]);

  useEffect(() => {
    if (reduce) return;
    const t = setInterval(() => setTick((v) => v + 1), 1500);
    return () => clearInterval(t);
  }, [reduce]);

  const p = PREDICTIONS[tick % PREDICTIONS.length];
  const order = ORDERS[Math.floor(tick / 2) % ORDERS.length];
  const camera = reduce ? { duration: 0 } : { duration: 1.4, ease: [0.65, 0, 0.35, 1] as const };

  return (
    <div className="story-wrap">
      <div className="card story-stage">
        <motion.svg initial={{ viewBox: OVERVIEW }} animate={{ viewBox: s.vb }} transition={camera} preserveAspectRatio="xMidYMid meet"
          role="img" aria-label={`Pipeline diagram, step ${i + 1} of ${SCENES.length}: ${s.title}`}>
          <defs>
            <filter id="st-shadow" x="-20%" y="-20%" width="140%" height="150%">
              <feDropShadow dx="0" dy="8" stdDeviation="10" floodColor="#0f172a" floodOpacity="0.08" />
            </filter>
            <filter id="st-glow" x="-100%" y="-100%" width="300%" height="300%">
              <feGaussianBlur stdDeviation="4" result="b" />
              <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
            </filter>
            <linearGradient id="st-grad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stopColor="#4f46e5" />
              <stop offset="1" stopColor="#06b6d4" />
            </linearGradient>
            {[["#6366f1", "#8b5cf6"], ["#06b6d4", "#257de0"], ["#f47230", "#ec4899"]].map(([a, b], k) => (
              <linearGradient key={k} id={`reel${k}`} x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stopColor={a} />
                <stop offset="1" stopColor={b} />
              </linearGradient>
            ))}
            <pattern id="st-dots" width="28" height="28" patternUnits="userSpaceOnUse">
              <circle cx="2" cy="2" r="1.4" fill="#cbd3e3" />
            </pattern>
            <clipPath id="st-screen"><rect x={98} y={197} width={104} height={206} rx={14} /></clipPath>
          </defs>
          <rect x={-1200} y={-600} width={4600} height={2000} fill="url(#st-dots)" />

          {/* ------------------------------------------------------------ edges + particles */}
          {ALL_EDGES.map((id) => {
            const e = EDGES[id];
            const active = s.edges.includes(id);
            return (
              <motion.g key={id} initial={false} animate={{ opacity: active ? 1 : 0.14 }} transition={{ duration: 0.6 }}>
                <path d={e.d} fill="none" stroke={LINE} strokeWidth={3} strokeDasharray="5 7" />
                {active && (
                  <motion.path key={`${id}-${i}`} d={e.d} fill="none" stroke={e.color} strokeOpacity={0.45} strokeWidth={3} strokeLinecap="round"
                    initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: reduce ? 0 : 0.9, delay: reduce ? 0 : 0.5 }} />
                )}
                {!reduce && [0, 1, 2].map((k) => (
                  <g key={k} filter="url(#st-glow)">
                    {[0, 0.06, 0.12].map((lag, t) => (
                      <circle key={t} r={6 - t * 1.6} fill={e.color} opacity={1 - t * 0.35} stroke={t ? "none" : "#fff"} strokeWidth={2}>
                        <animateMotion dur="2s" begin={`${-k * 0.66 - lag}s`} repeatCount="indefinite" path={e.d} keyPoints="0;1" keyTimes="0;1" calcMode="spline" keySplines="0.4 0 0.6 1" />
                      </circle>
                    ))}
                  </g>
                ))}
                {e.label && (
                  <text x={e.label[0]} y={e.label[1]} textAnchor="middle" style={{ font: "600 13px var(--mono)", fill: active ? e.color : MUTED }}>{e.label[2]}</text>
                )}
              </motion.g>
            );
          })}

          {/* ------------------------------------------------------------ 1 viewers */}
          <Dim on={on("phone")}>
            <Halo x={88} y={185} w={124} h={230} r={26} show={focus("phone")} />
            <rect x={88} y={185} width={124} height={230} rx={26} fill={INK} filter="url(#st-shadow)" />
            <g clipPath="url(#st-screen)">
              <motion.g animate={reduce ? undefined : { y: [0, 0, -206, -206, -412, -412, -618] }}
                transition={{ duration: 6, times: [0, 0.27, 0.33, 0.6, 0.66, 0.93, 1], repeat: Infinity, ease: "easeInOut" }}>
                {[0, 1, 2, 0].map((g, k) => {
                  const o = 206 * k;
                  return (
                    <g key={k}>
                      <rect x={98} y={197 + o} width={104} height={206} fill={`url(#reel${g})`} />
                      <circle cx={150} cy={286 + o} r={16} fill="#fff" opacity={0.9} />
                      <path d={`M145,${277 + o} L159,${286 + o} L145,${295 + o} Z`} fill={INK} opacity={0.8} />
                      <rect x={108} y={370 + o} width={58} height={6} rx={3} fill="#fff" opacity={0.85} />
                      <rect x={108} y={382 + o} width={38} height={6} rx={3} fill="#fff" opacity={0.6} />
                      <circle cx={188} cy={320 + o} r={7} fill="#fff" opacity={0.9} />
                      <circle cx={188} cy={344 + o} r={7} fill="#fff" opacity={0.9} />
                    </g>
                  );
                })}
              </motion.g>
            </g>
            <T x={150} y={444} size={21} weight={750} anchor="middle">Viewers</T>
          </Dim>
          <Detail show={focus("phone")}>
            <Card x={10} y={478} w={420} h={100}>
              <T x={28} y={503} size={12.5} weight={500} color={MUTED} mono>one view becomes events</T>
              <line x1={40} x2={400} y1={540} y2={540} stroke={LINE} strokeWidth={3} strokeLinecap="round" />
              {!reduce && (
                <motion.circle cy={540} r={6} fill={BLUE} animate={{ cx: [40, 400] }} transition={{ duration: 3.6, repeat: Infinity, ease: "linear", repeatDelay: 0.6 }} />
              )}
              {[["view_start", 0, 40], ["like", 1.4, 200], ["view_end", 2.1, 330]].map(([t, sec, x], k) => (
                <motion.g key={String(t)} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.2 + k * 0.45 }}>
                  <circle cx={Number(x)} cy={540} r={5} fill="#fff" stroke={BLUE} strokeWidth={2.5} />
                  <rect x={Number(x) - 8} y={550} width={String(t).length * 8.6 + 16} height={22} rx={11} fill="#eef4fd" />
                  <T x={Number(x)} y={565} size={12.5} weight={600} mono>{String(t)}</T>
                  <T x={Number(x)} y={528} size={11.5} weight={500} color={MUTED} mono>{Number(sec).toFixed(1)} s</T>
                </motion.g>
              ))}
            </Card>
          </Detail>

          {/* ------------------------------------------------------------ 2 collector */}
          <Dim on={on("collector")}>
            <NodeBox x={355} y={210} w={190} h={180} active={focus("collector")} title="Collector" sub="Go · franz-go" showSub={zoomed} logos={["go"]} />
            {[0, 1, 2, 3, 4].map((k) => (
              <rect key={k} x={395 + k * 23} y={350} width={18} height={18} rx={5} fill={BLUE}>
                {!reduce && <animate attributeName="opacity" values="0.15;1;1;0.15" keyTimes="0;0.2;0.8;1" dur="2s" begin={`${k * 0.18}s`} repeatCount="indefinite" />}
              </rect>
            ))}
          </Dim>
          <Detail show={focus("collector")}>
            <Card x={150} y={490} w={190} h={80}>
              <T x={245} y={522} size={22} weight={750} anchor="middle">≤ 500</T>
              <T x={245} y={548} size={12.5} weight={500} color={MUTED} anchor="middle" mono>events per batch</T>
            </Card>
            <path d="M450,392 L450,488" stroke={ORANGE} strokeWidth={2.5} strokeDasharray="5 5" />
            <Card x={360} y={490} w={180} h={80} stroke={ORANGE}>
              <T x={450} y={522} size={15} weight={700} anchor="middle">dead-letter topic</T>
              <T x={450} y={548} size={12.5} weight={500} color={MUTED} anchor="middle" mono>bad events kept</T>
            </Card>
            <Card x={560} y={490} w={210} h={80}>
              <T x={665} y={522} size={15} weight={700} anchor="middle">acks=all · idempotent</T>
              <T x={665} y={548} size={12.5} weight={500} color={MUTED} anchor="middle" mono>no duplicates on retry</T>
            </Card>
          </Detail>

          {/* ------------------------------------------------------------ 3 kafka */}
          <Dim on={on("kafka")}>
            <NodeBox x={655} y={200} w={210} h={200} active={focus("kafka")} title="Kafka" sub="12 partitions · key = video" showSub={zoomed} logos={["kafka"]} ty={234} />
            {[0, 1, 2].map((lane) => (
              <g key={lane}>
                <rect x={680} y={318 + lane * 24} width={160} height={16} rx={8} fill="#f1f4fa" />
                {[0, 1, 2].map((k) => (
                  <rect key={k} x={684} y={321 + lane * 24} width={16} height={10} rx={3} fill={BLUE}>
                    {!reduce && <animate attributeName="x" from="684" to="820" dur={`${2.2 + lane * 0.4}s`} begin={`${-k * (0.75 + lane * 0.12)}s`} repeatCount="indefinite" />}
                  </rect>
                ))}
              </g>
            ))}
          </Dim>
          <Detail show={focus("kafka")}>
            {([["clickhouse", "ClickHouse", 560], ["spark", "Spark · stats", 720], ["spark", "Spark · model", 880]] as [LogoName, string, number][]).map(([logo, t, x], k) => (
              <motion.g key={t} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.1 + k * 0.2 }}>
                <path d={`M760,402 C760,450 ${x + 70},440 ${x + 70},492`} fill="none" stroke={BLUE} strokeOpacity={0.5} strokeWidth={2.5} strokeDasharray="5 5" />
                <Card x={x} y={494} w={140} h={70}>
                  <SvgLogo name={logo} x={x + 28} y={529} size={22} />
                  <T x={x + 50} y={526} size={13.5} weight={700}>{t}</T>
                  <T x={x + 50} y={545} size={11.5} weight={500} color={MUTED} mono>own offset</T>
                </Card>
              </motion.g>
            ))}
          </Detail>

          {/* ------------------------------------------------------------ 4/5 spark */}
          <Dim on={on("stats") || on("scoring")}>
            <Halo x={975} y={170} w={250} h={260} show={focus("stats") || focus("scoring")} />
            <rect x={975} y={170} width={250} height={260} rx={20} fill="#fff" stroke={focus("stats") || focus("scoring") ? INDIGO : LINE} strokeWidth={focus("stats") || focus("scoring") ? 2.5 : 1.5} filter="url(#st-shadow)" />
            <SvgLogo name="spark" x={1022} y={207} size={30} />
            <T x={1046} y={215} size={21} weight={750}>Spark</T>
          </Dim>
          <Dim on={on("stats")}>
            <rect x={990} y={238} width={220} height={86} rx={12} fill="#f7f9fd" stroke={focus("stats") ? AQUA : "#e6ebf3"} strokeWidth={focus("stats") ? 2 : 1} />
            <T x={1002} y={258} size={12} weight={600} color={MUTED} mono>1-min windows</T>
            {[0, 1, 2].map((k) => (
              <rect key={k} x={1006 + k * 66} y={290} width={52} height={24} rx={4} fill={AQUA} opacity={0.85}>
                {!reduce && (
                  <>
                    <animate attributeName="height" values="4;46;46;4" keyTimes="0;0.7;0.95;1" dur="4.5s" begin={`${-k * 1.5}s`} repeatCount="indefinite" />
                    <animate attributeName="y" values="314;268;268;314" keyTimes="0;0.7;0.95;1" dur="4.5s" begin={`${-k * 1.5}s`} repeatCount="indefinite" />
                  </>
                )}
              </rect>
            ))}
          </Dim>
          <Dim on={on("scoring")}>
            <rect x={990} y={334} width={220} height={84} rx={12} fill="#f7f9fd" stroke={focus("scoring") ? ORANGE : "#e6ebf3"} strokeWidth={focus("scoring") ? 2 : 1} />
            <T x={1002} y={354} size={12} weight={600} color={MUTED} mono>swipe-risk model</T>
            <rect x={1002} y={368} width={196} height={14} rx={7} fill="#e6ebf3" />
            <motion.rect x={1002} y={368} width={196} height={14} rx={7} fill={p >= THRESHOLD ? ORANGE : BLUE} initial={false}
              animate={{ scaleX: p }} transition={{ type: "spring", stiffness: 120, damping: 18 }} style={{ originX: 0, originY: 0.5 }} />
            <line x1={1002 + 196 * THRESHOLD} x2={1002 + 196 * THRESHOLD} y1={363} y2={387} stroke={INK} strokeWidth={1.5} />
            <T x={1002} y={406} size={13} weight={700} mono>p = {p.toFixed(2)}</T>
            <T x={1198} y={406} size={12.5} weight={700} anchor="end" color={p >= THRESHOLD ? "#b42324" : "#1d4ed8"}>{p >= THRESHOLD ? "▲ will swipe" : "● will watch"}</T>
          </Dim>
          <Detail show={focus("stats")}>
            <Card x={860} y={478} w={480} h={104}>
              {["12:00", "12:01", "12:02"].map((t, k) => (
                <g key={t}>
                  <rect x={884 + k * 148} y={498} width={136} height={56} rx={8} fill={k === 2 ? "#f7f9fd" : "#effaf6"} stroke={k === 2 ? LINE : AQUA} strokeDasharray={k === 2 ? "4 4" : undefined} />
                  <T x={896 + k * 148} y={520} size={13} weight={700} mono>{t}</T>
                  <T x={896 + k * 148} y={541} size={11.5} weight={500} color={MUTED} mono>{k === 2 ? "still open" : "closed"}</T>
                </g>
              ))}
              <line x1={1180} x2={1180} y1={490} y2={562} stroke={ORANGE} strokeWidth={2.5} strokeDasharray="5 4">
                {!reduce && (
                  <>
                    <animate attributeName="x1" values="1150;1250;1150" dur="5s" repeatCount="indefinite" />
                    <animate attributeName="x2" values="1150;1250;1150" dur="5s" repeatCount="indefinite" />
                  </>
                )}
              </line>
              <T x={884} y={574} size={11.5} weight={600} color={ORANGE} mono>dashed orange = watermark: late events wait 30 s</T>
            </Card>
          </Detail>
          <Detail show={focus("scoring")}>
            {["viewer's history", "video's swipe rate", "length · category · hour"].map((t, k) => (
              <motion.g key={t} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 1.1 + k * 0.18 }}>
                <rect x={800} y={480 + k * 36} width={240} height={28} rx={14} fill="#fff" stroke={LINE} filter="url(#st-shadow)" />
                <T x={816} y={499 + k * 36} size={12.5} weight={600} mono>{t}</T>
                <path d={`M1042,${494 + k * 36} C1070,${494 + k * 36} 1070,530 1092,530`} fill="none" stroke={ORANGE} strokeOpacity={0.6} strokeWidth={2} />
              </motion.g>
            ))}
            <Card x={1094} y={500} w={100} h={60} stroke={ORANGE}>
              <T x={1144} y={528} size={16} weight={750} anchor="middle">GBT</T>
              <T x={1144} y={548} size={11} weight={500} color={MUTED} anchor="middle" mono>vs logistic</T>
            </Card>
            <path d="M1196,530 L1232,530" stroke={ORANGE} strokeWidth={2.5} />
            <Card x={1234} y={500} w={140} h={60}>
              <T x={1304} y={528} size={18} weight={750} anchor="middle" mono>{(p * 100).toFixed(0)}%</T>
              <T x={1304} y={548} size={11} weight={500} color={MUTED} anchor="middle" mono>leaves within 3 s</T>
            </Card>
          </Detail>

          {/* ------------------------------------------------------------ 6 clickhouse */}
          <Dim on={on("clickhouse")}>
            <NodeBox x={1345} y={210} w={190} h={180} active={focus("clickhouse")} title="ClickHouse" sub="Kafka engine + MVs" showSub={zoomed} logos={["clickhouse"]} />
            {[BLUE, AQUA, ORANGE, INDIGO].map((c, k) => (
              <g key={k}>
                <rect x={1392 + k * 26} y={338} width={18} height={40} rx={4} fill="#f1f4fa" />
                <rect x={1392 + k * 26} y={358} width={18} height={20} rx={4} fill={c} opacity={0.85}>
                  {!reduce && (
                    <>
                      <animate attributeName="height" values="8;38;8" dur={`${2.6 + k * 0.5}s`} repeatCount="indefinite" />
                      <animate attributeName="y" values="370;340;370" dur={`${2.6 + k * 0.5}s`} repeatCount="indefinite" />
                    </>
                  )}
                </rect>
              </g>
            ))}
          </Dim>
          <Detail show={focus("clickhouse")}>
            {TABLES.map(([name, per, c], k) => {
              const x = 1200 + (k % 2) * 250;
              const y = 478 + Math.floor(k / 2) * 56;
              return (
                <Card key={name} x={x} y={y} w={235} h={46}>
                  <rect x={x + 12} y={y + 15} width={6} height={16} rx={3} fill={c} />
                  <T x={x + 26} y={y + 28} size={12.5} weight={700} mono>{name}</T>
                  <T x={x + 222} y={y + 28} size={12} weight={500} color={MUTED} anchor="end" mono>
                    +{(per * (1 + (tick % 5) * 0.03)).toFixed(0)}/s
                  </T>
                </Card>
              );
            })}
          </Detail>

          {/* ------------------------------------------------------------ 7 signals */}
          <Dim on={on("signals")}>
            <NodeBox x={1645} y={210} w={190} h={180} active={focus("signals")} title="Signals" sub="trending + anomalies" showSub={zoomed} logos={["python", "redis"]} />
            {[0, 1, 2].map((k) => (
              <rect key={k} x={1690} y={340 + k * 13} width={100 - k * 26} height={8} rx={4} fill={INDIGO} opacity={0.75 - k * 0.2} />
            ))}
          </Dim>
          <Detail show={focus("signals")}>
            <Card x={1500} y={472} w={230} h={124}>
              <T x={1516} y={494} size={11.5} weight={600} color={MUTED} mono>trending, re-ranked every 5 s</T>
              {ROWS.map((r, k) => {
                const pos = order.indexOf(k);
                return (
                  <motion.g key={r} initial={false} animate={{ y: pos * 22 }} transition={{ type: "spring", stiffness: 220, damping: 22 }}>
                    <rect x={1512} y={502} width={206} height={18} rx={5} fill={pos === 0 ? "#eef0ff" : "#f7f9fd"} />
                    <T x={1520} y={515} size={12} weight={700} mono>{pos + 1}. video {r}</T>
                    <rect x={1648} y={507} width={62 - pos * 12} height={8} rx={4} fill={BLUE} opacity={0.8} />
                  </motion.g>
                );
              })}
            </Card>
            <motion.g initial={{ opacity: 0, scale: 0.85 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: 1.6, type: "spring", stiffness: 260, damping: 18 }}
              style={{ originX: "1860px", originY: "520px" }}>
              <Card x={1750} y={486} w={230} h={74} stroke={ORANGE}>
                <rect x={1750} y={486} width={6} height={74} rx={3} fill={ORANGE} />
                <T x={1770} y={512} size={13.5} weight={750} color="#b42324">▲ View surge · z = +18</T>
                <T x={1770} y={533} size={12} weight={500} color={MUTED} mono>181 views/min</T>
                <T x={1770} y={549} size={12} weight={500} color={MUTED} mono>vs 1.0 expected</T>
              </Card>
            </motion.g>
          </Detail>

          {/* ------------------------------------------------------------ 8 dashboard */}
          <Dim on={on("dash")}>
            <Halo x={1938} y={215} w={204} h={150} r={14} show={focus("dash")} />
            <rect x={1938} y={215} width={204} height={150} rx={14} fill={INK} filter="url(#st-shadow)" />
            <rect x={1948} y={225} width={184} height={130} rx={8} fill="#f7f9fd" />
            {[0, 1, 2].map((k) => (
              <rect key={k} x={1958 + k * 58} y={235} width={50} height={22} rx={5} fill="#fff" stroke="#e3e8f1" />
            ))}
            <motion.path d="M1960,340 L1980,326 L1998,331 L2016,306 L2034,316 L2052,290 L2072,298 L2092,276 L2120,270" fill="none" stroke={BLUE} strokeWidth={3} strokeLinecap="round" strokeLinejoin="round"
              animate={reduce ? undefined : { pathLength: [0, 1, 1] }} transition={{ duration: 3, times: [0, 0.6, 1], repeat: Infinity }} />
            <rect x={2025} y={365} width={30} height={16} fill={INK} />
            <rect x={2000} y={381} width={80} height={6} rx={3} fill={INK} />
            <T x={2040} y={415} size={21} weight={750} anchor="middle">Dashboard</T>
          </Dim>
          <Detail show={focus("dash")}>
            {([["fastapi", "FastAPI", "REST + WebSocket", 1830], ["nextjs", "Next.js", "live dashboard", 2050]] as [LogoName, string, string, number][]).map(([l, t, sub, x]) => (
              <Card key={t} x={x} y={470} w={200} h={64}>
                <SvgLogo name={l} x={x + 30} y={502} size={26} />
                <T x={x + 56} y={498} size={15} weight={750}>{t}</T>
                <T x={x + 56} y={517} size={12} weight={500} color={MUTED} mono>{sub}</T>
              </Card>
            ))}
          </Detail>

          {/* overview badges: stage numbers */}
          {([[150, 160], [450, 185], [760, 175], [1100, 145], [1440, 185], [1740, 185], [2040, 190]] as [number, number][]).map(([x, y], k) => (
            <Badge key={k} x={x} y={y} n={k + 1} show={!zoomed} />
          ))}
        </motion.svg>

        <div className="story-legend" style={{ opacity: zoomed ? 0 : 1 }}>
          <span><i style={{ background: BLUE }} />raw events</span>
          <span><i style={{ background: AQUA }} />per-minute stats</span>
          <span><i style={{ background: ORANGE }} />risk scores</span>
          <span><i style={{ background: INDIGO }} />live updates</span>
        </div>
        <div className="story-chapter">{String(i + 1).padStart(2, "0")} · {s.key}</div>
      </div>

      <div className="card story-caption">
        <div className="story-bar">
          <button className="icon-btn" onClick={() => step(i - 1)} disabled={i === 0} aria-label="Previous step">←</button>
          <button className="icon-btn play" onClick={() => (i === last && !playing ? (go(0), setPlaying(true)) : setPlaying((v) => !v))}>
            {playing ? "❚❚" : i === last ? "↺" : "▶"}
          </button>
          <button className="icon-btn" onClick={() => step(i + 1)} disabled={i === last} aria-label="Next step">→</button>
          <div className="story-dots" role="tablist" aria-label="Walkthrough steps">
            {SCENES.map((sc, k) => (
              <button key={k} role="tab" aria-selected={k === i} aria-label={`Step ${k + 1}: ${sc.key}`} title={sc.key} className={k < i ? "done" : ""} onClick={() => step(k)}>
                {k === i && (
                  <motion.span key={`${i}-${playing}`} initial={{ scaleX: playing ? 0 : 1 }} animate={{ scaleX: 1 }}
                    transition={playing ? { duration: STEP_MS / 1000, ease: "linear" } : { duration: 0 }}
                    onAnimationComplete={() => playing && advance()} />
                )}
              </button>
            ))}
          </div>
          <span className="story-count mono">{i + 1}/{SCENES.length}</span>
        </div>

        <AnimatePresence mode="wait">
          <motion.div key={i} className="story-cap" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.3 }}>
            <div className="story-text">
              <h2>{s.title}</h2>
              <p>{s.line}</p>
              <div className="tech-row">
                {s.tech.map(([l, label]) => <TechChip key={`${l}${label ?? ""}`} name={l} label={label} />)}
              </div>
            </div>
            <div className="story-metrics">
              {s.metrics.map(([v, f, t]) => (
                <div key={t}>
                  <b><AnimatedNumber value={v} format={f} /></b>
                  <span>{t}</span>
                </div>
              ))}
            </div>
            {i === last && (
              <div className="story-cta">
                <Link href="/" className="btn">Open the live dashboard</Link>
                <Link href="/about" className="btn ghost">Architecture</Link>
              </div>
            )}
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}
