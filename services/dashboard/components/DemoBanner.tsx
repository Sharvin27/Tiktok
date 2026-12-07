import { DEMO } from "@/lib/demo";

/** Shown only in the hosted build, which replays a recording instead of talking to the pipeline. */
export default function DemoBanner() {
  if (!DEMO) return null;
  return (
    <div className="demo-banner">
      Recorded demo: about 4 minutes captured from the real pipeline (2,500 events/s of replayed KuaiRec sessions,
      Kafka, Spark, ClickHouse), replayed in your browser. The hosted version has no backend.
    </div>
  );
}
