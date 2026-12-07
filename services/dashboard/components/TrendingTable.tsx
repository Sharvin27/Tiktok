"use client";

import Link from "next/link";
import type { Trending } from "@/lib/api";
import { durationLabel, num, pct } from "@/lib/format";

export default function TrendingTable({ rows, limit = 15 }: { rows: Trending[]; limit?: number }) {
  return (
    <div className="card">
      <h2>Trending now</h2>
      <p className="sub">Re-ranked every 5 s: views in the last 5 min × momentum × watch quality × engagement</p>
      {rows.length === 0 ? (
        <div className="empty">No videos with enough views yet…</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Video</th>
                <th className="num">Views/min</th>
                <th className="num">Momentum</th>
                <th className="num">3-s swipe-away</th>
                <th className="num">Watch ratio</th>
                <th className="num">Score</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, limit).map((r) => (
                <tr key={r.video_id}>
                  <td className="muted">{r.rank}</td>
                  <td>
                    <Link href={`/video?id=${r.video_id}`}>
                      <b>#{r.video_id}</b> <span className="pill">{r.category}</span>{" "}
                      <span className="muted" style={{ fontSize: 12.5 }}>{durationLabel(r.duration_ms)}</span>
                    </Link>
                    {r.caption && <span className="caption" title={r.caption}>{r.caption}</span>}
                  </td>
                  <td className="num">{num(r.views_per_min, 1)}</td>
                  <td className="num">
                    <span className={`pill ${r.momentum >= 3 ? "hot" : r.momentum >= 1.3 ? "up" : ""}`}>
                      {r.momentum >= 1.05 ? "↑" : r.momentum <= 0.95 ? "↓" : "→"} {num(r.momentum, 2)}×
                    </span>
                  </td>
                  <td className={`num ${r.early_exit_rate > 0.3 ? "bad" : r.early_exit_rate < 0.12 ? "good" : ""}`}>
                    {pct(r.early_exit_rate)}
                  </td>
                  <td className="num">{num(r.avg_watch_ratio, 2)}</td>
                  <td className="num mono">{num(r.score, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
