#!/usr/bin/env python3
"""Offline swarm edit eval. Run: python3 -I -B bench/eval_swarm_edit.py ./firec"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import stat
import subprocess
import sys
import tempfile
from threading import Barrier, BrokenBarrierError, Lock, Thread
import tty
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_swarm import MODEL, ROUTE, job, reply


PAIR = [dict(job('alpha'), edit='a.py'), dict(job('beta'), edit='b.py')]
PATCH = {'alpha': dict(old_string='x = "old"', new_string='x = "new"'),
         'beta': dict(old_string='y = 2', new_string='y = 3\nz = 4')}
FILES = {'a.py': ('# PRIVATE-alpha π\r\nx = "old"\r\n# end\r\n', 0o751),
         'b.py': ('# PRIVATE-beta\ny = 2', 0o640), 'other.py': ('# PRIVATE-other\nx = "old"\n', 0o600)}
CONFIRM = b'  Allow this file operation and share its result? [y/N] '


class Peer(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_POST(self):
        s = self.server
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        match = re.search(r'UNIQUE-([a-z]+)', body['input'][-1].get('content', ''))
        name = match[1] if match else 'parent'
        with s.lock:
            posts = s.requests.setdefault(name, [])
            turn = len(posts)
            posts.append((self.path, body))
        packet = reply(name, turn)
        if name == 'parent' and not turn:
            packet['output'] = [{'type': 'function_call', 'name': 'swarm', 'call_id': 'call_edit',
                                 'arguments': json.dumps({'jobs': s.jobs})}]
        elif name in PATCH:
            if s.gate:
                try:
                    s.gate.wait(timeout=5)  # Both writers must be in flight before either can reply.
                except BrokenBarrierError:
                    self.send_error(400, 'writers did not overlap')
                    return
            text = json.dumps(PATCH[name])
            if name == 'alpha':
                if s.case == 'stale':
                    # Change only unrelated bytes, leaving the proposed match unique.
                    (s.work / 'a.py').write_bytes(s.external)
                elif s.case == 'malformed':
                    text += ' trailing'
                elif s.case == 'extra path':
                    text = json.dumps(dict(PATCH[name], path='other.py'))
            packet['output'][0]['content'][0]['text'] = text
        data = json.dumps(packet).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def approval(tool, path, **args):
    data = json.dumps(dict(path=path, **args), separators=(',', ':'))
    return f'  {tool} {data}\n'.encode() + CONFIRM


class SwarmEdit(unittest.TestCase):
    def session(self, cmd, peer, env, reject):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        tty.setraw(slave)

        def receive():
            buf = b''
            while not buf.endswith((b'fire> ', b'[y/N] ')):
                self.assertTrue(select.select([master], [], [], 15)[0], buf)
                buf += os.read(master, 4096)
                self.assertLess(len(buf), 65536)
            self.assertNotIn(b'PRIVATE-', buf)
            return buf

        with subprocess.Popen(cmd, cwd=peer.work, env=env, stdin=slave, stderr=slave,
                              stdout=subprocess.PIPE, start_new_session=True) as proc:
            try:
                greeting = receive()
                self.assertTrue(greeting.endswith(b'fire> '), greeting)
                os.write(master, b'PROMPT-0\n')
                # Reads precede dispatch; proposals settle in declaration order, not reply order.
                if not reject:
                    for j in PAIR:
                        log = receive()
                        self.assertTrue(log.endswith(approval('read_file', j['edit'])), log)
                        os.write(master, b'y\n')
                    for j in PAIR:
                        name = j['name']
                        if name == 'alpha' and peer.case in ('malformed', 'extra path', 'duplicate'):
                            continue
                        log = receive()
                        self.assertTrue(log.endswith(approval('edit_file', j['edit'], **PATCH[name])), log)
                        os.write(master, b'n\n' if name == 'alpha' and peer.case == 'deny' else b'y\n')
                log = receive()
                self.assertTrue(log.endswith(b'fire> '), log)
                if not reject:
                    self.assertIn(b'  swarm | ', log)
                os.write(master, b'/quit\n')
                self.assertEqual(proc.wait(timeout=5), 0, log)
                self.assertIn(b'REPORT-1:parent', proc.stdout.read())
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
                    tty.tcflush(slave, tty.TCIOFLUSH)  # On macOS, unread output keeps a killed child from exiting.
                    proc.wait()

    def fire(self, case, jobs=PAIR, *, reject=False):
        files = FILES.copy()
        if case == 'duplicate':
            files['a.py'] = (FILES['a.py'][0] + 'x = "old"\n', 0o751)
        with tempfile.TemporaryDirectory() as work, ThreadingHTTPServer(('127.0.0.1', 0), Peer) as peer:
            peer.work, peer.jobs, peer.case = Path(work), jobs, case
            peer.requests, peer.lock = {}, Lock()
            peer.gate = Barrier(2) if case == 'ok' else None
            peer.external = (files['a.py'][0] + '# external change\n').encode()
            for path, (text, mode) in files.items():
                (peer.work / path).write_bytes(text.encode())
                (peer.work / path).chmod(mode)
            env = {'HOME': work, 'TERM': 'dumb', 'NO_COLOR': '1', 'FIRE_API_KEY': 'loopback-only',
                   'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin',
                   'FIRE_API_URL': f'http://127.0.0.1:{peer.server_port}{ROUTE}'}
            cmd = [FIREC, 'code', 'normal', '--provider', 'openai', '--model', MODEL, '--swarm', 'auto',
                   '--swarm-trace', '--max-model-calls', '12', '--plan' if case == 'plan' else '--build']
            if case != 'no flag':
                cmd += ['--swarm-edit', 'a.py', '--swarm-edit', 'b.py']
            thread = Thread(target=peer.serve_forever, args=(0.01,), daemon=True)
            thread.start()
            try:
                if case == 'plan':
                    run = subprocess.run(cmd, cwd=work, env=env, input=b'', capture_output=True, timeout=15)
                    self.assertGreater(run.returncode, 0)
                    self.assertIn(b'--swarm-edit', run.stderr)
                    self.assertFalse(peer.requests)
                else:
                    self.session(cmd, peer, env, reject)
            finally:
                peer.shutdown()
                thread.join()
            if peer.gate:
                self.assertFalse(peer.gate.broken)
            for path, (text, mode) in files.items():
                expected = text.encode()
                if not reject and (path == 'b.py' or (path == 'a.py' and case == 'ok')):
                    patch = PATCH['alpha' if path == 'a.py' else 'beta']
                    expected = text.replace(patch['old_string'], patch['new_string']).encode()
                if path == 'a.py' and case == 'stale':
                    expected = peer.external
                actual = peer.work / path
                self.assertEqual(actual.read_bytes(), expected, path)
                self.assertEqual(stat.S_IMODE(actual.stat().st_mode), mode, path)

        if case == 'plan':
            return
        for posts in peer.requests.values():
            for route, body in posts:
                self.assertEqual((route, body['model']), (ROUTE, MODEL))
        parents = peer.requests.pop('parent', [])
        self.assertEqual(len(parents), 2)
        self.assertNotIn('PRIVATE-', json.dumps(parents))
        swarm, = [t for t in parents[0][1]['tools'] if t['name'] == 'swarm']
        fields = swarm['parameters']['properties']['jobs']['items']['properties']
        if case == 'no flag':
            self.assertNotIn('edit', fields)
        else:
            self.assertCountEqual(fields['edit']['enum'], ['a.py', 'b.py'])
        result = parents[1][1]['input'][-1]
        self.assertEqual((result['type'], result['call_id']), ('function_call_output', 'call_edit'))
        output = result['output'].partition('\n[runtime:')[0]
        if reject:
            self.assertFalse(peer.requests)
            self.assertRegex(output, r'(?i)swarm|denied|invalid|error|expected|requires')
            self.assertNotIn('"completed"', output)
            return

        rows = json.loads(output)
        self.assertCountEqual([row['name'] for row in rows], [j['name'] for j in jobs])
        by_name = {row['name']: row for row in rows}
        self.assertCountEqual(peer.requests, [j['name'] for j in jobs if j['name'] not in ('skip', 'leaf')])
        for j in jobs:
            name = j['name']
            row = by_name[name]
            status = 'failed' if name == 'alpha' and case != 'ok' else 'completed'
            if name in ('skip', 'leaf'):
                status = 'blocked'
            self.assertEqual(row['status'], status, row)
            if status == 'completed':
                self.assertTrue(row['report'].strip())
                if 'edit' in j:
                    self.assertIs(row.get('verified'), True)
                    self.assertEqual(row['patch'], dict(path=j['edit'], **PATCH[name]))
            else:
                self.assertTrue(row['reason'].strip())
                self.assertNotIn('report', row)
                self.assertNotIn('patch', row)
                self.assertFalse(row.get('verified'))
            if status == 'blocked':
                continue
            ((_, body),) = peer.requests[name]
            self.assertFalse(body.get('tools'))
            self.assertNotIn('previous_response_id', body)
            content = body['input'][-1]['content']
            self.assertTrue(content.startswith('PROMPT-0'))
            assignment = json.loads(content[len('PROMPT-0'):])
            self.assertEqual(assignment['task'], j['task'])
            self.assertEqual(assignment['reports'], {k: by_name[k]['report'] for k in j.get('after', [])})
            self.assertEqual(re.findall('PRIVATE-([a-z]+)', json.dumps(body)), [name] if 'edit' in j else [])
            if 'edit' in j:
                self.assertEqual(assignment['edit'], j['edit'])
                self.assertEqual(assignment['evidence'], files[j['edit']][0])

    def test_two_concurrent_writers(self):
        self.fire('ok')

    def test_denial_blocks_only_descendants(self):
        self.fire('deny', [PAIR[0], job('skip', 'alpha'), PAIR[1], job('leaf', 'skip'), job('review', 'beta')])

    def test_refused_edits(self):
        for case in ('stale', 'malformed', 'extra path', 'duplicate'):
            with self.subTest(case=case):
                self.fire(case)

    def test_whole_swarm_rejected_before_reads(self):
        for case, changes in [('no flag', {}), ('plan', {}), ('unlisted', dict(edit='other.py')),
                              ('conflict', dict(edit='a.py')), ('wrong type', dict(edit=['b.py'])),
                              ('empty', dict(edit='')), ('edit and code', dict(code='print("test")'))]:
            with self.subTest(case=case):
                self.fire(case, [PAIR[0], dict(PAIR[1], **changes)], reject=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    FIREC = str(parser.parse_args().firec.resolve(strict=True))
    unittest.main(argv=[__file__], verbosity=2)
