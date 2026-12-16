// fawk implements just field projection and unsigned column sums.
package main

import (
	"bufio"
	"bytes"
	"errors"
	"fmt"
	"math"
	"os"
	"strconv"
	"strings"

	"fire/tools/internal/cli"
)

const usage = `usage: fawk [-F CHAR] '{print $N}' [FILE]
       fawk [-F CHAR] 'sum($N)' [FILE]
Read stdin by default or with FILE '-'. $1 is the first field; $0 is the whole line.
Split on whitespace runs or one literal separator byte. Empty/missing fields print blank and add zero.
sum accepts unsigned decimal integers and checks for u64 overflow.`

func main() { cli.Run("fawk", run) }

func run(args []string, out *bufio.Writer) error {
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		fmt.Fprintln(os.Stderr, usage)
		return nil
	}
	var sep byte
	if len(args) > 0 && strings.HasPrefix(args[0], "-F") {
		s := args[0][2:]
		args = args[1:]
		if s == "" && len(args) > 0 {
			s, args = args[0], args[1:]
		}
		if len(s) != 1 || s == "\n" {
			return errors.New("-F needs one non-newline byte")
		}
		sep = s[0]
	}
	if len(args) < 1 || len(args) > 2 {
		return cli.Usage(usage)
	}
	expr := args[0]
	sum := strings.HasPrefix(expr, "sum($") && strings.HasSuffix(expr, ")")
	if sum {
		expr = expr[5 : len(expr)-1]
	} else if strings.HasPrefix(expr, "{print $") && strings.HasSuffix(expr, "}") {
		expr = expr[8 : len(expr)-1]
	} else {
		return cli.Usage(usage)
	}
	col, err := strconv.ParseUint(expr, 10, 64)
	if err != nil {
		return errors.New("expected a decimal u64 field number after '$'")
	}
	return cli.Input(args[1:], func(f *os.File) error {
		scan := cli.LineBlocks(f, make([]byte, 128*1024))
		var total uint64
		line := 0
		for scan.Scan() {
			data := scan.Bytes()
			// Locate the first NUL once per block. Report it only after
			// processing all earlier rows, preserving their output and errors.
			nul := bytes.IndexByte(data, 0)
			if nul >= 0 {
				data = data[:bytes.LastIndexByte(data[:nul], '\n')+1]
			}
			for len(data) > 0 {
				line++
				var row []byte
				row, data, _ = bytes.Cut(data, []byte{'\n'})
				if len(row) > 0 && row[len(row)-1] == '\r' {
					row = row[:len(row)-1]
				}
				value := field(row, col, sep)
				if !sum {
					out.Write(value)
					if err := out.WriteByte('\n'); err != nil {
						return err
					}
				} else if len(value) != 0 {
					n, err := decimal(value)
					if err != nil {
						if errors.Is(err, strconv.ErrRange) {
							return fmt.Errorf("line %d: u64 field overflow", line)
						}
						return fmt.Errorf("line %d: expected unsigned decimal digits", line)
					}
					if n > math.MaxUint64-total {
						return fmt.Errorf("line %d: u64 sum overflow", line)
					}
					total += n
				}
			}
			if nul >= 0 {
				return errors.New("unexpected NUL in text input")
			}
		}
		if err := scan.Err(); err != nil {
			return err
		}
		if sum {
			fmt.Fprintln(out, total)
		}
		return nil
	})
}

// Up to 19 decimal digits always fit in a u64. Keep ParseUint's overflow
// and syntax diagnostics for longer fields, including leading zeros.
func decimal(value []byte) (uint64, error) {
	if len(value) > 19 {
		return strconv.ParseUint(string(value), 10, 64)
	}
	var n uint64
	for _, b := range value {
		d := b - '0'
		if d > 9 {
			return 0, strconv.ErrSyntax
		}
		n = n*10 + uint64(d)
	}
	return n, nil
}

// A literal separator keeps empty fields. Only the default mode collapses
// runs of ASCII whitespace; bytes in UTF-8 text are not delimiters.
func field(row []byte, col uint64, sep byte) []byte {
	if col == 0 {
		return row
	}
	for len(row) > 0 {
		var end int
		if sep != 0 {
			end = bytes.IndexByte(row, sep)
			if end < 0 {
				end = len(row)
			}
		} else {
			for len(row) > 0 && space(row[0]) {
				row = row[1:]
			}
			for end < len(row) && !space(row[end]) {
				end++
			}
		}
		if col == 1 {
			return row[:end]
		}
		if end == len(row) {
			break
		}
		row, col = row[end+1:], col-1
	}
	return nil
}

func space(c byte) bool { return c == ' ' || c >= '\t' && c <= '\r' }
