"use client";

import Link from "next/link";
import { useState } from "react";
import { usePoll } from "@/lib/api";
import { durationLabel, num, pct } from "@/lib/format";

type Row = {
  video_id: number; category: string; caption: string; duration_ms: number; views: number;
  early_exit_rate: number; avg_watch_ratio: number;
};
type Cat = { category: string; views: number };

export default function VideosPage() {
  const [category, setCategory] = useState("");
  const [minutes, setMinutes] = useState(60);
  const { data: cats } = usePoll<Cat[]>(`/api/categories?minutes=${minutes}`, 30000);
  const { data } = usePoll<Row[]>(
    `/api/videos?minutes=${minutes}&limit=50${category ? `&category=${encodeURIComponent(category)}` : ""}`,
    10000,
  );
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Videos</h1>
          <p className="mt-note">Captions are machine-translated from Chinese: KuaiRec comes from Kuaishou, a Chinese short-video app.</p>
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <select className="btn ghost" value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
            {[15, 60, 360, 1440].map((m) => (
              <option key={m} value={m}>{m < 60 ? `${m} min` : `${m / 60} h`}</option>
            ))}
          </select>
          <select className="btn ghost" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All categories</option>
            {(cats ?? []).map((c) => (
              <option key={c.category} value={c.category}>{c.category}</option>
            ))}
          </select>
        </div>
      </div>
      <div className="card table-wrap">
        {!data || data.length === 0 ? (
          <div className="empty">No views in this window.</div>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Video</th><th>Category</th><th className="num">Length</th><th className="num">Views</th>
                <th className="num">3-s swipe-away</th><th className="num">Watch ratio</th>
              </tr>
            </thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.video_id}>
                  <td>
                    <Link href={`/video?id=${r.video_id}`}><b>#{r.video_id}</b></Link>
                    {r.caption && <span className="caption" title={r.caption}>{r.caption}</span>}
                  </td>
                  <td><span className="pill">{r.category ?? "Unknown"}</span></td>
                  <td className="num">{durationLabel(r.duration_ms)}</td>
                  <td className="num">{num(r.views)}</td>
                  <td className={`num ${r.early_exit_rate > 0.3 ? "bad" : r.early_exit_rate < 0.12 ? "good" : ""}`}>{pct(r.early_exit_rate)}</td>
                  <td className="num">{num(r.avg_watch_ratio, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
