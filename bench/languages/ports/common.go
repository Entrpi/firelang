// Written for this suite: the upstream repository has no Go program with a clock inside.
package main

import (
	"fmt"
	"math"
	"os"
	"strconv"
	"time"
)

func number(i int) int {
	if i >= len(os.Args) {
		fmt.Fprintln(os.Stderr, "usage: PROGRAM RUN_MS WARMUP_MS INPUT")
		os.Exit(2)
	}
	n, err := strconv.Atoi(os.Args[i])
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	return n
}

// measure calls f until its times add up to limit milliseconds.
func measure[T any](f func() T, limit int) (times []time.Duration, last T) {
	spent := time.Duration(0)
	for spent < time.Duration(limit)*time.Millisecond {
		start := time.Now()
		last = f()
		took := time.Since(start)
		times = append(times, took)
		spent += took
	}
	return times, last
}

func bench[T any](f func() T, value func(T) int) {
	run, warmup := number(1), number(2)
	measure(f, warmup)
	times, last := measure(f, run)
	if len(times) == 0 {
		os.Exit(2)
	}
	ms := func(d time.Duration) float64 { return float64(d.Nanoseconds()) / 1e6 }
	sum, low, high := 0.0, times[0], times[0]
	for _, t := range times {
		sum += ms(t)
		low = min(low, t)
		high = max(high, t)
	}
	mean, squares := sum/float64(len(times)), 0.0
	for _, t := range times {
		squares += (ms(t) - mean) * (ms(t) - mean)
	}
	deviation := math.Sqrt(squares / float64(len(times)))
	fmt.Printf("%.6f,%.6f,%.6f,%.6f,%d,%d\n", mean, deviation, ms(low), ms(high), len(times), value(last))
}
