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
python3 -B bench/dropin/bench_normalized.py --candidate-dir .fire-build/dropin --threads 1
```
