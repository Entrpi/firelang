# Compare the five Fire utilities with Blood

On Apple Silicon, start from the same setup as [the Fire utility suite](../examples/tools/README.md#reproduce-the-comparison). Use the local bootstrapped compiler, cJSON, Python 3.9 or newer, macOS command line tools, ripgrep, fd, jq and the system versions of find, stat and awk.

```sh
python3 -B bench/tools_blood.py
python3 -B bench/tool_scorecard.py dist/bench/Fire-vs-Blood.json dist/bench/Fire-vs-Blood.html
```

The runner builds a private copy of the Fire tools. It downloads five pinned macOS arm64 releases from [Blood](https://blood-lang.org/), checks their archive hashes and verifies their code signatures. It runs the comparisons in a temporary directory under a common read-only sandbox with networking disabled. The tools are removed after the run. Use `--archives DIR` for offline reruns with the original tarballs, named like `bgrep-0.1.7-macos-arm64.tar.gz`.

## Read the results

The headline counts lower median times between Fire and Blood on the five fixtures from [tools.py](tools.py). The third column of timings is the original reference command. Each result applies to that task on that machine. These tools have different feature sets.

- Each program runs three warmups, then 30 timed samples. The six possible orders each run five times. Use `--rounds 6` for a quick check or `--core-only` to skip the nine extra cases.
- The timer includes process startup, execution and collecting stdout through a pipe. It excludes compilation, fixture generation and checking answers. The worker checks every exit code and output against an independently generated expected result.
- File lists and multi-file searches are compared after sorting complete lines. For sizes, a single tab separator is treated as a space. Both tools sum apparent bytes for regular files without links. The reference runs find, stat and awk together.
- The extra workloads use generated local inputs. All searchers get the same 2,530 explicit file paths, with one matching line per file. There is no repository discovery. All JPG matches have the exact lowercase suffix. JSON uses one array and sums use positive integer fields.
- Blood's published scores use other inputs and machines. No times from the website enter this comparison. The JSON records raw milliseconds, versions, hashes, commands, run order and expected output hashes.

## Local comparison on 15 December 2026

On the same Apple M4 Pro, macOS 27.2.1, Fire 0.1.0, bgrep 0.1.7, bfd 0.1.2 and bdu, bjq and bawk 0.1.1, the previous Fire tools won zero of five core workloads. The optimized tools won all five. Each median below is in milliseconds across 30 timed samples per tool. Both runs used the same Fire compiler binary, fixture generator, timing code, command arguments and expected output hashes. The changes were in the tools and their native helpers.

| Task | Previous Fire | Optimized Fire | Blood | Blood time / Fire time |
|---|---:|---:|---:|---:|
| Count matching lines in 262,144 lines | 4.500 | 2.283 | 3.479 | 1.52× |
| List 1,200 files | 7.042 | 3.055 | 3.897 | 1.28× |
| Sum logical sizes of 1,200 files | 4.844 | 3.087 | 4.094 | 1.33× |
| Extract 12,000 JSON strings | 5.597 | 2.658 | 3.733 | 1.40× |
| Sum a column of 200,000 rows | 11.026 | 3.337 | 5.474 | 1.64× |

Fire also recorded lower medians than Blood on all nine extra workloads. The largest change from the prior Fire build was 80.742 ms to 8.022 ms when summing the third field of a million uniform rows. The largest gap to Blood on those nine tasks was on the same input, where bawk took 17.502 ms. Timings include scheduling, CPU parallelism, startup and output handling. They measure elapsed time only. The programs support different subsets of operations and the test inputs were used for tuning.

A timed subprocess wait can add polling latency if a tool closes stdout before exit. A second pass on identical binaries used a blocking wait and 18 timed samples per tool. Fire again had lower medians across all 14 tasks. All 2,268 warmup and measured executions across the two optimized runs produced the expected results.

To repeat the blocking check on the same tools, run the following in a shell from the checkout root. The temporary copy changes just the timed subprocess wait. All tools still execute inside the sandbox.

```sh
(
  set -eu
  script=$(mktemp bench/verify-wait.XXXXXXXX)
  trap 'rm -f "$script"' EXIT
  sed 's/sp.run(argv\[role\], stdout=sp.PIPE, timeout=30)/sp.run(argv[role], stdout=sp.PIPE)/' bench/tools_blood.py > "$script"
  python3 -B "$script" --rounds 18 --out dist/bench/Fire-Blocking-Wait.json
)
```

To show a previous run and the independent repeat in one report, preserve the earlier JSON before rebuilding. The scorecard checks workload and output hashes against the new run, plus exact binary identity for the repeat.

```sh
python3 -B bench/tool_scorecard.py dist/bench/Fire-Optimized.json dist/bench/Fire-Optimized.html \
  --before dist/bench/Fire-vs-Blood.json --blocking dist/bench/Fire-Blocking-Wait.json
```
