// Fire Code's stdio ACP v2 adapter. The native Fire worker owns model and
// tool execution. Only this event loop owns ACP state or writes to stdout.
package main

import (
	"bufio"
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"os/signal"
	"path/filepath"
	"sort"
	"strings"
	"syscall"
	"time"
)

type object = map[string]any

func token() string {
	var b [16]byte
	if _, err := rand.Read(b[:]); err != nil {
		panic(err)
	}
	return hex.EncodeToString(b[:])
}

func str(v any) string { s, _ := v.(string); return s }
func obj(v any) object { m, _ := v.(object); return m }
func send(m object) {
	m["jsonrpc"] = "2.0"
	if json.NewEncoder(os.Stdout).Encode(m) != nil {
		panic("ACP output closed")
	}
}
func result(id any, data object) { send(object{"id": id, "result": data}) }
func fail(id any, code int, msg string) {
	send(object{"id": id, "error": object{"code": code, "message": msg}})
}
func invalid(id any)                      { fail(id, -32602, "Invalid params") }
func notify(method string, params object) { send(object{"method": method, "params": params}) }

type server struct {
	binary, version, root string
	initialized, used     bool
	sessions              map[string]*session
	events                chan workerEvent
}

func (a *server) initialize(id any, p object) {
	if a.used {
		fail(id, -32600, "Initialization already complete")
		return
	}
	var version uint16
	v, ok := p["protocolVersion"].(json.Number)
	if !ok || json.Unmarshal([]byte(v.String()), &version) != nil {
		invalid(id)
		return
	}
	if version < 2 {
		send(object{"id": id, "error": object{"code": -32022, "message": "Unsupported protocol version", "data": object{"requested": version, "supported": []int{2}}}})
		return
	}
	info := obj(p["info"])
	if version == 2 && (obj(p["capabilities"]) == nil || str(info["name"]) == "" || str(info["version"]) == "") {
		invalid(id)
		return
	}
	a.initialized = true
	result(id, object{"protocolVersion": 2, "capabilities": object{"session": object{}}, "info": object{"name": "firecode", "title": "Fire Code", "version": a.version}})
}

func workspace(p object) bool {
	cwd := str(p["cwd"])
	if !filepath.IsAbs(cwd) || p["systemPrompt"] != nil {
		return false
	}
	for _, k := range []string{"mcpServers", "additionalDirectories", "additionalRoots"} {
		if p[k] != nil {
			if list, ok := p[k].([]any); !ok || len(list) != 0 {
				return false
			}
		}
	}
	info, err := os.Stat(cwd)
	return err == nil && info.IsDir()
}

func (a *server) list(id any, p object) {
	cwd := str(p["cwd"])
	if p["cursor"] != nil || (p["cwd"] != nil && !filepath.IsAbs(cwd)) {
		invalid(id)
		return
	}
	rows := []object{}
	for _, s := range a.sessions {
		if cwd == "" || filepath.Clean(cwd) == s.cwd {
			rows = append(rows, object{"sessionId": s.id, "cwd": s.cwd, "updatedAt": s.updated.Format(time.RFC3339Nano)})
		}
	}
	sort.Slice(rows, func(i, j int) bool {
		return a.sessions[str(rows[i]["sessionId"])].updated.After(a.sessions[str(rows[j]["sessionId"])].updated)
	})
	result(id, object{"sessions": rows})
}

func (a *server) handle(line []byte) {
	if !json.Valid(line) {
		fail(nil, -32700, "Parse error")
		return
	}
	var r object
	d := json.NewDecoder(bytes.NewReader(line))
	d.UseNumber()
	if d.Decode(&r) != nil || r["jsonrpc"] != "2.0" {
		fail(nil, -32600, "Invalid request")
		return
	}
	id, request := r["id"]
	switch id.(type) {
	case nil, string, json.Number:
	default:
		fail(nil, -32600, "Invalid id")
		return
	}
	if _, ok := r["method"]; !ok && (r["result"] != nil || r["error"] != nil) {
		for _, s := range a.sessions {
			if s.permission != "" && s.permission == id {
				outcome := obj(obj(r["result"])["outcome"])
				s.decide(r["error"] == nil && outcome["outcome"] == "selected" && outcome["optionId"] == "allow-once")
				break
			}
		}
		return
	}
	m, ok := r["method"].(string)
	if !ok {
		fail(nil, -32600, "Invalid request")
		return
	}
	p := obj(r["params"])
	sid := str(p["sessionId"])
	s := a.sessions[sid]
	if !request {
		if !a.initialized {
			return
		}
		if m == "session/cancel" && s != nil && s.active {
			s.cancel()
		}
		if m == "$/cancel_request" {
			for _, ss := range a.sessions {
				ss.withdraw(p["requestId"])
			}
		}
		return
	}
	if m == "initialize" {
		a.initialize(id, p)
		return
	}
	if !a.initialized {
		fail(id, -32600, "Initialize first")
		return
	}
	a.used = true
	if r["params"] != nil && p == nil {
		invalid(id)
		return
	}
	switch m {
	case "session/new":
		if !workspace(p) {
			invalid(id)
			return
		}
		if len(a.sessions) >= 32 {
			fail(id, -32000, "Connection session limit reached")
			return
		}
		sid = token()
		s = &session{server: a, id: sid, cwd: filepath.Clean(str(p["cwd"])), active: true, updated: time.Now().UTC(), keys: map[string]string{}}
		if os.Mkdir(filepath.Join(a.root, sid), 0700) != nil {
			fail(id, -32603, "Cannot create session")
			return
		}
		a.sessions[sid] = s
		result(id, object{"sessionId": sid})
	case "session/list":
		a.list(id, p)
	case "session/close", "session/resume", "session/prompt":
		if sid == "" {
			invalid(id)
			return
		}
		if s == nil || (!s.active && m != "session/resume") {
			fail(id, -32002, "Session not found")
			return
		}
		switch m {
		case "session/close":
			s.cancel()
			s.stop()
			s.active = false
			result(id, object{})
		case "session/resume":
			if !workspace(p) || filepath.Clean(str(p["cwd"])) != s.cwd || (p["replayFrom"] != nil && obj(p["replayFrom"])["type"] != "start") {
				invalid(id)
				return
			}
			if p["replayFrom"] != nil {
				for _, u := range s.history {
					s.update(u)
				}
				s.update(object{"sessionUpdate": "replay_complete"})
			}
			s.snapshot()
			s.active = true
			result(id, object{})
		case "session/prompt":
			s.prompt(id, p)
		}
	default:
		fail(id, -32601, "Method not found")
	}
}

func main() {
	if len(os.Args) != 3 || !filepath.IsAbs(os.Args[1]) {
		fmt.Fprintln(os.Stderr, "Use firecode acp --model provider/model")
		os.Exit(2)
	}
	root, err := os.MkdirTemp("/tmp", "fire-acp-")
	if err != nil {
		panic(err)
	}
	defer os.RemoveAll(root)
	a := &server{binary: os.Args[1], version: strings.TrimSpace(os.Args[2]), root: root, sessions: map[string]*session{}, events: make(chan workerEvent)}
	defer func() {
		for _, s := range a.sessions {
			s.stop()
		}
	}()
	signals := make(chan os.Signal, 1)
	signal.Notify(signals, os.Interrupt, syscall.SIGTERM, syscall.SIGHUP, syscall.SIGPIPE)
	lines := make(chan []byte)
	go func() {
		defer close(lines)
		in := bufio.NewScanner(os.Stdin)
		in.Buffer(nil, 1<<20)
		for in.Scan() {
			lines <- bytes.Clone(in.Bytes())
		}
		if in.Err() != nil {
			fmt.Fprintln(os.Stderr, "ACP input failed or exceeded 1 MiB")
		}
	}()
	for {
		select {
		case <-signals:
			return
		case line, ok := <-lines:
			if !ok {
				return
			}
			a.handle(line)
		case event := <-a.events:
			if event.s.worker == event.w {
				event.s.receive(event.data)
			}
		}
	}
}
