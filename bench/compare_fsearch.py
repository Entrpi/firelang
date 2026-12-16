"""macOS: python3 bench/compare_fsearch.py directory-of-ffd-and-fgrep

Fetch pinned upstream sources and locked Rust dependencies; install nothing.
Use only examples/snap.rs's single-folder builder, never the daemon or Engine.
"""
import argparse
from hashlib import sha256
from itertools import permutations
import json
import os
from pathlib import Path
import platform
import re
import shutil
from statistics import median
import subprocess
import tempfile
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
REV = '4bc11cef48db33c45cff6578037cadb3a22bdd91'
ARCHIVE = '4c99f32f126e1405aeafc860c1dbad45f1cd966fbb96c19cc1cca4e4509a17ac'
N, ROUNDS, WARMUPS = 4096, 12, 2

# Same read-only library calls as upstream's quality and snap examples. Emit
# all results on every iteration, timing through relative path materialization.
PROBE = r'''
use fsearch::{Case, Grep, GrepMode, Query, content::Content, index::Index,
              live::Live, query::Searcher};
use std::{io::Write, path::Path, time::Instant};
fn main() {
    let a: Vec<_> = std::env::args().collect();
    let (dir, root, pat) = (Path::new(&a[1]), &a[2], &a[4]);
    let names = a[3] == "ffd";
    let live = names.then(|| Live::new(Index::load(&dir.join("index.bin")).unwrap()));
    let text = (!names).then(|| Content::open_shared(dir.join("content")));
    let prefix = format!("{root}/");
    let limit = a[5].parse().unwrap();
    let rounds = a[6].parse::<usize>().unwrap();
    for _ in 0..rounds {
        let start = Instant::now();
        let mut out = Vec::new();
        let mut emit = |p: &[u8]| {
            out.extend_from_slice(p.strip_prefix(prefix.as_bytes()).unwrap());
            out.push(b'\n');
        };
        if let Some(live) = &live {
            let mut q = Query::parse(&format!("kind:file '{pat}"), root).unwrap();
            q.limit = limit;
            q.scope = Some(root.as_bytes().to_vec());
            let mut p = Vec::new();
            for hit in (Searcher { live }).search(&q) {
                live.base.path(hit.idx as usize, &mut p);
                emit(&p);
            }
        } else {
            let mut q = Query::parse("", root).unwrap();
            q.limit = limit;
            let mut g = Grep::with_case(pat, GrepMode::Literal, Case::Sensitive).unwrap();
            g.budget = None;
            g.max_per_file = 1;
            let r = text.as_ref().unwrap().search(&g, &q);
            assert!(r.complete && r.next.is_none());
            for f in &r.files { emit(&f.path); }
        }
        let ns = start.elapsed().as_nanos();
        std::io::stdout().write_all(&out).unwrap();
        if rounds > 1 { eprintln!("{ns}"); }
    }
}
'''


def compile_reference(tmp):
    source = tmp / 'ref'
    source.mkdir()
    archive = tmp / 'source.tgz'
    url = f'https://codeload.github.com/noahdunnagan/fsearch/tar.gz/{REV}'
    subprocess.run(['curl', '-qfsSL', '--max-time', '30', url, '-o', archive], check=True)
    if sha256(archive.read_bytes()).hexdigest() != ARCHIVE:
        raise SystemExit('Unexpected upstream archive; check pinned source before building')
    subprocess.run(['tar', '-xzf', archive, '--strip-components', '1', '-C', source], check=True)
    (source / 'examples/probe.rs').write_text(PROBE)
    target = source / 'target'
    env = dict(os.environ, TMPDIR=str(tmp), CARGO_HOME=str(tmp / 'cargo'),
               CARGO_TARGET_DIR=str(target), CARGO_BUILD_BUILD_DIR=str(target))
    subprocess.run(['cargo', 'build', '--release', '--locked', '--quiet', '--target-dir', target,
                    '--example', 'snap', '--example', 'probe'], cwd=source, env=env, check=True)
    return target / 'release/examples'


def fixture(home):
    home.mkdir()
    files = {}
    for i in range(N):
        name = f'src/group {i // 64:02}/unit{i:04}.rs'
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = f'// unit {i}\n' + '// ordinary line of text\n' * (36 + i % 64)
        if i % 256 == 0:
            text += 'fn RareMarker() {}\n'
        text += 'fn CommonMarker() {}\n'
        path.write_bytes(text.encode())
        files[name] = text
    return files


def check_paths(data, expected, repeats=1):
    length = sum(map(len, expected))
    if len(data) != length * repeats:
        raise ValueError(f'Expected {length * repeats} output bytes, got {len(data)}')
    for offset in range(0, len(data), length):
        if sorted(data[offset:offset + length].splitlines(keepends=True)) != expected:
            raise ValueError('Wrong paths, duplicates or missing newline')


def benchmark(tmp, ref, tools, native):
    home, index = tmp / 'fixture', tmp / 'index'
    files = fixture(home)

    def run(args):
        start = perf_counter_ns()
        proc = subprocess.run(args, cwd=home, env={'HOME': str(home), 'TMPDIR': str(tmp)},
                              stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=30)
        return (perf_counter_ns() - start) / 1e6, proc.stdout, proc.stderr

    builds = []
    for i in range(3):
        if i:
            shutil.rmtree(index)
        ms, raw, stats = run(['/usr/bin/time', '-l', ref / 'snap', 'build', home, index])
        build = json.loads(raw)
        if build['text_docs'] != N:
            raise ValueError('Not all fixture files were indexed')
        rss = re.search(rb'(\d+)\s+maximum resident set size', stats)
        builds.append(dict(wall_ms=round(ms, 4), name_ms=round(build['names_s'] * 1000, 4),
                           content_ms=round(build['merged_s'] * 1000, 4), peak_rss_bytes=int(rss[1])))
    _, docs, _ = run([ref / 'snap', 'docs', index, home])
    check_paths(docs, sorted(f'{home / name}\n'.encode() for name in files))
    cases = []
    for tool, pattern in [('ffd', 'unit0123.rs'), ('ffd', 'unit0'),
                          ('fgrep', 'RareMarker'), ('fgrep', 'CommonMarker')]:
        names = tool == 'ffd'
        expected = sorted(f'{name}\n'.encode() for name, text in files.items()
                          if pattern in (Path(name).name if names else text))
        fire = [tools / tool, pattern, 'src'] if names else [tools / tool, '-l', pattern, *files]
        probe = [ref / 'probe', index, home, tool, pattern, str(N + 1)]
        commands = {'fire_cli_ms': fire, 'fsearch_process_ms': [*probe, '1']}
        if native:
            commands['native_cli_ms'] = [native / tool, *fire[1:]]
        samples = {key: [] for key in commands}
        orders = list(permutations(commands.items()))
        for i in range(-WARMUPS, ROUNDS):
            for key, command in orders[i % len(orders)]:
                elapsed, raw, errors = run(command)
                if errors:
                    raise ValueError(f'{key} returned stderr')
                check_paths(raw, expected)
                if i >= 0:
                    samples[key].append(elapsed)
        _, raw, ns = run([*probe, str(ROUNDS + WARMUPS)])
        check_paths(raw, expected, ROUNDS + WARMUPS)
        samples['fsearch_warm_ms'] = [int(n) / 1e6 for n in ns.splitlines()[WARMUPS:]]
        if any(len(times) != ROUNDS for times in samples.values()):
            raise ValueError('Missing samples')
        cases.append(dict(tool=tool, pattern=pattern, matches=len(expected),
                          sorted_stdout_sha256=sha256(b''.join(expected)).hexdigest(), samples=samples,
                          **{key: round(median(times), 6) for key, times in samples.items()}))
    def hashes(folder):
        return {key: sha256((folder / key).read_bytes()).hexdigest() for key in ('ffd', 'fgrep')}

    return dict(upstream='noahdunnagan/fsearch', revision=REV, platform=platform.system(),
                arch=platform.machine(), fire_sha256=hashes(tools), native_sha256=hashes(native) if native else None,
                files=N, directories_under_src=64, text_bytes=sum(map(len, files.values())),
                index_bytes=sum(p.stat().st_size for p in index.rglob('*') if p.is_file()),
                name_index_bytes=(index / 'index.bin').stat().st_size, builds=builds,
                build_note='Empty index, OS caches not flushed. snap build wall includes time -l and startup; phases internal.',
                query_note='Median ms. CLI and one-shot Rust library probe include process startup, output and exit; probe reopens index. Warm probe includes parse, search and path formatting, not process, index open or stdout. No daemon.',
                verification='Checked indexed paths and every result vs generator, sorting only. Lowercase literal name substring; case-sensitive literal content file list (-l), Fire supplied all file arguments, enumeration excluded.',
                rounds=ROUNDS, warmups=WARMUPS, cases=cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tools', type=Path, help='directory of extracted standalone tools')
    parser.add_argument('--native', type=Path, help='also time native Fire ffd and fgrep')
    args = parser.parse_args()
    tools = args.tools.resolve()
    native = args.native.resolve() if args.native else None
    if platform.system() != 'Darwin' or not all(os.access(folder / t, os.X_OK)
                                                for folder in (tools, native) if folder for t in ('ffd', 'fgrep')):
        parser.error('requires macOS and executable ffd and fgrep')
    scratch = ROOT / '.fire-build/compare-fsearch'
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as work:
        tmp = Path(work)
        report = benchmark(tmp, compile_reference(tmp), tools, native)
    result = ROOT / 'dist/bench/FSearch.json'
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text(json.dumps(report, indent=2) + '\n')
    print('Index bytes:', report['index_bytes'], 'Build ms:', [b['wall_ms'] for b in report['builds']])
    for row in report['cases']:
        print(row['tool'], row['pattern'], row['matches'], {k: row[k] for k in row['samples']})


if __name__ == '__main__':
    main()
