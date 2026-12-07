"""Spark Structured Streaming job: the stateful and ML parts of the hot path.

Raw events reach ClickHouse through its own Kafka consumer (see infra/clickhouse/init.sql).
Spark runs two queries in one application, each with its own Kafka source and checkpoint:

  stats        1-minute per-video windows with a 30 s watermark (RocksDB state, update mode)
               into `video_stats_1m`
  predictions  every view_start is scored by the promoted MLlib model (broadcast joins with
               the feature tables) into `view_predictions`; ClickHouse joins the score with
               the view's real outcome later, so scoring keeps no state and scales linearly

The job watches models/abandonment/current.json. When the trainer promotes a new model, only
the predictions query restarts, from its checkpoint, so no offsets are lost or re-read.

Run:  python -m reelpulse.stream
"""
from __future__ import annotations

import json
import logging
import os
import time

from prometheus_client import Gauge, start_http_server
from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql import types as T
from pyspark.sql.streaming import StreamingQuery, StreamingQueryListener

from . import config, sink
from .features import FeatureTables, assemble
from .session import spark_session

log = logging.getLogger("reelpulse.stream")

EVENT_SCHEMA = T.StructType([
    T.StructField("event_id", T.StringType()),
    T.StructField("event_type", T.StringType()),
    T.StructField("ts", T.LongType()),
    T.StructField("view_id", T.StringType()),
    T.StructField("user_id", T.LongType()),
    T.StructField("video_id", T.LongType()),
    T.StructField("video_duration_ms", T.IntegerType()),
    T.StructField("watch_ms", T.IntegerType()),
    T.StructField("end_reason", T.StringType()),
    T.StructField("device", T.StringType()),
    T.StructField("country", T.StringType()),
    T.StructField("app_version", T.StringType()),
    T.StructField("received_at", T.LongType()),
])

TRIGGER = os.environ.get("STREAM_TRIGGER", "1 second")
MAX_OFFSETS = os.environ.get("MAX_OFFSETS_PER_TRIGGER", "300000")
STARTING_OFFSETS = os.environ.get("STARTING_OFFSETS", "earliest")
METRICS_PORT = int(os.environ.get("METRICS_PORT", "9108"))

input_rate = Gauge("stream_input_rows_per_second", "Rows read from Kafka per second", ["query"])
process_rate = Gauge("stream_processed_rows_per_second", "Rows processed per second", ["query"])
batch_ms = Gauge("stream_batch_duration_ms", "Wall time of the last micro-batch", ["query"])
batch_rows = Gauge("stream_batch_rows", "Rows in the last micro-batch", ["query"])
offsets_behind = Gauge("stream_offsets_behind_latest", "Kafka offsets not yet read (max over partitions)", ["query"])
batch_phase_ms = Gauge("stream_batch_phase_ms", "Time per micro-batch phase (addBatch, queryPlanning, ...)",
                       ["query", "phase"])
model_version_info = Gauge("stream_model_info", "Model version the predictions query scores with", ["version"])


class MetricsListener(StreamingQueryListener):
    """Exports each query's progress to Prometheus."""

    def onQueryStarted(self, event):
        log.info("query started: %s", event.name)

    def onQueryProgress(self, event):
        p = event.progress
        name = p.name or "unnamed"
        input_rate.labels(name).set(p.inputRowsPerSecond or 0)
        process_rate.labels(name).set(p.processedRowsPerSecond or 0)
        batch_ms.labels(name).set(p.batchDuration or 0)
        batch_rows.labels(name).set(p.numInputRows or 0)
        for phase, ms in (p.durationMs or {}).items():
            batch_phase_ms.labels(name, phase).set(ms)
        if p.sources:
            metrics = p.sources[0].metrics or {}
            offsets_behind.labels(name).set(float(metrics.get("maxOffsetsBehindLatest", 0) or 0))

    def onQueryIdle(self, event):
        pass

    def onQueryTerminated(self, event):
        log.warning("query terminated: %s %s", event.id, event.exception or "")


def read_events(spark: SparkSession) -> DataFrame:
    raw = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", config.KAFKA_BOOTSTRAP)
        .option("subscribe", config.EVENTS_TOPIC)
        .option("startingOffsets", STARTING_OFFSETS)
        .option("maxOffsetsPerTrigger", MAX_OFFSETS)
        .option("failOnDataLoss", "false")
        .load()
    )
    return (
        raw.select(F.from_json(F.col("value").cast("string"), EVENT_SCHEMA).alias("e"))
        .select("e.*")
        .where(F.col("event_id").isNotNull() & F.col("ts").isNotNull())
        .withColumn("event_time", F.timestamp_millis("ts"))
    )


def early_exit(watch_col: str, duration_col: str):
    """Same label as the trainer: under 3 s of play and under half the video."""
    return (F.col(watch_col) < config.EARLY_EXIT_MS) & (
        F.col(watch_col) < F.col(duration_col) * config.EARLY_EXIT_FRACTION
    )


# ---------------------------------------------------------------- query 1: 1-minute rollups
def start_stats_query(spark: SparkSession) -> StreamingQuery:
    ch = sink.client()
    ev = read_events(spark)
    is_end = F.col("event_type") == "view_end"

    def count_if(cond):
        return F.sum(F.when(cond, 1).otherwise(0))

    agg = (
        ev.withWatermark("event_time", "30 seconds")
        .groupBy(F.window("event_time", "1 minute").alias("w"), "video_id")
        .agg(
            count_if(F.col("event_type") == "view_start").alias("views"),
            count_if(is_end).alias("ends"),
            count_if(is_end & early_exit("watch_ms", "video_duration_ms")).alias("early_exits"),
            count_if(is_end & (F.col("end_reason") == "complete")).alias("completes"),
            count_if(F.col("event_type") == "like").alias("likes"),
            count_if(F.col("event_type") == "share").alias("shares"),
            count_if(F.col("event_type") == "comment").alias("comments"),
            count_if(F.col("event_type") == "follow").alias("follows"),
            F.sum(F.when(is_end, F.col("watch_ms")).otherwise(0)).alias("watch_ms_sum"),
            F.sum(
                F.when(is_end, F.least(F.col("watch_ms") / F.col("video_duration_ms"), F.lit(5.0))).otherwise(0.0)
            ).alias("watch_ratio_sum"),
        )
        .select(F.col("w.start").alias("window_start"), "video_id", "views", "ends", "early_exits", "completes",
                "likes", "shares", "comments", "follows", "watch_ms_sum", "watch_ratio_sum")
    )

    def write(df: DataFrame, batch_id: int) -> None:
        pdf = df.toPandas()
        if pdf.empty:
            return
        pdf["version"] = time.time_ns() // 1_000_000
        ch.insert_df("video_stats_1m", pdf)

    return (
        agg.writeStream.queryName("stats")
        .outputMode("update")
        .foreachBatch(write)
        .option("checkpointLocation", str(config.CHECKPOINT_DIR / "stats"))
        .trigger(processingTime=TRIGGER)
        .start()
    )


# ---------------------------------------------------------------- query 2: in-stream scoring
def read_pointer() -> dict | None:
    path = config.MODEL_ROOT / "current.json"
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


_pinned: list[DataFrame] = []


def start_predictions_query(spark: SparkSession, pointer: dict) -> StreamingQuery:
    ch = sink.client()
    root = config.MODEL_ROOT / pointer["version"]
    model = PipelineModel.load(str(root / "model"))
    ft = FeatureTables.load(spark, root / "features")
    while _pinned:  # release the previous model's lookup tables
        _pinned.pop().unpersist()
    for t in ft.tables().values():
        t.cache().count()  # pin the lookup tables in memory once
        _pinned.append(t)
    threshold = float(pointer.get("threshold", 0.5))
    version = pointer["version"]
    model_version_info.clear()
    model_version_info.labels(version).set(1)

    starts = (
        read_events(spark)
        .where(F.col("event_type") == "view_start")
        .select("view_id", F.col("user_id").cast("int").alias("user_id"),
                F.col("video_id").cast("int").alias("video_id"),
                F.col("video_duration_ms").alias("duration_ms"), "event_time")
    )
    p = vector_to_array("probability")[1]
    out = model.transform(assemble(starts, ft)).select(
        "view_id", "video_id", "user_id", F.col("event_time").alias("ts"),
        p.cast("float").alias("p_abandon"),
        (p >= threshold).cast("int").alias("predicted"),
        F.lit(version).alias("model_version"),
    )

    def write(df: DataFrame, batch_id: int) -> None:
        pdf = df.toPandas()
        if pdf.empty:
            return
        ch.insert_df("view_predictions", pdf)

    log.info("scoring with model %s (threshold %.2f)", version, threshold)
    return (
        out.writeStream.queryName("predictions")
        .outputMode("append")
        .foreachBatch(write)
        .option("checkpointLocation", str(config.CHECKPOINT_DIR / "predictions"))
        .trigger(processingTime=TRIGGER)
        .start()
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    start_http_server(METRICS_PORT)
    sink.wait_for_clickhouse()
    # FAIR scheduling with one pool per query: a slow rollup batch cannot hold the scoring
    # query's tasks in a FIFO queue, which is what drives tail latency under load.
    spark = spark_session("reelpulse-stream", extra={
        "spark.scheduler.mode": "FAIR",
        "spark.locality.wait": "0s",
        "spark.sql.streaming.stateStore.rocksdb.changelogCheckpointing.enabled": "true",
    })
    spark.conf.set(
        "spark.sql.streaming.stateStore.providerClass",
        "org.apache.spark.sql.execution.streaming.state.RocksDBStateStoreProvider",
    )
    spark.streams.addListener(MetricsListener())

    sc = spark.sparkContext
    sc.setLocalProperty("spark.scheduler.pool", "stats")
    queries = [start_stats_query(spark)]
    sc.setLocalProperty("spark.scheduler.pool", "predictions")
    pointer = read_pointer()
    predictions = start_predictions_query(spark, pointer) if pointer else None
    if not pointer:
        log.warning("no promoted model yet (models/abandonment/current.json); scoring is off")

    while True:
        spark.streams.awaitAnyTermination(timeout=15)
        for q in [*queries, predictions]:
            if q is not None and not q.isActive and q.exception() is not None:
                raise RuntimeError(f"query {q.name} failed: {q.exception()}")
        latest = read_pointer()
        if latest and (pointer is None or latest["version"] != pointer["version"]):
            log.info("new model promoted: %s -> %s", pointer and pointer["version"], latest["version"])
            if predictions is not None:
                predictions.stop()
            predictions = start_predictions_query(spark, latest)
            pointer = latest
        spark.streams.resetTerminated()


if __name__ == "__main__":
    main()
