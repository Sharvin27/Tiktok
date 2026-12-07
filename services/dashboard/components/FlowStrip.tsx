"use client";

import Link from "next/link";
import { useReducedMotion } from "motion/react";
import { SvgLogo } from "./LogoMark";
import type { LogoName } from "@/lib/logos";

const NODES: { t: string; logo: LogoName }[] = [
  { t: "Collector", logo: "go" },
  { t: "Kafka", logo: "kafka" },
  { t: "Spark", logo: "spark" },
  { t: "ClickHouse", logo: "clickhouse" },
  { t: "FastAPI", logo: "fastapi" },
  { t: "Next.js", logo: "nextjs" },
];
const W = 1200;
const BOX = 150;
const GAP = (W - BOX * NODES.length) / (NODES.length - 1);
const Y = 10;
const HB = 44;

/** The pipeline as a strip of stages with events flowing between them. Links to the walkthrough. */
export default function FlowStrip() {
  const reduce = useReducedMotion();
  return (
    <Link href="/story" className="card flow-strip" title="Open the walkthrough" style={{ display: "block" }}>
      <svg viewBox={`0 0 ${W} 64`} preserveAspectRatio="xMidYMid meet" role="img" aria-label="Pipeline: Go collector, Kafka, Spark, ClickHouse, FastAPI, Next.js">
        <defs>
          <linearGradient id="fs-grad" x1="0" x2="1">
            <stop offset="0" stopColor="#4f46e5" />
            <stop offset="1" stopColor="#06b6d4" />
          </linearGradient>
        </defs>
        {NODES.slice(1).map((_, i) => {
          const x1 = i * (BOX + GAP) + BOX;
          const d = `M${x1 + 4},${Y + HB / 2} L${x1 + GAP - 4},${Y + HB / 2}`;
          return (
            <g key={i}>
              <path d={d} stroke="#d5dceb" strokeWidth={2} strokeDasharray="3 5" />
              {!reduce &&
                [0, 1, 2].map((k) => (
                  <circle key={k} r={3.5} fill="url(#fs-grad)">
                    <animateMotion dur="1.2s" begin={`${-k * 0.4 - i * 0.13}s`} repeatCount="indefinite" path={d} />
                  </circle>
                ))}
            </g>
          );
        })}
        {NODES.map((n, i) => {
          const x = i * (BOX + GAP);
          return (
            <g key={n.t}>
              <rect x={x} y={Y} width={BOX} height={HB} rx={12} fill="#fff" stroke="#d5dceb" />
              <SvgLogo name={n.logo} x={x + 26} y={Y + HB / 2} size={20} />
              <text x={x + 48} y={Y + HB / 2 + 5} style={{ font: "650 14.5px var(--font)", fill: "#0f172a" }}>{n.t}</text>
            </g>
          );
        })}
      </svg>
    </Link>
  );
}
