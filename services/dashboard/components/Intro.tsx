"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useState } from "react";
import { DEMO } from "@/lib/demo";
import type { LogoName } from "@/lib/logos";
import { TechChip } from "./LogoMark";

const KEY = "reelpulse-intro-v1";
export const openIntro = () => window.dispatchEvent(new Event("rp:intro"));

const NUMBERS = [
  ["14,632", "events/s peak"],
  ["0.7 s", "p95 ingest at 5k/s"],
  ["0.80", "model AUC"],
];
const STACK: LogoName[] = ["go", "kafka", "spark", "clickhouse", "fastapi", "nextjs", "airflow", "docker"];

function Swipe() {
  return (
    <svg viewBox="0 0 200 74" aria-hidden>
      <rect x={78} y={2} width={44} height={70} rx={9} fill="#0f172a" />
      <clipPath id="ip-screen"><rect x={82} y={6} width={36} height={62} rx={6} /></clipPath>
      <g clipPath="url(#ip-screen)">
        <motion.g animate={{ y: [0, 0, -62, -62, -124] }} transition={{ duration: 3.2, times: [0, 0.35, 0.5, 0.85, 1], repeat: Infinity, ease: "easeInOut" }}>
          {["#6366f1", "#06b6d4", "#6366f1"].map((c, i) => (
            <rect key={i} x={82} y={6 + i * 62} width={36} height={62} fill={c} opacity={0.85} />
          ))}
        </motion.g>
      </g>
      {[0, 1, 2].map((i) => (
        <motion.circle key={i} cx={130} cy={37} r={3.5} fill="#257de0"
          animate={{ cx: [128, 190], opacity: [0, 1, 0] }} transition={{ duration: 1.6, delay: i * 0.53, repeat: Infinity, ease: "easeOut" }} />
      ))}
    </svg>
  );
}

function Stream() {
  const d = "M10,37 L190,37";
  return (
    <svg viewBox="0 0 200 74" aria-hidden>
      <path d={d} stroke="#cfd7e6" strokeWidth={2} strokeDasharray="3 5" />
      {["Kafka", "Spark", "ClickHouse"].map((t, i) => (
        <g key={t}>
          <rect x={14 + i * 64} y={22} width={44 + (i === 2 ? 8 : 0)} height={30} rx={8} fill="#fff" stroke="#cfd7e6" />
          <text x={36 + i * 64 + (i === 2 ? 4 : 0)} y={41} textAnchor="middle" style={{ font: "600 9.5px var(--font)", fill: "#0f172a" }}>{t}</text>
        </g>
      ))}
      {[0, 1, 2, 3].map((k) => (
        <circle key={k} r={3} fill="#4f46e5">
          <animateMotion dur="2s" begin={`${-k * 0.5}s`} repeatCount="indefinite" path={d} />
        </circle>
      ))}
    </svg>
  );
}

function Insight() {
  const bars = [30, 44, 26, 52, 38, 60];
  return (
    <svg viewBox="0 0 200 74" aria-hidden>
      {bars.map((h, i) => (
        <motion.rect key={i} x={20 + i * 22} width={14} rx={3} fill="#257de0"
          animate={{ height: [h * 0.4, h, h * 0.7, h], y: [70 - h * 0.4, 70 - h, 70 - h * 0.7, 70 - h] }}
          transition={{ duration: 2.4, delay: i * 0.12, repeat: Infinity, repeatType: "mirror" }} />
      ))}
      <motion.g animate={{ scale: [0.9, 1.05, 1], opacity: [0, 1, 1] }} transition={{ duration: 1.2, repeat: Infinity, repeatDelay: 1.4 }} style={{ originX: "170px", originY: "18px" }}>
        <rect x={146} y={6} width={50} height={22} rx={11} fill="#fff" stroke="#f47230" />
        <text x={171} y={21} textAnchor="middle" style={{ font: "700 9.5px var(--mono)", fill: "#b42324" }}>z = +18</text>
      </motion.g>
    </svg>
  );
}

export default function Intro() {
  const [open, setOpen] = useState(false);
  const path = usePathname();

  useEffect(() => {
    if (path !== "/story" && !localStorage.getItem(KEY)) setOpen(true);
    const show = () => setOpen(true);
    window.addEventListener("rp:intro", show);
    return () => window.removeEventListener("rp:intro", show);
    // only on first load
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const close = useCallback(() => {
    localStorage.setItem(KEY, "1");
    setOpen(false);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, close]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div className="intro-backdrop" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={close}>
          <motion.div
            className="intro"
            role="dialog"
            aria-modal="true"
            aria-labelledby="intro-title"
            initial={{ opacity: 0, y: 28, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 16, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 260, damping: 26 }}
            onClick={(e) => e.stopPropagation()}
          >
            <button className="intro-close" onClick={close} aria-label="Close">✕</button>
            <div className="eyebrow">Real-time data project</div>
            <h2 id="intro-title">
              ReelPulse turns every swipe into <span className="grad-text">live analytics</span>
            </h2>
            <p className="lede">A streaming pipeline for a TikTok-style app: trends, alerts and swipe predictions, about a second after each swipe.</p>
            <div className="intro-steps">
              {[
                { n: "01", h: "Viewers swipe", art: <Swipe /> },
                { n: "02", h: "Events stream through", art: <Stream /> },
                { n: "03", h: "Insights appear live", art: <Insight /> },
              ].map((s, i) => (
                <motion.div key={s.n} className="intro-step" initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.25 + i * 0.15 }}>
                  {s.art}
                  <div className="n">{s.n}</div>
                  <h3>{s.h}</h3>
                </motion.div>
              ))}
            </div>
            <div className="intro-nums">
              {NUMBERS.map(([b, s], i) => (
                <motion.div key={s} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.7 + i * 0.08 }}>
                  <b>{b}</b>
                  <span>{s}</span>
                </motion.div>
              ))}
            </div>
            <div className="tech-row" style={{ marginTop: 14 }}>
              {STACK.map((t) => <TechChip key={t} name={t} />)}
            </div>
            <div className="intro-actions">
              <Link href="/story" className="btn" onClick={close}>▶ Watch the walkthrough</Link>
              <button className="btn ghost" onClick={close}>Explore the dashboard</button>
              {DEMO && <span className="note">Recorded from the real pipeline.</span>}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
