"use client";

import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import type { Alert } from "@/lib/api";
import { clock } from "@/lib/format";

const LABEL: Record<string, string> = {
  view_surge: "▲ View surge",
  swipe_surge: "▼ Swipe-away surge",
  throughput_spike: "▲ Throughput spike",
  throughput_drop: "▼ Throughput drop",
};

export default function AlertsFeed({ alerts }: { alerts: Alert[] }) {
  return (
    <div className="card">
      <h2 style={{ marginBottom: 10 }}>Alerts</h2>
      {alerts.length === 0 ? (
        <div className="empty">All quiet. Trigger a viral spike to see one.</div>
      ) : (
        <div className="alerts">
          <AnimatePresence initial={false}>
            {alerts.map((a) => (
              <motion.div
                key={a.ts + a.message}
                layout
                className={`alert ${a.kind}`}
                initial={{ opacity: 0, y: -14, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0 }}
                transition={{ type: "spring", stiffness: 320, damping: 28 }}
              >
                <div className="meta">
                  <span className="kind">{LABEL[a.kind] ?? a.kind}</span>
                  <span>{clock(a.ts)}</span>
                  <span>z = {a.zscore > 0 ? "+" : ""}{a.zscore.toFixed(1)}</span>
                </div>
                <div className="msg">
                  {a.video_id != null ? <Link href={`/video?id=${a.video_id}`}>{a.message}</Link> : a.message}
                </div>
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      )}
    </div>
  );
}
