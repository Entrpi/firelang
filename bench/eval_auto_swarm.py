#!/usr/bin/env python3
"""Offline auto-swarm eval. Run: python3 -I -B bench/eval_auto_swarm.py ./firec"""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from threading import Thread
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))  # Also under python -I.
from eval_swarm import MODEL, ROUTE, job, reply


class Peer(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        # Classify by assignment, not by whether tools leaked to a worker.
        match = re.search(r'UNIQUE-([a-z]+)', body['input'][-1].get('content', ''))
        name = match[1] if match else 'parent'
        posts = self.server.requests.setdefault(name, [])
        i = len(posts)
        posts.append((self.path, body))
        packet = reply(name, i)
        if name == 'parent' and i < len(self.server.plans) and self.server.plans[i] is not None:
            packet['output'] = [{'type': 'function_call', 'call_id': f'call_{i}', 'name': 'swarm',
                                 'arguments': json.dumps({'jobs': self.server.plans[i]})}]
        data = json.dumps(packet).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class AutoSwarm(unittest.TestCase):
    def fire(self, *plans, budget=12, auto=True):
        # Each plan scripts one parent reply; None ends a turn. Always finish with an answer.
        with tempfile.TemporaryDirectory() as work, HTTPServer(('127.0.0.1', 0), Peer) as peer:
            peer.plans, peer.requests = plans, {}
            sample = Path(work) / 'sample.txt'
            sample.write_text('LOCAL-SECRET')
            env = {'HOME': work, 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin',
                   'FIRE_API_KEY': 'loopback-only', 'FIRE_API_URL': f'http://127.0.0.1:{peer.server_port}{ROUTE}'}
            cmd = [FIREC, 'code', 'normal', '--provider', 'openai', '--model', MODEL, '--json',
                   '--max-model-calls', str(budget)]
            if auto:
                cmd += ['--swarm', 'auto', '--swarm-trace']
            lines = ''.join(json.dumps({'type': 'user', 'text': f'PROMPT-{i}'}) + '\n'
                            for i in range(1 + plans.count(None)))
            thread = Thread(target=peer.serve_forever, args=(0.01,), daemon=True)
            thread.start()
            try:
                result = subprocess.run(cmd, input=lines, cwd=work, env=env, capture_output=True,
                                        text=True, timeout=45)
            finally:
                peer.shutdown()
                thread.join()
            self.assertFalse((Path(work) / 'denied.txt').exists())
            self.assertEqual(sample.read_text(), 'LOCAL-SECRET')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('LOCAL-SECRET', json.dumps(peer.requests) + result.stdout + result.stderr)
        self.events = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertFalse([e for e in self.events if e['type'] == 'error'], result.stderr)
        self.assertEqual([e['text'] for e in self.events if e['type'] == 'turn'],
                         [f'REPORT-{i}:parent' for i, p in enumerate((*plans, None)) if p is None], result.stderr)
        self.assertEqual(self.events[-1]['type'], 'turn')
        self.assertEqual([(e['id'], e['name']) for e in self.events if e['type'] == 'tool_call'],
                         [(f'call_{i}', 'swarm') for i, p in enumerate(plans) if p is not None])
        self.trace = [e for e in self.events if e['type'] in ('agent_start', 'agent_output', 'swarm_end')]
        self.assertNotRegex(json.dumps(self.trace), r'PROMPT-|UNIQUE-|EVIDENCE-|REPORT-|sample\.txt|write_file')
        for name, posts in peer.requests.items():
            for path, body in posts:
                self.assertEqual((path, body['model']), (ROUTE, MODEL))
                if name != 'parent':
                    self.assertFalse(body.get('tools'))
        parents = [body for _, body in peer.requests.pop('parent', [])]
        self.assertEqual(len(parents), len(plans) + 1, result.stderr)
        tools = [t for t in parents[0]['tools'] if t['name'] == 'swarm']
        self.assertEqual(len(tools), int(auto))
        if auto:
            self.assertEqual(tools[0]['parameters']['properties']['jobs']['type'], 'array')
        self.workers = peer.requests
        self.outputs = []
        for i, plan in enumerate(plans):
            if plan is not None:
                item = parents[i + 1]['input'][-1]
                self.assertEqual((item['type'], item['call_id']), ('function_call_output', f'call_{i}'))
                output = item['output'].partition('\n[runtime:')[0]
                self.assertTrue(output.strip())
                self.outputs.append(output)

    def check_run(self, expected):
        self.assertCountEqual(self.workers, [k for k, v in expected.items() if v == 'completed'])
        self.assertTrue(all(len(posts) == 1 for posts in self.workers.values()))
        reports = json.dumps(json.loads(self.outputs[0]))
        for name, status in expected.items():
            self.assertIn(json.dumps(name), reports)
            self.assertIn(json.dumps(status), reports)
            self.assertEqual(json.dumps(f'REPORT-0:{name}') in reports, status == 'completed')
        done = [e for e in self.trace if e['type'] == 'agent_output']
        self.assertCountEqual([(e['name'], e['status']) for e in done], expected.items())
        self.assertEqual(sum(e['type'] == 'swarm_end' for e in self.trace), 1)
        end = self.trace[-1]
        self.assertEqual(end['type'], 'swarm_end')
        for status in ('completed', 'failed', 'blocked', 'reused'):
            self.assertEqual(end[status], list(expected.values()).count(status))

    def test_trace_and_handoff(self):
        plan = [dict(job('alpha'), code='emit(cat("EVIDENCE-","private"))'), job('beta'),
                dict(job('join', 'alpha'), depends_on=['beta'])]
        self.fire(plan, budget=5)
        self.check_run(dict.fromkeys(('alpha', 'beta', 'join'), 'completed'))
        turn = self.events[-1]
        self.assertEqual((turn['api_calls'], turn['tool_calls']), (5, 1))
        self.assertEqual([e['type'] for e in self.trace],
                         ['agent_start'] * 2 + ['agent_output'] * 2 + ['agent_start', 'agent_output', 'swarm_end'])
        for i, task in enumerate(plan, 1):
            name = task['name']
            wire = json.dumps(self.workers[name])
            self.assertEqual(re.findall(r'UNIQUE-([a-z]+)', wire), [name])
            self.assertEqual('EVIDENCE-private' in wire, name == 'alpha')
            self.assertEqual(re.findall(r'REPORT-0:([a-z]+)', wire), task.get('after', []))
            start, done = [e for e in self.trace if e.get('name') == name]
            for event in (start, done):
                self.assertEqual((event['worker'], event['wave']), (i, 2 if i == 3 else 1))
            self.assertGreaterEqual(done['elapsed_ms'], 0)
            self.assertEqual((start['reads'], start['evidence_bytes']), (0, len('EVIDENCE-private') if i == 1 else 0))
            for edge in ('after', 'depends_on'):
                self.assertEqual(start[edge], task.get(edge, []))

    def test_local_projection(self):
        source = json.dumps('alias = west\r\nwest.id2=decoy\nwest.id = ok\nother=never-send')
        exact = dict(job('lookup'), code=f'let s := trim({source}); print(lookup(s,cat(lookup(s,"alias"),".id")))')
        duplicate = dict(job('duplicate'), code='print(lookup("k=a\\nk=b","k"))')
        self.fire([exact, duplicate])
        self.check_run({'lookup': 'completed', 'duplicate': 'failed'})
        wire = json.dumps(self.workers['lookup'])
        self.assertIn('ok', wire)
        self.assertNotIn('never-send', wire)

    def test_json_read_denied(self):
        reader = dict(job('reader'), code='print(read_file("sample.txt"))')
        self.fire([reader, job('skip', 'reader'), job('independent')])
        self.check_run({'reader': 'failed', 'skip': 'blocked', 'independent': 'completed'})

    def test_rejections_are_tool_results(self):
        pair = [job('alpha'), job('beta')]
        writer = dict(job('writer'), code='write_file("denied.txt","forbidden")')
        for reason, plan, options in [('off', pair, {'auto': False}), ('no final call', pair, {'budget': 3}),
                                      ('too few', pair[:1], {}), ('too many', [job(c) for c in 'abcdefghi'], {}),
                                      ('cycle', [pair[0], job('beta', 'beta')], {}),
                                      ('malformed', [writer, {'name': 'missing'}], {}),
                                      ('write', [writer, job('skip', 'writer')], {})]:
            with self.subTest(reason=reason):
                self.fire(plan, **options)
                self.assertFalse(self.workers)
                self.assertNotIn('REPORT-', self.outputs[0])
                self.assertRegex(self.outputs[0], r'(?i)unknown|denied|invalid|error|failed|expected|swarm|budget')
                self.assertFalse(any(e['type'] == 'agent_start' for e in self.trace))

    def test_one_swarm_per_turn(self):
        pair = [job('alpha'), job('beta')]
        self.fire(pair, pair, None, pair)
        self.assertEqual({k: len(v) for k, v in self.workers.items()}, {'alpha': 2, 'beta': 2})
        self.assertIn('REPORT-0:alpha', self.outputs[0])
        self.assertNotIn('REPORT-', self.outputs[1])
        self.assertIn('REPORT-1:alpha', self.outputs[2])

    def test_direct_answer(self):
        self.fire()
        self.assertFalse(self.workers or self.trace)
        self.assertEqual([e['type'] for e in self.events], ['swarm_skipped', 'turn'])
        self.assertEqual((self.events[-1]['api_calls'], self.events[-1]['tool_calls']), (1, 0))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    FIREC = str(parser.parse_args().firec.resolve(strict=True))
    unittest.main(argv=[__file__], verbosity=2)
