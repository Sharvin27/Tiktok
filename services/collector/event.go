package main

import (
	"fmt"
	"time"
)

// Event is the v1 viewing event. Field names match schemas/event.v1.json.
type Event struct {
	EventID         string `json:"event_id"`
	EventType       string `json:"event_type"`
	TS              int64  `json:"ts"`
	ViewID          string `json:"view_id"`
	UserID          int64  `json:"user_id"`
	VideoID         int64  `json:"video_id"`
	VideoDurationMS int32  `json:"video_duration_ms"`
	WatchMS         *int32 `json:"watch_ms,omitempty"`
	EndReason       string `json:"end_reason,omitempty"`
	Device          string `json:"device,omitempty"`
	Country         string `json:"country,omitempty"`
	AppVersion      string `json:"app_version,omitempty"`
	ReceivedAt      int64  `json:"received_at"`
}

var eventTypes = map[string]bool{
	"view_start": true, "view_end": true, "like": true, "share": true, "follow": true, "comment": true,
}

var endReasons = map[string]bool{"swipe": true, "complete": true, "exit": true}

const (
	maxPast   = 24 * time.Hour
	maxFuture = 5 * time.Minute
	// Ten minutes: longer than any short video in the data set.
	maxDurationMS = 10 * 60 * 1000
)

// Validate returns a reason when the event breaks the v1 contract, or "" when it is fine.
func (e *Event) Validate(now time.Time) string {
	switch {
	case e.EventID == "" || len(e.EventID) > 64:
		return "event_id missing or longer than 64 characters"
	case !eventTypes[e.EventType]:
		return fmt.Sprintf("unknown event_type %q", e.EventType)
	case e.ViewID == "" || len(e.ViewID) > 64:
		return "view_id missing or longer than 64 characters"
	case e.UserID < 0:
		return "user_id must not be negative"
	case e.VideoID < 0:
		return "video_id must not be negative"
	case e.VideoDurationMS <= 0 || e.VideoDurationMS > maxDurationMS:
		return "video_duration_ms must be between 1 and 600000"
	}
	ts := time.UnixMilli(e.TS)
	if ts.Before(now.Add(-maxPast)) || ts.After(now.Add(maxFuture)) {
		return "ts is more than 24 h in the past or 5 min in the future"
	}
	if e.EventType == "view_end" {
		if e.WatchMS == nil || *e.WatchMS < 0 {
			return "view_end needs watch_ms >= 0"
		}
		if !endReasons[e.EndReason] {
			return fmt.Sprintf("view_end needs end_reason swipe, complete or exit, got %q", e.EndReason)
		}
	} else if e.WatchMS != nil || e.EndReason != "" {
		return "watch_ms and end_reason are only allowed on view_end"
	}
	if len(e.Device) > 32 || len(e.Country) > 8 || len(e.AppVersion) > 32 {
		return "device, country or app_version too long"
	}
	return ""
}
