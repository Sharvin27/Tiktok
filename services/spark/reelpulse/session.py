from pyspark.sql import SparkSession

from . import config


def spark_session(app: str, driver_memory: str | None = None, extra: dict[str, str] | None = None) -> SparkSession:
    """Local-mode Spark tuned for one machine. UTC everywhere so event times never shift."""
    builder = (
        SparkSession.builder.appName(app)
        .master(config.SPARK_MASTER)
        .config("spark.driver.memory", driver_memory or config.SPARK_DRIVER_MEMORY)
        .config("spark.sql.shuffle.partitions", config.SPARK_SHUFFLE_PARTITIONS)
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.driver.extraJavaOptions", "-Duser.timezone=UTC")
        .config("spark.sql.execution.arrow.pyspark.enabled", "true")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.sql.adaptive.enabled", "true")
    )
    for k, v in (extra or {}).items():
        builder = builder.config(k, v)
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark
