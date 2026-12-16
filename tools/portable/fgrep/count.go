package main

import (
	"bytes"
	"io"
	"os"
	"runtime"
	"sync"
)

// Parallelize counts on one named regular file. Keep stdin sequential,
// avoid a stat per file on multi-file searches and let -l stop early.
func fileMatches(f *os.File, buf, needle []byte, list, single bool) (int, error) {
	if !list && single && len(needle) <= 4096 {
		if info, err := f.Stat(); err == nil && info.Mode().IsRegular() {
			// At least 1 MiB per worker, at most ten 128 KiB buffers.
			n := int(min(info.Size()>>20, 10, int64(runtime.GOMAXPROCS(0))))
			if n > 1 {
				if hits, ok := countSections(f, info, n, buf, needle); ok {
					return hits, nil
				}
			}
		}
	}
	return matchLines(f, buf, needle, list)
}

// ReadAt leaves the offset untouched for streaming fallback on long lines,
// short reads or a file change. Split only after LF to count each line once.
func countSections(f *os.File, info os.FileInfo, n int, buf, needle []byte) (int, bool) {
	bounds := make([]int64, n+1)
	bounds[n] = info.Size()
	for i := 1; i < n; i++ {
		pos := info.Size() / int64(n) * int64(i)
		if _, err := f.ReadAt(buf[:4096], pos); err != nil {
			return 0, false
		}
		lf := bytes.IndexByte(buf[:4096], '\n')
		if lf < 0 {
			return 0, false
		}
		bounds[i] = pos + int64(lf+1)
	}
	var wg sync.WaitGroup
	counts := make([]int, n)
	work := func(i int, scratch []byte) {
		size := bounds[i+1] - bounds[i]
		r := io.NewSectionReader(f, bounds[i], size)
		hits, err := matchLines(r, scratch, needle, false)
		if read, _ := r.Seek(0, io.SeekCurrent); err != nil || read != size {
			hits = -1
		}
		counts[i] = hits
	}
	for i := 1; i < n; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			work(i, make([]byte, len(buf)))
		}()
	}
	work(0, buf)
	wg.Wait()
	if after, err := f.Stat(); err != nil || after.Size() != info.Size() || !after.ModTime().Equal(info.ModTime()) {
		return 0, false
	}
	total := 0
	for _, hits := range counts {
		if hits < 0 {
			return 0, false
		}
		total += hits
	}
	return total, true
}
