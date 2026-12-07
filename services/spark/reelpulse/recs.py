"""Collaborative-filtering recommendations with Spark MLlib ALS.

Every KuaiRec row is an exposure, so implicit-feedback ALS would only learn what users were
shown. Watch ratio is mostly a property of the video (short clips loop), so a plain ALS on it
recommends the same few dozen videos to everyone. This is a biased matrix factorization instead:
smoothed global, video and user effects are removed, ALS (explicit) learns what is left, the
personal taste, and videos are ranked by video effect + personal residual. Precision@20 is measured on the small matrix, which is almost
fully observed and shares no interactions with the big one, against three baselines: random
(the liked rate), most-viewed, and highest average watch ratio. Writes each user's top 20 to
ClickHouse `user_recs`.

Run:  python -m reelpulse.recs
"""
from __future__ import annotations

import json
import os
import time

from pyspark.ml.recommendation import ALS
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from . import config, sink
from .session import spark_session

K = 20
# KuaiRec's own convention: a watch ratio of 2 or more means the user liked the video.
LIKED_RATIO = 2.0
SMOOTH = 20  # pseudo-views pulling a video's or user's effect toward zero


def precision_at_k(top: DataFrame, truth: DataFrame) -> float:
    hits = top.join(truth, ["user_id", "video_id"], "left").groupBy("user_id").agg(
        (F.sum(F.col("liked").isNotNull().cast("int")) / F.lit(K)).alias("p")
    )
    return float(hits.agg(F.avg("p")).first()[0])


def main() -> None:
    started = time.time()
    spark = spark_session("reelpulse-recs", driver_memory=os.environ.get("TRAIN_DRIVER_MEMORY", "6g"))
    big = spark.read.parquet(str(config.LAKE_DIR / "views"))
    small = spark.read.parquet(str(config.LAKE_DIR / "views_small"))

    ratings = (
        big.groupBy("user_id", "video_id")
        .agg(F.max(F.least(F.col("watch_ratio"), F.lit(5.0))).alias("rating"))
        .cache()
    )
    g = float(ratings.agg(F.avg("rating")).first()[0])
    item_bias = ratings.groupBy("video_id").agg(
        ((F.sum("rating") + F.lit(g * SMOOTH)) / (F.count("*") + SMOOTH) - g).alias("b_i")).cache()
    r1 = ratings.join(item_bias, "video_id").withColumn("r1", F.col("rating") - g - F.col("b_i"))
    user_bias = r1.groupBy("user_id").agg((F.sum("r1") / (F.count("*") + SMOOTH)).alias("b_u"))
    resid = (r1.join(user_bias, "user_id")
             .select("user_id", "video_id", (F.col("r1") - F.col("b_u")).alias("resid")).cache())
    als = ALS(
        userCol="user_id", itemCol="video_id", ratingCol="resid", implicitPrefs=False,
        rank=32, maxIter=12, regParam=0.1, coldStartStrategy="drop", seed=7,
    )
    t0 = time.time()
    model = als.fit(resid)
    fit_secs = time.time() - t0

    def ranked(pairs: DataFrame) -> DataFrame:
        """Top K per user by video effect + personal residual (the user effect does not change order)."""
        w = Window.partitionBy("user_id").orderBy(F.col("score").desc())
        return (
            model.transform(pairs).where(F.col("prediction").isNotNull())
            .join(item_bias, "video_id")
            .withColumn("score", F.col("b_i") + F.col("prediction"))
            .withColumn("r", F.row_number().over(w)).where(F.col("r") <= K)
        )

    # Evaluation on the small matrix: rank only its 3,327 videos for its 1,411 users.
    truth = small.where(F.col("watch_ratio") >= LIKED_RATIO).select("user_id", "video_id", F.lit(1).alias("liked"))
    users = small.select("user_id").distinct()
    items = small.select("video_id").distinct()
    als_top = ranked(users.crossJoin(items)).select("user_id", "video_id").cache()
    def top_items(score) -> DataFrame:
        return (ratings.join(items, "video_id").groupBy("video_id").agg(score.alias("s"))
                .orderBy(F.col("s").desc()).limit(K).select("video_id"))

    most_viewed = users.crossJoin(top_items(F.count("*")))
    best_ratio = users.crossJoin(top_items(F.avg("rating")))
    metrics = {
        "precision_at_20": round(precision_at_k(als_top, truth), 4),
        "popular_baseline_precision_at_20": round(precision_at_k(most_viewed, truth), 4),
        "best_watch_ratio_baseline_precision_at_20": round(precision_at_k(best_ratio, truth), 4),
        "distinct_videos_recommended_small": als_top.select("video_id").distinct().count(),
        "liked_rate_in_small_matrix": round(float(small.agg(F.avg((F.col("watch_ratio") >= LIKED_RATIO).cast("int"))).first()[0]), 4),
        "fit_seconds": round(fit_secs),
        "rank": 32,
        "mode": "biased MF: video + user effects, ALS on residuals; watch ratio capped at 5",
        "ratings": ratings.count(),
    }

    version = time.strftime("als-%Y%m%d-%H%M%S", time.gmtime())
    out = config.DATA_DIR / "models" / "recs" / version
    out.mkdir(parents=True, exist_ok=True)

    # Serving: every user against the 1,000 best videos by video effect (about a tenth of the
    # catalog), re-ranked per user by the personal residual.
    pool = item_bias.orderBy(F.col("b_i").desc()).limit(1000).select("video_id")
    all_users = ratings.select("user_id").distinct()
    recs = (
        ranked(all_users.crossJoin(pool))
        .select("user_id", F.col("r").alias("rank"), "video_id", F.col("score").cast("float").alias("score"))
        .toPandas()
    )
    metrics["distinct_videos_recommended_all_users"] = int(recs["video_id"].nunique())
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2))
    recs["model_version"] = version
    try:
        ch = sink.client()
        ch.insert_df("user_recs", recs)
        print(f"wrote {len(recs):,} recommendations to ClickHouse")
    except Exception as exc:  # the stack may be down when this runs; keep the file copy
        print(f"ClickHouse not reachable ({exc}); recommendations kept as Parquet only")
    recs.to_parquet(out / "user_recs.parquet", index=False)

    print(json.dumps(metrics, indent=2))
    print(f"recs {version} done in {time.time() - started:.0f}s")
    spark.stop()


if __name__ == "__main__":
    main()
