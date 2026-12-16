#!/usr/bin/env python3
"""Offline Normal-profile Code Mode eval. Run: python3 bench/eval_codemode.py ./firec"""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import tempfile
import time
import tty
import unittest


CALLS = [('call_read', 'let s := peek("fixture.txt")', 's: first=314159\n[... more]\n'),
         ('call_reuse', 'emit(grep(s,"second="))', 'second=271828\n')]
SENTINEL = 'LOCAL_ONLY_abcdef0123456789'
APPROVAL = (b'  read_file {"path":"fixture.txt"}\n'
            b'  Allow this file operation and share its result? [y/N] ')


def reply(provider, step):
    calling = step < len(CALLS)
    if calling:
        ident, code, _ = CALLS[step]
        args = {'code': code}
        fn = {'name': 'codemode', 'arguments': json.dumps(args)}
    text = {'type': 'text', 'text': 'done'}
    if provider == 'openai':
        item = (dict(fn, type='function_call', call_id=ident) if calling else
                {'type': 'message', 'role': 'assistant', 'content': [dict(text, type='output_text')]})
        return {'status': 'completed', 'output': [item]}
    if provider == 'openai-chat':
        msg = {'role': 'assistant', 'content': None if calling else 'done'}
        if calling:
            msg['tool_calls'] = [{'type': 'function', 'id': ident, 'function': fn}]
        return {'choices': [{'message': msg, 'finish_reason': 'tool_calls' if calling else 'stop'}]}
    if provider == 'anthropic':
        block = {'type': 'tool_use', 'id': ident, 'name': 'codemode', 'input': args} if calling else text
        return {'type': 'message', 'role': 'assistant', 'content': [block],
                'stop_reason': 'tool_use' if calling else 'end_turn'}
    item = ({'type': 'function_call', 'id': ident, 'name': 'codemode', 'arguments': args} if calling else
            {'type': 'model_output', 'content': [text]})
    return {'id': f'ix_{step}', 'status': 'requires_action' if calling else 'completed', 'steps': [item]}


class Endpoint(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_POST(self):
        step = len(self.server.requests)
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.requests.append((self.path, body))
        if step > len(CALLS):
            self.send_error(400, 'unexpected request')
            return
        if step == 1:
            # Round two must use the in-memory snapshot, not reopen the file.
            self.server.fixture.unlink()
        data = json.dumps(reply(self.server.provider, step)).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def receive(fd, server):
    end = time.monotonic() + 30
    buf = bytearray()
    while not buf.endswith((b'fire> ', b'[y/N] ')):
        ready, _, _ = select.select([fd, server], [], [], max(0, end - time.monotonic()))
        if len(buf) > 65536 or not ready:
            raise AssertionError(f'No Fire prompt: {buf[-400:]!r}')
        if server in ready:
            server.handle_request()
        if fd in ready:
            buf.extend(os.read(fd, 8192))
    return bytes(buf)


class CodeMode(unittest.TestCase):
    def drive(self, root, server, provider, model, path):
        url = f'http://127.0.0.1:{server.server_port}{path}'
        env = {'HOME': str(root), 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin',
               'FIRE_API_KEY': 'loopback-only', 'FIRE_API_URL': url, 'TERM': 'dumb', 'NO_COLOR': '1',
               'FIRE_CODE_PEEK_LINES': '1'}
        cmd = [FIREC, 'code', 'normal', '--provider', provider, '--model', model,
               '--max-model-calls', '3', '--max-run-tool-calls', '2']
        master, slave = pty.openpty()
        try:
            tty.setraw(slave)
            with subprocess.Popen(cmd, cwd=root, env=env, stdin=slave, stderr=slave,
                                  stdout=subprocess.PIPE, start_new_session=True) as proc:
                try:
                    self.assertTrue(receive(master, server).endswith(b'fire> '))
                    os.write(master, b'Inspect the two fields.\n')
                    # Approve just this complete request, never a suffix or a second read.
                    self.assertEqual(receive(master, server), APPROVAL)
                    os.write(master, b'y\n')
                    log = receive(master, server)
                    self.assertTrue(log.endswith(b'fire> '), log)
                    os.write(master, b'/quit\n')
                    out, _ = proc.communicate(timeout=10)
                    self.assertEqual(proc.returncode, 0, log)
                    self.assertEqual(out.strip(), b'done', log)
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGKILL)
                        tty.tcflush(slave, tty.TCIOFLUSH)  # On macOS, unread output keeps a killed child from exiting.
        finally:
            os.close(slave)
            os.close(master)

    def check_pair(self, provider, call, result, expected):
        ident, code, projection = expected
        if provider == 'openai-chat':
            call, = call['tool_calls']
            self.assertEqual((result['role'], result['tool_call_id']), ('tool', ident))
            args, output = json.loads(call['function']['arguments']), result['content']
            name = call['function']['name']
        elif provider == 'anthropic':
            call, = call['content']
            result, = result['content']
            self.assertEqual((result['type'], result['tool_use_id']), ('tool_result', ident))
            name, args, output = call['name'], call['input'], result['content']
        elif provider == 'google':
            self.assertEqual((result['type'], result['call_id'], result['name']),
                             ('function_result', ident, 'codemode'))
            part, = result['result']
            name, args, output = call['name'], call['arguments'], part['text']
        else:
            self.assertEqual((result['type'], result['call_id']), ('function_call_output', ident))
            name, args, output = call['name'], json.loads(call['arguments']), result['output']
        self.assertEqual(call['call_id' if provider == 'openai' else 'id'], ident)
        self.assertEqual((name, args), ('codemode', {'code': code}))
        self.assertEqual(output.partition('\n[runtime: ')[0], projection)

    def check_route(self, provider, model, path):
        with tempfile.TemporaryDirectory() as work, HTTPServer(('127.0.0.1', 0), Endpoint) as server:
            root = Path(work)
            server.fixture = root / 'fixture.txt'
            server.fixture.write_text('first=314159\n' + (SENTINEL + '\n') * 400 + CALLS[1][2])
            server.provider, server.requests = provider, []
            self.drive(root, server, provider, model, path)
        self.assertEqual(len(server.requests), 3)
        for step, (target, body) in enumerate(server.requests):
            self.assertEqual((target, body['model']), (path, model))
            tools = [t['function'] if provider == 'openai-chat' else t for t in body['tools']]
            key = 'input_schema' if provider == 'anthropic' else 'parameters'
            schemas = {t['name']: t[key] for t in tools}
            self.assertEqual(schemas['codemode']['required'], ['code'])
            self.assertEqual(schemas['codemode']['properties']['code']['type'], 'string')
            self.assertEqual(schemas['read_file']['required'], ['path'])
            # No intermediate file content, duplicate output or early second field.
            wire = json.dumps(body)
            self.assertIn('peek(', next(t['description'] for t in tools if t['name'] == 'codemode'))
            self.assertNotIn(SENTINEL, wire)
            history = body.get('input', body.get('messages'))
            for i, expected in enumerate(CALLS):
                self.assertEqual(wire.count(json.dumps(expected[2])[1:-1]), int(i < step))
                if i < step:
                    pos = len(history) - 2 * (step - i)
                    self.check_pair(provider, history[pos], history[pos + 1], expected)

    def test_peek_limits_and_utf8(self):
        with tempfile.TemporaryDirectory() as work:
            fixture = Path(work) / 'wide.txt'
            data = 'a' * 767 + 'é' + 'b' * 1000
            fixture.write_text(data)
            def run(code):
                return subprocess.run([FIREC, 'code', '--local', code], cwd=work, text=True,
                                      env={'HOME': work, 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin'},
                                      capture_output=True, timeout=15)
            result = run('let a := peek("wide.txt"); print(len(a))')
            self.assertEqual(result.stdout, 'a: ' + 'a' * 767 + '[... more]\n1769\n')
            for invalid in ('peek("wide.txt")', 'print(peek("wide.txt"))', 'let a := peek("../wide.txt")',
                            ';'.join(['let a := peek("wide.txt")'] * 9)):
                self.assertNotEqual(run(invalid).returncode, 0)

    def test_astra_responses(self):
        self.check_route('openai', 'gpt-6.3-astra', '/v1/responses')

    def test_chat_completions(self):
        self.check_route('openai-chat', 'synthetic-chat', '/v1/chat/completions')

    def test_anthropic_messages(self):
        self.check_route('anthropic', 'synthetic-messages', '/v1/messages')

    def test_google_interactions(self):
        self.check_route('google', 'synthetic-interactions', '/v1beta/interactions')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    FIREC = str(parser.parse_args().firec.resolve(strict=True))
    unittest.main(argv=[__file__], verbosity=2)
