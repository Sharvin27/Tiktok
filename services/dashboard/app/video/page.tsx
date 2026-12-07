"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import Kpi from "@/components/Kpi";
import { usePoll } from "@/lib/api";
import { durationLabel, num, pct } from "@/lib/format";
import { axis, C, tip } from "@/lib/theme";

type Detail = {
  video: { video_id: number; category?: string; caption?: string; duration_ms?: number; author_id?: number; upload_dt?: string };
  last_hour: {
    views: number; ends: number; early_exits: number; completes: number; likes: number; shares: number;
    comments: number; follows: number; early_exit_rate: number; avg_watch_ratio: number; completion_rate: number;
  };
  model: { predicted_early_exit: number | null; actual_early_exit: number | null; scored_views: number };
  trending_rank: number | null;
};
type Minute = { t: string; views: number; ends: number; early_exits: number; actions: number; avg_watch_ratio: number };
type Retention = { views: number; curve: { position: number; share: number }[] };

const hhmm = (t: string) =>
  new Date(t.endsWith("Z") || t.includes("+") ? t : t + "Z").toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" });

function VideoView() {
  const id = Number(useSearchParams().get("id"));
  const valid = Number.isInteger(id) && id >= 0;
  const { data: d, error } = usePoll<Detail>(valid ? `/api/videos/${id}` : null, 5000);
  const { data: series } = usePoll<Minute[]>(valid ? `/api/videos/${id}/timeseries?minutes=60` : null, 10000);
  const { data: ret } = usePoll<Retention>(valid ? `/api/videos/${id}/retention?hours=24` : null, 15000);

  if (!valid) return <div className="empty">Pick a video from the Live or Videos page.</div>;
  if (error && !d) return <div className="empty">Video {id}: {error}</div>;
  const h = d?.last_hour;
  const rows = (series ?? []).map((r) => ({ ...r, early_rate: r.ends ? r.early_exits / r.ends : null }));

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Video detail</div>
          <h1>
            Video #{id} {d?.video.category && <span className="pill">{d.video.category}</span>}{" "}
            {d?.trending_rank && <span className="pill hot">#{d.trending_rank} trending</span>}
          </h1>
          <p>
            {d?.video.caption || "No caption"} · {durationLabel(d?.video.duration_ms)}
            {d?.video.upload_dt ? ` · uploaded ${d.video.upload_dt}` : ""}
          </p>
        </div>
      </div>

      <div className="grid kpis">
        <Kpi label="Views, 60 min" value={num(h?.views)} />
        <Kpi label="3-s swipe-away" value={pct(h?.early_exit_rate)} tone={h && h.early_exit_rate > 0.25 ? "bad" : undefined} />
        <Kpi label="Watched to the end" value={pct(h?.completion_rate)} />
        <Kpi label="Avg watch ratio" value={num(h?.avg_watch_ratio, 2)} />
        <Kpi label="Likes · shares" value={`${num(h?.likes)} · ${num(h?.shares)}`} />
        <Kpi
          label="Predicted / actual"
          value={`${pct(d?.model.predicted_early_exit, 0)} / ${pct(d?.model.actual_early_exit, 0)}`}
        />
      </div>

      <div className="grid halves section">
        <div className="card">
          <h2 style={{ marginBottom: 8 }}>Per minute · 60 min</h2>
          {rows.length === 0 ? (
            <div className="empty">No views in the last hour.</div>
          ) : (
            <>
              <div className="legend" style={{ marginBottom: 4 }}><span><i style={{ background: C.blue }} />views per minute</span></div>
              <div style={{ height: 130 }}>
                <ResponsiveContainer>
                  <BarChart data={rows} margin={{ top: 4, right: 8, left: -12, bottom: 0 }} syncId="video">
                    <CartesianGrid stroke={C.grid} vertical={false} />
                    <XAxis dataKey="t" tickFormatter={hhmm} {...axis} minTickGap={30} hide />
                    <YAxis {...axis} width={50} />
                    <Tooltip contentStyle={tip} cursor={{ fill: "rgba(79,70,229,0.06)" }} labelFormatter={(t) => hhmm(String(t))} formatter={(v: number) => [num(v), "views"]} />
                    <Bar dataKey="views" fill={C.blue} radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="legend" style={{ margin: "8px 0 4px" }}><span><i className="line" style={{ background: C.orange }} />swipe-away within 3 s</span></div>
              <div style={{ height: 130 }}>
                <ResponsiveContainer>
                  <LineChart data={rows} margin={{ top: 4, right: 8, left: -12, bottom: 0 }} syncId="video">
                    <CartesianGrid stroke={C.grid} vertical={false} />
                    <XAxis dataKey="t" tickFormatter={hhmm} {...axis} minTickGap={30} />
                    <YAxis {...axis} width={50} domain={[0, 1]} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} />
                    <Tooltip contentStyle={tip} cursor={{ stroke: C.axis, strokeDasharray: "3 3" }} labelFormatter={(t) => hhmm(String(t))} formatter={(v: number) => [pct(v), "swipe-away"]} />
                    <Line dataKey="early_rate" stroke={C.orange} dot={false} strokeWidth={2} connectNulls isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </>
          )}
        </div>
        <div className="card">
          <h2>Retention curve</h2>
          <p className="sub">Viewers still watching, by % of video · 24 h</p>
          <div style={{ height: 260 }}>
            {!ret || ret.curve.length === 0 ? (
              <div className="empty">No finished views yet.</div>
            ) : (
              <ResponsiveContainer>
                <AreaChart data={ret.curve} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                  <defs>
                    <linearGradient id="ret" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor={C.aqua} stopOpacity={0.25} />
                      <stop offset="100%" stopColor={C.aqua} stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke={C.grid} vertical={false} />
                  <XAxis dataKey="position" {...axis} tickFormatter={(v: number) => `${v}%`} />
                  <YAxis {...axis} domain={[0, 1]} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} />
                  <Tooltip contentStyle={tip} labelFormatter={(v) => `${v}% into the video`} formatter={(v: number) => [pct(v), "still watching"]} />
                  <Area type="monotone" dataKey="share" stroke={C.aqua} fill="url(#ret)" strokeWidth={2} isAnimationActive={false} />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

export default function VideoPage() {
  return (
    <Suspense fallback={<div className="empty">Loading…</div>}>
      <VideoView />
    </Suspense>
  );
}
