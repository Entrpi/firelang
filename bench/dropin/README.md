# Drop-In Conformance Suites & Normalized Benchmark

Strict differential conformance test suites and a held-out, non-uniform, matched-concurrency benchmark runner for the pure-Fire CLI drop-in replacements (`fdu`, `ffd`, `fgrep`, `fjq`, `fawk`).

## Conformance Suites

Each script takes a candidate binary path (or command name on `PATH`) on `argv[1]` and compares **stdout**, **stderr presence on errors**, and **exit code** byte-for-byte against the host reference tool with **zero custom flags** and **zero output-rewriting normalizers**. Line sorting is applied **only** where directory traversal order is inherently unspecified (`fd`, `du` multi-level/`-a`/`-d`, `grep -r`).

| Script | Reference Tool | Key Covered Semantics |
|---|---|---|
| `test_fdu.py` | `/usr/bin/du` (and `gdu` or Python GNU `-b` oracle) | `-s`, `-k`, `-a`, `-c`, `-d N`, `-b` apparent bytes (with dir `st_size`), multi-path args, `<size>\t<path>\n`, hardlink inode dedup, symlinks not followed, missing path exit `> 0` |
| `test_ffd.py` | `fd` | `-H`/`--hidden`, `-I`/`--no-ignore`, `-t f\|d\|l`, `-e ext` (excluding `foo.jpg.bak`), `-F`, `-g`, `-i`/`-s`/smart-case, `-d N`, `-p`, `.gitignore` + negation, regex, exit codes |
| `test_fgrep.py` | `/usr/bin/grep` | `-F` (1B/3B/12B/32B needles + >64 KiB lines), regex (`-E`/default), `-i`, `-v`, `-w`, `-x`, `-c`, `-l`, `-n`, `-o`, `-q`, `-m N`, `-A/-B/-C`, `-r`, `-e`, `--`, multi-file prefixing, stdin `-`, exit codes `0`/`1`/`2` |
| `test_fjq.py` | `/usr/bin/jq` | `-r`, `-c`, `-e`, `-s`, `-n`, `-S`, `null` on missing keys / out-of-range array indices (not exit 2), >2.5 MiB pretty mixed-key JSON, NDJSON streams, `\|`, `,`, `select`, `map`, `length`, `keys`, `type`, `has`, `{}`/`[]`, escapes & Unicode surrogates |
| `test_fawk.py` | `/usr/bin/awk` | `-F` (char & regex), `-v var=val`, `-f progfile`, multi-file `NR`/`FNR`, `BEGIN`/`END`, pattern-action, `$0..$NF`, `NF`/`FS`/`OFS`, floats/negatives/string-to-0 coercion, associative arrays + `for (k in a)`, `if`/`else`/`while`/`for`, `print`/`printf`, `length`/`substr`/`split`/`sub`/`gsub` |

### Self-Checking Against Host Reference Tools

```sh
python3 -B bench/dropin/test_fdu.py /usr/bin/du
python3 -B bench/dropin/test_ffd.py "$(command -v fd)"
python3 -B bench/dropin/test_fgrep.py /usr/bin/grep
python3 -B bench/dropin/test_fjq.py /usr/bin/jq
python3 -B bench/dropin/test_fawk.py /usr/bin/awk
```

Notes:
- **macOS `du -b`**: Stock `/usr/bin/du` lacks GNU `-b`. When `candidate` is `/usr/bin/du` itself and `gdu` is absent, `test_fdu.py` logs and skips `-b` cases while enforcing the strict Python GNU-`du -b` oracle (file/symlink/directory `st_size` + `(st_dev, st_ino)` hardlink dedup) for `fdu` and all other candidates.
- **`fgrep` vs `rg`**: `fgrep` targets POSIX/GNU `grep` semantics (`/usr/bin/grep`). If `/opt/homebrew/bin/rg` is passed to `test_fgrep.py`, grep-only colliding flags (`-E` encoding vs ERE, `-r` replace vs recursive, zero-count `-c`, multi-file `<stdin>` prefix) are explicitly skipped and logged; `fdu`/`fgrep` candidates run 100% of cases with zero skips.

## Normalized Benchmark Runner

`bench/dropin/bench_normalized.py` generates **held-out, non-uniform** fixtures on each run (seeded via `--seed`):
- **Access logs (`awk`)**: variable-width tab-delimited rows with variable URL lengths, query strings, non-numeric `"-"` sizes, and negative/float latencies.
- **Multi-MB JSON & NDJSON (`jq`)**: >2.5 MiB pretty-printed mixed-key-order JSON with optional nested objects/escapes/UTF-8 plus streaming NDJSON.
- **Mixed source corpus (`grep`/`rg`)**: `.fire`/`.rs`/`.py`/`.c`/`.md` files with varying line lengths, short + long literals, and ERE regexes.
- **Nested tree (`fd` & `du`)**: `.git` + nested `.gitignore` negations, hidden entries, symlinks (file/dir/broken), cross-directory hardlinks, and varied file sizes.

Concurrency defaults to `--threads 1` (single-threaded parity: `rg -j 1`, `fd -j 1`, 1v1 `awk`/`jq`/`du`), and `rg` is always passed `--no-config`.

```sh
# Reference baseline smoke check (no candidate binaries required)
python3 -B bench/dropin/bench_normalized.py --reference-only --quick

# Compare pure-Fire drop-in binaries at matched 1-thread parity
python3 -B bench/dropin/bench_normalized.py --candidate-dir .fire-build/tools --threads 1
```

## Held-Out Baseline Results (Apple Silicon, `--threads 1`, `--seed 20261225`)

Generated once from `.fire-build/tools` (built via `./examples/tools/build.sh` after `sh bootstrap/build.sh --seed`) with **zero tuning on `--seed 20261225`** (`AGENTS.md` Rule 6). Raw samples and unrounded medians live verbatim in [`results_macos_arm64.json`](results_macos_arm64.json).

### Run Metadata

- **UTC**: `2026-12-18T21:05:12.637330+00:00`
- **OS / Machine**: `Darwin 27.0` / `arm64`
- **Concurrency / Seed / Mode**: `threads: 1`, `seed: 20261225`, `quick: false`
- **Sampling**: `rounds: 6`, `warmups: 2`
- **Corpus sizes**: `access_tsv_bytes: 11669129`, `events_pretty_bytes: 3867861`, `events_ndjson_bytes: 1170188`, `corpus_all_bytes: 2382596`, `corpus_file_count: 400`, `repo_a_files: 1000`
- **Reference binaries**:
  - `du`: `/usr/bin/du`
  - `fd`: `/Users/rachpradhan/.local/bin/fd`
  - `rg`: `/opt/homebrew/Cellar/ripgrep/15.1.0/bin/rg`
  - `grep`: `/usr/bin/grep`
  - `jq`: `/usr/bin/jq`
  - `awk`: `/usr/bin/awk`

### 16-Workload Results

Values below match `results_macos_arm64.json` (ms rounded to 3 decimals and `ref/cand` to 2 decimals, matching `bench_normalized.py` output). Ratios `> 1.00x` indicate the pure-Fire binary was faster than the reference; `< 1.00x` indicates slower.

| Workload | Candidate (ms) | Reference (ms) | `ref/cand` | Parity / Notes |
|---|---:|---:|---:|---|
| `awk-access-filter-sum` | 624.109 | 208.551 | 0.33x | 1-thread vs 1-thread |
| `awk-access-status-hist` | 612.559 | 215.303 | 0.35x | 1-thread vs 1-thread; sorted for unordered `for(k in c)` |
| `awk-access-coerce-regex` | 1298.874 | 238.758 | 0.18x | 1-thread vs 1-thread |
| `jq-pretty-filter` | 78.591 | 86.938 | 1.11x | 1-thread vs 1-thread; >1 MiB pretty mixed-key JSON |
| `jq-ndjson-construct` | 120.892 | 57.252 | 0.47x | 1-thread vs 1-thread; NDJSON streaming |
| `jq-pretty-sort-keys` | 53.299 | 81.114 | 1.52x | 1-thread vs 1-thread; `-S` recursive key sort |
| `grep-short-literal-1t` | 5.387 | 5.607 | 1.04x | 1-thread vs 1-thread (`rg -j 1`) |
| `grep-long-literal-1t` | 4.821 | 5.126 | 1.06x | 1-thread vs 1-thread (`rg -j 1`) |
| `grep-regex-1t` | 100.396 | 6.006 | 0.06x | 1-thread vs 1-thread (`rg` ERE default vs `fgrep -E`) |
| `grep-multifile-matched` | 11.322 | 15.297 | 1.35x | matched concurrency (`-j 1` for `rg`) |
| `fd-ext-fire` | 46.011 | 10.056 | 0.22x | matched `-j 1` |
| `fd-regex-hidden-path` | 57.429 | 24.187 | 0.42x | matched `-j 1` |
| `fd-noignore-glob` | 46.030 | 9.740 | 0.21x | matched `-j 1` |
| `du-posix-summary-k` | 7.407 | 6.548 | 0.88x | 1-thread POSIX `-s -k` with cross-dir hardlink dedup |
| `du-posix-depth-c` | 6.723 | 6.122 | 0.91x | POSIX `-d 2 -c` |
| `du-apparent-bytes` | 7.305 | — | — | `oracle_verified`; Python GNU `du -b` oracle (`gdu` absent) |

### Candid Assessment

- **Parity**: All 16/16 workloads matched expected SHA-256 outputs with zero output-rewriting normalizers (only `awk-access-status-hist` sorts unordered `for(k in c)` output).
- **Strengths**: 5 of 15 timed head-to-head workloads beat their reference at `--threads 1`: `fjq` beats `/usr/bin/jq` on both >3.8 MiB pretty-printed mixed-key JSON workloads (`1.52x` on `-S` recursive key sort, `1.11x` on filtering), and `fgrep` beats single-threaded `rg -j 1` on all three literal-search workloads (`1.04x` short literal, `1.06x` long literal, `1.35x` multi-file). `fdu` is within ~9–12% of `/usr/bin/du` on POSIX `-d 2 -c` (`0.91x`) and `-s -k` with hardlink dedup (`0.88x`), and passes the GNU `-b` oracle (`7.305 ms`; no timed reference because `gdu` is absent on this host).
- **Gaps**: Pure-Fire v1 trails substantially on four areas:
  - `fgrep -E` regex (`0.06x`, `100.396 ms` vs `6.006 ms` for `rg -j 1`): largest gap (~16.7x slower).
  - `fawk` (`0.18x`–`0.35x`, `612.559`–`1298.874 ms` vs `208.551`–`238.758 ms` for `/usr/bin/awk`): ~2.8x–5.4x slower, widest on `awk-access-coerce-regex`.
  - `ffd` (`0.21x`–`0.42x`, `46.011`–`57.429 ms` vs `9.740`–`24.187 ms` for `fd -j 1`): ~2.4x–4.7x slower on directory walking and ignore/filter matching.
  - `fjq` NDJSON streaming (`0.47x`, `120.892 ms` vs `57.252 ms` for `/usr/bin/jq`): ~2.1x slower on `1,170,188`-byte NDJSON object construction.
