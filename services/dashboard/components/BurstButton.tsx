"use client";

import Link from "next/link";
import { useState } from "react";
import { api, DEMO } from "@/lib/api";

export default function BurstButton() {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<React.ReactNode>(null);
  const go = async () => {
    setBusy(true);
    try {
      const r = await api<{ video_id: number; views_per_sec: number; seconds: number }>("/api/demo/burst", { method: "POST" });
      setMsg(
        <>
          Video <Link href={`/video?id=${r.video_id}`}><b>#{r.video_id}</b></Link> is going viral: +{r.views_per_sec} views/s for {r.seconds} s.
          Watch it climb the leaderboard and trip an alert.
        </>,
      );
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  if (DEMO) return <span className="pill" title="Recorded from the real pipeline">Recorded demo</span>;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
      <button className="btn" onClick={go} disabled={busy}>
        ⚡ {busy ? "Starting…" : "Make a video go viral"}
      </button>
      {msg && <span className="note">{msg}</span>}
    </div>
  );
}
