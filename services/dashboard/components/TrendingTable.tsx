"use client";

import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import type { Trending } from "@/lib/api";
import { durationLabel, num, pct } from "@/lib/format";

export default function TrendingTable({ rows, limit = 15 }: { rows: Trending[]; limit?: number }) {
  return (
    <div className="card">
      <h2 style={{ marginBottom: 8 }}>Trending</h2>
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
                <th className="num">Swipe-away</th>
              </tr>
            </thead>
            <tbody>
              <AnimatePresence initial={false}>
                {rows.slice(0, limit).map((r) => (
                  <motion.tr
                    key={r.video_id}
                    layout="position"
                    initial={{ opacity: 0, backgroundColor: "rgba(79,70,229,0.12)" }}
                    animate={{ opacity: 1, backgroundColor: "rgba(79,70,229,0)" }}
                    exit={{ opacity: 0 }}
                    transition={{ layout: { type: "spring", stiffness: 300, damping: 30 }, duration: 0.8 }}
                  >
                    <td><span className={`rank ${r.rank <= 3 ? "top" : ""}`}>{r.rank}</span></td>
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
                        {r.momentum >= 1.05 ? "↑" : r.momentum <= 0.95 ? "↓" : "→"} {r.momentum >= 9.95 ? "10×+" : `${num(r.momentum, 1)}×`}
                      </span>
                    </td>
                    <td className={`num ${r.early_exit_rate > 0.3 ? "bad" : r.early_exit_rate < 0.12 ? "good" : ""}`}>
                      {pct(r.early_exit_rate)}
                    </td>
                  </motion.tr>
                ))}
              </AnimatePresence>
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
