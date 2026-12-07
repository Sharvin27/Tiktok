"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import {
  Area,
  AreaChart,
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import Kpi from "@/components/Kpi";
import { usePoll } from "@/lib/api";
import { durationLabel, num, pct } from "@/lib/format";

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

const tip = { background: "#161a24", border: "1px solid #232938", borderRadius: 8 };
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
        <Kpi label="Likes · shares" value={`${num(h?.likes)} · ${num(h?.shares)}`} hint={`${num(h?.comments)} comments · ${num(h?.follows)} follows`} />
        <Kpi
          label="Model: predicted vs actual"
          value={`${pct(d?.model.predicted_early_exit, 0)} / ${pct(d?.model.actual_early_exit, 0)}`}
          hint={`mean predicted risk vs real swipe-away, ${num(d?.model.scored_views)} views`}
        />
      </div>

      <div className="grid halves section">
        <div className="card">
          <h2>Views and swipe-aways per minute</h2>
          <p className="sub">Bars = views · line = share of ended views abandoned in the first 3 s</p>
          <div style={{ height: 260 }}>
            {rows.length === 0 ? (
              <div className="empty">No views in the last hour.</div>
            ) : (
              <ResponsiveContainer>
                <ComposedChart data={rows} margin={{ top: 8, right: 0, left: -12, bottom: 0 }}>
                  <CartesianGrid stroke="#232938" vertical={false} />
                  <XAxis dataKey="t" tickFormatter={hhmm} stroke="#8a93a8" fontSize={12} minTickGap={30} />
                  <YAxis yAxisId="v" stroke="#8a93a8" fontSize={12} />
                  <YAxis yAxisId="r" orientation="right" stroke="#8a93a8" fontSize={12} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} domain={[0, 1]} />
                  <Tooltip contentStyle={tip} labelFormatter={(t) => hhmm(String(t))}
                    formatter={(v: number, n: string) => (n === "early_rate" ? [pct(v), "swipe-away"] : [num(v), "views"])} />
                  <Bar yAxisId="v" dataKey="views" fill="#4cc3ff" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                  <Line yAxisId="r" dataKey="early_rate" stroke="#ff3d6e" dot={false} strokeWidth={2} isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
        <div className="card">
          <h2>Retention curve</h2>
          <p className="sub">Share of viewers still watching at each point of the video, last 24 h ({num(ret?.views)} views)</p>
          <div style={{ height: 260 }}>
            {!ret || ret.curve.length === 0 ? (
              <div className="empty">No finished views yet.</div>
            ) : (
              <ResponsiveContainer>
                <AreaChart data={ret.curve} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                  <defs>
                    <linearGradient id="ret" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#36d399" stopOpacity={0.35} />
                      <stop offset="100%" stopColor="#36d399" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="#232938" vertical={false} />
                  <XAxis dataKey="position" stroke="#8a93a8" fontSize={12} tickFormatter={(v: number) => `${v}%`} />
                  <YAxis stroke="#8a93a8" fontSize={12} domain={[0, 1]} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} />
                  <Tooltip contentStyle={tip} labelFormatter={(v) => `${v}% into the video`} formatter={(v: number) => [pct(v), "still watching"]} />
                  <Area type="monotone" dataKey="share" stroke="#36d399" fill="url(#ret)" strokeWidth={2} isAnimationActive={false} />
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
