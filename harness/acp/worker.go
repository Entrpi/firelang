package main

import (
	"bufio"
	"encoding/json"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
)

// A process and its private pipes belong to exactly one ACP session. Reuse
// the worker for connection caching, bindings and tool state. Only the
// native transcript is restored after cancellation or session/close.
type worker struct {
	cmd  *exec.Cmd
	in   io.WriteCloser
	done chan struct{}
}

type workerEvent struct {
	s    *session
	w    *worker
	data object
}

func (s *session) start() bool {
	cmd := exec.Command(s.binary, "--acp-worker")
	cmd.Dir = s.cwd
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	cmd.Env = append(cmd.Environ(), "FIRE_CONTEXT_DIR="+filepath.Join(s.root, s.id), "FIRE_CONTINUE=1", "FIRE_INTERACTIONS_STORE=0")
	cmd.Stderr = os.Stderr
	in, err := cmd.StdinPipe()
	if err != nil {
		return false
	}
	out, err := cmd.StdoutPipe()
	if err != nil {
		in.Close()
		return false
	}
	if cmd.Start() != nil {
		return false
	}
	w := &worker{cmd, in, make(chan struct{})}
	s.worker = w
	go func() {
		scanner := bufio.NewScanner(out)
		scanner.Buffer(nil, 4<<20)
		for scanner.Scan() {
			var data object
			if json.Unmarshal(scanner.Bytes(), &data) != nil || data == nil {
				break
			}
			select {
			case s.events <- workerEvent{s, w, data}:
			case <-w.done:
				return
			}
		}
		select {
		case s.events <- workerEvent{s, w, nil}:
		case <-w.done:
		}
	}()
	return true
}
func (s *session) stop() {
	w := s.worker
	if w == nil {
		return
	}
	s.worker = nil
	close(w.done)
	// Kill this worker's group, including any outstanding read-only tool.
	syscall.Kill(-w.cmd.Process.Pid, syscall.SIGKILL)
	w.in.Close()
	w.cmd.Wait()
}

func (s *session) receive(data object) {
	if data == nil {
		s.stop()
		if s.busy {
			s.finish("error")
		}
		return
	}
	if !s.busy {
		return
	}
	switch data["type"] {
	case "permission":
		s.askPermission(data)
	case "tool_call":
		s.tool = token()
		s.message = ""
		s.record(object{"sessionUpdate": "tool_call_update", "toolCallId": s.tool, "name": data["name"], "title": data["name"], "status": "in_progress"})
	case "tool_failed":
		s.failed = true
	case "tool_done":
		s.endTool()
	case "delta", "turn":
		if s.message == "" {
			s.message = token()
		}
		block := object{"type": "text", "text": data["text"]}
		// A full message replaces (never appends to) its streamed chunks.
		if data["type"] == "delta" {
			s.record(object{"sessionUpdate": "agent_message_chunk", "messageId": s.message, "content": block})
		} else {
			s.record(object{"sessionUpdate": "agent_message", "messageId": s.message, "content": []object{block}})
			s.finish("end_turn")
		}
	case "error":
		s.finish("error")
	}
}
