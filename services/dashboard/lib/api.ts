"use client";

import { useEffect, useRef, useState } from "react";

// Empty = same origin (Caddy proxies /api and /ws). Set for `npm run dev` against a local API.
const BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";

/**
 * Demo mode (NEXT_PUBLIC_DEMO=1): no backend. Every REST call reads a JSON file recorded from
 * the real stack by scripts/record_demo.py, and the live feed replays the recorded WebSocket
 * frames in a loop. All timestamps are shifted so the recording ends "now".
 */
import { DEMO } from "./demo";
export { DEMO };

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

type Frame = { t: number; overview: Overview; trending: Trending[]; model: ModelLive | null; alerts: Alert[] };
type Timeline = { meta: { started_at: number; recorded_at: number; burst_video: number | null }; frames: Frame[] };

let timeline: Promise<Timeline> | null = null;
export const loadTimeline = () => (timeline ??= fetch("/demo/timeline.json").then((r) => r.json() as Promise<Timeline>));

/** Same rule as slug() in scripts/record_demo.py, applied to the decoded path. */
const demoFile = (path: string) => path.replace(/[^A-Za-z0-9]+/g, "_").replace(/^_+|_+$/g, "") + ".json";

/** ClickHouse times are UTC without a zone; returns ISO-8601 UTC moved by `deltaSec`. */
export function shiftIso(s: string, deltaSec: number): string {
  const iso = s.replace(" ", "T").replace(/(\.\d{3})\d+/, "$1");
  const ms = Date.parse(/Z$|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z");
  return Number.isNaN(ms) ? s : new Date(ms + deltaSec * 1000).toISOString();
}

function shiftTimes(v: unknown, deltaSec: number): unknown {
  if (Array.isArray(v)) return v.map((x) => shiftTimes(x, deltaSec));
  if (v && typeof v === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, x] of Object.entries(v)) {
      out[k] = (k === "t" || k === "ts") && typeof x === "string" ? shiftIso(x, deltaSec) : shiftTimes(x, deltaSec);
    }
    return out;
  }
  return v;
}

async function demoApi<T>(path: string, init?: RequestInit): Promise<T> {
  if (init?.method && init.method !== "GET") {
    throw new Error("This is a recorded demo. Run the stack yourself to trigger a viral spike.");
  }
  const res = await fetch(`/demo/api/${demoFile(decodeURIComponent(path))}`);
  if (!res.ok) throw new Error("not part of the recorded demo");
  const { meta } = await loadTimeline();
  const data = shiftTimes(await res.json(), Date.now() / 1000 - meta.recorded_at);
  return data as T;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  if (DEMO) return demoApi<T>(path, init);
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
    if (!DEMO) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    loadTimeline().then(({ meta, frames }) => {
      if (stopped || frames.length === 0) return;
      setStatus("live");
      let i = 0;
      const tick = () => {
        if (stopped) return;
        const f = frames[i];
        const now = Date.now() / 1000;
        setOverview({ ...f.overview, updated_at: now });
        setTrending(f.trending);
        if (f.model) setModel(f.model);
        if (f.alerts.length) {
          // Keep each alert's age relative to its frame, landing it at the current time.
          const delta = now - (meta.started_at + f.t);
          const fresh = f.alerts.map((a) => ({ ...a, ts: shiftIso(a.ts, delta) })).reverse();
          setAlerts((prev) => [...fresh, ...prev].slice(0, 30));
        }
        const next = (i + 1) % frames.length;
        const wait = next === 0 ? 2 : frames[next].t - f.t;
        i = next;
        timer = setTimeout(tick, Math.max(0.5, wait) * 1000);
      };
      tick();
    });
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    if (DEMO) return;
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
