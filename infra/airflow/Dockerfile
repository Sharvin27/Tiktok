# Airflow with a separate virtualenv for the ReelPulse Spark jobs, so their dependencies
# (pyspark, mlflow-skinny, clickhouse-connect) never fight with Airflow's own pins.
FROM apache/airflow:2.10.4-python3.11

USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
 && rm -rf /var/lib/apt/lists/* \
 && ln -s "$(dirname "$(dirname "$(readlink -f "$(command -v java)")")")" /opt/java \
 && python -m venv /opt/rp && chown -R airflow:root /opt/rp
ENV JAVA_HOME=/opt/java

USER airflow
COPY services/spark/requirements.txt /tmp/rp-requirements.txt
RUN /opt/rp/bin/pip install --no-cache-dir -r /tmp/rp-requirements.txt
COPY --chown=airflow:root services/spark/reelpulse /opt/reelpulse/reelpulse
COPY --chown=airflow:root infra/airflow/entrypoint.sh /opt/reelpulse/entrypoint.sh

ENTRYPOINT ["/usr/bin/dumb-init", "--", "bash", "/opt/reelpulse/entrypoint.sh"]
