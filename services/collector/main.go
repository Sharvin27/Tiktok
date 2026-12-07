// Collector: accepts batches of viewing events over HTTP, validates them, and writes them to
// Kafka keyed by video_id. It answers 202 only after Kafka has acknowledged every good event
// (acks=all, idempotent producer), so an accepted event is never lost.
package main

import (
	"compress/gzip"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/prometheus/client_golang/prometheus"
	"github.com/prometheus/client_golang/prometheus/promauto"
	"github.com/prometheus/client_golang/prometheus/promhttp"
	"github.com/twmb/franz-go/pkg/kgo"
)

const (
	maxBatch    = 500
	maxBodySize = 4 << 20 // 4 MiB after decompression
)

var (
	eventsTotal = promauto.NewCounterVec(prometheus.CounterOpts{
		Name: "collector_events_total", Help: "Events received, by result.",
	}, []string{"result"})
	requestSeconds = promauto.NewHistogramVec(prometheus.HistogramOpts{
		Name:    "collector_request_seconds",
		Help:    "Time to validate a batch and get Kafka acks, by HTTP status.",
		Buckets: []float64{.001, .0025, .005, .01, .025, .05, .1, .25, .5, 1, 2.5},
	}, []string{"status"})
	batchSize = promauto.NewHistogram(prometheus.HistogramOpts{
		Name: "collector_batch_size", Help: "Events per request.",
		Buckets: []float64{1, 10, 50, 100, 200, 300, 400, 500},
	})
	produceErrors = promauto.NewCounter(prometheus.CounterOpts{
		Name: "collector_produce_errors_total", Help: "Records Kafka failed to acknowledge.",
	})
)

type server struct {
	kafka    *kgo.Client
	topic    string
	dlqTopic string
	apiKeys  map[string]bool
	log      *slog.Logger
}

type rejection struct {
	Index  int    `json:"index"`
	Reason string `json:"reason"`
}

type response struct {
	Accepted int         `json:"accepted"`
	Rejected int         `json:"rejected"`
	Errors   []rejection `json:"errors,omitempty"`
}

func (s *server) handleEvents(w http.ResponseWriter, r *http.Request) {
	start := time.Now()
	status := http.StatusAccepted
	defer func() { requestSeconds.WithLabelValues(strconv.Itoa(status)).Observe(time.Since(start).Seconds()) }()

	fail := func(code int, msg string) {
		status = code
		http.Error(w, msg, code)
	}
	if r.Method != http.MethodPost {
		fail(http.StatusMethodNotAllowed, "POST only")
		return
	}
	if !s.apiKeys[r.Header.Get("X-API-Key")] {
		fail(http.StatusUnauthorized, "missing or wrong X-API-Key")
		return
	}

	var body io.Reader = r.Body
	if strings.EqualFold(r.Header.Get("Content-Encoding"), "gzip") {
		gz, err := gzip.NewReader(r.Body)
		if err != nil {
			fail(http.StatusBadRequest, "bad gzip body")
			return
		}
		defer gz.Close()
		body = gz
	}
	raw, err := io.ReadAll(io.LimitReader(body, maxBodySize+1))
	if err != nil || len(raw) > maxBodySize {
		fail(http.StatusRequestEntityTooLarge, "body larger than 4 MiB")
		return
	}

	var items []json.RawMessage
	if err := json.Unmarshal(raw, &items); err != nil {
		fail(http.StatusBadRequest, "body must be a JSON array of events")
		return
	}
	if len(items) == 0 || len(items) > maxBatch {
		fail(http.StatusBadRequest, "send between 1 and 500 events per request")
		return
	}
	batchSize.Observe(float64(len(items)))

	now := time.Now()
	good := make([]*kgo.Record, 0, len(items))
	bad := make([]*kgo.Record, 0)
	resp := response{}
	for i, item := range items {
		var e Event
		reason := ""
		if err := json.Unmarshal(item, &e); err != nil {
			reason = "not a valid event object"
		} else {
			reason = e.Validate(now)
		}
		if reason != "" {
			resp.Rejected++
			if len(resp.Errors) < 10 {
				resp.Errors = append(resp.Errors, rejection{Index: i, Reason: reason})
			}
			dead, _ := json.Marshal(map[string]any{"reason": reason, "payload": item, "received_at": now.UnixMilli()})
			bad = append(bad, &kgo.Record{Topic: s.dlqTopic, Value: dead})
			continue
		}
		e.ReceivedAt = now.UnixMilli()
		value, _ := json.Marshal(&e)
		good = append(good, &kgo.Record{
			Topic: s.topic,
			Key:   []byte(strconv.FormatInt(e.VideoID, 10)),
			Value: value,
		})
	}

	ctx, cancel := context.WithTimeout(r.Context(), 10*time.Second)
	defer cancel()
	if len(good) > 0 {
		if err := s.kafka.ProduceSync(ctx, good...).FirstErr(); err != nil {
			produceErrors.Add(float64(len(good)))
			s.log.Error("kafka produce failed", "err", err, "records", len(good))
			fail(http.StatusServiceUnavailable, "event log unavailable, retry")
			return
		}
	}
	if len(bad) > 0 {
		// The dead-letter write is best effort: a lost rejection does not lose a good event.
		for _, rec := range bad {
			s.kafka.Produce(context.Background(), rec, func(_ *kgo.Record, err error) {
				if err != nil {
					produceErrors.Inc()
				}
			})
		}
	}
	resp.Accepted = len(good)
	eventsTotal.WithLabelValues("accepted").Add(float64(resp.Accepted))
	eventsTotal.WithLabelValues("rejected").Add(float64(resp.Rejected))

	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(http.StatusAccepted)
	_ = json.NewEncoder(w).Encode(resp)
}

func (s *server) handleReady(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
	defer cancel()
	if err := s.kafka.Ping(ctx); err != nil {
		http.Error(w, "kafka not reachable", http.StatusServiceUnavailable)
		return
	}
	_, _ = w.Write([]byte("ok"))
}

func env(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}

func main() {
	log := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	brokers := strings.Split(env("KAFKA_BOOTSTRAP", "kafka:9092"), ",")
	keys := map[string]bool{}
	for _, k := range strings.Split(env("COLLECTOR_API_KEYS", "dev-key"), ",") {
		if k = strings.TrimSpace(k); k != "" {
			keys[k] = true
		}
	}

	client, err := kgo.NewClient(
		kgo.SeedBrokers(brokers...),
		kgo.RequiredAcks(kgo.AllISRAcks()), // idempotent producer is on by default with acks=all
		kgo.ProducerBatchCompression(kgo.ZstdCompression(), kgo.Lz4Compression(), kgo.NoCompression()),
		kgo.ProducerLinger(5*time.Millisecond),
		kgo.ProducerBatchMaxBytes(1<<20),
		kgo.MaxBufferedRecords(200_000),
		kgo.RecordRetries(10),
	)
	if err != nil {
		log.Error("kafka client", "err", err)
		os.Exit(1)
	}
	defer client.Close()

	s := &server{
		kafka:    client,
		topic:    env("EVENTS_TOPIC", "reelpulse.events.v1"),
		dlqTopic: env("DLQ_TOPIC", "reelpulse.events.dlq"),
		apiKeys:  keys,
		log:      log,
	}

	mux := http.NewServeMux()
	mux.HandleFunc("/v1/events", s.handleEvents)
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte("ok")) })
	mux.HandleFunc("/readyz", s.handleReady)
	mux.Handle("/metrics", promhttp.Handler())

	addr := ":" + env("PORT", "8088")
	srv := &http.Server{
		Addr:              addr,
		Handler:           mux,
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       30 * time.Second,
		WriteTimeout:      30 * time.Second,
		IdleTimeout:       120 * time.Second,
	}

	go func() {
		log.Info("collector listening", "addr", addr, "brokers", brokers, "topic", s.topic)
		if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Error("http server", "err", err)
			os.Exit(1)
		}
	}()

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGINT, syscall.SIGTERM)
	<-stop
	log.Info("shutting down: draining requests and flushing Kafka")
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	_ = srv.Shutdown(ctx)
	_ = client.Flush(ctx)
}
