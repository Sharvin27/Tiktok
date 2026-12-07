"use client";

import { useState } from "react";

const W = 200;
const H = 30;

/** Single-series trend line for a KPI tile; hover shows the value at that point. */
export default function Sparkline({ data, color, format }: { data: number[]; color: string; format: (v: number) => string }) {
  const [hover, setHover] = useState<number | null>(null);
  if (data.length < 2) return <div className="spark" aria-hidden />;
  const min = Math.min(...data);
  const max = Math.max(...data);
  const span = max - min || 1;
  const x = (i: number) => (i / (data.length - 1)) * W;
  const y = (v: number) => H - 3 - ((v - min) / span) * (H - 6);
  const line = data.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const i = hover ?? data.length - 1;
  return (
    <div className="spark-wrap">
      <svg
        className="spark"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        onMouseMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          setHover(Math.round(((e.clientX - r.left) / r.width) * (data.length - 1)));
        }}
        onMouseLeave={() => setHover(null)}
        role="img"
        aria-label={`trend, latest ${format(data[data.length - 1])}`}
      >
        <path d={`${line}L${W},${H}L0,${H}Z`} fill={color} opacity={0.1} />
        <path d={line} fill="none" stroke={color} strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
        {hover != null && <line x1={x(i)} x2={x(i)} y1={0} y2={H} stroke="#94a3b8" strokeWidth={1} vectorEffect="non-scaling-stroke" />}
      </svg>
      {hover != null && (
        <span className="spark-tip mono" style={{ left: `${(i / (data.length - 1)) * 100}%` }}>
          {format(data[i])}
        </span>
      )}
    </div>
  );
}
