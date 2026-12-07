import pytest
from pyspark.sql import SparkSession

from reelpulse.features import FEATURE_COLS, SMOOTH_M, assemble, build_feature_tables


@pytest.fixture(scope="module")
def spark():
    s = (SparkSession.builder.master("local[1]").appName("tests")
         .config("spark.sql.shuffle.partitions", "1").config("spark.ui.enabled", "false").getOrCreate())
    yield s
    s.stop()


@pytest.fixture(scope="module")
def tables(spark):
    # user 1 abandons 3 of 4 views; user 2 never abandons. All before cutoff 1000.
    history = spark.createDataFrame(
        [(1, 10, 1000, 10000, 0.1, 1, 100.0), (1, 10, 1000, 10000, 0.1, 1, 200.0),
         (1, 11, 1000, 10000, 0.1, 1, 900.0), (1, 11, 9000, 10000, 0.9, 0, 950.0),
         (2, 10, 9000, 10000, 0.9, 0, 300.0), (2, 11, 12000, 10000, 1.2, 0, 400.0)],
        "user_id int, video_id int, play_ms int, duration_ms int, watch_ratio double, label int, ts_s double",
    )
    videos = spark.createDataFrame([(10, 5, 0, 100), (11, 7, 0, 100)],
                                   "video_id int, category_id int, is_ad int, author_id long")
    users = spark.createDataFrame(
        [(1, 3, 10, 5, 2, 100, 0), (2, 2, 0, 0, 0, 50, 0), (3, 1, 0, 0, 0, 10, 0)],
        "user_id long, active_level int, follow_user_num long, fans_user_num long, friend_user_num long, "
        "register_days long, is_video_author long",
    )
    import datetime as dt
    # The cutoff (ts 1000) falls on 1970-01-01: that day's stats are not complete yet, so only
    # earlier days may count. The 1970-01-01 row would push the like rate to 1.0 if it leaked.
    daily = spark.createDataFrame(
        [(10, dt.date(1969, 12, 31), 100, 80, 40, 5, 1, 2), (10, dt.date(1970, 1, 1), 100, 80, 40, 80, 1, 2)],
        "video_id int, date date, show_cnt long, play_cnt long, complete_play_cnt long, like_cnt long, "
        "share_cnt long, comment_cnt long",
    )
    return build_feature_tables(history, videos, users, daily, cutoff_ts=1000.0)


def test_global_rate(tables):
    assert tables.globals["abandon_rate"] == pytest.approx(3 / 6)


def test_user_rate_is_smoothed_toward_global(tables):
    rows = {r.user_id: r for r in tables.user.collect()}
    p = 0.5
    assert rows[1].u_abandon_rate == pytest.approx((3 + p * SMOOTH_M) / (4 + SMOOTH_M))
    assert rows[2].u_abandon_rate == pytest.approx((0 + p * SMOOTH_M) / (2 + SMOOTH_M))
    assert rows[1].u_abandon_rate > rows[2].u_abandon_rate
    # A user with no history gets exactly the prior.
    assert rows[3].u_abandon_rate == pytest.approx(p)


def test_assemble_fills_every_feature(spark, tables):
    rows = spark.createDataFrame(
        [(1, 10, 10000), (99, 999, 45000)],  # known user/video, and an unseen pair
        "user_id int, video_id int, duration_ms int",
    )
    out = assemble(rows, tables).select(*FEATURE_COLS).collect()
    assert len(out) == 2
    for r in out:
        for c in FEATURE_COLS:
            assert r[c] is not None, c
    unseen = [r for r in out if r.v_duration_s == 45.0][0]
    assert unseen.category_id == -124
    assert unseen.duration_bucket == 3
    assert unseen.v_abandon_rate == pytest.approx(0.5)


def test_daily_rates_use_only_days_before_cutoff(tables):
    v = {r.video_id: r for r in tables.video.collect()}
    assert v[10].v_like_rate == pytest.approx(5 / 80)
    assert v[11].v_like_rate == 0.0
