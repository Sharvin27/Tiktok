package main

import (
	"testing"
	"time"
)

func ptr(v int32) *int32 { return &v }

func validEvent(now time.Time) Event {
	return Event{
		EventID: "e1", EventType: "view_start", TS: now.UnixMilli(), ViewID: "v1",
		UserID: 14, VideoID: 148, VideoDurationMS: 11200, Device: "android", Country: "US",
	}
}

func TestValidate(t *testing.T) {
	now := time.Now()
	cases := []struct {
		name   string
		mutate func(*Event)
		ok     bool
	}{
		{"valid view_start", func(*Event) {}, true},
		{"valid view_end", func(e *Event) { e.EventType = "view_end"; e.WatchMS = ptr(2500); e.EndReason = "swipe" }, true},
		{"user and video id zero allowed", func(e *Event) { e.UserID = 0; e.VideoID = 0 }, true},
		{"unknown type", func(e *Event) { e.EventType = "click" }, false},
		{"missing event id", func(e *Event) { e.EventID = "" }, false},
		{"missing view id", func(e *Event) { e.ViewID = "" }, false},
		{"negative user", func(e *Event) { e.UserID = -1 }, false},
		{"zero duration", func(e *Event) { e.VideoDurationMS = 0 }, false},
		{"too old", func(e *Event) { e.TS = now.Add(-25 * time.Hour).UnixMilli() }, false},
		{"from the future", func(e *Event) { e.TS = now.Add(10 * time.Minute).UnixMilli() }, false},
		{"view_end without watch_ms", func(e *Event) { e.EventType = "view_end"; e.EndReason = "swipe" }, false},
		{"view_end bad reason", func(e *Event) { e.EventType = "view_end"; e.WatchMS = ptr(10); e.EndReason = "bored" }, false},
		{"watch_ms on view_start", func(e *Event) { e.WatchMS = ptr(10) }, false},
		{"negative watch_ms", func(e *Event) { e.EventType = "view_end"; e.WatchMS = ptr(-5); e.EndReason = "exit" }, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			e := validEvent(now)
			tc.mutate(&e)
			reason := e.Validate(now)
			if tc.ok && reason != "" {
				t.Fatalf("expected valid, got %q", reason)
			}
			if !tc.ok && reason == "" {
				t.Fatal("expected a rejection reason")
			}
		})
	}
}
