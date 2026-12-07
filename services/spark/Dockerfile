# One image for every Spark workload: data prep, training, recommendations and the
# streaming job. pyspark from pip ships Spark itself, so no separate Spark install.
FROM python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=UTC

RUN apt-get update \
 && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps curl tini \
 && rm -rf /var/lib/apt/lists/* \
 && ln -s "$(dirname "$(dirname "$(readlink -f "$(command -v java)")")")" /opt/java

# The JDK path differs between amd64 and arm64; /opt/java works on both.
ENV JAVA_HOME=/opt/java

COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

# Kafka source for Structured Streaming. Fetched at build time so containers start offline.
RUN set -eux; \
    jars="$(python -c 'import os, pyspark; print(os.path.join(os.path.dirname(pyspark.__file__), "jars"))')"; \
    cd "$jars"; \
    for u in \
      https://repo1.maven.org/maven2/org/apache/spark/spark-sql-kafka-0-10_2.12/3.5.3/spark-sql-kafka-0-10_2.12-3.5.3.jar \
      https://repo1.maven.org/maven2/org/apache/spark/spark-token-provider-kafka-0-10_2.12/3.5.3/spark-token-provider-kafka-0-10_2.12-3.5.3.jar \
      https://repo1.maven.org/maven2/org/apache/kafka/kafka-clients/3.4.1/kafka-clients-3.4.1.jar \
      https://repo1.maven.org/maven2/org/apache/commons/commons-pool2/2.11.1/commons-pool2-2.11.1.jar ; \
    do curl -fsSLO "$u"; done

WORKDIR /app
COPY reelpulse /app/reelpulse
COPY tests /app/tests

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "reelpulse.stream"]
