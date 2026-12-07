# ReelPulse

Real-time analytics for a TikTok-style short-video app. Every swipe becomes an event; within about a second
it is queryable in ClickHouse, rolled up per video per minute by Spark, and scored by a Spark
MLlib model that predicts, the moment a view starts, whether the viewer will swipe away in the
first 3 seconds. A live dashboard shows trending videos, anomaly alerts, retention curves and
how well the model is doing on views it has never seen.

The traffic is real: the simulator replays 2.5 million viewing sessions from
[KuaiRec](https://kuairec.com/) (Kuaishou, 7,176 users, 10,728 videos) as live sessions, with
the original watch times and each video's real like, share, comment and follow rates.
KuaiRec's captions are Chinese; `scripts/translate_captions.py` machine-translates them offline
(MarianMT opus-mt-zh-en through CTranslate2) and the UI marks them as machine-translated.

**Live demo: [reelpulse-live.vercel.app](https://reelpulse-live.vercel.app)**. The hosted copy has no backend: it
replays about 4 minutes recorded from the real pipeline at 2,500 events/s (`scripts/record_demo.py`), shifted to
the current time. Start with the **[1-minute walkthrough](https://reelpulse-live.vercel.app/story)**: an
animated tour of each stage with the measured numbers. Run the stack locally for the real thing.

![ReelPulse live dashboard (hosted demo)](docs/dashboard.jpg)

![The animated walkthrough](docs/walkthrough.jpg)

## Measured results

Single machine, every service in Docker (8 logical CPUs, 12 GB for Docker). Full table and
method in [bench/results.md](bench/results.md).

| | |
| --- | --- |
| Ingest throughput | **14,632 events/s** written to ClickHouse (878,000 events a minute), p95 2.5 s |
| Ingest latency at 5,000 events/s, event created to queryable | p50 **351 ms**, p95 **700 ms** |
| Full pipeline with Spark windows + ML scoring, p95 under 5 s | **4,952 events/s** (297,000 events, 140,000 scored views a minute); scoring p95 4.0 s |
| Model, held-out period (2.5M views) | ROC-AUC **0.803**, PR-AUC **0.436** (base rate 18%), recall 68% at precision 38% |
| Model, live on the replayed stream | ROC-AUC **0.785** on the last 100,000 finished views |
| End-to-end test | 9 checks: exact counts at every layer, no duplicates, rollups equal raw counts |

## Architecture

```mermaid
flowchart LR
  SIM[Simulator<br/>Go, KuaiRec replay] -->|HTTPS batches| COL[Collector<br/>Go]
  COL -->|acks=all, idempotent| K[(Kafka<br/>KRaft, 12 partitions)]
  COL -.->|invalid| DLQ[(DLQ topic)]
  K -->|Kafka engine + MV| CH[(ClickHouse)]
  K --> SP[Spark Structured Streaming]
  SP -->|1-min windows, watermark, RocksDB| CH
  SP -->|MLlib GBT score per view| CH
  CH --> SIG[Signals worker<br/>trending + anomaly z-scores]
  SIG --> R[(Redis<br/>sorted set, pub/sub)]
  CH --> API[FastAPI<br/>REST + WebSocket]
  R --> API
  API --> UI[Next.js dashboard<br/>behind Caddy]
  LAKE[(Parquet lake)] --> TR[Spark MLlib trainer]
  TR -->|promote if better| SP
  AF[Airflow nightly DAG] --> TR
  TR --> MLF[MLflow]
  CH -->|daily export| LAKE
```

**Hot path.** The Go collector validates batches of up to 500 events, writes them to Kafka keyed
by video and answers only after Kafka has them (`acks=all`, idempotent producer); bad events go to
a dead-letter topic. ClickHouse consumes the topic itself through its Kafka engine and a
materialized view, so raw events skip any extra hop. A second materialized view labels each
finished view with its real outcome.

**Spark** does what needs state or a model: 1-minute per-video windows with a 30 s watermark
(RocksDB state store, update mode, exactly-once checkpoints) and in-stream scoring of every view
start with the live MLlib model, using broadcast joins against point-in-time feature tables.
Scores are joined with outcomes in ClickHouse, so scoring keeps no state and scales linearly.
When the trainer promotes a new model, the stream hot-swaps it without losing its Kafka position.

**Signals.** Every 5 s a worker ranks trending videos (volume × momentum × quality × engagement),
runs EWMA and Poisson/binomial z-score checks for view surges and swipe-away spikes, and pushes
everything through Redis to the API's WebSocket.

**Idempotent sinks.** Every ClickHouse table is a ReplacingMergeTree. A Kafka message delivered
twice or a Spark batch replayed after a crash collapses to one row; rollups carry a version so
the latest window update wins. The e2e test checks that counts match exactly.

## The model

Label: the viewer played the video for under 3 s **and** under half its length (18% of views).

* **No leakage.** KuaiRec's views are split into three time periods. Training rows come from period 2
  with features computed only from period 1; the test set is period 3 with features from periods 1-2.
  The stream replays period 3, so live numbers are out-of-sample too.
* **Features (32).** User, video, creator, user × category and user × video-length history
  (Bayesian-smoothed rates), plus video metadata and daily engagement rates before the cutoff.
* **Model selection.** Each run trains gradient-boosted trees and a logistic-regression baseline,
  serves whichever wins on validation, and promotes it only if it beats the live model.
* **Why accuracy is not the headline.** "Nobody ever swipes away" is 82% accurate. ROC-AUC, PR-AUC
  and recall at a chosen threshold say how useful the score is.

Recommendations: Spark MLlib ALS (implicit feedback) on the 12.5M-view matrix, evaluated on
KuaiRec's fully observed small matrix: precision@20 **0.572**, against 0.553 for the best non-personalized list (highest average watch ratio), 0.044 for most-viewed and 0.047 for random. Watch ratio on KuaiRec is mostly a property of the video (short clips loop), so the model is a biased matrix factorization: video and user effects first, ALS on what is left.

## Run it

Needs Docker with about 10 GB of memory and 6 GB of disk.

```bash
make data     # download KuaiRec (432 MB), build the Parquet lake and replay files (~5 min)
make train    # train and promote the abandonment model (~15 min)
make up       # start everything; dashboard on http://localhost:3000, API docs on :8000/docs
make e2e      # end-to-end test against the running stack
make load RATE=5000      # change the simulator rate (events/s)
make bench    # load ramp, writes bench/results.md
make up-obs   # + Prometheus and Grafana (:3001)
make up-ml    # + Airflow (:8080) and MLflow (:5000)
make recs     # ALS recommendations into ClickHouse
```

English captions (optional, about 50 minutes on CPU): see the docstring in
[scripts/translate_captions.py](scripts/translate_captions.py); restart `signals` afterwards to load them.

No `make` (Windows): run the commands from the [Makefile](Makefile) directly.

## Hosting

**Demo on Vercel.** `services/dashboard` builds as a static site; with `NEXT_PUBLIC_DEMO=1` (set in
`vercel.json`) every API call reads the JSON recorded by `scripts/record_demo.py` and the live feed replays
the recorded WebSocket frames. Re-record with the stack running, then `vercel deploy --prod` from
`services/dashboard`.

**Full stack on a VM.** `deploy/setup-vm.sh <domain>` turns a fresh Ubuntu VM into a running instance with HTTPS:
Docker, firewall ports, data, training and the stack behind Caddy (automatic Let's Encrypt).
It is sized for an Oracle Cloud Always Free Ampere A1 VM (4 cores, 24 GB, free); a Hetzner
CAX31 works the same way. Only Caddy is public; every other port is bound to localhost.
GitHub Actions runs unit tests, the dashboard build and the e2e test on every push, and
publishes multi-arch (amd64 + arm64) images to GHCR.

## Repository

```
services/collector    Go ingestion API (franz-go)
services/simulator    Go KuaiRec replayer with live rate control and a "go viral" burst
services/spark        PySpark: data prep, features, trainer, stream job, ALS, export
services/signals      trending and anomaly detection
services/api          FastAPI REST + WebSocket
services/dashboard    Next.js 15 static dashboard, served by Caddy
infra/                ClickHouse schema, Prometheus, Grafana, Airflow
scripts/              e2e test, load ramp, data download
deploy/               production compose override, VM setup
schemas/event.v1.json event contract
```

## Tech

Go · Apache Kafka (KRaft) · Apache Spark 3.5 Structured Streaming · Spark MLlib (GBT, logistic
regression, ALS) · ClickHouse (Kafka engine, materialized views, ReplacingMergeTree) · Redis ·
FastAPI · WebSockets · Next.js 15 · React 19 · TypeScript · Recharts · Apache Airflow · MLflow ·
Prometheus · Grafana · Caddy · Docker Compose · GitHub Actions · GHCR

Code: MIT, see [LICENSE](LICENSE). Data: KuaiRec, Gao et al., CIKM 2022, CC BY-SA 4.0. Logos: Simple Icons (CC0); the marks belong to their owners.
