// Package cli shares stream handling between the standalone Fire utilities.
package cli

import (
	"bufio"
	"bytes"
	"errors"
	"fmt"
	"io"
	"math"
	"os"
	"sync"
)

// The standalone commands never redirect their own stdout. Reuse its
// identity for the same-file check across all inputs in one invocation.
var outputInfo = sync.OnceValues(os.Stdout.Stat)

// NoMatch is fgrep's distinct, non-diagnostic exit status.
var NoMatch = errors.New("no match")

// Usage carries trusted, potentially multi-line help text.
type Usage string

func (s Usage) Error() string { return string(s) }

func Run(name string, run func([]string, *bufio.Writer) error) {
	out := bufio.NewWriterSize(os.Stdout, 65536)
	err := run(os.Args[1:], out)
	writeErr := out.Flush()
	closeErr := os.Stdout.Close()
	if writeErr != nil || closeErr != nil {
		err = errors.New("write failed")
	}
	if err == NoMatch {
		os.Exit(1)
	}
	if err != nil {
		if _, ok := err.(Usage); ok {
			fmt.Fprintln(os.Stderr, err)
		} else if multi, ok := err.(interface{ Unwrap() []error }); ok {
			for _, e := range multi.Unwrap() {
				fmt.Fprintf(os.Stderr, "%s: %s\n", name, Clean(e.Error()))
			}
		} else {
			fmt.Fprintf(os.Stderr, "%s: %s\n", name, Clean(err.Error()))
		}
		os.Exit(2)
	}
}

// Input reads stdin by default and for an explicit dash. Never stream a
// growing output file back into itself, including via a hard link.
func Input(paths []string, read func(*os.File) error) error {
	f := os.Stdin
	if len(paths) > 0 && paths[0] != "-" {
		var err error
		f, err = os.Open(paths[0])
		if err != nil {
			return err
		}
		defer f.Close()
	}
	if out, err := outputInfo(); err == nil && out.Mode().IsRegular() {
		info, err := f.Stat()
		if err != nil {
			return err
		}
		if os.SameFile(out, info) {
			return errors.New("input is also the output file")
		}
	}
	return read(f)
}

// LineBlocks returns complete lines up to the last available LF, including
// delimiters. Only the final block can end with an unterminated line.
func LineBlocks(r io.Reader, buf []byte) *bufio.Scanner {
	scan := bufio.NewScanner(r)
	scan.Buffer(buf, math.MaxInt)
	checked := 0
	scan.Split(func(data []byte, eof bool) (int, []byte, error) {
		if eof {
			if len(data) == 0 {
				return 0, nil, nil
			}
			return len(data), data, nil
		}
		// A long line on a pipe may arrive in many small reads. Don't
		// rescan the unfinished prefix every time the buffer grows.
		if i := bytes.LastIndexByte(data[checked:], '\n'); i >= 0 {
			end := checked + i + 1
			checked = 0
			return end, data[:end], nil
		}
		checked = len(data)
		return 0, nil, nil
	})
	return scan
}

func Terminal() bool {
	info, err := outputInfo()
	return err == nil && info.Mode()&os.ModeCharDevice != 0
}

// Keep terminal controls out of diagnostics, file names and search results.
// Piped search results and file names are written byte for byte instead.
func Clean(s string) string {
	b := []byte(s)
	for i, c := range b {
		if c < 32 && c != '\t' || c == 127 {
			b[i] = '?'
		}
	}
	return string(b)
}
