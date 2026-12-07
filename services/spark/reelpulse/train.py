"""Train the early-abandonment model (Spark MLlib) and promote it if it beats the live one.

Run:  python -m reelpulse.train [--sample 0.4] [--iters 60] [--depth 6] [--force]

Time split (from prep): period 1 builds training features, period 2 trains (its last 10% picks
the decision threshold), period 3 tests with features from periods 1 and 2. Nothing from a
period leaks into the features used to score it.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np
from pyspark.ml import Pipeline
from pyspark.ml.classification import GBTClassifier, LogisticRegression
from pyspark.ml.evaluation import BinaryClassificationEvaluator
from pyspark.ml.feature import StandardScaler, VectorAssembler
from pyspark.ml.functions import vector_to_array
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from . import config
from .features import FEATURE_COLS, assemble, build_feature_tables
from .session import spark_session


def p_abandon(df: DataFrame) -> DataFrame:
    return df.withColumn("p", vector_to_array("probability")[1])


def evaluate(scored: DataFrame, threshold: float) -> dict:
    roc = BinaryClassificationEvaluator(labelCol="label", rawPredictionCol="probability", metricName="areaUnderROC")
    pr = BinaryClassificationEvaluator(labelCol="label", rawPredictionCol="probability", metricName="areaUnderPR")
    s = p_abandon(scored)
    agg = s.agg(
        F.count("*").alias("n"),
        F.sum("label").alias("pos"),
        F.sum(((F.col("p") >= 0.5) == (F.col("label") == 1)).cast("int")).alias("correct_05"),
        F.sum(((F.col("p") >= threshold) == (F.col("label") == 1)).cast("int")).alias("correct_t"),
        F.sum(((F.col("p") >= threshold) & (F.col("label") == 1)).cast("int")).alias("tp"),
        F.sum(((F.col("p") >= threshold) & (F.col("label") == 0)).cast("int")).alias("fp"),
        F.sum(((F.col("p") < threshold) & (F.col("label") == 1)).cast("int")).alias("fn"),
    ).first()
    n, pos = agg["n"], agg["pos"]
    precision = agg["tp"] / max(agg["tp"] + agg["fp"], 1)
    recall = agg["tp"] / max(agg["tp"] + agg["fn"], 1)
    return {
        "rows": n,
        "positive_rate": round(pos / n, 4),
        "roc_auc": round(roc.evaluate(scored), 4),
        "pr_auc": round(pr.evaluate(scored), 4),
        "accuracy_at_0_5": round(agg["correct_05"] / n, 4),
        "accuracy_at_threshold": round(agg["correct_t"] / n, 4),
        "majority_class_accuracy": round(1 - pos / n, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(2 * precision * recall / max(precision + recall, 1e-9), 4),
        "threshold": round(threshold, 4),
    }


def best_f1_threshold(scored: DataFrame) -> float:
    pdf = p_abandon(scored).select("p", "label").toPandas()
    p, y = pdf["p"].to_numpy(), pdf["label"].to_numpy()
    best_t, best_f1 = 0.5, -1.0
    for t in np.linspace(0.05, 0.95, 91):
        pred = p >= t
        tp = float(np.sum(pred & (y == 1)))
        prec = tp / max(pred.sum(), 1)
        rec = tp / max((y == 1).sum(), 1)
        f1 = 2 * prec * rec / max(prec + rec, 1e-9)
        if f1 > best_f1:
            best_t, best_f1 = float(t), f1
    return best_t


def current_pointer() -> dict | None:
    path = config.MODEL_ROOT / "current.json"
    return json.loads(path.read_text()) if path.exists() else None


def promote(version: str, metrics: dict) -> None:
    pointer = {
        "version": version,
        "model_type": metrics["model_type"],
        "path": str(config.MODEL_ROOT / version),
        "roc_auc": metrics["test"]["roc_auc"],
        "threshold": metrics["test"]["threshold"],
        "promoted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    tmp = config.MODEL_ROOT / "current.json.tmp"
    tmp.write_text(json.dumps(pointer, indent=2))
    os.replace(tmp, config.MODEL_ROOT / "current.json")  # atomic: the stream never reads half a file


def log_mlflow(version: str, params: dict, metrics: dict, model_dir: Path) -> None:
    if not config.MLFLOW_TRACKING_URI:
        return
    try:
        import mlflow

        mlflow.set_tracking_uri(config.MLFLOW_TRACKING_URI)
        mlflow.set_experiment("reelpulse-abandonment")
        with mlflow.start_run(run_name=version):
            mlflow.log_params(params)
            for split in ("valid", "test"):
                for k, v in metrics[split].items():
                    if isinstance(v, (int, float)):
                        mlflow.log_metric(f"{split}_{k}", v)
            mlflow.log_metric("baseline_lr_test_roc_auc", metrics["baseline_lr"]["roc_auc"])
            mlflow.log_artifact(str(model_dir / "metrics.json"))
            mlflow.log_artifacts(str(model_dir / "model"), artifact_path="spark-model")
            mlflow.set_tag("promoted", str(metrics["promoted"]))
        print(f"logged run {version} to MLflow at {config.MLFLOW_TRACKING_URI}")
    except Exception as exc:  # tracking must never fail a training run
        print(f"MLflow logging skipped: {exc}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=float, default=float(os.environ.get("TRAIN_SAMPLE", "0.4")))
    ap.add_argument("--iters", type=int, default=60)
    ap.add_argument("--depth", type=int, default=6)
    ap.add_argument("--force", action="store_true", help="promote even if it does not beat the live model")
    ap.add_argument("--no-promote", action="store_true")
    args = ap.parse_args()

    started = time.time()
    spark = spark_session("reelpulse-train", driver_memory=os.environ.get("TRAIN_DRIVER_MEMORY", "5g"))
    lake = config.LAKE_DIR
    split = json.loads((lake / "split.json").read_text())
    views = spark.read.parquet(str(lake / "views"))
    videos = spark.read.parquet(str(lake / "videos"))
    users = spark.read.parquet(str(lake / "users"))
    daily = spark.read.parquet(str(lake / "video_daily"))

    p1 = views.where("period = 1")
    p2 = views.where("period = 2")
    p3 = views.where("period = 3")

    ft_train = build_feature_tables(p1, videos, users, daily, split["cut_1"])
    ft_serve = build_feature_tables(p1.unionByName(p2), videos, users, daily, split["cut_2"])

    p2s = p2.sample(fraction=args.sample, seed=7)
    v_cut = p2s.approxQuantile("ts_s", [0.9], 0.001)[0]
    rows = assemble(p2s, ft_train).select("ts_s", "label", *FEATURE_COLS).cache()
    train = rows.where(F.col("ts_s") < v_cut).cache()
    valid = rows.where(F.col("ts_s") >= v_cut)
    test = assemble(p3, ft_serve).select("label", *FEATURE_COLS)
    n_train = train.count()
    print(f"train rows {n_train:,}  (sample {args.sample} of period 2)")

    # Two candidates from the same features. The one with the better validation ROC-AUC is
    # served; the test period is only used to report and to compare against the live model.
    candidates = {
        "gbt": Pipeline(stages=[
            VectorAssembler(inputCols=FEATURE_COLS, outputCol="features", handleInvalid="keep"),
            GBTClassifier(labelCol="label", featuresCol="features", maxIter=args.iters, maxDepth=args.depth,
                          stepSize=0.1, subsamplingRate=0.8, maxBins=64, seed=7),
        ]),
        "logistic_regression": Pipeline(stages=[
            VectorAssembler(inputCols=FEATURE_COLS, outputCol="raw", handleInvalid="keep"),
            StandardScaler(inputCol="raw", outputCol="features", withMean=True, withStd=True),
            LogisticRegression(labelCol="label", featuresCol="features", maxIter=100, regParam=1e-4),
        ]),
    }
    roc = BinaryClassificationEvaluator(labelCol="label", rawPredictionCol="probability", metricName="areaUnderROC")
    fitted, report = {}, {}
    for name, pipe in candidates.items():
        t0 = time.time()
        fitted[name] = pipe.fit(train)
        secs = time.time() - t0
        valid_scored = fitted[name].transform(valid).cache()
        threshold = best_f1_threshold(valid_scored)
        report[name] = {
            "train_seconds": round(secs),
            "valid_roc_auc": round(roc.evaluate(valid_scored), 4),
            "threshold": threshold,
            "valid": evaluate(valid_scored, threshold),
            "test": evaluate(fitted[name].transform(test), threshold),
        }
        valid_scored.unpersist()
        print(f"{name}: trained in {secs:.0f}s, valid AUC {report[name]['valid_roc_auc']}, "
              f"test AUC {report[name]['test']['roc_auc']}")

    chosen = max(report, key=lambda n: report[n]["valid_roc_auc"])
    model = fitted[chosen]
    metrics = {
        "model_type": chosen,
        "valid": report[chosen]["valid"],
        "test": report[chosen]["test"],
        "candidates": {n: {k: r[k] for k in ("train_seconds", "valid_roc_auc", "test")} for n, r in report.items()},
        "baseline_lr": report["logistic_regression"]["test"],
        "train_rows": n_train,
        "train_seconds": {n: r["train_seconds"] for n, r in report.items()},
        "label": f"play < {config.EARLY_EXIT_MS} ms and < {config.EARLY_EXIT_FRACTION:.0%} of the video",
        "split": split,
    }
    gbt_imp = fitted["gbt"].stages[-1].featureImportances.toArray().tolist()
    metrics["gbt_feature_importance"] = dict(
        sorted(zip(FEATURE_COLS, [round(x, 4) for x in gbt_imp], strict=True), key=lambda kv: -kv[1])
    )
    # Logistic weights on standardized inputs are comparable; share of total |weight|.
    coefs = [abs(x) for x in fitted["logistic_regression"].stages[-1].coefficients.toArray().tolist()]
    total = sum(coefs) or 1.0
    metrics["lr_feature_weight"] = dict(
        sorted(zip(FEATURE_COLS, [round(c / total, 4) for c in coefs], strict=True), key=lambda kv: -kv[1])
    )
    metrics["feature_importance"] = (
        metrics["gbt_feature_importance"] if chosen == "gbt" else metrics["lr_feature_weight"]
    )

    version = time.strftime("v%Y%m%d-%H%M%S", time.gmtime())
    out = config.MODEL_ROOT / version
    model.write().overwrite().save(str(out / "model"))
    ft_serve.save(out / "features")

    live = current_pointer()
    beats = live is None or metrics["test"]["roc_auc"] > live["roc_auc"]
    should_promote = not args.no_promote and (args.force or beats)
    metrics["promoted"] = should_promote
    metrics["previous_version"] = live["version"] if live else None
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2))
    if should_promote:
        promote(version, metrics)

    params = {"sample": args.sample, "gbt_max_iter": args.iters, "gbt_max_depth": args.depth,
              "features": len(FEATURE_COLS), "train_rows": n_train, "chosen": chosen}
    log_mlflow(version, params, metrics, out)

    print(json.dumps({k: metrics[k] for k in ("model_type", "test", "candidates", "promoted")}, indent=2))
    print(json.dumps(metrics["feature_importance"], indent=2))
    print(f"model {version} written to {out}  ({time.time() - started:.0f}s total)")
    spark.stop()


if __name__ == "__main__":
    main()
