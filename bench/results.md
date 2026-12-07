# Load test results

Run 2026-12-07 06:27 UTC on `Windows-10-10.0.26100-SP0` (8 logical CPUs), 120 s per step after a 30 s warm-up. All services on one Docker host.

**Highest sustained rate: 4,952 events/s** (297,120 events a minute).

| Offered (events/s) | Sent | Written | Ingest p50 | Ingest p95 | Ingest p99 | Views/s | Scored/s | Scoring p50 | Scoring p95 | Sustained |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 2,500 | 2,487 | 2,487 | 347 ms | 782 ms | 1,326 ms | 1,219 | 1,213 | 1,993 ms | 4,310 ms | yes |
| 5,000 | 4,955 | 4,952 | 351 ms | 700 ms | 1,185 ms | 2,438 | 2,334 | 2,027 ms | 3,986 ms | yes |
| 7,500 | 7,443 | 7,436 | 502 ms | 4,139 ms | 5,450 ms | 3,651 | 3,676 | 5,270 ms | 14,697 ms | no |
| 10,000 | 9,941 | 9,919 | 440 ms | 2,351 ms | 4,354 ms | 4,884 | 4,657 | 3,654 ms | 9,263 ms | no |
| 15,000 | 14,902 | 14,632 | 623 ms | 2,485 ms | 4,746 ms | 7,221 | 7,013 | 15,744 ms | 28,541 ms | no |

- **Ingest** = `ingested_at - ts` on `events`: from the moment the simulator creates an event to the moment its row is queryable in ClickHouse (HTTP batch, collector, Kafka acks=all, ClickHouse Kafka engine).
- **Scoring** = `ingested_at - ts` on `view_predictions`: from view start to the model's risk score being queryable (Kafka, Spark micro-batch, feature joins, MLlib GBT, ClickHouse insert).
- Events/s counts every event type; a view is about 2.05 events (start, end, sometimes a like or share).
