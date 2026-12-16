package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"math"
	"strconv"
	"strings"
	"unicode/utf8"
)

var invalid = errors.New("invalid JSON")

func project(out *bytes.Buffer, data []byte, steps []step, raw bool) error {
	data = bytes.TrimPrefix(data, []byte("\xef\xbb\xbf")) // cJSON accepts a UTF-8 BOM.
	if !utf8.Valid(data) || !json.Valid(data) {
		return invalid
	}
	// encoding/json accepts unpaired surrogate escapes (as U+FFFD). Reject
	// those and escaped NULs just as the native tool does. json.Valid above
	// guarantees the escape lengths and hex digits, even in skipped values.
	for i := 0; i < len(data); i++ {
		offset := bytes.IndexByte(data[i:], '\\')
		if offset < 0 {
			break
		}
		i += offset + 1
		if data[i] != 'u' {
			continue
		}
		code, _ := strconv.ParseUint(string(data[i+1:i+5]), 16, 16)
		i += 4
		if code == 0 {
			return errors.New("NUL in JSON string")
		}
		if code >= 0xd800 && code <= 0xdfff {
			if code > 0xdbff || !bytes.HasPrefix(data[i+1:], []byte(`\u`)) {
				return invalid
			}
			low, _ := strconv.ParseUint(string(data[i+3:i+7]), 16, 16)
			if low < 0xdc00 || low > 0xdfff {
				return invalid
			}
			i += 6
		}
	}
	p := projection{data: data, steps: steps, out: out, raw: raw}
	if err := p.value(0, true); err != nil {
		return err
	}
	return p.selectionErr
}

// Walk the validated document in input order without building a tree. Even
// after selection fails, depth and number errors take precedence over it.
type projection struct {
	data         []byte
	steps        []step
	out          *bytes.Buffer
	raw          bool
	selectionErr error
}

// json.Valid guarantees the next token and all required delimiters exist.
func (p *projection) next() byte {
	for p.data[0] <= ' ' || p.data[0] == ',' || p.data[0] == ':' {
		p.data = p.data[1:]
	}
	return p.data[0]
}

func (p *projection) value(depth int, selected bool) error {
	ch := p.next()
	selected = selected && p.selectionErr == nil
	write := selected && depth >= len(p.steps)
	row := write && depth == len(p.steps)
	var seek *step
	if selected && !write {
		next := &p.steps[depth]
		switch {
		case next.key != "" && ch != '{':
			p.selectionErr = errors.New("expected an object")
		case next.key == "" && ch != '[':
			p.selectionErr = errors.New("expected an array")
		default:
			seek = next
		}
	}
	switch ch {
	case '{', '[':
		if err := p.container(depth, write, seek); err != nil {
			return err
		}
	case '"':
		s := p.quoted()
		if row && p.raw {
			p.out.Write(s.text())
		} else if write {
			p.writeString(s)
		}
	default:
		n := bytes.IndexAny(p.data, ",]} \t\n\r")
		if n < 0 {
			n = len(p.data)
		}
		token := p.data[:n]
		p.data = p.data[n:]
		if ch == 't' || ch == 'f' || ch == 'n' {
			if write {
				p.out.Write(token)
			}
		} else if err := p.number(string(token), write); err != nil {
			return err
		}
	}
	if row {
		p.out.WriteByte('\n')
	}
	return nil
}

// Write an entire selected container, seek matching children, or just
// validate a skipped subtree (write == false and seek == nil).
func (p *projection) container(depth int, write bool, seek *step) error {
	if depth == 64 {
		return errors.New("JSON nesting exceeds 64")
	}
	open := p.data[0]
	p.data = p.data[1:]
	if write {
		p.out.WriteByte(open)
	}
	for i := 0; ; i++ {
		ch := p.next()
		if ch == '}' || ch == ']' {
			p.data = p.data[1:]
			if write {
				p.out.WriteByte(ch)
			}
			break
		}
		if write && i > 0 {
			p.out.WriteByte(',')
		}
		match := false
		if open == '{' {
			key := p.quoted()
			if write {
				p.writeString(key)
				p.out.WriteByte(':')
			}
			match = seek != nil && string(key.text()) == seek.key
		} else if seek != nil {
			match = seek.index == -1 || seek.index == i
		}
		if match && seek.index != -1 {
			seek = nil // only the first matching key or index wins
		}
		if err := p.value(depth+1, write || match); err != nil {
			return err
		}
	}
	if seek != nil && seek.index != -1 {
		if open == '{' {
			p.selectionErr = errors.New("missing key")
		} else {
			p.selectionErr = errors.New("index out of range")
		}
	}
	return nil
}

// Keep the original token until we actually need its decoded text.
type quoted []byte

func (p *projection) quoted() quoted {
	s := p.data
	for i := 1; ; i++ {
		switch s[i] {
		case '\\':
			i++
		case '"':
			p.data = s[i+1:]
			return s[:i+1]
		}
	}
}

func (s quoted) text() []byte {
	if bytes.IndexByte(s, '\\') < 0 {
		return s[1 : len(s)-1]
	}
	var text string
	json.Unmarshal(s, &text) // already validated
	return []byte(text)
}

func (p *projection) writeString(s quoted) {
	// Go escapes U+2028 and U+2029 even with HTML escaping disabled.
	if bytes.IndexByte(s, '\\') < 0 && bytes.IndexByte(s, 0xe2) < 0 {
		p.out.Write(s)
		return
	}
	enc := json.NewEncoder(p.out)
	enc.SetEscapeHTML(false)
	enc.Encode(string(s.text()))
	p.out.Truncate(p.out.Len() - 1) // Encoder.Encode appends LF
}

func (p *projection) number(s string, write bool) error {
	// Short integers are exact doubles and need no reformatting, except -0.
	if len(s) <= 15 && s != "-0" && !strings.ContainsAny(s, ".eE") {
		if write {
			p.out.WriteString(s)
		}
		return nil
	}
	v, err := strconv.ParseFloat(s, 64)
	// ParseFloat doesn't signal underflow. Distinguish a true zero
	// (including 0e-500) from a subnormal or rounded-to-zero number.
	mantissa := s
	if i := strings.IndexAny(s, "eE"); i >= 0 {
		mantissa = s[:i]
	}
	if err != nil || math.Abs(v) < 0x1p-1022 && strings.ContainsAny(mantissa, "123456789") {
		return errors.New("number outside cJSON range")
	}
	if !write {
		return nil
	}
	// cJSON uses 15 significant digits, falling back to 17 only when
	// that would not round-trip within one double-precision epsilon.
	if v == 0 {
		p.out.WriteByte('0')
		return nil
	}
	s = strconv.FormatFloat(v, 'g', 15, 64)
	back, err := strconv.ParseFloat(s, 64)
	if err != nil || math.Abs(v-back) > math.Max(math.Abs(v), math.Abs(back))*0x1p-52 {
		s = strconv.FormatFloat(v, 'g', 17, 64)
	}
	p.out.WriteString(s)
	return nil
}
