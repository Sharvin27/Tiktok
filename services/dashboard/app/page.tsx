"use client";

import { useEffect, useState } from "react";
import AlertsFeed from "@/components/AlertsFeed";
import BurstButton from "@/components/BurstButton";
import CategoryBars from "@/components/CategoryBars";
import FlowStrip from "@/components/FlowStrip";
import Kpi from "@/components/Kpi";
import ThroughputChart from "@/components/ThroughputChart";
import TrendingTable from "@/components/TrendingTable";
import { useLive } from "@/lib/api";
import { num, pct, secs } from "@/lib/format";
import { C } from "@/lib/theme";

const KEEP = 40;
type History = { eps: number[]; views: number[]; early: number[]; watch: number[]; fresh: number[] };
const push = (a: number[], v: number | null | undefined) => (v == null || Number.isNaN(v) ? a : [...a, v].slice(-KEEP));

export default function LivePage() {
  const { overview: o, trending, model, alerts, status } = useLive();
  const [h, setH] = useState<History>({ eps: [], views: [], early: [], watch: [], fresh: [] });

  useEffect(() => {
    if (!o) return;
    setH((p) => ({
      eps: push(p.eps, o.events_per_sec),
      views: push(p.views, o.views_5m),
      early: push(p.early, o.early_exit_rate),
      watch: push(p.watch, o.avg_watch_ratio),
      fresh: push(p.fresh, o.fresh_p95),
    }));
  }, [o]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Live</div>
          <h1>
            Every swipe, <span className="grad-text">analysed as it happens</span>
          </h1>
        </div>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 10 }}>
          <span className="status">
            <span className={`dot ${status}`} /> {status === "live" ? "Live" : status === "offline" ? "Reconnecting" : "Connecting"}
          </span>
          <BurstButton />
        </div>
      </div>

      <FlowStrip />

      <div className="grid kpis section">
        <Kpi label="Events / s" n={o?.events_per_sec} fmt={(v) => num(v, 0)} spark={h.eps} />
        <Kpi label="Views · 5 min" n={o?.views_5m} fmt={(v) => num(v, 0)} spark={h.views} sparkColor={C.aqua} />
        <Kpi
          label="Swipe-away < 3 s"
          n={o?.early_exit_rate}
          fmt={(v) => pct(v)}
          tone={o?.early_exit_rate != null && o.early_exit_rate > 0.25 ? "bad" : undefined}
          spark={h.early}
          sparkColor={C.orange}
        />
        <Kpi label="Watch ratio" n={o?.avg_watch_ratio} fmt={(v) => num(v, 2)} spark={h.watch} sparkColor={C.aqua} />
        <Kpi label="Latency p95" n={o?.fresh_p95} fmt={(v) => secs(v)} spark={h.fresh} sparkColor={C.accent} />
        <Kpi
          label="Model AUC"
          n={model?.roc_auc}
          fmt={(v) => num(v, 3)}
          hint="live, last 30 min"
          tone={model?.roc_auc != null && model.roc_auc >= 0.75 ? "good" : undefined}
        />
      </div>

      <div className="grid two section">
        <ThroughputChart />
        <AlertsFeed alerts={alerts} />
      </div>

      <div className="grid two section">
        <TrendingTable rows={trending} />
        <CategoryBars />
      </div>
    </>
  );
}
