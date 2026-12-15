#!/usr/bin/env python3
"""Offline native Messages eval. Run: python3 bench/eval_anthropic.py ./firec"""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
from threading import Thread


MODEL = 'claude-sonnet-5-5'
CACHE = {'type': 'ephemeral'}
USAGE = {'input_tokens': 3, 'cache_creation_input_tokens': 7,
         'cache_read_input_tokens': 90, 'output_tokens': 4}


def text(value):
    return {'type': 'text', 'text': value}


def proposal(number):
    return {'type': 'tool_use', 'name': 'bash', 'id': 'toolu_' + str(number),
            'input': {'command': 'printf test' + str(number)}}


# More than 20 blocks since the previous breakpoint. Signatures must be
# independent; one signed block deliberately has an empty summary.
BATCH = [{'type': 'thinking', 'thinking': 'private summary', 'signature': 'signed-one'},
         text('café'), proposal(1), {'type': 'redacted_thinking', 'data': 'private ciphertext'},
         {'type': 'thinking', 'thinking': '', 'signature': 'signed-two'},
         *[text(str(i)) for i in range(16)], proposal(2)]
ANSWER = [{'type': 'thinking', 'thinking': 'private note', 'signature': 'signed-end'},
          text('all '), text('done')]


def response(blocks, reason='end_turn'):
    return {'type': 'message', 'role': 'assistant', 'content': blocks,
            'stop_reason': reason, 'usage': USAGE}


def stream(blocks, reason='end_turn'):
    start = response([], None)
    start['usage'] = dict(USAGE, cache_read_input_tokens=0, output_tokens=1)
    events = [{'type': 'message_start', 'message': start}, {'type': 'ping'}]
    for i, block in enumerate(blocks):
        initial = block.copy()
        parts = []
        for field, kind in [('text', 'text_delta'), ('thinking', 'thinking_delta'),
                            ('signature', 'signature_delta'), ('input', 'input_json_delta')]:
            if field not in block:
                continue
            value = initial.pop(field)
            if field == 'input':
                value = json.dumps(value)
                field = 'partial_json'
                initial['input'] = {}
            elif field != 'signature':
                initial[field] = ''
            for chunk in (value[:2], value[2:]):
                if chunk:
                    parts.append({'type': 'content_block_delta', 'index': i,
                                  'delta': {'type': kind, field: chunk}})
        events.append({'type': 'content_block_start', 'index': i, 'content_block': initial})
        events.extend(parts)
        events.append({'type': 'content_block_stop', 'index': i})
    events.extend([{'type': 'message_delta', 'delta': {'stop_reason': reason},
                    'usage': {'output_tokens': 4, 'cache_read_input_tokens': 90}},
                   {'type': 'message_stop'}])
    return events


class Endpoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.received.append((self.path, self.headers, body))
        if not self.server.replies:
            self.send_error(400, 'extra request')
            return
        reply = self.server.replies.pop(0)
        if isinstance(reply, list):
            mime = 'text/event-stream'
            data = ''.join('event: {}\ndata: {}\n\n'.format(e['type'], json.dumps(e)) for e in reply)
        else:
            mime = 'application/json'
            data = json.dumps(reply)
        payload = data.encode()
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def run(firec, replies, prompts=('check',), model=MODEL, cache='', effort='', restart=False):
    streaming = isinstance(replies[0], list)
    command = [str(firec), 'code', 'base', '--provider', 'anthropic', '--model', model,
               '--json', '--max-model-calls', '2', '--max-run-tool-calls', '2']
    if streaming:
        command.append('--stream')
    if restart:
        command.append('-c')
    # JSON mode denies the proposed shell calls. Test the real dispatch and
    # grouped result path without executing commands or inheriting credentials.
    with tempfile.TemporaryDirectory() as work, HTTPServer(('127.0.0.1', 0), Endpoint) as server:
        home = Path(work).resolve() / 'home'
        home.mkdir(mode=0o700)
        server.received, server.replies = [], list(replies)
        worker = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        env = {'HOME': str(home), 'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
               'FIRE_API_URL': 'http://127.0.0.1:{}/v1/messages'.format(server.server_port),
               'FIRE_API_KEY': 'synthetic-loopback-only', 'ANTHROPIC_API_KEY': 'must-not-forward',
               'FIRE_ANTHROPIC_CACHE': cache, 'FIRE_ANTHROPIC_EFFORT': effort}
        lines = [json.dumps({'type': 'user', 'text': p}) + '\n' for p in prompts]
        events = []
        try:
            for batch in (lines if restart else [''.join(lines)]):
                result = subprocess.run(command, cwd=work, env=env, input=batch, text=True,
                                        capture_output=True, timeout=60)
                assert result.returncode == 0, result.stderr
                for phrase in ('private summary', 'private ciphertext', 'private note', 'signed-',
                               'synthetic-loopback-only', 'must-not-forward'):
                    assert phrase not in result.stdout + result.stderr, 'private data rendered'
                events.extend(json.loads(line) for line in result.stdout.splitlines())
        finally:
            server.shutdown()
            worker.join()
        assert len(server.received) == len(replies), (len(server.received), result.stderr)
        requests = []
        for path, headers, body in server.received:
            assert path == '/v1/messages' and headers['anthropic-version'] == '2023-06-01'
            assert headers.get_all('x-api-key') == ['synthetic-loopback-only']
            if restart:
                assert headers['anthropic-beta'] == 'thinking-binding-controls-2026-08-01'
            assert 'Authorization' not in headers and 'must-not-forward' not in str(headers)
            assert headers['Accept'] == ('text/event-stream' if streaming else 'application/json')
            assert body.get('stream', False) == streaming and body['model'] == model
            assert 'tool_choice' not in body and 'prompt_cache_key' not in body
            requests.append(body)
        return requests, events


def walkthrough(firec, streaming):
    encode = stream if streaming else response
    requests, events = run(firec, [encode(BATCH, 'tool_use'), encode(ANSWER), encode([text('again')])],
                           ('first', 'follow-up'))
    first, second, third = requests
    for i, body in enumerate(requests):
        assert body['thinking'] == {'type': 'adaptive', 'display': 'summarized',
                                    'block_binding': {'prefix_mismatch_behavior': 'drop_block'}}
        assert body['max_tokens'] == (64000 if streaming else 16000)
        assert body['output_config'] == {'effort': 'medium'}
        assert body['system'] == first['system'] and body['system'][0]['cache_control'] == CACHE
        assert body['tools'] == first['tools'] and body['tools'][0]['name'] == 'bash'
        assert body['tools'][0]['input_schema']['type'] == 'object'
        assert json.dumps(body).count('"cache_control"') == (2 if i == 0 else 3)
    assert first['messages'] == [{'role': 'user', 'content': [dict(text('first'), cache_control=CACHE)]}]
    assert second['messages'][:1] == first['messages']
    assert second['messages'][1] == {'role': 'assistant', 'content': BATCH}
    results = second['messages'][2]
    assert len(second['messages']) == 3 and results['role'] == 'user'
    assert [p['tool_use_id'] for p in results['content']] == ['toolu_1', 'toolu_2']
    assert all(p['type'] == 'tool_result' and 'Denied' in p['content'] for p in results['content'])
    assert 'cache_control' not in results['content'][0] and results['content'][1]['cache_control'] == CACHE
    assert third['messages'][0]['content'] == [text('first')]
    assert third['messages'][1:3] == second['messages'][1:3]
    assert third['messages'][3:] == [{'role': 'assistant', 'content': ANSWER},
                                    {'role': 'user', 'content': [dict(text('follow-up'), cache_control=CACHE)]}]
    assert [e['id'] for e in events if e['type'] == 'tool_call'] == ['toolu_1', 'toolu_2']
    turns = [e for e in events if e['type'] == 'turn']
    assert [(e['text'], e['api_calls'], e['tool_calls']) for e in turns] == [('all done', 2, 2), ('again', 1, 0)]
    for n, event in enumerate(turns, 2):
        assert event['usage_complete'] and event['session_tokens'] == n * 104
        assert event['session_input_tokens'] == n * 100 and event['session_output_tokens'] == n * 4
        assert event['session_cache_read_tokens'] == n * 90 and event['session_uncached_input_tokens'] == n * 10
    delta = ''.join(e['text'] for e in events if e['type'] == 'delta')
    assert delta == (''.join(b.get('text', '') for b in BATCH) + 'all doneagain' if streaming else '')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    parser.add_argument('--restart', action='store_true', help='also verify -c replay and binding beta header')
    args = parser.parse_args()
    firec = args.firec.resolve(strict=True)
    walkthrough(firec, False)
    walkthrough(firec, True)
    if args.restart:
        saved, events = run(firec, [stream(BATCH, 'tool_use'), stream(ANSWER), stream([text('again')])],
                            ('first', 'follow-up'), restart=True)
        assert saved[2]['messages'][1]['content'] == BATCH and saved[2]['messages'][3]['content'] == ANSWER
        assert [e['tool_calls'] for e in events if e['type'] == 'turn'] == [2, 0]
    legacy, _ = run(firec, [response([text('ok')])], model='claude-sonnet-4-20250514', cache='off')
    assert 'cache_control' not in json.dumps(legacy) and 'thinking' not in legacy[0]
    assert isinstance(legacy[0]['system'], str) and 'output_config' not in legacy[0]
    high, _ = run(firec, [stream([text('ok')])], model='claude-opus-5-5', effort='max', cache='1h')
    assert high[0]['max_tokens'] == 128000 and high[0]['output_config']['effort'] == 'max'
    assert high[0]['system'][0]['cache_control'] == dict(CACHE, ttl='1h')
    assert high[0]['messages'][0]['content'][0]['cache_control'] == dict(CACHE, ttl='1h')
    complete = stream([proposal(1)], 'tool_use')
    broken = stream([proposal(1)], 'tool_use')
    broken[3]['delta']['partial_json'] = '!'
    unsigned = {'type': 'thinking', 'thinking': 'private summary'}
    for bad in (complete[:-1], complete[:-3] + complete[-2:], broken,
                stream([proposal(1)], 'max_tokens'), stream([proposal(1)], 'end_turn'),
                response([unsigned, proposal(1)], 'tool_use'), stream([unsigned, proposal(1)], 'tool_use'),
                stream([dict(proposal(1), input={'command': 'printf a\x00b'})], 'tool_use')):
        _, events = run(firec, [bad])
        assert [e['type'] for e in events] == ['error'] and events[0]['tool_calls'] == 0, events
    print('Anthropic offline PASS: JSON + SSE tool rounds, signed replay, cache, usage, model options, 8 rejected batches')


if __name__ == '__main__':
    main()
