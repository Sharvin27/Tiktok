"use client";

import { usePoll } from "@/lib/api";
import { num, pct } from "@/lib/format";

type Row = { category: string; views: number; early_exit_rate: number; avg_watch_ratio: number; actions_per_view: number };

export default function CategoryBars() {
  const { data } = usePoll<Row[]>("/api/categories?minutes=15", 10000);
  const rows = (data ?? []).slice(0, 10);
  const max = Math.max(...rows.map((r) => r.views), 1);
  return (
    <div className="card">
      <h2>Categories, last 15 minutes</h2>
      <p className="sub">Bar = views · right = share of views abandoned in the first 3 s</p>
      {rows.length === 0 ? (
        <div className="empty">Waiting for rollups…</div>
      ) : (
        <div className="bars">
          {rows.map((r) => (
            <div key={r.category} className="bar-row">
              <span title={`${num(r.views)} views`}>{r.category}</span>
              <div className="bar-track">
                <div className="bar-fill" style={{ width: `${(r.views / max) * 100}%` }} />
              </div>
              <span className={`num ${r.early_exit_rate > 0.25 ? "bad" : r.early_exit_rate < 0.14 ? "good" : "muted"}`} style={{ textAlign: "right" }}>
                {pct(r.early_exit_rate, 0)}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
