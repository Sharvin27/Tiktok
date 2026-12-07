package main

import (
	"container/heap"
	"math/rand/v2"
	"regexp"
	"testing"
	"time"
)

var uuidRe = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$`)

func TestNewIDIsUUIDv4(t *testing.T) {
	r := rand.New(rand.NewPCG(1, 2))
	seen := map[string]bool{}
	for i := 0; i < 1000; i++ {
		id := newID(r)
		if !uuidRe.MatchString(id) {
			t.Fatalf("not a v4 UUID: %s", id)
		}
		if seen[id] {
			t.Fatalf("duplicate id %s", id)
		}
		seen[id] = true
	}
}

func TestEndHeapOrdersByDueTime(t *testing.T) {
	h := &endHeap{}
	base := time.Now()
	for _, s := range []int{5, 1, 3, 2, 4} {
		heap.Push(h, pending{due: base.Add(time.Duration(s) * time.Second)})
	}
	prev := time.Time{}
	for h.Len() > 0 {
		p := heap.Pop(h).(pending)
		if p.due.Before(prev) {
			t.Fatal("heap returned an earlier due time after a later one")
		}
		prev = p.due
	}
}

func TestPickCountryAlwaysKnown(t *testing.T) {
	r := rand.New(rand.NewPCG(3, 4))
	known := map[string]bool{}
	for _, c := range countries {
		known[c.code] = true
	}
	for i := 0; i < 10000; i++ {
		if c := pickCountry(r); !known[c] {
			t.Fatalf("unexpected country %q", c)
		}
	}
}
