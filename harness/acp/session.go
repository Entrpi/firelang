package main

import (
	"encoding/json"
	"io"
	"strings"
	"time"
	"unicode/utf8"
)

type submission struct {
	requests []any
	key      string
	blocks   []any
	line     []byte
}

type session struct {
	*server
	id, cwd                   string
	active, busy              bool
	updated                   time.Time
	history                   []object
	keys                      map[string]string
	queue                     []*submission
	worker                    *worker
	permission, tool, message string
	failed                    bool
}

func (s *session) update(u object) { notify("session/update", object{"sessionId": s.id, "update": u}) }
func (s *session) record(u object) {
	s.history = append(s.history, u)
	s.updated = time.Now().UTC()
	s.update(u)
}
func (s *session) snapshot() {
	state := "idle"
	if s.busy {
		state = "running"
	}
	if s.permission != "" {
		state = "requires_action"
	}
	s.update(object{"sessionUpdate": "state_update", "state": state})
}

// Do not dereference links or accept arbitrary embedded resources. Only the
// content supplied in the prompt crosses the provider boundary here.
func promptLine(blocks []any) []byte {
	var parts []string
	for _, block := range blocks {
		b := obj(block)
		switch b["type"] {
		case "text":
			text, ok := b["text"].(string)
			if !ok {
				return nil
			}
			parts = append(parts, text)
		case "resource_link":
			uri, name := str(b["uri"]), str(b["name"])
			if uri == "" || name == "" {
				return nil
			}
			parts = append(parts, "[Resource link: "+name+" — "+uri+"]")
		default:
			return nil
		}
	}
	text := strings.Join(parts, "\n")
	if strings.TrimSpace(text) == "" || strings.IndexByte(text, 0) >= 0 {
		return nil
	}
	line, _ := json.Marshal(object{"type": "user", "text": text})
	if len(line) >= 16384 {
		return nil
	}
	return append(line, '\n')
}

func (s *session) prompt(id any, p object) {
	key := str(p["idempotencyKey"])
	if p["idempotencyKey"] != nil {
		if key == "" || utf8.RuneCountInString(key) > 255 {
			invalid(id)
			return
		}
		if msg := s.keys[key]; msg != "" {
			result(id, object{"messageId": msg})
			return
		}
		for _, pending := range s.queue {
			if pending.key == key {
				pending.requests = append(pending.requests, id)
				return
			}
		}
	}
	blocks, _ := p["prompt"].([]any)
	line := promptLine(blocks)
	if line == nil {
		invalid(id)
		return
	}
	if len(s.queue) >= 16 || len(s.history) >= 4096 {
		fail(id, -32000, "Session limit reached")
		return
	}
	s.queue = append(s.queue, &submission{[]any{id}, key, blocks, line})
	s.next()
}

func (s *session) next() {
	for !s.busy && len(s.queue) > 0 {
		p := s.queue[0]
		s.queue = s.queue[1:]
		if s.worker == nil && !s.start() {
			for _, id := range p.requests {
				fail(id, -32603, "Unable to start Fire Code")
			}
			continue
		}
		s.busy = true
		msg := token()
		if p.key != "" {
			s.keys[p.key] = msg
		}
		s.record(object{"sessionUpdate": "user_message", "messageId": msg, "content": p.blocks})
		for _, id := range p.requests {
			result(id, object{"messageId": msg})
		}
		s.snapshot()
		if _, err := s.worker.in.Write(p.line); err != nil {
			s.stop()
			s.finish("error")
		}
	}
}

func reject(p *submission) {
	for _, id := range p.requests {
		fail(id, -32800, "Request cancelled")
	}
}
func (s *session) withdraw(request any) {
	if request == nil {
		return
	}
	for i, p := range s.queue {
		for _, id := range p.requests {
			if request == id {
				reject(p)
				s.queue = append(s.queue[:i], s.queue[i+1:]...)
				return
			}
		}
	}
}
func (s *session) cancel() {
	for _, p := range s.queue {
		reject(p)
	}
	s.queue = nil
	if s.busy {
		s.stop()
		s.finish("cancelled")
	}
}
func (s *session) finish(reason string) {
	if s.permission != "" {
		notify("$/cancel_request", object{"requestId": s.permission})
		s.permission = ""
	}
	if s.tool != "" {
		s.failed = true
		s.endTool()
	}
	u := object{"sessionUpdate": "state_update", "state": "idle", "stopReason": reason}
	if reason == "error" {
		u["error"] = object{"code": -32000, "message": "Fire Code turn failed; check the model, credentials and limits on stderr"}
	}
	s.busy = false
	s.message = ""
	s.update(u)
	s.next()
}

func (s *session) askPermission(event object) {
	s.permission = token()
	details, _ := json.Marshal(event["arguments"])
	s.snapshot()
	send(object{"method": "session/request_permission", "id": s.permission, "params": object{
		"sessionId": s.id, "title": "Allow read and share result with the model?",
		"description": str(event["name"]) + " " + string(details),
		"subject":     object{"type": "tool_call", "toolCall": object{"toolCallId": s.tool}},
		"options":     []object{{"optionId": "allow-once", "name": "Allow once", "kind": "allow_once"}, {"optionId": "reject-once", "name": "Reject", "kind": "reject_once"}},
	}})
}
func (s *session) decide(approved bool) {
	s.permission = ""
	answer := "n\n"
	if approved {
		answer = "y\n"
	} else {
		s.failed = true
	}
	s.snapshot()
	if _, err := io.WriteString(s.worker.in, answer); err != nil {
		s.stop()
		s.finish("error")
	}
}
func (s *session) endTool() {
	status := "completed"
	if s.failed {
		status = "failed"
	}
	s.record(object{"sessionUpdate": "tool_call_update", "toolCallId": s.tool, "status": status})
	s.tool = ""
	s.failed = false
}
