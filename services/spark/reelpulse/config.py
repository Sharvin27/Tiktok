"""Settings read from the environment, with defaults that match docker-compose.yml."""
import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
RAW_DIR = DATA_DIR / "raw" / "kuairec" / "data"
LAKE_DIR = DATA_DIR / "lake"          # Parquet written by prep
REPLAY_DIR = DATA_DIR / "replay"      # what the simulator replays
MODEL_ROOT = DATA_DIR / "models" / "abandonment"
CHECKPOINT_DIR = Path(os.environ.get("CHECKPOINT_DIR", str(DATA_DIR / "checkpoints")))

KAFKA_BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092")
EVENTS_TOPIC = os.environ.get("EVENTS_TOPIC", "reelpulse.events.v1")

CLICKHOUSE_HOST = os.environ.get("CLICKHOUSE_HOST", "clickhouse")
CLICKHOUSE_PORT = int(os.environ.get("CLICKHOUSE_PORT", "8123"))
CLICKHOUSE_USER = os.environ.get("CLICKHOUSE_USER", "reelpulse")
CLICKHOUSE_PASSWORD = os.environ.get("CLICKHOUSE_PASSWORD", "reelpulse")
CLICKHOUSE_DB = os.environ.get("CLICKHOUSE_DB", "reelpulse")

SPARK_MASTER = os.environ.get("SPARK_MASTER", "local[4]")
SPARK_DRIVER_MEMORY = os.environ.get("SPARK_DRIVER_MEMORY", "2g")
SPARK_SHUFFLE_PARTITIONS = os.environ.get("SPARK_SHUFFLE_PARTITIONS", "8")

MLFLOW_TRACKING_URI = os.environ.get("MLFLOW_TRACKING_URI", "")

# A view is an early abandonment when it ends in under 3 s of play AND before half the video.
# The second condition keeps very short clips (a 4 s clip watched for 2.5 s) from counting.
EARLY_EXIT_MS = 3000
EARLY_EXIT_FRACTION = 0.5
