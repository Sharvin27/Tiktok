import { TechChip } from "@/components/LogoMark";
import type { LogoName } from "@/lib/logos";

const STACK: LogoName[] = ["go", "kafka", "spark", "clickhouse", "python", "redis", "fastapi", "nextjs", "airflow", "mlflow", "docker", "prometheus", "grafana", "actions"];

export default function About() {
  return (
    <div className="prose" style={{ maxWidth: 820 }}>
      <div className="page-head">
        <div>
          <h1>Architecture</h1>
          <p>A real-time analytics pipeline for short-video apps, built to run on one machine and scale out.</p>
          <div className="tech-row" style={{ marginTop: 14 }}>
            {STACK.map((l) => <TechChip key={l} name={l} />)}
          </div>
        </div>
      </div>

      <h2>The data</h2>
      <p>
        Views come from <a href="https://kuairec.com/">KuaiRec</a>, a public dataset of 12.5 million real viewing sessions
        on the Kuaishou short-video app (7,176 users, 10,728 videos). The simulator replays the latest 2.5 million views,
        which the model never saw in training, as live sessions: a <code>view_start</code> now, a <code>view_end</code> after
        the real watch time, and likes, shares, comments and follows at each video&apos;s real rates.
      </p>

      <h2>The hot path</h2>
      <ol>
        <li><b>Collector (Go)</b> validates batches of up to 500 events and writes them to Kafka keyed by video, answering only after Kafka acknowledges (acks=all, idempotent producer). Bad events go to a dead-letter topic.</li>
        <li><b>Kafka</b> (KRaft mode, 12 partitions) holds the event log.</li>
        <li><b>ClickHouse</b> reads the topic itself through its Kafka engine and a materialized view, so raw events are queryable about a second after they happen. A second materialized view labels each finished view with its real outcome. ReplacingMergeTree tables make every sink idempotent, so a redelivered message never double counts.</li>
        <li><b>Spark Structured Streaming</b> runs the stateful and ML work: 1-minute per-video windows with a 30-second watermark (RocksDB state, exactly-once checkpoints), and in-stream scoring of every view start with the live MLlib model. Scores are joined with outcomes in ClickHouse, so scoring keeps no state and scales with the cluster.</li>
        <li><b>Signals worker</b> ranks trending videos every 5 s and runs EWMA and Poisson z-score anomaly checks, publishing through Redis.</li>
        <li><b>FastAPI</b> serves REST and a WebSocket; this dashboard (Next.js) listens to it.</li>
      </ol>

      <h2>The model</h2>
      <p>
        A Spark MLlib gradient-boosted tree classifier predicts whether a view will be abandoned in the first 3 seconds, using
        only what is known when the view starts: the viewer&apos;s history, the video&apos;s and creator&apos;s history, and the
        video&apos;s length. Features come from strictly earlier time periods, so nothing leaks. A nightly Airflow DAG retrains it,
        logs the run to MLflow and promotes it only if it beats the live model; the stream picks up the new model without
        losing its place in Kafka.
      </p>

      <h2>Source</h2>
      <p>
        Code, architecture notes and load-test results are in the project&apos;s GitHub repository. The REST API is documented
        at <code>/docs</code> on a running stack.
      </p>
    </div>
  );
}
