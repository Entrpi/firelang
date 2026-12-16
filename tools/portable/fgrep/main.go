// fgrep searches for one byte literal, not a regular expression.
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

const usage = `usage: fgrep [-cln] [--] PATTERN [FILE ...]  (no FILE or - reads stdin)
  -c count matching lines   -l list matching files   -n show line numbers`

func main() { cli.Run("fgrep", run) }

func run(args []string, out *bufio.Writer) error {
	var list, count, number bool
	for len(args) > 0 && strings.HasPrefix(args[0], "-") && args[0] != "-" {
		arg := args[0]
		args = args[1:]
		if arg == "--help" {
			fmt.Fprintln(out, usage)
			return nil
		}
		if arg == "--" {
			break
		}
		for _, flag := range arg[1:] {
			switch flag {
			case 'l':
				list = true
			case 'c':
				count = true
			case 'n':
				number = true
			default:
				return cli.Usage(usage)
			}
		}
	}
	if len(args) == 0 {
		return cli.Usage(usage)
	}
	needle := []byte(args[0])
	if bytes.IndexByte(needle, '\n') >= 0 {
		return errors.New("expected one literal without a newline")
	}
	files := args[1:]
	if len(files) == 0 {
		files = []string{"-"}
	}
	tty := cli.Terminal()
	matched := false
	var failures []error
	// Reuse storage across files. Leave space for a partial literal.
	buf := make([]byte, 128*1024+len(needle))
	for _, path := range files {
		name := path
		if path == "-" {
			name = "(standard input)"
		}
		if tty {
			name = cli.Clean(name)
		}
		prefix := ""
		if len(files) > 1 {
			prefix = name + ":"
		}
		err := cli.Input([]string{path}, func(f *os.File) error {
			if list || count {
				single := len(files) == 1 && path != "-"
				hits, err := fileMatches(f, buf, needle, list, single)
				if err != nil {
					return err
				}
				matched = matched || hits != 0
				if !list {
					fmt.Fprintf(out, "%s%d\n", prefix, hits)
				} else if hits != 0 {
					fmt.Fprintln(out, name)
				}
				return nil
			}
			hit, err := printMatches(cli.LineBlocks(f, buf), out, needle, prefix, number, tty)
			matched = matched || hit
			return err
		})
		if err != nil {
			failures = append(failures, err)
		}
	}
	if len(failures) != 0 {
		return errors.Join(failures...)
	}
	if !matched {
		return cli.NoMatch
	}
	return nil
}

// Only locate line boundaries around actual hits. On numbered output count
// skipped LFs even in blocks that contain no match at all.
func printMatches(scan *bufio.Scanner, out *bufio.Writer, needle []byte, prefix string, number, tty bool) (bool, error) {
	matched := false
	n := 1
	for scan.Scan() {
		data := scan.Bytes()
		for len(data) > 0 {
			i := bytes.Index(data, needle)
			if i < 0 {
				if number {
					n += bytes.Count(data, []byte{'\n'})
				}
				break
			}
			matched = true
			start := bytes.LastIndexByte(data[:i], '\n') + 1
			out.WriteString(prefix)
			if number {
				n += bytes.Count(data[:start], []byte{'\n'})
				label := strconv.AppendInt(out.AvailableBuffer(), int64(n), 10)
				out.Write(append(label, ':'))
				n++
			}
			line, rest, _ := bytes.Cut(data[start:], []byte{'\n'})
			data = rest
			if tty {
				out.WriteString(cli.Clean(string(line)))
			} else {
				out.Write(line)
			}
			if err := out.WriteByte('\n'); err != nil {
				return matched, err
			}
			if tty {
				if err := out.Flush(); err != nil {
					return matched, err
				}
			}
		}
	}
	return matched, scan.Err()
}

// Find matches across whole buffers: the literal cannot contain LF. Once a
// line has scored, skip to its end even if it spans many more reads. Neither
// -c nor -l needs to retain an entire line; -l can stop before the first LF.
func matchLines(r io.Reader, buf, needle []byte, list bool) (int, error) {
	hits, kept := 0, 0
	skip := false
	for {
		n, err := r.Read(buf[kept:])
		data := buf[:kept+n]
		kept = 0
		for len(data) > 0 {
			if !skip {
				i := bytes.Index(data, needle)
				if i < 0 {
					kept = min(len(data), len(needle)-1)
					copy(buf, data[len(data)-kept:])
					break
				}
				if list {
					return 1, nil
				}
				hits++
				data = data[i+len(needle):]
			}
			end := bytes.IndexByte(data, '\n')
			skip = end < 0
			if skip {
				break
			}
			data = data[end+1:]
		}
		if err == io.EOF {
			return hits, nil
		}
		if err != nil {
			return 0, err
		}
	}
}
