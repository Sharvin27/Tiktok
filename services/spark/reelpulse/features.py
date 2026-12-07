"""Point-in-time features for the early-abandonment model.

The trainer and the streaming job both use this module, so a feature is computed one way only.
Every feature is known when a view starts: history aggregates come from views strictly before
the period being scored, and the video length arrives on the event itself.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

# Bayesian smoothing weight: a user or video with few views is pulled toward the global rate.
SMOOTH_M = 20.0
# Watch ratio counts loops (2.0 = watched twice); cap it so a few loopers don't dominate means.
WATCH_RATIO_CAP = 3.0

USER_COLS = [
    "u_views_log", "u_abandon_rate", "u_watch_ratio", "u_play_log", "u_recent_abandon_rate",
    "u_recent_views_log", "u_active_level", "u_register_days", "u_follow_log", "u_fans_log",
    "u_friend_log", "u_is_author",
]
VIDEO_COLS = [
    "v_views_log", "v_abandon_rate", "v_watch_ratio", "v_impr_log", "v_play_rate", "v_like_rate",
    "v_share_rate", "v_complete_rate", "v_comment_rate", "v_is_ad", "a_abandon_rate", "a_views_log",
]
UC_COLS = ["uc_views_log", "uc_abandon_rate", "uc_watch_ratio"]
UD_COLS = ["ud_views_log", "ud_abandon_rate"]
FEATURE_COLS = ["v_duration_s", "duration_bucket", "category_id", *USER_COLS, *VIDEO_COLS, *UC_COLS, *UD_COLS]

UNKNOWN_CATEGORY = -124
# "Recent" user behaviour = the last 3 days of history before the cutoff.
RECENT_DAYS = 3


def duration_bucket(col: str = "duration_ms"):
    """0: under 7 s, 1: 7-12 s, 2: 12-30 s, 3: 30 s and longer."""
    d = F.col(col)
    return F.when(d < 7000, 0).when(d < 12000, 1).when(d < 30000, 2).otherwise(3)


@dataclass
class FeatureTables:
    user: DataFrame
    video: DataFrame
    uc: DataFrame
    ud: DataFrame
    globals: dict

    def tables(self) -> dict[str, DataFrame]:
        return {"user": self.user, "video": self.video, "uc": self.uc, "ud": self.ud}

    def save(self, root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        for name, df in self.tables().items():
            df.write.mode("overwrite").parquet(str(root / name))
        (root / "globals.json").write_text(json.dumps(self.globals, indent=2))

    @staticmethod
    def load(spark: SparkSession, root: Path) -> "FeatureTables":
        read = lambda name: spark.read.parquet(str(root / name))  # noqa: E731
        return FeatureTables(
            user=read("user"), video=read("video"), uc=read("uc"), ud=read("ud"),
            globals=json.loads((root / "globals.json").read_text()),
        )


def _smooth(hits, n, prior: float):
    return (F.coalesce(hits, F.lit(0.0)) + F.lit(prior * SMOOTH_M)) / (F.coalesce(n, F.lit(0.0)) + F.lit(SMOOTH_M))


def _rate(num: str, den: str):
    return F.coalesce(F.col(num) / F.when(F.col(den) > 0, F.col(den)), F.lit(0.0))


def build_feature_tables(
    history: DataFrame, videos: DataFrame, users: DataFrame, daily: DataFrame, cutoff_ts: float
) -> FeatureTables:
    """Aggregate `history` (views before `cutoff_ts`, epoch seconds) into lookup tables."""
    wr = F.least(F.col("watch_ratio"), F.lit(WATCH_RATIO_CAP))
    g = history.agg(F.avg("label").alias("p"), F.avg(wr).alias("w")).first()
    p_ab, p_wr = float(g["p"]), float(g["w"])

    play_log = F.log1p(F.col("play_ms").cast("double"))
    p_play = float(history.agg(F.avg(play_log)).first()[0])
    u = history.groupBy("user_id").agg(
        F.count("*").alias("n"), F.sum("label").alias("ab"), F.sum(wr).alias("wr"), F.sum(play_log).alias("pl")
    )
    recent = (
        history.where(F.col("ts_s") >= F.lit(cutoff_ts - RECENT_DAYS * 86400))
        .groupBy("user_id")
        .agg(F.count("*").alias("rn"), F.sum("label").alias("rab"))
    )
    user = users.join(u, "user_id", "left").join(recent, "user_id", "left").select(
        "user_id",
        F.log1p(F.coalesce(F.col("n"), F.lit(0))).alias("u_views_log"),
        _smooth(F.col("ab"), F.col("n"), p_ab).alias("u_abandon_rate"),
        _smooth(F.col("wr"), F.col("n"), p_wr).alias("u_watch_ratio"),
        _smooth(F.col("pl"), F.col("n"), p_play).alias("u_play_log"),
        _smooth(F.col("rab"), F.col("rn"), p_ab).alias("u_recent_abandon_rate"),
        F.log1p(F.coalesce(F.col("rn"), F.lit(0))).alias("u_recent_views_log"),
        F.col("active_level").cast("double").alias("u_active_level"),
        F.col("register_days").cast("double").alias("u_register_days"),
        F.log1p(F.col("follow_user_num")).alias("u_follow_log"),
        F.log1p(F.col("fans_user_num")).alias("u_fans_log"),
        F.log1p(F.col("friend_user_num")).alias("u_friend_log"),
        F.col("is_video_author").cast("double").alias("u_is_author"),
    )

    v = history.groupBy("video_id").agg(
        F.count("*").alias("n"), F.sum("label").alias("ab"), F.sum(wr).alias("wr")
    )
    cutoff_date = F.to_date(F.from_unixtime(F.lit(cutoff_ts)))
    d = (
        daily.where(F.col("date") < cutoff_date)
        .groupBy("video_id")
        .agg(
            F.countDistinct("date").alias("days"),
            F.sum("show_cnt").alias("shows"), F.sum("play_cnt").alias("plays"),
            F.sum("complete_play_cnt").alias("completes"), F.sum("like_cnt").alias("likes"),
            F.sum("share_cnt").alias("shares"), F.sum("comment_cnt").alias("comments"),
        )
    )
    a = (
        history.join(videos.select("video_id", "author_id"), "video_id")
        .groupBy("author_id")
        .agg(F.count("*").alias("an"), F.sum("label").alias("aab"))
    )
    video = (
        videos.select("video_id", "category_id", "is_ad", "author_id")
        .join(v, "video_id", "left")
        .join(d, "video_id", "left")
        .join(a, "author_id", "left")
        .select(
            "video_id",
            F.col("category_id").cast("int").alias("category_id"),
            F.log1p(F.coalesce(F.col("n"), F.lit(0))).alias("v_views_log"),
            _smooth(F.col("ab"), F.col("n"), p_ab).alias("v_abandon_rate"),
            _smooth(F.col("wr"), F.col("n"), p_wr).alias("v_watch_ratio"),
            F.log1p(F.coalesce(F.col("shows") / F.col("days"), F.lit(0.0))).alias("v_impr_log"),
            _rate("plays", "shows").alias("v_play_rate"),
            _rate("likes", "plays").alias("v_like_rate"),
            _rate("shares", "plays").alias("v_share_rate"),
            _rate("completes", "plays").alias("v_complete_rate"),
            _rate("comments", "plays").alias("v_comment_rate"),
            F.col("is_ad").cast("double").alias("v_is_ad"),
            _smooth(F.col("aab"), F.col("an"), p_ab).alias("a_abandon_rate"),
            F.log1p(F.coalesce(F.col("an"), F.lit(0))).alias("a_views_log"),
        )
    )

    uc = (
        history.join(videos.select("video_id", "category_id"), "video_id")
        .groupBy("user_id", "category_id")
        .agg(F.count("*").alias("n"), F.sum("label").alias("ab"), F.sum(wr).alias("wr"))
        .select(
            "user_id",
            F.col("category_id").cast("int").alias("category_id"),
            F.log1p(F.col("n")).alias("uc_views_log"),
            _smooth(F.col("ab"), F.col("n"), p_ab).alias("uc_abandon_rate"),
            _smooth(F.col("wr"), F.col("n"), p_wr).alias("uc_watch_ratio"),
        )
    )

    ud = (
        history.withColumn("duration_bucket", duration_bucket())
        .groupBy("user_id", "duration_bucket")
        .agg(F.count("*").alias("n"), F.sum("label").alias("ab"))
        .select(
            "user_id", "duration_bucket",
            F.log1p(F.col("n")).alias("ud_views_log"),
            _smooth(F.col("ab"), F.col("n"), p_ab).alias("ud_abandon_rate"),
        )
    )
    globals_ = {"abandon_rate": p_ab, "watch_ratio": p_wr, "play_log": p_play, "cutoff_ts": cutoff_ts}
    return FeatureTables(user=user, video=video, uc=uc, ud=ud, globals=globals_)


def defaults(globals_: dict) -> dict:
    """Values for users, videos or user-category pairs never seen in history."""
    p_ab, p_wr = globals_["abandon_rate"], globals_["watch_ratio"]
    out = {c: 0.0 for c in FEATURE_COLS}
    out.update({
        "u_abandon_rate": p_ab, "v_abandon_rate": p_ab, "uc_abandon_rate": p_ab,
        "u_recent_abandon_rate": p_ab, "a_abandon_rate": p_ab, "ud_abandon_rate": p_ab,
        "u_watch_ratio": p_wr, "v_watch_ratio": p_wr, "uc_watch_ratio": p_wr,
        "u_play_log": globals_.get("play_log", 8.5),
    })
    out.pop("category_id")
    out.pop("duration_bucket")
    return out


def assemble(df: DataFrame, ft: FeatureTables) -> DataFrame:
    """Attach features to rows that have user_id, video_id and duration_ms."""
    out = (
        df.withColumn("duration_bucket", duration_bucket())
        .join(F.broadcast(ft.video), "video_id", "left")
        .withColumn("category_id", F.coalesce(F.col("category_id"), F.lit(UNKNOWN_CATEGORY)))
        .join(F.broadcast(ft.user), "user_id", "left")
        .join(F.broadcast(ft.uc), ["user_id", "category_id"], "left")
        .join(F.broadcast(ft.ud), ["user_id", "duration_bucket"], "left")
        .withColumn("v_duration_s", F.col("duration_ms").cast("double") / 1000.0)
    )
    return out.fillna(defaults(ft.globals))
