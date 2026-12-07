"use client";

import Link from "next/link";
import type { Alert } from "@/lib/api";
import { clock } from "@/lib/format";

const LABEL: Record<string, string> = {
  view_surge: "View surge",
  swipe_surge: "Swipe-away surge",
  throughput_spike: "Throughput spike",
  throughput_drop: "Throughput drop",
};

export default function AlertsFeed({ alerts }: { alerts: Alert[] }) {
  return (
    <div className="card">
      <h2>Anomaly alerts</h2>
      <p className="sub">EWMA and Poisson z-scores on throughput, views and swipe-aways</p>
      {alerts.length === 0 ? (
        <div className="empty">All quiet. Trigger a viral spike to see one.</div>
      ) : (
        <div className="alerts">
          {alerts.map((a, i) => (
            <div key={a.ts + i} className={`alert ${a.kind}`}>
              <div className="meta">
                <span>{clock(a.ts)}</span>
                <span>{LABEL[a.kind] ?? a.kind}</span>
                <span>z = {a.zscore > 0 ? "+" : ""}{a.zscore.toFixed(1)}</span>
              </div>
              <div className="msg">
                {a.video_id != null ? <Link href={`/video?id=${a.video_id}`}>{a.message}</Link> : a.message}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
