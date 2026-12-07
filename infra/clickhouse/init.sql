-- ReelPulse analytics schema. Runs once, on the first start of an empty ClickHouse volume.

CREATE DATABASE IF NOT EXISTS reelpulse;

-- Every event. ClickHouse consumes Kafka itself (events_queue -> events_mv below), at least
-- once; ReplacingMergeTree collapses a redelivered message (same sort key) on merge, so the
-- sink is idempotent. Sorting by hour first serves both "last N seconds" queries and
-- per-video lookups within a time range.
CREATE TABLE IF NOT EXISTS reelpulse.events
(
    event_id          String,
    event_type        LowCardinality(String),
    ts                DateTime64(3, 'UTC'),
    view_id           String,
    user_id           UInt32,
    video_id          UInt32,
    video_duration_ms UInt32,
    watch_ms          Nullable(UInt32),
    end_reason        LowCardinality(String),
    device            LowCardinality(String),
    country           LowCardinality(String),
    app_version       LowCardinality(String),
    received_at       DateTime64(3, 'UTC'),
    ingested_at       DateTime64(3, 'UTC') DEFAULT now64(3),
    INDEX idx_ts ts TYPE minmax GRANULARITY 1
)
ENGINE = ReplacingMergeTree
PARTITION BY toYYYYMMDD(ts)
ORDER BY (toStartOfHour(ts), video_id, ts, event_id)
TTL toDateTime(ts) + INTERVAL 3 DAY;

-- Per-video, per-minute rollup from Spark. Spark's update mode re-emits a window each time it
-- changes; the row with the highest version (write time in ms) wins, so nothing double counts.
CREATE TABLE IF NOT EXISTS reelpulse.video_stats_1m
(
    window_start    DateTime('UTC'),
    video_id        UInt32,
    views           UInt32,
    ends            UInt32,
    early_exits     UInt32,
    completes       UInt32,
    likes           UInt32,
    shares          UInt32,
    comments        UInt32,
    follows         UInt32,
    watch_ms_sum    UInt64,
    watch_ratio_sum Float64,
    version         UInt64
)
ENGINE = ReplacingMergeTree(version)
PARTITION BY toYYYYMMDD(window_start)
ORDER BY (window_start, video_id)
TTL window_start + INTERVAL 30 DAY;

-- Kafka consumer. Three consumers (one thread each) share the topic's 12 partitions and flush
-- every 500 ms, so a row is queryable about a second after the collector acknowledged it.
CREATE TABLE IF NOT EXISTS reelpulse.events_queue
(
    event_id          String,
    event_type        String,
    ts                Int64,
    view_id           String,
    user_id           UInt32,
    video_id          UInt32,
    video_duration_ms UInt32,
    watch_ms          Nullable(UInt32),
    end_reason        String,
    device            String,
    country           String,
    app_version       String,
    received_at       Int64
)
ENGINE = Kafka
SETTINGS kafka_broker_list = 'kafka:9092',
         kafka_topic_list = 'reelpulse.events.v1',
         kafka_group_name = 'clickhouse-events',
         kafka_format = 'JSONEachRow',
         kafka_num_consumers = 3,
         kafka_thread_per_consumer = 1,
         kafka_max_block_size = 65536,
         kafka_flush_interval_ms = 500,
         kafka_handle_error_mode = 'stream',
         input_format_skip_unknown_fields = 1;

CREATE MATERIALIZED VIEW IF NOT EXISTS reelpulse.events_mv TO reelpulse.events AS
SELECT
    event_id, event_type,
    fromUnixTimestamp64Milli(ts_ms, 'UTC') AS ts,
    view_id, user_id, video_id, video_duration_ms, watch_ms, end_reason, device, country, app_version,
    fromUnixTimestamp64Milli(if(received_ms = 0, ts_ms, received_ms), 'UTC') AS received_at,
    now64(3) AS ingested_at
FROM
(
    -- raw epoch-ms columns renamed so the DateTime aliases above cannot shadow them
    SELECT *, ts AS ts_ms, received_at AS received_ms
    FROM reelpulse.events_queue
    WHERE length(_error) = 0  -- the collector validates; anything unparsable is skipped, not retried forever
);

-- The outcome of each view, labelled the same way as the trainer: abandoned if played for
-- under 3 s and under half the video. Filled by a materialized view on every view_end.
CREATE TABLE IF NOT EXISTS reelpulse.view_outcomes
(
    view_id     String,
    video_id    UInt32,
    user_id     UInt32,
    end_ts      DateTime64(3, 'UTC'),
    watch_ms    UInt32,
    duration_ms UInt32,
    label       UInt8
)
ENGINE = ReplacingMergeTree
PARTITION BY toYYYYMMDD(end_ts)
ORDER BY (toStartOfHour(end_ts), view_id)
TTL toDateTime(end_ts) + INTERVAL 7 DAY;

CREATE MATERIALIZED VIEW IF NOT EXISTS reelpulse.view_outcomes_mv TO reelpulse.view_outcomes AS
SELECT
    view_id, video_id, user_id, ts AS end_ts,
    assumeNotNull(watch_ms) AS watch_ms,
    video_duration_ms AS duration_ms,
    toUInt8(assumeNotNull(watch_ms) < 3000 AND assumeNotNull(watch_ms) < video_duration_ms * 0.5) AS label
FROM reelpulse.events
WHERE event_type = 'view_end' AND watch_ms IS NOT NULL;

-- One row per view: the model's risk score, written by Spark the moment the view starts.
-- Live accuracy joins it with view_outcomes on view_id.
CREATE TABLE IF NOT EXISTS reelpulse.view_predictions
(
    view_id       String,
    video_id      UInt32,
    user_id       UInt32,
    ts            DateTime64(3, 'UTC'),
    p_abandon     Float32,
    predicted     UInt8,
    model_version LowCardinality(String),
    ingested_at   DateTime64(3, 'UTC') DEFAULT now64(3),
    INDEX idx_ts ts TYPE minmax GRANULARITY 1
)
ENGINE = ReplacingMergeTree
PARTITION BY toYYYYMMDD(ts)
ORDER BY (toStartOfHour(ts), video_id, view_id)
TTL toDateTime(ts) + INTERVAL 7 DAY;

CREATE TABLE IF NOT EXISTS reelpulse.alerts
(
    ts       DateTime64(3, 'UTC'),
    kind     LowCardinality(String),
    scope    LowCardinality(String),
    video_id Nullable(UInt32),
    metric   LowCardinality(String),
    value    Float64,
    expected Float64,
    zscore   Float64,
    message  String
)
ENGINE = MergeTree
ORDER BY ts
TTL toDateTime(ts) + INTERVAL 30 DAY;

CREATE TABLE IF NOT EXISTS reelpulse.videos
(
    video_id    UInt32,
    author_id   Int64,
    category_id Int32,
    category    LowCardinality(String),
    caption     String,
    duration_ms UInt32,
    is_ad       UInt8,
    upload_dt   String
)
ENGINE = ReplacingMergeTree
ORDER BY video_id;

CREATE TABLE IF NOT EXISTS reelpulse.user_recs
(
    user_id       UInt32,
    rank          UInt8,
    video_id      UInt32,
    score         Float32,
    model_version LowCardinality(String),
    created_at    DateTime DEFAULT now()
)
ENGINE = ReplacingMergeTree(created_at)
ORDER BY (user_id, rank);
