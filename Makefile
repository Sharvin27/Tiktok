COMPOSE ?= docker compose
RATE ?= 5000

.PHONY: help data train recs up up-obs up-ml down clean logs ps load burst e2e bench test test-go test-py fmt

help:            ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*##/\t/'

data:            ## download KuaiRec (432 MB) and build the Parquet lake + replay files
	./scripts/get-data.sh
	$(COMPOSE) --profile jobs run --rm prep

train:           ## train the abandonment model (GBT + logistic baseline) and promote if better
	$(COMPOSE) --profile jobs run --rm trainer

recs:            ## train ALS recommendations and load them into ClickHouse
	$(COMPOSE) --profile jobs run --rm recs

up:              ## start the core stack; dashboard on http://localhost:3000
	$(COMPOSE) up -d --build
	@echo "dashboard http://localhost:3000   api docs http://localhost:8000/docs"

up-obs:          ## core stack + Prometheus (:9090) and Grafana (:3001)
	$(COMPOSE) --profile obs up -d --build

up-ml:           ## core stack + Airflow (:8080) and MLflow (:5000)
	$(COMPOSE) --profile ml up -d --build

down:            ## stop everything, keep data
	$(COMPOSE) --profile obs --profile ml down

clean:           ## stop everything and delete volumes (Kafka, ClickHouse, checkpoints)
	$(COMPOSE) --profile obs --profile ml down -v

logs:            ## follow logs of the hot path
	$(COMPOSE) logs -f --tail=50 collector stream signals api

ps:
	$(COMPOSE) ps

load:            ## set the simulator rate: make load RATE=10000
	curl -s -X POST "http://localhost:9091/rate?value=$(RATE)"

burst:           ## make a random video go viral for 90 s
	curl -s -X POST "http://localhost:9091/burst?views_per_sec=150&seconds=90"

e2e:             ## end-to-end smoke test against the running stack
	python3 scripts/e2e.py

bench:           ## load ramp; writes bench/results.md
	python3 scripts/bench.py --rates 1000,2500,5000,10000 --seconds 180

test: test-go test-py  ## unit tests in containers

test-go:
	docker run --rm -v "$(CURDIR)/services/collector:/src" -w /src golang:1.23-alpine go test ./...
	docker run --rm -v "$(CURDIR)/services/simulator:/src" -w /src golang:1.23-alpine go test ./...

test-py:
	$(COMPOSE) build signals api stream
	docker run --rm reelpulse/signals:dev python -m pytest -q tests
	docker run --rm reelpulse/api:dev python -m pytest -q tests
	docker run --rm reelpulse/spark:dev python -m pytest -q tests
