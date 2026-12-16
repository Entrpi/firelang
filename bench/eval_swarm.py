#!/usr/bin/env python3
"""Offline swarm-plan eval. Run: python3 bench/eval_swarm.py ./firec"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import subprocess
import tempfile
from threading import Barrier, BrokenBarrierError, Lock, Thread
import tty
import unittest


MODEL = 'gpt-6.3-astra'
ROUTE = '/v1/responses'


def job(name, *after):
    item = {'name': name, 'task': f'UNIQUE-{name}'}
    if after:
        item['after'] = list(after)
    return item


def reply(name, turn):
    text = {'type': 'output_text', 'text': f'REPORT-{turn}:{name}'}
    output = [{'type': 'message', 'role': 'assistant', 'content': [text]}]
    if name == 'bad':
        # Even the accompanying text must be discarded on a tool proposal.
        output.append({'type': 'function_call', 'call_id': 'call_private', 'name': 'read_file',
                       'arguments': json.dumps({'path': 'plan.json'})})
    return {'id': f'resp_private_{turn}_{name}', 'status': 'completed', 'output': output}


class Endpoint(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        wire = json.dumps(body)
        names = re.findall(r'UNIQUE-([a-z]+)', wire)
        name = names[0] if names and not body.get('tools') else 'parent'
        with self.server.lock:
            posts = self.server.requests.setdefault(name, [])
            turn = len(posts)
            posts.append((self.path, body))
        # Neither peer gets a response until both requests are in flight.
        gate = self.server.gates.get(name)
        if gate:
            try:
                gate.wait(timeout=5)
            except BrokenBarrierError:
                self.send_error(400, 'expected concurrent requests')
                return
        if name == 'parent' and turn < self.server.interruptions:
            self.send_error(400, 'interrupted before synthesis')
            return
        data = json.dumps(reply(name, turn)).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class SwarmPlan(unittest.TestCase):
    def fire(self, plan, budget, turns=1, batches=(), recovery=False):
        with tempfile.TemporaryDirectory() as work, ThreadingHTTPServer(('127.0.0.1', 0), Endpoint) as peer:
            raw = plan if isinstance(plan, str) else json.dumps(plan)
            (Path(work) / 'plan.json').write_text(raw, encoding='utf-8')
            peer.lock, peer.requests, peer.gates = Lock(), {}, {}
            peer.interruptions = 2 if recovery else 0
            for batch in batches:
                peer.gates.update(dict.fromkeys(batch, Barrier(len(batch))))
            env = {'HOME': work, 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin',
                   'FIRE_API_KEY': 'loopback-only', 'FIRE_API_URL': f'http://127.0.0.1:{peer.server_port}{ROUTE}'}
            cmd = [FIREC, 'code', 'normal', '--provider', 'openai', '--model', MODEL, '--json',
                   '--swarm-plan', 'plan.json', '--max-model-calls', str(budget)]
            lines = ''.join(json.dumps({'type': 'user', 'text': f'PROMPT-{i}'}) + '\n' for i in range(turns))
            thread = Thread(target=peer.serve_forever, args=(0.01,), daemon=True)
            thread.start()
            try:
                if recovery:
                    cmd.remove('--json')
                    result = self.resume(cmd + ['--max-run-tool-calls', '1', '-c'], work, env)
                else:
                    result = subprocess.run(cmd, input=lines, cwd=work, env=env, capture_output=True,
                                            text=True, timeout=45)
            finally:
                peer.shutdown()
                thread.join()
            self.assertFalse((Path(work) / 'denied.txt').exists())
            for name, gate in peer.gates.items():
                self.assertFalse(gate.broken, f'{name} did not run concurrently with its peers')
            return result, peer.requests

    def resume(self, cmd, work, env):
        # Fail synthesis twice. Retry once with identical inputs, then change
        # only the file feeding alpha. Re-approval is required on every retry.
        env.update(TERM='dumb', NO_COLOR='1')
        logs = []
        for tag in ('first', 'first', 'changed'):
            (Path(work) / 'sample.txt').write_text(f'private-line\nselected={tag}\n')
            master, slave = pty.openpty()
            self.addCleanup(os.close, slave)
            self.addCleanup(os.close, master)
            tty.setraw(slave)

            def receive():
                buf = b''
                while not buf.endswith((b'fire> ', b'[y/N] ')):
                    self.assertTrue(select.select([master], [], [], 10)[0], buf)
                    buf += os.read(master, 4096)
                    self.assertLess(len(buf), 65536)
                return buf

            with subprocess.Popen(cmd, cwd=work, env=env, stdin=slave, stderr=slave,
                                  stdout=subprocess.PIPE, start_new_session=True) as proc:
                try:
                    self.assertTrue(receive().endswith(b'fire> '))
                    os.write(master, b'PROMPT-0\n')
                    request = receive()
                    self.assertTrue(request.endswith(b'  read_file {"path":"sample.txt"}\n'
                                                     b'  Allow this file operation and share its result? [y/N] '), request)
                    os.write(master, b'y\n')
                    log = receive()
                    self.assertTrue(log.endswith(b'fire> '), log)
                    logs.append(log)
                    os.write(master, b'/swarm\n')
                    summary = receive()
                    self.assertIn(b'wave 2 | join <- ["alpha"]', summary)
                    self.assertIn(b'3 completed', summary)
                    self.assertNotRegex(summary, rb'UNIQUE-|REPORT-|selected=|private-line')
                    os.write(master, b'/swarm reports\n')
                    details = receive()
                    self.assertIn(b'assignment: "UNIQUE-alpha"', details)
                    self.assertIn(b'unverified: "REPORT-0:beta"', details)
                    self.assertNotIn(b'private-line', details)
                    os.write(master, b'/quit\n')
                    self.assertEqual(proc.wait(timeout=5), 0)
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGKILL)
                        tty.tcflush(slave, tty.TCIOFLUSH)  # On macOS, unread output keeps a killed child from exiting.
                        proc.wait()
            saves = list(Path(work).glob('.fire-code/*/*.swarm'))
            if tag == 'first':
                self.assertEqual(len(saves), 1, log)
                checkpoint = saves[0].read_text()
                for private in ('selected=', 'private-line', 'read_file', 'UNIQUE-', 'candidates'):
                    self.assertNotIn(private, checkpoint)
            else:
                self.assertFalse(saves, log)
        return logs

    def test_evidence_isolation_and_restart(self):
        reader = dict(job('alpha'), code='let s := read_file("sample.txt"); print(grep(s,"selected="))')
        leak = dict(job('leak'), code='print(s)')
        jobs = [reader, job('beta'), leak, job('join', 'alpha'), job('skip', 'leak')]
        logs, requests = self.fire(jobs, len(jobs) + 1, recovery=True)
        self.assertEqual({k: len(v) for k, v in requests.items()},
                         {'alpha': 2, 'beta': 1, 'join': 2, 'parent': 3}, logs)
        self.assertEqual([log.count(b': reused') for log in logs], [0, 3, 1], logs)
        self.assertNotIn('private-line', json.dumps(requests))
        for name, posts in requests.items():
            if name != 'alpha':
                self.assertNotIn('selected=', json.dumps(posts))
        for idx, tag in enumerate(('first', 'changed')):
            self.assertIn('selected=' + tag, json.dumps(requests['alpha'][idx]))
            self.assertIn(f'REPORT-{idx}:alpha', json.dumps(requests['join'][idx]))
        final = json.dumps(requests['parent'][-1][1]['input'])
        self.assertEqual(final.count('PROMPT-0'), 1)
        self.assertEqual(re.findall(r'REPORT-\d+:[a-z]+', final),
                         ['REPORT-1:alpha', 'REPORT-0:beta', 'REPORT-1:join'])

    def check_plan(self, plan, *, statuses=None, local_failures=(), turns=1, batches=()):
        result, requests = self.fire(plan, len(plan) + 1, turns, batches)
        self.assertEqual(result.returncode, 0, result.stderr)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertFalse([e for e in events if e['type'] in ('error', 'tool_call')], result.stderr)
        workers = [e for e in events if e['type'] == 'agent_output']
        expected = {j['name']: 'completed' for j in plan}
        expected.update(statuses or {})
        expected.update(dict.fromkeys(local_failures, 'failed'))
        self.assertCountEqual([(e['name'], e['status']) for e in workers], list(expected.items()) * turns)
        self.assertFalse(any(e.get('reused') for e in workers))

        attempted = [name for name, status in expected.items() if status != 'blocked' and name not in local_failures]
        accepted = [name for name, status in expected.items() if status == 'completed']
        self.assertCountEqual(requests, attempted + ['parent'])
        deps = {j['name']: j.get('after', []) for j in plan}
        for name, posts in requests.items():
            self.assertEqual(len(posts), turns, name)
            for turn, (path, body) in enumerate(posts):
                self.assertEqual((path, body['model']), (ROUTE, MODEL))
                wire = json.dumps(body)
                self.assertNotIn('resp_private_', wire)
                self.assertNotIn('call_private', wire)
                if name == 'parent':
                    history = json.dumps(body['input'])
                    self.assertIn(f'PROMPT-{turn}', history)
                    if turn:
                        self.assertIn(f'REPORT-{turn - 1}:parent', history)
                    # Declaration order differs from the execution batches.
                    self.assertEqual(re.findall(fr'REPORT-{turn}:([a-z]+)', history), accepted)
                else:
                    self.assertFalse(body.get('tools'))
                    self.assertNotIn('previous_response_id', body)
                    if turn:
                        self.assertNotIn(f'PROMPT-{turn - 1}', wire)
                    self.assertEqual(set(re.findall(r'UNIQUE-([a-z]+)', wire)), {name})
                    self.assertCountEqual(re.findall(r'REPORT-\d+:[a-z]+', wire),
                                          [f'REPORT-{turn}:{dep}' for dep in deps[name]])

        answers = [e for e in events if e['type'] == 'turn']
        self.assertCountEqual([(e['text'], e['api_calls'], e['tool_calls']) for e in answers],
                              [(f'REPORT-{i}:parent', len(attempted) + 1, 0) for i in range(turns)])

    def test_concurrent_batches_and_direct_handoffs(self):
        plan = [job('alpha'), job('beta', 'alpha'), job('gamma'), job('delta', 'gamma'),
                job('join', 'beta', 'delta')]
        self.check_plan(plan, turns=2, batches=[('alpha', 'gamma'), ('beta', 'delta')])

    def test_wait_without_sharing(self):
        plan = [job('alpha'), job('beta'), dict(job('join', 'beta'), depends_on=['alpha']),
                job('bad'), dict(job('skip'), depends_on=['bad'])]
        self.check_plan(plan, statuses={'bad': 'failed', 'skip': 'blocked'})

    def test_failed_worker_blocks_only_its_descendants(self):
        plan = [job('bad'), job('alpha'), job('mixed', 'alpha', 'bad'), job('leaf', 'mixed'),
                job('beta', 'alpha')]
        self.check_plan(plan, statuses={'bad': 'failed', 'mixed': 'blocked', 'leaf': 'blocked'})

    def test_mutating_code_fails_before_worker_request(self):
        writer = dict(job('writer'), code='write_file("denied.txt","not allowed")')
        self.check_plan([writer, job('alpha')], local_failures=['writer'])

    def test_rejected_before_inference(self):
        pair = [job('alpha'), job('beta')]
        cases = {'duplicate name': ([pair[0], dict(pair[1], name='alpha')], 3),
                 'forward reference': ([pair[0], job('beta', 'gamma'), job('gamma')], 4),
                 'malformed JSON': (json.dumps(pair) + ' trailing', 3),
                 'unknown job key': ([dict(pair[0], write_set=['x']), pair[1]], 3),
                 'cycle': ([pair[0], dict(pair[1], depends_on=['beta'])], 3),
                 'duplicate edge': ([pair[0], dict(job('beta', 'alpha'), depends_on=['alpha'])], 3),
                 'missing task': ([pair[0], {'name': 'beta'}], 3),
                 'too few': (pair[:1], 3),
                 'too many': ([job(c) for c in 'abcdefghi'], 10),
                 'no synthesis budget': (pair, 2)}
        for reason, (plan, budget) in cases.items():
            with self.subTest(reason=reason):
                result, requests = self.fire(plan, budget)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse(requests, result.stderr)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    FIREC = str(parser.parse_args().firec.resolve(strict=True))
    unittest.main(argv=[__file__], verbosity=2)
