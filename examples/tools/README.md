# Five Fire utilities and a source navigator

Build on Apple Silicon with the bootstrapped compiler, macOS Command Line Tools and cJSON (`brew install cjson`). From the repository root:

```sh
./examples/tools/build.sh
t=.fire-build/tools
"$t/fgrep" -n requires examples/ring.fire
"$t/ffd" .fire examples
"$t/fdu" examples/tools
"$t/fjq" -r '.items[].name' examples/tools/sample.json  # ring, then stride
"$t/fawk" -F , 'sum($2)' examples/tools/sample.csv     # 42
"$t/fnav" around harness capture
"$t/fnav" callpath harness 'agentLoop procWait'
"$t/fnav" context bootstrap parse
./firec code --demo-tools  # all six through the offline agent
```

These are focused utilities, not drop-in replacements for the full tools below. The build uses the trusted `--system` profile, [shared Fire helpers](../../harness/base.fire), Darwin APIs and statically linked cJSON. The executables implement the operations rather than calling the reference commands.

- `fgrep [-cln] [--] PATTERN [FILE ...]` searches for one byte literal, not a regular expression. No file or `-` reads stdin. List matching files (`-l`), count matching lines (`-c`) or number lines (`-n`). Exit status: 0 match, 1 no match, 2 error.
- `ffd LITERAL [DIR]` matches substrings of regular file names, not the whole path. `fdu [DIR]` sums logical bytes per regular file entry, not allocated blocks. Both include hidden entries, skip symlink entries and limit recursion depth to 64. Use a trusted root path.
- `fjq [-r] FILTER [FILE|-]` selects from **one** JSON value using `.key`, `[0]` and array iteration `[]`. `-r` emits unquoted strings. Missing keys and invalid indexes are errors. Input is limited to 1 MiB and 64 nested containers. Numbers use cJSON's double precision. Don't use it for lossless large integers.
- `fawk` supports field printing and unsigned decimal sums. Use whitespace or a literal delimiter with `-F`; no CSV quoting, regex or general awk expressions. Invalid or overflowing sums fail.

- `fnav ACTION DIR QUERY` builds a fresh in-memory index of `.fire` declarations and same-line calls, ignoring strings and `--` comments. `around` shows matching declarations and callers, one location per caller (32 results). `callpath` finds a shortest path between unambiguous names. `context` ranks up to eight matching declarations and their callers by identifier fragment. `status` accepts an empty query. This is lexical navigation, not type resolution. Duplicate names are left out of the graph, so choose a narrower directory when needed.

`fnav` and the agent-specific `--workspace` forms of `ffd` and `fdu` skip hidden names, dependency/output directories and links. The agent sends file snapshots to the other tools on stdin. See [Fire Code](../../README.md#fire-code--a-terminal-coding-agent-in-fire) for the ranking experiment and approval rules.

## Optimized paths on Apple Silicon

The tools keep the stream and workspace interfaces. The [three-way benchmark](../../bench/tools_blood.md) compares these implementations against the previous timings, the five Blood tools and the reference commands.

- `fgrep -c` uses an ARM64 NEON helper to count lines containing literals of one to four bytes. A large, single regular file can be split at newlines for parallel reads. Pipes, longer patterns, failed partitions and detected file changes keep the streaming path.
- `ffd` uses directory entry types where available and batches path output. `fdu` reads logical sizes in batches and can scan up to three subdirectories concurrently. Both tools retain the separate restricted walk for `--workspace`.
- `fjq -r` collects simple ASCII string projections as it parses compact input. It only emits after validating the complete document. The existing parser handles escapes, non-ASCII text and more complex filters.
- `fawk` checks the delimiter and line layout of every record in a block. When the layout is uniform it can process a column across the block. Otherwise it uses the row parser, which also handles overflows and reports line numbers.

Run the checks from the repository root.

```sh
./examples/tools/build.sh
for test in examples/tools/test_*.py; do python3 -B "$test" || exit 1; done
```

## Reproduce the comparison

Run `python3 -B bench/tools.py` with `rg`, `fd`, `jq`, BSD `stat`, `find` and `awk` on PATH. It builds the examples, generates local fixtures, warms each command twice, then alternates order over ten measured pairs. The clock includes startup and collecting stdout, not building, generating fixtures or checking answers. Every result must match its expected output (paths sorted for `ffd`).

Historical Apple M4 Pro medians from before the utility optimizations

| Workload | Fire | Reference | Reference / Fire |
|---|---:|---:|---:|
| `fgrep` count literal in 262,144 lines | 5.85 ms | `rg -F -c` 6.63 ms | 1.13× |
| `ffd` list 1,200 matching files | 7.61 ms | `fd -F` 8.89 ms | 1.17× |
| `fdu` sum 1,200 regular file sizes | 6.01 ms | `find` + `stat` + `awk` 13.85 ms | 2.31× |
| `fjq` select 12,000 string values | 7.35 ms | `jq -r` 9.47 ms | 1.29× |
| `fawk` sum the second field of 200,000 rows | 13.33 ms | `awk` 46.69 ms | 3.50× |

The size comparison uses a multi-process pipeline because `du` counts different things. These small, warm, synthetic workloads favor specialized tools. They are **not** Blood's corpus, timings or binaries, and do not establish general speed or feature parity.
