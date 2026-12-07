import { DEMO } from "@/lib/demo";

/** Shown only in the hosted build, which replays a recording instead of talking to the pipeline. */
export default function DemoBanner() {
  if (!DEMO) return null;
  return (
    <div className="demo-banner">
      <b>Recorded demo</b> · real pipeline data, replayed in your browser
    </div>
  );
}
