// fjq selects keys and array members from a single bounded JSON value.
package main

import (
	"bufio"
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"strconv"
	"strings"

	"fire/tools/internal/cli"
)

const usage = `usage: fjq [-r] FILTER [FILE|-]
  .  .key  .items[0].name  .items[].name  .[]  (arrays only for [])
  Read one JSON value (stdin by default). -r writes strings without quotes.
  Keys: A-Z, a-z, 0-9, _ and -. Indexes: 1-9 decimal digits.
  Limits: 1 MiB JSON, 64 nested containers, 4096 filter bytes, 64 steps.`

func main() { cli.Run("fjq", run) }

func run(args []string, out *bufio.Writer) error {
	if len(args) == 1 && args[0] == "--help" {
		fmt.Fprintln(os.Stderr, usage)
		return nil
	}
	raw := len(args) > 0 && args[0] == "-r"
	if raw {
		args = args[1:]
	}
	if len(args) < 1 || len(args) > 2 {
		return cli.Usage(usage)
	}
	steps, err := parseFilter(args[0])
	if err != nil {
		return err
	}
	return cli.Input(args[1:], func(f *os.File) error {
		const limit = 1 << 20
		// Reserve room for one read past the expected end. Stat is only a
		// hint; the reader still enforces the cap on pipes and growing files.
		var input bytes.Buffer
		if info, err := f.Stat(); err == nil && info.Mode().IsRegular() && info.Size() > 0 && info.Size() <= limit {
			input.Grow(int(info.Size()) + bytes.MinRead)
		}
		_, err := input.ReadFrom(io.LimitReader(f, limit+1))
		data := input.Bytes()
		if err != nil {
			return errors.New("cannot read input")
		}
		if len(data) > limit {
			return errors.New("input exceeds 1 MiB")
		}
		// Keep results private until even the last row has passed selection.
		var results bytes.Buffer
		if err := project(&results, data, steps, raw); err != nil {
			return err
		}
		_, err = results.WriteTo(out)
		return err
	})
}

type step struct {
	key   string
	index int // -1 for []
}

func parseFilter(s string) ([]step, error) {
	if !strings.HasPrefix(s, ".") {
		return nil, errors.New("filter must begin with '.'")
	}
	if len(s) > 4096 {
		return nil, errors.New("filter exceeds 4096 bytes")
	}
	if s == "." || strings.HasPrefix(s, ".[") {
		s = s[1:]
	}
	var steps []step
	for len(s) != 0 {
		if len(steps) == 64 {
			return nil, errors.New("filter exceeds 64 steps")
		}
		switch s[0] {
		case '.':
			const keys = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
			tail := strings.TrimLeft(s[1:], keys)
			key := s[1 : len(s)-len(tail)]
			if key == "" {
				return nil, errors.New("expected a key after '.'")
			}
			steps = append(steps, step{key: key})
			s = tail
		case '[':
			index, tail, ok := strings.Cut(s[1:], "]")
			if !ok || len(index) > 9 || strings.TrimLeft(index, "0123456789") != "" {
				return nil, errors.New("invalid array index")
			}
			i := -1
			if index != "" {
				i, _ = strconv.Atoi(index)
			}
			steps = append(steps, step{index: i})
			s = tail
		default:
			return nil, errors.New("expected .key, [index] or []")
		}
	}
	return steps, nil
}
