"use client";

import { useEffect, useRef, useState } from "react";

// Empty = same origin (Caddy proxies /api and /ws). Set for `npm run dev` against a local API.
const BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";

export type Overview = {
  events_per_sec: number | null;
  views_5m: number;
  ends_5m: number;
  early_5m: number;
  actions_5m: number;
  active_videos: number;
  active_users: number;
  fresh_p50: number | null;
  fresh_p95: number | null;
  avg_watch_ratio: number | null;
  early_exit_rate: number | null;
  events_total: number;
  updated_at: number;
};

export type Trending = {
  rank: number;
  video_id: number;
  score: number;
  views_5m: number;
  views_per_min: number;
  momentum: number;
  early_exit_rate: number;
  avg_watch_ratio: number;
  engagement: number;
  category: string;
  caption: string;
  duration_ms: number | null;
};

export type ModelLive = {
  model_version: string;
  n: number;
  positive_rate: number | null;
  mean_p: number | null;
  roc_auc: number | null;
  accuracy: number | null;
  precision: number | null;
  recall: number | null;
};

export type Alert = {
  ts: string;
  kind: string;
  scope: string;
  video_id: number | null;
  metric: string;
  value: number;
  expected: number;
  zscore: number;
  message: string;
};

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { cache: "no-store", ...init });
  if (!res.ok) {
    let detail = `${res.status}`;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

/** Poll an endpoint every `ms`; keeps the last good value through errors. */
export function usePoll<T>(path: string | null, ms: number): { data: T | null; error: string | null } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!path) return;
    let alive = true;
    const load = () =>
      api<T>(path)
        .then((d) => alive && (setData(d), setError(null)))
        .catch((e: Error) => alive && setError(e.message));
    load();
    const t = setInterval(load, ms);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [path, ms]);
  return { data, error };
}

type Status = "connecting" | "live" | "offline";

/** One WebSocket for everything pushed live; reconnects with backoff. */
export function useLive() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [trending, setTrending] = useState<Trending[]>([]);
  const [model, setModel] = useState<ModelLive | null>(null);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [status, setStatus] = useState<Status>("connecting");
  const seen = useRef(new Set<string>());

  useEffect(() => {
    api<Alert[]>("/api/alerts?limit=20")
      .then((rows) => {
        rows.forEach((a) => seen.current.add(a.ts + a.message));
        setAlerts(rows);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let stopped = false;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const url = () => {
      const base = BASE || window.location.origin;
      return base.replace(/^http/, "ws") + "/ws/live";
    };
    const connect = () => {
      setStatus("connecting");
      ws = new WebSocket(url());
      ws.onopen = () => {
        retry = 0;
        setStatus("live");
      };
      ws.onmessage = (m) => {
        const msg = JSON.parse(m.data as string) as { type: string; data: unknown };
        if (msg.type === "overview") setOverview(msg.data as Overview);
        else if (msg.type === "trending") setTrending(msg.data as Trending[]);
        else if (msg.type === "model") setModel(msg.data as ModelLive);
        else if (msg.type === "alert") {
          const a = msg.data as Alert;
          const key = a.ts + a.message;
          if (!seen.current.has(key)) {
            seen.current.add(key);
            setAlerts((prev) => [a, ...prev].slice(0, 30));
          }
        }
      };
      ws.onclose = () => {
        setStatus("offline");
        if (!stopped) timer = setTimeout(connect, Math.min(1000 * 2 ** retry++, 15000));
      };
      ws.onerror = () => ws?.close();
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, []);

  return { overview, trending, model, alerts, status };
}
