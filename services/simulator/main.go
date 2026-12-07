// Simulator: replays real KuaiRec views (period 3, never seen by the model) as live viewing
// sessions. Each view becomes a view_start now and a view_end when its real play time has
// passed, plus likes, shares, comments and follows drawn from that video's real rates.
//
// Control API (port 9091):  POST /rate?value=5000   POST /burst?video_id=148&views_per_sec=150&seconds=90
//                           GET /stats              GET /metrics
package main

import (
	"bufio"
	"bytes"
	"compress/gzip"
	"container/heap"
	"context"
	"encoding/csv"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log/slog"
	"math"
	"math/rand/v2"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/prometheus/client_golang/prometheus"
	"github.com/prometheus/client_golang/prometheus/promauto"
	"github.com/prometheus/client_golang/prometheus/promhttp"
)

type view struct {
	user, video, playMS, durMS int32
}

type probs struct{ like, share, comment, follow float64 }

type event struct {
	EventID         string `json:"event_id"`
	EventType       string `json:"event_type"`
	TS              int64  `json:"ts"`
	ViewID          string `json:"view_id"`
	UserID          int32  `json:"user_id"`
	VideoID         int32  `json:"video_id"`
	VideoDurationMS int32  `json:"video_duration_ms"`
	WatchMS         *int32 `json:"watch_ms,omitempty"`
	EndReason       string `json:"end_reason,omitempty"`
	Device          string `json:"device"`
	Country         string `json:"country"`
	AppVersion      string `json:"app_version"`
}

// pending is a view whose view_end is due at `due`.
type pending struct {
	due    time.Time
	v      view
	viewID string
	device string
	cc     string
}

type endHeap []pending

func (h endHeap) Len() int           { return len(h) }
func (h endHeap) Less(i, j int) bool { return h[i].due.Before(h[j].due) }
func (h endHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *endHeap) Push(x any)        { *h = append(*h, x.(pending)) }
func (h *endHeap) Pop() any {
	old := *h
	n := len(old)
	x := old[n-1]
	*h = old[:n-1]
	return x
}

var (
	sentTotal = promauto.NewCounterVec(prometheus.CounterOpts{
		Name: "sim_events_sent_total", Help: "Events accepted by the collector, by type.",
	}, []string{"type"})
	sendErrors = promauto.NewCounter(prometheus.CounterOpts{
		Name: "sim_send_errors_total", Help: "Batches the collector did not accept.",
	})
	requestSeconds = promauto.NewHistogram(prometheus.HistogramOpts{
		Name: "sim_request_seconds", Help: "Collector round trip per batch.",
		Buckets: []float64{.001, .0025, .005, .01, .025, .05, .1, .25, .5, 1},
	})
	targetRate = promauto.NewGauge(prometheus.GaugeOpts{
		Name: "sim_target_events_per_second", Help: "Configured event rate.",
	})
)

var countries = []struct {
	code string
	w    float64
}{{"US", .35}, {"IN", .2}, {"BR", .1}, {"ID", .1}, {"MX", .08}, {"GB", .07}, {"DE", .05}, {"JP", .05}}

type sim struct {
	log        *slog.Logger
	rows       []view
	probs      map[int32]probs
	rate       atomic.Int64 // events per second
	timeScale  float64
	maxViews   int64
	collector  string
	apiKey     string
	batchSize  int
	flushEvery time.Duration

	burstMu      sync.Mutex
	burstVideo   int32
	burstRows    []view
	burstPerSec  float64
	burstUntil   time.Time
	viewsStarted atomic.Int64
	eventsSent   atomic.Int64
	byType       sync.Map // type -> *atomic.Int64
	out          chan event
}

func newID(r *rand.Rand) string {
	var b [16]byte
	binaryPut(b[:8], r.Uint64())
	binaryPut(b[8:], r.Uint64())
	b[6] = (b[6] & 0x0f) | 0x40 // UUID v4
	b[8] = (b[8] & 0x3f) | 0x80
	var s [36]byte
	hex.Encode(s[0:8], b[0:4])
	s[8] = '-'
	hex.Encode(s[9:13], b[4:6])
	s[13] = '-'
	hex.Encode(s[14:18], b[6:8])
	s[18] = '-'
	hex.Encode(s[19:23], b[8:10])
	s[23] = '-'
	hex.Encode(s[24:], b[10:])
	return string(s[:])
}

func binaryPut(b []byte, v uint64) {
	for i := 0; i < 8; i++ {
		b[i] = byte(v >> (8 * i))
	}
}

func loadViews(path string) ([]view, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	gz, err := gzip.NewReader(bufio.NewReaderSize(f, 1<<20))
	if err != nil {
		return nil, err
	}
	r := csv.NewReader(bufio.NewReaderSize(gz, 1<<20))
	r.ReuseRecord = true
	if _, err := r.Read(); err != nil { // header: user_id,video_id,play_ms,duration_ms
		return nil, err
	}
	rows := make([]view, 0, 2_600_000)
	for {
		rec, err := r.Read()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return nil, err
		}
		u, _ := strconv.Atoi(rec[0])
		v, _ := strconv.Atoi(rec[1])
		p, _ := strconv.Atoi(rec[2])
		d, _ := strconv.Atoi(rec[3])
		if d <= 0 || d > 600_000 {
			continue
		}
		rows = append(rows, view{int32(u), int32(v), int32(p), int32(d)})
	}
	return rows, nil
}

func loadProbs(path string) (map[int32]probs, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	r := csv.NewReader(f)
	if _, err := r.Read(); err != nil { // video_id,like_p,share_p,comment_p,follow_p
		return nil, err
	}
	out := map[int32]probs{}
	for {
		rec, err := r.Read()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return nil, err
		}
		id, _ := strconv.Atoi(rec[0])
		f := func(s string) float64 { x, _ := strconv.ParseFloat(s, 64); return x }
		out[int32(id)] = probs{f(rec[1]), f(rec[2]), f(rec[3]), f(rec[4])}
	}
	return out, nil
}

func (s *sim) count(t string) {
	v, _ := s.byType.LoadOrStore(t, &atomic.Int64{})
	v.(*atomic.Int64).Add(1)
}

func pickCountry(r *rand.Rand) string {
	x := r.Float64()
	for _, c := range countries {
		if x < c.w {
			return c.code
		}
		x -= c.w
	}
	return "US"
}

// generate emits view_starts at the target rate and view_ends when they fall due.
func (s *sim) generate(ctx context.Context) {
	r := rand.New(rand.NewPCG(42, uint64(time.Now().UnixNano())))
	ends := &endHeap{}
	cursor := 0
	tick := time.NewTicker(10 * time.Millisecond)
	defer tick.Stop()
	last := time.Now()
	var credit, burstCredit float64
	// Each view yields a start, an end and on average a few percent of actions.
	const eventsPerView = 2.05
	stopStarts := false

	startView := func(now time.Time, v view) {
		id := newID(r)
		dev := "android"
		if r.Float64() < 0.3 {
			dev = "ios"
		}
		cc := pickCountry(r)
		s.out <- event{EventID: newID(r), EventType: "view_start", TS: now.UnixMilli(), ViewID: id,
			UserID: v.user, VideoID: v.video, VideoDurationMS: v.durMS, Device: dev, Country: cc, AppVersion: "4.12.0"}
		delay := time.Duration(float64(v.playMS)*s.timeScale) * time.Millisecond
		heap.Push(ends, pending{due: now.Add(delay), v: v, viewID: id, device: dev, cc: cc})
		s.viewsStarted.Add(1)
	}

	for {
		select {
		case <-ctx.Done():
			return
		case now := <-tick.C:
			dt := now.Sub(last).Seconds()
			last = now
			if !stopStarts {
				credit += float64(s.rate.Load()) / eventsPerView * dt
				for credit >= 1 {
					credit--
					if s.maxViews > 0 && s.viewsStarted.Load() >= s.maxViews {
						stopStarts = true
						break
					}
					startView(now, s.rows[cursor])
					cursor = (cursor + 1) % len(s.rows)
				}
			}
			s.burstMu.Lock()
			if now.Before(s.burstUntil) && len(s.burstRows) > 0 {
				burstCredit += s.burstPerSec * dt
				for burstCredit >= 1 {
					burstCredit--
					startView(now, s.burstRows[r.IntN(len(s.burstRows))])
				}
			}
			s.burstMu.Unlock()

			for ends.Len() > 0 && !(*ends)[0].due.After(now) {
				p := heap.Pop(ends).(pending)
				watch := p.v.playMS
				reason := "swipe"
				if p.v.playMS >= p.v.durMS {
					reason = "complete"
				} else if r.Float64() < 0.05 {
					reason = "exit"
				}
				base := event{TS: now.UnixMilli(), ViewID: p.viewID, UserID: p.v.user, VideoID: p.v.video,
					VideoDurationMS: p.v.durMS, Device: p.device, Country: p.cc, AppVersion: "4.12.0"}
				end := base
				end.EventID, end.EventType, end.WatchMS, end.EndReason = newID(r), "view_end", &watch, reason
				s.out <- end
				// Engagement scales with how much of the video was watched.
				ratio := math.Min(float64(p.v.playMS)/float64(p.v.durMS), 2)
				pr := s.probs[p.v.video]
				for _, a := range []struct {
					t string
					p float64
				}{{"like", pr.like}, {"share", pr.share}, {"comment", pr.comment}, {"follow", pr.follow}} {
					if r.Float64() < math.Min(1, a.p*ratio*1.2) {
						act := base
						act.EventID, act.EventType = newID(r), a.t
						s.out <- act
					}
				}
			}
			if stopStarts && ends.Len() == 0 {
				close(s.out)
				return
			}
		}
	}
}

// batch groups events into requests of up to batchSize, flushing at least every flushEvery.
func (s *sim) batch(batches chan<- []event) {
	buf := make([]event, 0, s.batchSize)
	t := time.NewTicker(s.flushEvery)
	defer t.Stop()
	defer close(batches)
	for {
		select {
		case e, ok := <-s.out:
			if !ok {
				if len(buf) > 0 {
					batches <- buf
				}
				return
			}
			buf = append(buf, e)
			if len(buf) >= s.batchSize {
				batches <- buf
				buf = make([]event, 0, s.batchSize)
			}
		case <-t.C:
			if len(buf) > 0 {
				batches <- buf
				buf = make([]event, 0, s.batchSize)
			}
		}
	}
}

func (s *sim) send(client *http.Client, batches <-chan []event, wg *sync.WaitGroup) {
	defer wg.Done()
	var raw, gz bytes.Buffer
	for b := range batches {
		raw.Reset()
		gz.Reset()
		_ = json.NewEncoder(&raw).Encode(b)
		zw := gzip.NewWriter(&gz)
		_, _ = zw.Write(raw.Bytes())
		_ = zw.Close()
		for attempt := 0; ; attempt++ {
			req, _ := http.NewRequest(http.MethodPost, s.collector, bytes.NewReader(gz.Bytes()))
			req.Header.Set("Content-Type", "application/json")
			req.Header.Set("Content-Encoding", "gzip")
			req.Header.Set("X-API-Key", s.apiKey)
			start := time.Now()
			resp, err := client.Do(req)
			requestSeconds.Observe(time.Since(start).Seconds())
			if err == nil {
				_, _ = io.Copy(io.Discard, resp.Body)
				resp.Body.Close()
			}
			if err == nil && resp.StatusCode == http.StatusAccepted {
				for _, e := range b {
					sentTotal.WithLabelValues(e.EventType).Inc()
					s.count(e.EventType)
				}
				s.eventsSent.Add(int64(len(b)))
				break
			}
			sendErrors.Inc()
			if attempt >= 20 {
				s.log.Error("dropping batch after retries", "events", len(b), "err", err)
				break
			}
			time.Sleep(time.Duration(100*(attempt+1)) * time.Millisecond)
		}
	}
}

func (s *sim) stats() map[string]any {
	types := map[string]int64{}
	s.byType.Range(func(k, v any) bool { types[k.(string)] = v.(*atomic.Int64).Load(); return true })
	return map[string]any{
		"rate":          s.rate.Load(),
		"views_started": s.viewsStarted.Load(),
		"events_sent":   s.eventsSent.Load(),
		"by_type":       types,
	}
}

func (s *sim) controlServer(addr string) *http.Server {
	mux := http.NewServeMux()
	mux.Handle("/metrics", promhttp.Handler())
	mux.HandleFunc("/stats", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(s.stats())
	})
	mux.HandleFunc("/rate", func(w http.ResponseWriter, r *http.Request) {
		v, err := strconv.ParseInt(r.URL.Query().Get("value"), 10, 64)
		if r.Method != http.MethodPost || err != nil || v < 0 || v > 200_000 {
			http.Error(w, "POST /rate?value=<0..200000>", http.StatusBadRequest)
			return
		}
		s.rate.Store(v)
		targetRate.Set(float64(v))
		s.log.Info("rate changed", "events_per_sec", v)
		fmt.Fprintf(w, "rate=%d\n", v)
	})
	mux.HandleFunc("/burst", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "POST only", http.StatusMethodNotAllowed)
			return
		}
		q := r.URL.Query()
		perSec, _ := strconv.ParseFloat(q.Get("views_per_sec"), 64)
		if perSec <= 0 {
			perSec = 150
		}
		secs, _ := strconv.Atoi(q.Get("seconds"))
		if secs <= 0 {
			secs = 90
		}
		vid := int64(-1)
		if q.Get("video_id") != "" {
			vid, _ = strconv.ParseInt(q.Get("video_id"), 10, 32)
		}
		// Pick the video's real views; with no id, pick a random video that has enough of them.
		var rows []view
		for tries := 0; len(rows) < 20 && tries < 50; tries++ {
			target := int32(vid)
			if vid < 0 {
				target = s.rows[rand.IntN(len(s.rows))].video
			}
			rows = rows[:0]
			for _, v := range s.rows {
				if v.video == target && v.playMS >= v.durMS/2 { // viral: viewers keep watching
					rows = append(rows, v)
				}
			}
			if vid >= 0 {
				break
			}
		}
		if len(rows) == 0 {
			http.Error(w, "no replay views for that video", http.StatusNotFound)
			return
		}
		s.burstMu.Lock()
		s.burstVideo, s.burstRows, s.burstPerSec = rows[0].video, rows, perSec
		s.burstUntil = time.Now().Add(time.Duration(secs) * time.Second)
		s.burstMu.Unlock()
		s.log.Info("burst started", "video_id", rows[0].video, "views_per_sec", perSec, "seconds", secs)
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{"video_id": rows[0].video, "views_per_sec": perSec, "seconds": secs})
	})
	return &http.Server{Addr: addr, Handler: mux, ReadHeaderTimeout: 5 * time.Second}
}

func envInt(key string, def int) int {
	if v, err := strconv.Atoi(os.Getenv(key)); err == nil {
		return v
	}
	return def
}

func envStr(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}

func main() {
	log := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	rate := flag.Int("rate", envInt("SIM_RATE", 300), "events per second")
	maxViews := flag.Int64("max-views", int64(envInt("SIM_MAX_VIEWS", 0)), "stop after this many views (0 = run forever)")
	scale := flag.Float64("time-scale", 1.0, "multiply real play time by this before sending view_end")
	workers := flag.Int("workers", envInt("SIM_WORKERS", 8), "concurrent HTTP senders")
	flag.Parse()

	s := &sim{
		log:        log,
		timeScale:  *scale,
		maxViews:   *maxViews,
		collector:  envStr("COLLECTOR_URL", "http://collector:8088/v1/events"),
		apiKey:     envStr("COLLECTOR_API_KEY", "dev-key"),
		batchSize:  envInt("SIM_BATCH", 500),
		flushEvery: time.Duration(envInt("SIM_FLUSH_MS", 50)) * time.Millisecond,
		out:        make(chan event, 100_000),
	}
	s.rate.Store(int64(*rate))
	targetRate.Set(float64(*rate))

	started := time.Now()
	var err error
	if s.rows, err = loadViews(envStr("REPLAY_FILE", "/data/replay/views.csv.gz")); err != nil {
		log.Error("load replay views", "err", err)
		os.Exit(1)
	}
	if s.probs, err = loadProbs(envStr("VIDEOS_FILE", "/data/replay/videos.csv")); err != nil {
		log.Error("load video probabilities", "err", err)
		os.Exit(1)
	}
	log.Info("replay loaded", "views", len(s.rows), "videos", len(s.probs), "secs", time.Since(started).Seconds())

	ctx, cancel := context.WithCancel(context.Background())
	ctl := s.controlServer(":" + envStr("CONTROL_PORT", "9091"))
	go func() { _ = ctl.ListenAndServe() }()

	batches := make(chan []event, 256)
	client := &http.Client{Timeout: 15 * time.Second, Transport: &http.Transport{
		MaxIdleConns: 64, MaxIdleConnsPerHost: 64, IdleConnTimeout: 90 * time.Second,
	}}
	var wg sync.WaitGroup
	for i := 0; i < *workers; i++ {
		wg.Add(1)
		go s.send(client, batches, &wg)
	}
	go s.batch(batches)
	go s.generate(ctx)

	go func() {
		t := time.NewTicker(10 * time.Second)
		defer t.Stop()
		prev := int64(0)
		for range t.C {
			n := s.eventsSent.Load()
			log.Info("progress", "events_per_sec", (n-prev)/10, "events_sent", n, "views", s.viewsStarted.Load())
			prev = n
		}
	}()

	done := make(chan struct{})
	go func() { wg.Wait(); close(done) }()
	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGINT, syscall.SIGTERM)
	select {
	case <-stop:
		cancel()
	case <-done:
	}
	summary, _ := json.Marshal(s.stats())
	fmt.Println(string(summary))
}
