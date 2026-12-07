FROM python:3.11-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 TZ=UTC
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY signals ./signals
COPY tests ./tests
RUN python -m pytest -q tests
USER nobody
CMD ["python", "-m", "signals.main"]
