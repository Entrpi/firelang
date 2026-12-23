"""Blood's own command-line benchmark, for bench_corpora.py --split blood.

https://github.com/anomalyco/blood (MIT) times its tools with `blood-dev
bench-cli-suite` on files it generates from fixed formulas. `build` makes the
same files and refuses to go on unless they have the SHA-256s that Blood's
tests pin for `cli-suite-corpus-v3`. `workloads` asks the same questions of
the five tools that Fire has a counterpart for (apps/bdev/bench/cli/cases.blood).

These files are synthetic and uniform: every log line has the same length and
the tree holds 10,000 tiny files. AGENTS.md rule 6 forbids to tune on such
input or to publish it as a headline. The split shows how Fire does on Blood's
own ground, next to the real files of `dev` and `held`, never in their place.
"""
import hashlib

VERSION = 'cli-suite-corpus-v3'
SHA256 = {
    'log50m.txt': '5cd8bb327d8124c941add4ff761722957628528ea7ac02b142b62b2ff62663a4',
    'events.ndjson': 'ca25d73500cfdbb3433aba9c949a497a42019a85e24788ba2d73484ad4b5a446',
    'array15m.json': '5953804a64bacc258fb5e09f4c6d46663cb25acbdb90eca970b05aaf0f0a4edc',
    'rows500k.tsv': '104747f84fcbf0f2d9f101d50854434ea1bf41c8648735b8bb92fba322ac0a65',
    'rows500k.csv': 'd0565c2f1b9249744de82701b86a6b3f8fc1de308350d3186e437b1590da1588',
    'tree': '5457079e17fd4337223bab4da202b6309663d9680e91a705afcc7aac8115fbe3',  # of its sorted names
}


def stream(s1, s2, n):
    """Blood's two linear congruential generators, joined."""
    for _ in range(n):
        s1 = (s1 * 251 + 11) % 32749
        s2 = (s2 * 241 + 7) % 32719
        yield s1 * 32719 + s2


def log_lines():
    words = 'alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu'.split()
    levels = ['ERROR', 'WARN', 'DEBUG'] + ['INFO'] * 17
    for i, r in enumerate(stream(7, 11, 500_000)):
        needle = ' NEEDLE_A' if i % 997 == 0 else ''
        yield (f'2026-12-10T12:{i // 60 % 60:02}:{i % 60:02}Z level={levels[r % 20]} svc=svc-{r % 32:02} '
               f'host=node-{r % 128:03} req={i:07} ms={r % 900 + 1:03} trace={r:08x} msg={words[r % 12]}{needle}\n')


def events():
    levels = ['info', 'warn', 'error', 'debug']
    for i, r in enumerate(stream(23, 17, 100_000), 1):
        status = 500 if r % 10 == 0 else 404 if r % 5 == 0 else 200
        yield (f'{{"id":{i},"level":"{levels[r % 4]}","status":{status},"ms":{r % 900 + 1},"user":"u{r % 99999:05}",'
               f'"path":"/api/v1/items/{r % 5000}","shard":{r % 64},"ok":{"true" if status == 200 else "false"},'
               f'"message":"request {i} completed"}}')


def rows(sep):
    regions = ['us-east', 'us-west', 'eu-west', 'eu-central', 'ap-south']
    for i, r in enumerate(stream(41, 29, 500_000), 1):
        yield sep.join((str(i), regions[r % 5], str(r % 100_000), str(r % 2000), '500' if r % 10 == 0 else '200')) + '\n'


def build(root):
    def put(name, text):
        data = text.encode()
        check(name, data)
        (root / name).write_bytes(data)

    def check(name, data):
        if hashlib.sha256(data).hexdigest() != SHA256[name]:
            raise SystemExit(f'{name} is not the file of {VERSION}')

    put('log50m.txt', ''.join(log_lines()))
    lines = list(events())
    put('events.ndjson', '\n'.join(lines) + '\n')
    put('array15m.json', '[' + ','.join(lines) + ']\n')
    put('rows500k.tsv', ''.join(rows('\t')))
    put('rows500k.csv', 'id,region,bytes,ms,status\n' + ''.join(rows(',')))
    names = []
    for i in range(10_000):
        kind = ('log', 'log', 'log', 'log', 'txt', 'txt', 'txt', 'blood', 'blood', 'json')[i % 10]
        name = f'tree/d{i // 100:02}/file_{i % 100:03}.{kind}'
        if i % 100 == 0:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(f'alpha beta gamma\nNEEDLE_A file {i}\n' if i % 37 == 0 else f'alpha beta gamma delta {i}\n')
        names.append(name + '\n')
    check('tree', ''.join(sorted(names)).encode())


def workloads(threads):
    """The rows of bench_corpora.workloads: tool, name, fire, blood and reference arguments, sorted?"""
    j = ['-j', str(threads)]
    rg = ['--no-config', *j]

    def row(tool, name, args, ref, fire=None, unordered=False):
        return dict(tool=tool, name=name, fire=fire or args, blood=args, ref=[ref, *args], sort=unordered)

    # grep -c names every file, rg and bgrep only those with a match unless told otherwise, so
    # Blood's tree_count asks for the zeros here: the same 10,000 lines from all three.
    count = [*rg, '-c', '--include-zero', 'NEEDLE_A', 'tree']
    tab = r'-F\t'
    return [
        row('fgrep', 'grep-log_count', [*rg, '-c', 'ERROR', 'log50m.txt'], 'rg', fire=[*j, '-c', 'ERROR', 'log50m.txt']),
        row('fgrep', 'grep-tree_count', count, 'rg', fire=[*j, '-r', '-c', 'NEEDLE_A', 'tree'], unordered=True),
        row('ffd', 'fd-tree_ext', [*j, '-t', 'f', '-e', 'log', '.', 'tree'], 'fd', unordered=True),
        row('ffd', 'fd-tree_match', [*j, '-t', 'f', 'file_07', 'tree'], 'fd', unordered=True),
        row('fjq', 'jq-ndjson_levels', ['-r', '.level', 'events.ndjson'], 'jq'),
        row('fjq', 'jq-ndjson_select', ['-c', 'select(.status >= 400) | {id, level, ms}', 'events.ndjson'], 'jq'),
        row('fjq', 'jq-json_array_select', ['-r', '.[] | select(.status >= 500) | .id', 'array15m.json'], 'jq'),
        row('fawk', 'awk-tsv_sum', [tab, '{s+=$3} END{printf "%.0f\\n", s}', 'rows500k.tsv'], 'awk'),
        row('fawk', 'awk-csv_errors', ['-F,', 'NR>1 && $5==500 {n++} END{print n}', 'rows500k.csv'], 'awk'),
        *(dict(tool='fdu', name='du-tree_' + name[1:], fire=[*j, name, 'tree'], blood=[*j, name, 'tree'],
               ref=['du', name, 'tree'], sort=name == '-b') for name in ('-sb', '-sk', '-b')),
    ]
