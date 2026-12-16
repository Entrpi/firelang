#!/usr/bin/env python3
"""Offline Google Interactions wire eval. Run: python3 bench/eval_interactions.py ./firec"""
import argparse
import json
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


PRO = 'gemini-3.1-pro-preview'
CUSTOM = PRO + '-customtools'
FLASH = 'gemini-3.8-flash'
SIGNATURE = 'opaque+/sig=='
THOUGHT = {'type': 'thought', 'signature': SIGNATURE}
CALL = {'type': 'function_call', 'name': 'bash', 'id': 'call_A',
        'arguments': {'command': 'printf local-response'}}


def user(text):
    return {'type': 'user_input', 'content': text}


def output(*texts):
    return {'type': 'model_output', 'content': [{'type': 'text', 'text': t} for t in texts]}


def answer(ident, *steps, **fields):
    return dict({'id': ident, 'status': 'completed', 'steps': steps or [output('done')],
                 'usage': {'total_input_tokens': 10, 'total_output_tokens': 2,
                           'total_cached_tokens': 0, 'total_tokens': 12}}, **fields)


def event(name, **fields):
    data = json.dumps(dict(event_type=name, **fields))
    return f'event: {name}\r\ndata: {data}\r\n\r\n'


def streamed_call(created=None, complete=True):
    data = event('interaction.created', interaction=created or {'id': 'ix_A', 'model': CUSTOM})
    data += event('step.start', index=0, step={'type': 'thought'})
    data += event('step.delta', index=0, delta={'type': 'thought_summary', 'text': 'private summary'})
    data += event('step.delta', index=0, delta={'type': 'thought_signature', 'signature': SIGNATURE})
    data += event('step.stop', index=0)
    data += event('step.start', index=1, step={k: CALL[k] for k in ('type', 'name', 'id')})
    for chunk in ('{"command":"printf ', 'local-response"}'):
        data += event('step.delta', index=1, delta={'type': 'arguments_delta', 'arguments': chunk})
    data += event('step.stop', index=1)
    if complete:
        data += event('interaction.completed', interaction={'status': 'requires_action'})
        data += 'event: done\r\ndata: [DONE]\r\n\r\n'
    return data


def streamed_answer():
    data = event('interaction.created', interaction={'id': 'ix_B', 'model': CUSTOM})
    data += event('step.start', index=0, step={'type': 'model_output'})
    for chunk in ('do', 'ne'):
        data += event('step.delta', index=0, delta={'type': 'text', 'text': chunk})
    data += event('step.stop', index=0)
    data += event('interaction.completed', interaction={'status': 'completed', 'id': 'ix_B'})
    return data + 'event: done\r\ndata: [DONE]\r\n\r\n'


class Endpoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers['Content-Length']))
        self.server.requests.append((self.path, self.headers, json.loads(raw)))
        reply = self.server.replies.pop(0) if self.server.replies else (500, {'error': 'unexpected request'})
        status, body = reply if isinstance(reply, tuple) else (200, reply)
        sse = isinstance(body, str)
        data = (body if sse else json.dumps(body)).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'text/event-stream' if sse else 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Interactions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / 'home'
        self.home.mkdir()
        self.http = HTTPServer(('127.0.0.1', 0), Endpoint)
        self.addCleanup(self.http.server_close)
        thread = threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.http.shutdown)

    def fire(self, replies, *flags, model=PRO, prompt='inspect', env=None, fail=0, stdin=None):
        self.http.requests = []
        self.http.replies = list(replies)
        # No provider credentials, config, proxy, or session variables inherited.
        settings = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin',
                    'HOME': str(self.home), 'FIRE_API_KEY': 'loopback-only',
                    'FIRE_API_URL': f'http://127.0.0.1:{self.http.server_port}/v1beta/interactions'}
        settings.update(env or {})
        cmd = [FIREC, 'code', 'base', '--provider', 'google', '--model', model, *flags]
        if stdin is None:
            cmd.extend(['-p', prompt])
        proc = subprocess.run(cmd, cwd=self.root, env=settings, input=stdin or '',
                              text=True, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, fail, proc.stderr)
        self.assertEqual(len(self.http.requests), len(replies), proc.stderr)
        self.assertNotIn('loopback-only', proc.stdout + proc.stderr)
        self.bodies = []
        for path, headers, body in self.http.requests:
            self.assertEqual(path, '/v1beta/interactions')
            self.assertEqual(headers.get('x-goog-api-key'), 'loopback-only')
            self.assertNotIn('Authorization', headers)
            self.assertEqual(headers.get('Accept'), 'text/event-stream' if body.get('stream') else 'application/json')
            self.assertTrue(body['system_instruction'])
            self.assertFalse(set(body) - {'model', 'input', 'system_instruction', 'generation_config',
                                          'stream', 'store', 'tools', 'previous_interaction_id'})
            self.bodies.append(body)
        return proc

    def test_generation_and_tools(self):
        self.fire([answer('ix')])
        req, = self.bodies
        self.assertEqual(req['model'], CUSTOM)
        self.assertEqual(req['generation_config'], {'thinking_level': 'low', 'thinking_summaries': 'auto',
                                                    'tool_choice': 'validated'})
        self.assertEqual(req['input'], [user('inspect')])
        self.assertIs(req['store'], False)
        bash, = req['tools']
        self.assertEqual(set(bash), {'name', 'type', 'parameters', 'description'})
        self.assertEqual((bash['type'], bash['name']), ('function', 'bash'))
        self.assertEqual(bash['parameters']['required'], ['command'])
        self.fire([answer('ix')], '--max-run-tool-calls', '0', env={'FIRE_INTERACTIONS_THINKING': 'max'})
        req, = self.bodies
        self.assertEqual(req['model'], PRO)
        self.assertNotIn('tools', req)
        self.assertEqual(req['generation_config'], {'thinking_level': 'high', 'thinking_summaries': 'auto'})
        self.fire([], env={'FIRE_INTERACTIONS_THINKING': 'invalid'}, fail=2)

    def test_streamed_tool_and_rejected_chain(self):
        expired = {'error': {'code': 404, 'message': 'previous_interaction_id expired'}}
        run = self.fire([streamed_call(), (404, expired), streamed_answer()],
                        '--stream', '-c', '--allow-shell')
        first, delta, replay = self.bodies
        self.assertTrue(first['store'] and first['stream'])
        self.assertEqual(delta['previous_interaction_id'], 'ix_A')
        result, = delta['input']
        self.assertEqual(result, {'type': 'function_result', 'name': 'bash', 'call_id': CALL['id'],
                                  'result': [{'type': 'text', 'text': result['result'][0]['text']}]})
        self.assertIn('exit=0: local-response', result['result'][0]['text'])
        self.assertEqual(replay, dict(first, input=[user('inspect'), THOUGHT, CALL, result]))
        self.assertEqual(run.stdout.strip(), 'done')
        self.assertNotIn('private summary', run.stdout + run.stderr)
        self.assertNotIn(SIGNATURE, run.stdout + run.stderr)
        self.assertEqual(run.stderr.count('retrying once'), 1)
        self.assertIn('requests 3 | tools 1', run.stderr)
        self.fire([answer('ix_C')], '-c', prompt='again')
        self.assertEqual(self.bodies[0]['previous_interaction_id'], 'ix_B')
        self.assertEqual(self.bodies[0]['input'], [user('again')])

    def test_advisers_have_no_tools_or_chain(self):
        self.fire([answer('worker_1'), answer('worker_2'), answer('root')], '--swarm', '2', '-c')
        for req in self.bodies[:2]:
            self.assertEqual(req['model'], PRO)
            self.assertIs(req['store'], False)
            self.assertNotIn('tools', req)
            self.assertNotIn('tool_choice', req['generation_config'])
        root = self.bodies[-1]
        self.assertEqual(root['model'], CUSTOM)
        self.assertIs(root['store'], True)
        self.assertNotIn('previous_interaction_id', root)

    def test_wrong_model_and_bad_ids_force_full_tool_replay(self):
        second = dict(CALL, id='call_B', name='read_file', arguments={'path': 'fixture'})
        for metadata in ({'model': PRO}, {'previous_interaction_id': 'unknown'}):
            with self.subTest(metadata=metadata):
                self.fire([answer('ix_A', THOUGHT, CALL, second, status='requires_action', **metadata),
                           answer('ix_B')], env={'FIRE_INTERACTIONS_STORE': '1'})
                req = self.bodies[1]
                self.assertNotIn('previous_interaction_id', req)
                self.assertEqual(req['input'][:4], [user('inspect'), THOUGHT, CALL, second])
                results = req['input'][4:]
                self.assertEqual([(r['call_id'], r['name']) for r in results],
                                 [('call_A', 'bash'), ('call_B', 'read_file')])
                for result in results:
                    self.assertEqual(result['type'], 'function_result')
                    self.assertIn('Denied', result['result'][0]['text'])

    def test_saved_prefix_and_multipart_replay(self):
        steps = [output('α', 'β'), THOUGHT, output('γ')]
        proc = self.fire([answer('ix_A', *steps)], '-c', model=FLASH)
        self.assertEqual(proc.stdout.strip(), 'αβγ')
        self.assertEqual(self.bodies[0]['model'], FLASH)
        self.fire([answer('ix_B')], '-c', model=FLASH, prompt='again', env={'FIRE_INTERACTIONS_THINKING': 'medium'})
        req, = self.bodies
        self.assertNotIn('previous_interaction_id', req)
        self.assertEqual(req['input'], [user('inspect'), *steps, user('again')])
        self.assertEqual(req['generation_config']['thinking_level'], 'medium')
        path, = self.home.glob('.fire-code/*/transcript.json')
        doc = json.loads(path.read_text())
        doc['items'][0]['content'] = 'edited'
        path.write_text(json.dumps(doc))
        self.fire([answer('ix_C')], '-c', model=FLASH, env={'FIRE_INTERACTIONS_THINKING': 'medium'})
        self.assertNotIn('previous_interaction_id', self.bodies[0])
        self.assertEqual(self.bodies[0]['input'][0], user('edited'))
        self.fire([answer('ix_D')], '-c', model=FLASH, env={'FIRE_INTERACTIONS_STORE': '0'})
        self.assertIs(self.bodies[0]['store'], False)
        self.assertNotIn('previous_interaction_id', self.bodies[0])
        self.assertNotIn('google_continuation', json.loads(path.read_text()))

    def test_edited_part_boundaries_cannot_split_utf8(self):
        self.fire([answer('ix_A', output('α', 'β'))], '-c')
        path, = self.home.glob('.fire-code/*/transcript.json')
        doc = json.loads(path.read_text())
        parts = doc['items'][1]['google_order'][0]['parts']
        parts[0]['bytes'], parts[1]['bytes'] = 1, 3
        path.write_text(json.dumps(doc))
        failed = self.fire([], '-c', fail=2)
        self.assertIn('invalid saved transcript', failed.stderr)
        self.assertEqual(json.loads(path.read_text()), doc)

    def test_rejected_link_respects_model_call_limit(self):
        self.fire([answer('ix_A')], '-c')
        expired = (410, {'error': {'message': 'previous interaction gone'}})
        failed = self.fire([expired], '--max-model-calls', '1', '-c', fail=1)
        self.assertIn('model call limit', failed.stderr)
        self.fire([answer('ix_B')], '-c')
        self.assertNotIn('previous_interaction_id', self.bodies[0])

    def test_continued_prompt_usage(self):
        usage = {'total_tokens': 26, 'total_cached_tokens': 5, 'raw_prompt_token': 970,
                 'total_output_tokens': 9, 'total_thought_tokens': 7,
                 'model_invocation_token_counts': [
                     {'prompt_tokens_details': [{'tokens': 995}, {'tokens': 5}],
                      'cache_tokens_details': [{'tokens': 800}]},
                     {'prompt_tokens_details': [{'tokens': 100}], 'cache_tokens_details': [{'tokens': 80}]}]}
        stdin = ''.join(json.dumps({'type': 'user', 'text': text}) + '\n' for text in ('first', 'next'))
        proc = self.fire([answer('ix_A'), answer('ix_B', usage=usage)], '--json', '-c', stdin=stdin)
        self.assertEqual(self.bodies[1]['previous_interaction_id'], 'ix_A')
        turn = json.loads(proc.stdout.splitlines()[-1])
        self.assertEqual(turn['type'], 'turn')
        self.assertTrue(turn['usage_complete'])
        self.assertEqual(turn['session_input_tokens'], 1110)
        self.assertEqual(turn['session_output_tokens'], 18)
        self.assertEqual(turn['session_tokens'], 1128)
        self.assertEqual(turn['session_cache_read_tokens'], 880)
        self.assertEqual(turn['session_uncached_input_tokens'], 230)

    def test_gateway_errors_and_retry_limit(self):
        expired = {'error': {'code': 400, 'message': 'unknown previousInteractionId'}}
        self.fire([answer('ix_A')], '-c')
        self.fire([(429, expired)], '-c', fail=1)
        self.assertEqual(self.bodies[0]['previous_interaction_id'], 'ix_A')
        self.fire([expired, expired], '-c', fail=1)
        self.assertEqual(self.bodies[0]['previous_interaction_id'], 'ix_A')
        self.assertNotIn('previous_interaction_id', self.bodies[1])
        self.fire([answer('ix_B')], '-c')
        self.assertNotIn('previous_interaction_id', self.bodies[0])

    def test_errors_cannot_dispatch(self):
        for reply in [streamed_call(complete=False),
                      streamed_call(created={'id': 'bad', 'error': {'message': 'internal-only'}}),
                      answer('bad', CALL, status='failed'), answer('bad', dict(CALL, status='incomplete')),
                      answer('bad', CALL, CALL), answer('bad', dict(CALL, arguments='{}')),
                      answer('bad', output('no call'), status='requires_action')]:
            with self.subTest(reply=reply):
                proc = self.fire([reply], '--stream', fail=1)
                self.assertNotIn('bash [', proc.stderr)
                self.assertNotIn('internal-only', proc.stdout + proc.stderr)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    FIREC = str(parser.parse_args().firec.resolve(strict=True))
    unittest.main(argv=[__file__], verbosity=2)
