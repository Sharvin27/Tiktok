"use client";

import { Area, AreaChart, CartesianGrid, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { usePoll } from "@/lib/api";
import { num, secs } from "@/lib/format";

type Point = { t: string; events_per_sec: number; views_per_sec: number; freshness_p95_ms: number };

const time = (t: string) =>
  new Date(t.endsWith("Z") || t.includes("+") ? t : t + "Z").toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" });

export default function ThroughputChart() {
  const { data } = usePoll<Point[]>("/api/throughput?minutes=15", 5000);
  const rows = data ?? [];
  const last = rows.at(-1);
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>Events per second</h2>
          <p className="sub">Written to ClickHouse, 5-second buckets, last 15 minutes</p>
        </div>
        <span className="note">
          now <b className="mono">{num(last?.events_per_sec)}</b>/s · p95 freshness <b className="mono">{secs(last?.freshness_p95_ms)}</b>
        </span>
      </div>
      <div style={{ height: 240 }}>
        {rows.length === 0 ? (
          <div className="empty">Waiting for events…</div>
        ) : (
          <ResponsiveContainer>
            <AreaChart data={rows} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
              <defs>
                <linearGradient id="eps" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#ff3d6e" stopOpacity={0.35} />
                  <stop offset="100%" stopColor="#ff3d6e" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#232938" vertical={false} />
              <XAxis dataKey="t" tickFormatter={time} stroke="#8a93a8" fontSize={12} minTickGap={40} />
              <YAxis stroke="#8a93a8" fontSize={12} width={56} />
              <Tooltip
                contentStyle={{ background: "#161a24", border: "1px solid #232938", borderRadius: 8 }}
                labelFormatter={(t) => time(String(t))}
                formatter={(v: number, name: string) => [num(v, 0), name === "events_per_sec" ? "events/s" : "views/s"]}
              />
              <Area type="monotone" dataKey="events_per_sec" stroke="#ff3d6e" fill="url(#eps)" strokeWidth={2} isAnimationActive={false} />
              <Line type="monotone" dataKey="views_per_sec" stroke="#4cc3ff" dot={false} strokeWidth={1.5} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}
