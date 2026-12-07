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
      <div className="card-head" style={{ marginBottom: 12 }}>
        <h2>Categories · 15 min</h2>
        <span className="note mono" style={{ fontSize: 11 }}>views · swipe-away</span>
      </div>
      {rows.length === 0 ? (
        <div className="empty">Waiting for rollups…</div>
      ) : (
        <div className="bars">
          {rows.map((r) => (
            <div key={r.category} className="bar-row">
              <span title={`${num(r.views)} views`} style={{ fontWeight: 500 }}>{r.category}</span>
              <div className="bar-track" title={`${num(r.views)} views`}>
                <div className="bar-fill" style={{ width: `${(r.views / max) * 100}%` }} />
              </div>
              <span className={`num mono ${r.early_exit_rate > 0.25 ? "bad" : r.early_exit_rate < 0.14 ? "good" : "muted"}`} style={{ textAlign: "right", fontSize: 12.5 }}>
                {pct(r.early_exit_rate, 0)}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
