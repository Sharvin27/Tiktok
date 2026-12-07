"use client";

import AlertsFeed from "@/components/AlertsFeed";
import BurstButton from "@/components/BurstButton";
import CategoryBars from "@/components/CategoryBars";
import Kpi from "@/components/Kpi";
import ThroughputChart from "@/components/ThroughputChart";
import TrendingTable from "@/components/TrendingTable";
import { useLive } from "@/lib/api";
import { num, pct, secs } from "@/lib/format";

export default function LivePage() {
  const { overview: o, trending, model, alerts, status } = useLive();
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Live engagement</h1>
          <p>
            Real KuaiRec viewing sessions replayed as a live event stream: collector → Kafka → Spark Structured Streaming →
            ClickHouse, with every view scored for early-swipe risk as it starts.
          </p>
        </div>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 10 }}>
          <span className="status">
            <span className={`dot ${status}`} /> {status === "live" ? "Live" : status === "offline" ? "Reconnecting" : "Connecting"}
          </span>
          <BurstButton />
        </div>
      </div>

      <div className="grid kpis">
        <Kpi label="Events / s" value={num(o?.events_per_sec, 0)} hint={`${num(o?.events_total)} stored`} />
        <Kpi label="Views, 5 min" value={num(o?.views_5m)} hint={`${num(o?.active_videos)} videos · ${num(o?.active_users)} viewers`} />
        <Kpi
          label="3-s swipe-away"
          value={pct(o?.early_exit_rate)}
          hint="ends in < 3 s and < half the video"
          tone={o?.early_exit_rate != null && o.early_exit_rate > 0.25 ? "bad" : undefined}
        />
        <Kpi label="Avg watch ratio" value={num(o?.avg_watch_ratio, 2)} hint="1.0 = watched once through" />
        <Kpi label="Freshness p95" value={secs(o?.fresh_p95)} hint={`p50 ${secs(o?.fresh_p50)} · event → ClickHouse`} />
        <Kpi
          label="Live model AUC"
          value={num(model?.roc_auc, 3)}
          hint={model ? `${num(model.n)} views, last 30 min` : "waiting for outcomes"}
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
