"use client";

import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import Kpi from "@/components/Kpi";
import { usePoll, type ModelLive } from "@/lib/api";
import { num, pct } from "@/lib/format";

type Split = {
  rows: number; positive_rate: number; roc_auc: number; pr_auc: number; accuracy_at_0_5: number;
  accuracy_at_threshold: number; majority_class_accuracy: number; precision: number; recall: number; f1: number; threshold: number;
};
type ModelInfo = {
  current: { version: string; roc_auc: number; threshold: number; promoted_at: string } | null;
  offline: {
    model_type: string; test: Split; valid: Split; baseline_lr: Split; train_rows: number; label: string;
    train_seconds: { gbt: number; logistic_regression: number };
    candidates?: Record<string, { valid_roc_auc: number; test: Split; train_seconds: number }>;
    feature_importance: Record<string, number>;
  } | null;
  live: ModelLive | null;
  runs: { version: string; model_type: string; test_roc_auc: number; gbt_roc_auc: number; lr_roc_auc: number; promoted: boolean }[];
};
type Calib = { bucket: number; n: number; predicted: number; actual: number };

const tip = { background: "#161a24", border: "1px solid #232938", borderRadius: 8 };

const FEATURE_NAMES: Record<string, string> = {
  u_abandon_rate: "User: past swipe-away rate",
  u_recent_abandon_rate: "User: swipe-away rate, last 3 days",
  ud_abandon_rate: "User × video length: swipe-away rate",
  uc_abandon_rate: "User × category: swipe-away rate",
  u_watch_ratio: "User: avg watch ratio",
  u_play_log: "User: typical play time",
  v_duration_s: "Video length",
  duration_bucket: "Video length bucket",
  v_abandon_rate: "Video: past swipe-away rate",
  a_abandon_rate: "Creator: past swipe-away rate",
  a_views_log: "Creator: past views",
  u_views_log: "User: past views",
  u_recent_views_log: "User: views, last 3 days",
  u_register_days: "User: account age",
  u_follow_log: "User: accounts followed",
  u_fans_log: "User: followers",
  u_friend_log: "User: friends",
  u_active_level: "User: activity level",
  ud_views_log: "User × video length: past views",
  uc_views_log: "User × category: past views",
  uc_watch_ratio: "User × category: avg watch ratio",
  v_watch_ratio: "Video: avg watch ratio",
  v_like_rate: "Video: likes per play",
  v_share_rate: "Video: shares per play",
  v_comment_rate: "Video: comments per play",
  v_complete_rate: "Video: completion rate",
  v_play_rate: "Video: plays per impression",
  v_impr_log: "Video: daily impressions",
  v_views_log: "Video: past views",
  category_id: "Video category",
};

export default function ModelPage() {
  const { data: m } = usePoll<ModelInfo>("/api/model", 15000);
  const { data: calib } = usePoll<Calib[]>("/api/model/calibration?minutes=30", 15000);
  const t = m?.offline?.test;
  const lr = m?.offline?.baseline_lr;
  const gbt = m?.offline?.candidates?.gbt?.test;
  const type = m?.offline?.model_type ?? "gbt";
  const typeName = type === "gbt" ? "gradient-boosted trees" : "logistic regression";
  const imp = Object.entries(m?.offline?.feature_importance ?? {})
    .slice(0, 12)
    .map(([k, v]) => ({ name: FEATURE_NAMES[k] ?? k, value: v }));

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Early-abandonment model</h1>
          <p>
            A Spark MLlib pipeline predicts, when a view starts, whether the viewer will swipe away within 3 s (and before
            half the video). Each run trains gradient-boosted trees and logistic regression on 12.5M real KuaiRec views with a
            time split, and serves whichever scores higher on validation; live: {typeName}. The stream replays the held-out
            period, so live numbers are out-of-sample.
          </p>
        </div>
        <span className="pill mono">{m?.current?.version ?? "no model"}</span>
      </div>

      <div className="grid kpis">
        <Kpi label="Test ROC-AUC" value={num(t?.roc_auc, 3)} hint={`GBT ${num(gbt?.roc_auc, 3)} · logistic ${num(lr?.roc_auc, 3)}`} />
        <Kpi label="Test PR-AUC" value={num(t?.pr_auc, 3)} hint={`base rate ${pct(t?.positive_rate)}`} />
        <Kpi label="Recall · precision" value={`${pct(t?.recall, 0)} · ${pct(t?.precision, 0)}`} hint={`at threshold ${num(t?.threshold, 2)}`} />
        <Kpi label="Accuracy @ 0.5" value={pct(t?.accuracy_at_0_5)} hint={`"never abandons" scores ${pct(t?.majority_class_accuracy)}`} />
        <Kpi label="Live ROC-AUC" value={num(m?.live?.roc_auc, 3)} hint={`${num(m?.live?.n)} finished views, 30 min`} tone="good" />
        <Kpi label="Live accuracy" value={pct(m?.live?.accuracy)} hint={`live base rate ${pct(m?.live?.positive_rate)}`} />
      </div>

      <div className="grid halves section">
        <div className="card">
          <h2>Calibration, live</h2>
          <p className="sub">Mean predicted risk vs the real swipe-away rate, by score decile (last 30 min)</p>
          <div style={{ height: 260 }}>
            {!calib || calib.length === 0 ? (
              <div className="empty">Waiting for finished views…</div>
            ) : (
              <ResponsiveContainer>
                <LineChart data={calib} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                  <CartesianGrid stroke="#232938" />
                  <XAxis dataKey="predicted" type="number" domain={[0, 1]} stroke="#8a93a8" fontSize={12} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} />
                  <YAxis domain={[0, 1]} stroke="#8a93a8" fontSize={12} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} />
                  <Tooltip contentStyle={tip} labelFormatter={(v) => `predicted ${pct(Number(v))}`} formatter={(v: number) => [pct(v), "actual"]} />
                  <Line dataKey="actual" stroke="#ff3d6e" strokeWidth={2} isAnimationActive={false} />
                  <Line data={[{ predicted: 0, actual: 0 }, { predicted: 1, actual: 1 }]} dataKey="actual" stroke="#8a93a8" strokeDasharray="4 4" dot={false} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
        <div className="card">
          <h2>What the model looks at</h2>
          <p className="sub">{type === "gbt" ? "Tree feature importance" : "Share of total |weight| on standardized inputs"}, top 12</p>
          <div style={{ height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={imp} layout="vertical" margin={{ top: 0, right: 16, left: 8, bottom: 0 }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="name" width={230} stroke="#8a93a8" fontSize={11} interval={0} />
                <Tooltip contentStyle={tip} formatter={(v: number) => [num(v, 3), "importance"]} />
                <Bar dataKey="value" fill="#4cc3ff" radius={[0, 3, 3, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="grid halves section">
        <div className="card">
          <h2>Training run</h2>
          <p className="sub">{m?.offline?.label}</p>
          <div className="stat-list">
            <div><span>Training rows</span><span>{num(m?.offline?.train_rows)}</span></div>
            <div><span>Test rows</span><span>{num(t?.rows)}</span></div>
            <div><span>GBT train time</span><span>{num(m?.offline?.train_seconds.gbt)} s</span></div>
            <div><span>Logistic train time</span><span>{num(m?.offline?.train_seconds.logistic_regression)} s</span></div>
            <div><span>F1 (GBT)</span><span>{num(gbt?.f1 ?? t?.f1, 3)}</span></div>
            <div><span>F1 (logistic)</span><span>{num(lr?.f1, 3)}</span></div>
            <div><span>Promoted</span><span>{m?.current?.promoted_at ?? "–"}</span></div>
            <div><span>Threshold</span><span>{num(m?.current?.threshold, 2)}</span></div>
          </div>
        </div>
        <div className="card table-wrap">
          <h2>Run history</h2>
          <p className="sub">Test ROC-AUC per run; a run goes live only if its chosen model beats the live one</p>
          <table>
            <thead><tr><th>Version</th><th>Chosen</th><th className="num">GBT</th><th className="num">Logistic</th><th>Promoted</th></tr></thead>
            <tbody>
              {(m?.runs ?? []).map((r) => (
                <tr key={r.version}>
                  <td className="mono">{r.version}</td>
                  <td>{r.model_type === "gbt" ? "GBT" : "Logistic"}</td>
                  <td className="num">{num(r.gbt_roc_auc, 4)}</td>
                  <td className="num">{num(r.lr_roc_auc, 4)}</td>
                  <td>{r.promoted ? <span className="pill up">yes</span> : <span className="pill">no</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
