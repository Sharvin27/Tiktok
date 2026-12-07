"""Turn the raw KuaiRec CSVs into Parquet tables, a time split, and the simulator's replay files.

Run:  python -m reelpulse.prep
Reads /data/raw/kuairec/data, writes /data/lake and /data/replay.
"""
import json
import shutil
import time

import pandas as pd
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql import types as T

from . import config
from .categories import CATEGORY_EN
from .session import spark_session

VIEW_SCHEMA = T.StructType([
    T.StructField("user_id", T.IntegerType()),
    T.StructField("video_id", T.IntegerType()),
    T.StructField("play_duration", T.LongType()),
    T.StructField("video_duration", T.LongType()),
    T.StructField("time", T.StringType()),
    T.StructField("date", T.StringType()),
    T.StructField("timestamp", T.DoubleType()),
    T.StructField("watch_ratio", T.DoubleType()),
])

# Fraction of rows (by time) in each period: features | training | test and replay.
SPLIT_QUANTILES = [0.5, 0.8]


def label_expr(play_col: str = "play_ms", duration_col: str = "duration_ms"):
    """Early abandonment: under 3 s of play AND under half the video. Shared with the stream."""
    return (
        (F.col(play_col) < config.EARLY_EXIT_MS)
        & (F.col(play_col) < F.col(duration_col) * config.EARLY_EXIT_FRACTION)
    ).cast("int")


def read_views(spark: SparkSession, name: str) -> DataFrame:
    df = spark.read.csv(str(config.RAW_DIR / name), header=True, schema=VIEW_SCHEMA)
    return (
        df.where(F.col("timestamp").isNotNull() & (F.col("video_duration") > 0))
        .select(
            "user_id",
            "video_id",
            F.col("play_duration").cast("int").alias("play_ms"),
            F.col("video_duration").cast("int").alias("duration_ms"),
            F.col("timestamp").alias("ts_s"),
            F.col("timestamp").cast("timestamp").alias("event_time"),
            F.col("watch_ratio"),
        )
        .withColumn("label", label_expr())
    )


def build_videos(spark: SparkSession, daily_pd: pd.DataFrame) -> DataFrame:
    cap = pd.read_csv(
        config.RAW_DIR / "kuairec_caption_category.csv",
        usecols=["video_id", "caption", "first_level_category_id"],
        engine="python",
        on_bad_lines="skip",
    )
    cap["video_id"] = pd.to_numeric(cap["video_id"], errors="coerce")
    cap = cap.dropna(subset=["video_id"]).drop_duplicates("video_id")
    cap["video_id"] = cap["video_id"].astype("int32")
    cap["category_id"] = pd.to_numeric(cap["first_level_category_id"], errors="coerce").fillna(-124).astype("int32")
    cap["category"] = cap["category_id"].map(CATEGORY_EN).fillna("Other")
    cap["caption"] = cap["caption"].fillna("").astype(str).str.slice(0, 140)

    meta = (
        daily_pd.sort_values("date")
        .groupby("video_id")
        .agg(
            author_id=("author_id", "last"),
            video_type=("video_type", "last"),
            upload_dt=("upload_dt", "last"),
            duration_ms=("video_duration", "median"),
        )
        .reset_index()
    )
    meta["is_ad"] = (meta["video_type"] == "AD").astype("int32")
    meta["duration_ms"] = meta["duration_ms"].fillna(0).astype("int64")
    meta["author_id"] = meta["author_id"].fillna(-1).astype("int64")
    meta["upload_dt"] = meta["upload_dt"].fillna("").astype(str)

    videos = meta.merge(cap[["video_id", "category_id", "category", "caption"]], on="video_id", how="outer")
    videos["category_id"] = videos["category_id"].fillna(-124).astype("int32")
    videos["category"] = videos["category"].fillna("Other")
    videos["caption"] = videos["caption"].fillna("")
    videos["is_ad"] = videos["is_ad"].fillna(0).astype("int32")
    videos["duration_ms"] = videos["duration_ms"].fillna(0).astype("int64")
    videos["author_id"] = videos["author_id"].fillna(-1).astype("int64")
    videos["upload_dt"] = videos["upload_dt"].fillna("")
    videos["video_id"] = videos["video_id"].astype("int32")
    cols = ["video_id", "author_id", "category_id", "category", "caption", "duration_ms", "is_ad", "upload_dt"]
    return spark.createDataFrame(videos[cols])


def write_single_csv(df: DataFrame, target, compression: str | None = None) -> None:
    """Spark writes a folder of part files; the simulator wants one file."""
    tmp = target.parent / (target.name + ".tmp")
    writer = df.coalesce(1).write.mode("overwrite").option("header", True)
    if compression:
        writer = writer.option("compression", compression)
    writer.csv(str(tmp))
    part = next(p for p in tmp.iterdir() if p.name.startswith("part-"))
    if target.exists():
        target.unlink()
    shutil.move(str(part), str(target))
    shutil.rmtree(tmp)


def main() -> None:
    started = time.time()
    spark = spark_session("reelpulse-prep", driver_memory="4g")
    config.LAKE_DIR.mkdir(parents=True, exist_ok=True)
    config.REPLAY_DIR.mkdir(parents=True, exist_ok=True)

    # Daily per-video stats: small enough for pandas, and needed in pandas for the video table.
    daily_cols = [
        "video_id", "date", "author_id", "video_type", "upload_dt", "video_duration",
        "show_cnt", "play_cnt", "complete_play_cnt", "like_cnt", "comment_cnt", "follow_cnt", "share_cnt",
    ]
    daily_pd = pd.read_csv(config.RAW_DIR / "item_daily_features.csv", usecols=daily_cols)
    daily_pd["date"] = pd.to_datetime(daily_pd["date"].astype(str), format="%Y%m%d")
    for c in ["show_cnt", "play_cnt", "complete_play_cnt", "like_cnt", "comment_cnt", "follow_cnt", "share_cnt"]:
        daily_pd[c] = daily_pd[c].fillna(0).astype("int64")
    daily = spark.createDataFrame(
        daily_pd[["video_id", "date", "show_cnt", "play_cnt", "complete_play_cnt", "like_cnt",
                  "comment_cnt", "follow_cnt", "share_cnt"]]
    )
    daily.write.mode("overwrite").parquet(str(config.LAKE_DIR / "video_daily"))

    videos = build_videos(spark, daily_pd)
    videos.write.mode("overwrite").parquet(str(config.LAKE_DIR / "videos"))

    users_pd = pd.read_csv(
        config.RAW_DIR / "user_features.csv",
        usecols=["user_id", "user_active_degree", "is_live_streamer", "is_video_author",
                 "follow_user_num", "fans_user_num", "friend_user_num", "register_days"],
    )
    users_pd["active_level"] = users_pd["user_active_degree"].map(
        {"full_active": 3, "high_active": 2, "middle_active": 1}
    ).fillna(0).astype("int32")
    users = spark.createDataFrame(users_pd.drop(columns=["user_active_degree"]))
    users.write.mode("overwrite").parquet(str(config.LAKE_DIR / "users"))

    # Big matrix: real, naturally exposed views. Split by time into three periods.
    views = read_views(spark, "big_matrix.csv").cache()
    q1, q2 = views.approxQuantile("ts_s", SPLIT_QUANTILES, 0.0005)
    views = views.withColumn(
        "period", F.when(F.col("ts_s") < q1, 1).when(F.col("ts_s") < q2, 2).otherwise(3)
    )
    views.write.mode("overwrite").partitionBy("period").parquet(str(config.LAKE_DIR / "views"))

    # Small matrix: almost fully observed; used to evaluate recommendations honestly.
    small = read_views(spark, "small_matrix.csv")
    small.write.mode("overwrite").parquet(str(config.LAKE_DIR / "views_small"))

    stats = (
        views.groupBy("period")
        .agg(F.count("*").alias("rows"), F.avg("label").alias("abandon_rate"),
             F.min("event_time").alias("start"), F.max("event_time").alias("end"))
        .orderBy("period")
        .collect()
    )
    split = {
        "cut_1": q1,
        "cut_2": q2,
        "periods": [
            {"period": r["period"], "rows": r["rows"], "abandon_rate": round(r["abandon_rate"], 4),
             "start": str(r["start"]), "end": str(r["end"])}
            for r in stats
        ],
    }
    (config.LAKE_DIR / "split.json").write_text(json.dumps(split, indent=2))

    # Replay files for the simulator: period 3 in time order (out of sample for the model).
    replay = (
        spark.read.parquet(str(config.LAKE_DIR / "views"))
        .where("period = 3")
        .orderBy("ts_s")
        .select("user_id", "video_id", "play_ms", "duration_ms")
    )
    write_single_csv(replay, config.REPLAY_DIR / "views.csv.gz", compression="gzip")

    # Per-video action probabilities from the platform-wide daily stats.
    probs = (
        daily.groupBy("video_id")
        .agg(F.sum("play_cnt").alias("plays"), F.sum("like_cnt").alias("likes"),
             F.sum("share_cnt").alias("shares"), F.sum("comment_cnt").alias("comments"),
             F.sum("follow_cnt").alias("follows"))
        .select(
            "video_id",
            *[
                F.round(F.least(F.lit(1.0), F.col(c) / F.greatest(F.col("plays"), F.lit(1))), 5).alias(f"{n}_p")
                for c, n in [("likes", "like"), ("shares", "share"), ("comments", "comment"), ("follows", "follow")]
            ],
        )
    )
    write_single_csv(probs, config.REPLAY_DIR / "videos.csv")

    print(json.dumps(split, indent=2))
    print(f"prep done in {time.time() - started:.0f}s")
    spark.stop()


if __name__ == "__main__":
    main()
