"use client";

import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { usePoll } from "@/lib/api";
import { num } from "@/lib/format";
import { axis, C, tip } from "@/lib/theme";

type Point = { t: string; events_per_sec: number; views_per_sec: number; freshness_p95_ms: number };

const time = (t: string) =>
  new Date(t.endsWith("Z") || t.includes("+") ? t : t + "Z").toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" });

export default function ThroughputChart() {
  const { data } = usePoll<Point[]>("/api/throughput?minutes=15", 5000);
  const rows = data ?? [];
  const last = rows.at(-1);
  return (
    <div className="card" style={{ display: "flex", flexDirection: "column" }}>
      <div className="card-head" style={{ marginBottom: 10 }}>
        <div>
          <h2>Throughput · 15 min</h2>
        </div>
        <div className="legend">
          <span><i style={{ background: C.blue }} />events/s <b className="mono">{num(last?.events_per_sec)}</b></span>
          <span><i style={{ background: C.aqua }} />views/s <b className="mono">{num(last?.views_per_sec)}</b></span>
        </div>
      </div>
      <div style={{ flex: 1, minHeight: 250 }}>
        {rows.length === 0 ? (
          <div className="empty">Waiting for events…</div>
        ) : (
          <ResponsiveContainer>
            <AreaChart data={rows} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
              <defs>
                <linearGradient id="eps" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={C.blue} stopOpacity={0.22} />
                  <stop offset="100%" stopColor={C.blue} stopOpacity={0} />
                </linearGradient>
                <linearGradient id="vps" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={C.aqua} stopOpacity={0.18} />
                  <stop offset="100%" stopColor={C.aqua} stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke={C.grid} vertical={false} />
              <XAxis dataKey="t" tickFormatter={time} {...axis} minTickGap={40} />
              <YAxis {...axis} width={56} />
              <Tooltip
                contentStyle={tip}
                cursor={{ stroke: C.axis, strokeDasharray: "3 3" }}
                labelFormatter={(t) => time(String(t))}
                formatter={(v: number, name: string) => [num(v, 0), name === "events_per_sec" ? "events/s" : "views/s"]}
              />
              <Area type="monotone" dataKey="events_per_sec" stroke={C.blue} fill="url(#eps)" strokeWidth={2} isAnimationActive={false} />
              <Area type="monotone" dataKey="views_per_sec" stroke={C.aqua} fill="url(#vps)" strokeWidth={2} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}
