#!/usr/bin/env python3
"""OpenAI Responses protocol eval using a scripted, loopback-only WebSocket peer."""
import argparse
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import struct
import subprocess
import tempfile
from threading import Thread
import unittest


A, B = 'fire.adviser.1', 'fire.adviser.2'
USAGE = {'input_tokens': 100, 'input_tokens_details': {'cached_tokens': 80},
         'output_tokens': 3, 'total_tokens': 103}
CALL = {'type': 'function_call', 'call_id': 'c1', 'name': 'bash',
        'arguments': json.dumps({'command': 'printf sample'})}


def complete(text, lane=None, ident='resp_1', output=None):
    if output is None:
        output = [{'type': 'message', 'role': 'assistant',
                   'content': [{'type': 'output_text', 'text': text}]}]
    reply = {'id': ident, 'status': 'completed', 'output': output}
    if output:
        reply['usage'] = USAGE
    return event('response.completed', lane, response=reply)


def event(kind, lane=None, **data):
    if lane is not None:
        data['stream_id'] = lane
    return dict(type=kind, **data)


def reject(lane, code='previous_response_not_found'):
    return event('error', lane, status=400, error={'code': code})


class Peer(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.posts.append(body)
        data = ('data: ' + json.dumps(complete('http')) + '\n\n').encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.close_connection = True
        self.server.headers.append((self.path, self.headers))
        if self.server.reject:
            self.send_error(426)
            return
        key = self.headers['Sec-WebSocket-Key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
        self.send_response(101)
        self.send_header('Upgrade', 'websocket')
        self.send_header('Connection', 'Upgrade')
        self.send_header('Sec-WebSocket-Accept', base64.b64encode(hashlib.sha1(key.encode()).digest()).decode())
        self.end_headers()
        self.connection.settimeout(4)
        # Each entry is the list of events to send after ONE more request.
        # An empty list withholds replies until a concurrent send arrives.
        while self.server.script:
            head = self.rfile.read(2)
            if not head or head[0] == 0x88:
                return
            assert head[0] == 0x81 and head[1] & 128
            size = head[1] & 127
            if size >= 126:
                size = int.from_bytes(self.rfile.read(2 if size == 126 else 8), 'big')
            mask = self.rfile.read(4)
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(self.rfile.read(size)))
            self.server.frames.append(json.loads(data))
            batch = self.server.script.pop(0)
            if batch is None:
                return
            for packet in batch:
                data = json.dumps(packet).encode()
                n = len(data)
                length = bytes([n]) if n < 126 else (struct.pack('!BH', 126, n) if n < 65536 else struct.pack('!BQ', 127, n))
                self.wfile.write(b'\x81' + length + data)


class Responses(unittest.TestCase):
    def fire(self, script, *args, prompts=('task',), reject_upgrade=False, invalid=False):
        with tempfile.TemporaryDirectory() as work, HTTPServer(('127.0.0.1', 0), Peer) as peer:
            peer.frames, peer.posts, peer.headers = [], [], []
            peer.script, peer.reject = list(script), reject_upgrade
            thread = Thread(target=peer.serve_forever, args=(0.01,), daemon=True)
            thread.start()
            settings = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin',
                        'HOME': work, 'FIRE_API_KEY': 'local-only', 'OPENAI_API_KEY': 'not-for-localhost',
                        'FIRE_API_URL': f'http://127.0.0.1:{peer.server_port}/v1/responses',
                        'FIRE_OPENAI_CACHE_TTL': 'off'}
            lines = ''.join(json.dumps({'type': 'user', 'text': p}) + '\n' for p in prompts)
            command = [FIREC, 'code', 'base', '--model', 'openai/gpt-4.1', '--json', '--ws', *args]
            try:
                result = subprocess.run(command, input=lines, cwd=work, env=settings,
                                        capture_output=True, text=True, timeout=20)
            finally:
                peer.shutdown()
                thread.join()
            if invalid:
                self.assertNotEqual(result.returncode, 0, result.stderr)
                self.assertFalse(peer.headers or peer.posts)
                return
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(peer.script, result.stderr)
            for path, headers in peer.headers:
                self.assertEqual(path, '/v1/responses')
                self.assertEqual(headers.get_all('Authorization'), ['Bearer local-only'])
            self.events = [json.loads(s) for s in result.stdout.splitlines()]
            self.frames, self.posts, self.connections = peer.frames, peer.posts, len(peer.headers)
            for request in self.frames:
                self.assertEqual(request['type'], 'response.create')
                self.assertFalse(request['store'])
                self.assertFalse({'background', 'stream'} & request.keys())
            self.assertTrue(self.events, result.stderr)
            return self.events[-1]

    def test_named_tools_followup_and_usage(self):
        last = self.fire([[complete('', 'main', output=[CALL])], [complete('tool answer', 'main', 'resp_2')],
                          [complete('recalled', 'main', 'resp_3')]], '--stream-id', 'main', prompts=('task', 'again'))
        self.assertEqual(self.connections, 1)
        first, tool, follow = self.frames
        self.assertEqual([r['stream_id'] for r in self.frames], ['main'] * 3)
        self.assertNotIn('previous_response_id', first)
        self.assertEqual(tool['previous_response_id'], 'resp_1')
        self.assertEqual(len(tool['input']), 1)
        self.assertEqual(tool['input'][0]['type'], 'function_call_output')
        self.assertEqual(tool['input'][0]['call_id'], 'c1')
        self.assertIn('Denied', tool['input'][0]['output'])
        self.assertEqual(follow['previous_response_id'], 'resp_2')
        self.assertEqual(follow['input'], [{'role': 'user', 'content': 'again'}])
        self.assertEqual(last['text'], 'recalled')
        self.assertEqual(last['transport'], 'websocket')
        self.assertEqual(last['session_cache_read_tokens'], 240)
        self.assertEqual(last['session_uncached_input_tokens'], 60)

    def test_default_lane_expired_id(self):
        last = self.fire([[complete('one')], [reject(None)], [complete('two')]], prompts=('task', 'again'))
        self.assertEqual(last['api_calls'], 2)
        self.assertFalse(any('stream_id' in r for r in self.frames))
        self.assertNotIn('previous_response_id', self.frames[2])
        self.assertEqual([item['content'] for item in self.frames[2]['input']], ['task', 'one', 'again'])

    def test_no_retry_after_output_or_budget(self):
        for refusal, flags in [([event('response.output_text.delta', delta='partial'), reject(None)], []),
                               ([reject(None)], ['--max-model-calls', '1']), (None, [])]:
            last = self.fire([[complete('one')], refusal], *flags, prompts=('task', 'again'))
            self.assertEqual((last['type'], last['api_calls']), ('error', 1))
            self.assertEqual(self.connections, 1)

    def test_unknown_lane_never_dispatches(self):
        for lane in ('wrong', None, 'right\x00wrong'):
            last = self.fire([[complete('', lane, output=[CALL])]], '--stream-id', 'right')
            self.assertEqual((last['type'], last['tool_calls']), ('error', 0))

    def test_multiplexed_advisers(self):
        last = self.fire([[], [event('response.output_text.delta', A, delta='hidden'),
                               complete('second', B), complete('first', A)], [complete('final')]], '--swarm', '2')
        self.assertEqual(self.connections, 1)
        self.assertEqual(last['api_calls'], 3)
        self.assertEqual(last['session_input_tokens'], 300)
        self.assertEqual([e['worker'] for e in self.events if e['type'] == 'agent_output'], [2, 1])
        self.assertFalse(any(e['type'] == 'delta' for e in self.events))
        first, second, parent = self.frames
        self.assertEqual([first['stream_id'], second['stream_id']], [A, B])
        self.assertTrue(all('tools' not in frame for frame in (first, second)))
        self.assertIn('tools', parent)
        self.assertIn('first', parent['input'][1]['content'])
        self.assertIn('second', parent['input'][2]['content'])

    def test_fork_and_recover_one_child(self):
        last = self.fire([[complete('', 'fire.seed', 'seed', [])], [], [reject(A), complete('second', B)],
                          [complete('first', A)], [complete('final')]], '--swarm', '2', '--ws-fork')
        self.assertEqual((last['api_calls'], self.connections), (5, 1))
        seed, first, second, retry, parent = self.frames
        self.assertIs(seed['generate'], False)
        self.assertEqual(seed['input'], [{'role': 'user', 'content': 'task'}])
        for child in first, second:
            self.assertEqual(child['previous_response_id'], 'seed')
            self.assertEqual(child['prompt_cache_key'], seed['prompt_cache_key'])
            self.assertEqual(len(child['input']), 1)
            self.assertIn('Adviser focus:', child['input'][0]['content'])
        self.assertEqual(retry['input'], seed['input'] + first['input'])
        self.assertFalse(any('previous_response_id' in r for r in (seed, retry, parent)))

    def test_scoped_error_preserves_other_adviser(self):
        last = self.fire([[], [reject(A, 'websocket_stream_limit_reached'), complete('second', B)],
                          [complete('final')]], '--swarm', '2')
        self.assertEqual(last['text'], 'final')
        self.assertEqual([e['status'] for e in self.events[:-1]], ['failed', 'completed'])
        self.assertFalse(last['usage_complete'])

    def test_reconnect(self):
        last = self.fire([[reject(None, 'websocket_connection_limit_reached')], [complete('ok')]])
        self.assertEqual((last['api_calls'], self.connections), (2, 2))
        self.assertEqual(self.frames[0], self.frames[1])

    def test_http_fallback_has_no_socket_fields(self):
        last = self.fire([], '--stream-id', 'foo', reject_upgrade=True, prompts=('task', 'again'))
        self.assertEqual((last['text'], self.connections, len(self.posts)), ('http', 1, 2))
        for body in self.posts:
            self.assertTrue(body['stream'])
            self.assertFalse({'type', 'stream_id', 'previous_response_id', 'generate'} & body.keys())

    def test_cumulative_response_limit(self):
        padded = event('response.in_progress', padding='x' * 530000)
        last = self.fire([[padded, padded, complete('', output=[CALL])]])
        self.assertEqual((last['type'], last['tool_calls']), ('error', 0))

    def test_limits(self):
        for lane in ('', 'a' * 257, 'a/b', 'fire.seed', A):
            self.fire([], '--stream-id', lane, '--swarm', '2', invalid=True)
        self.fire([], '--ws-fork', '--swarm', '2', '--max-model-calls', '3', invalid=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    FIREC = str(parser.parse_args().firec.resolve(strict=True))
    unittest.main(argv=[__file__], verbosity=2)
