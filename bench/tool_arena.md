# Five tools: standalone downloads vs native Fire, Blood and standard CLIs

**Portable** is the [standalone kit](../tools/portable); **native** is built from [the Fire sources and native helpers](../examples/tools). The portable downloads do not require Fire. These are different implementations, not a language benchmark.

## Method

Each tool runs twice to warm up, then 12 times with the order rotated. The clock includes process startup, execution, pipe capture and exit. `wait4` also records per-process peak RSS. Expected output comes from the input generator; the runner checks every exit and answer outside the timer. It sorts whole lines for unordered results and permits a tab instead of a space for sizes. CLI timing runs in a shared read-only macOS sandbox with networking disabled. OS caches are not flushed. Workloads have been used for tuning.

The runner measures 17 substantive workloads and five tiny commands. The tiny commands approximate startup cost, not the loader alone. Compare executable sizes as on-disk bytes, including all architecture slices but excluding external libraries. Report small time differences cautiously: the [portable climb](climb_tools.py) uses a 3% threshold, not a significance test.

The tools implement different subsets, including literal rather than regex search and unsigned field sums rather than a general awk language. The runner checks GNU `gdu -sb` against regular-file totals on the generated trees; this is not a general identity for directories and links.

### How close is this to Blood's published benchmarks?

The [Blood benchmark descriptions](https://blood-lang.org/llms-full.txt) give sizes and commands, not the original input files. Run the pinned binaries on shared generated inputs rather than comparing with another machine's published results.

- Grep: same three literal tasks and 2,530-file count. One hit per file, explicit paths for everyone, no repository discovery. No PCRE, alternation or compressed input.
- Find and size: 373,809 ordinary files and a 141,620-file subset. Mostly empty files, no ignored entries or links, with 512 files per full directory. This measures metadata and path output, not a real home-directory mix. The smaller JPG fixture has only lowercase `.jpg` matches.
- Awk: sum field three of a generated 269,700,000-byte CSV (three million variable-width rows, repeating 30 records). It is not the original log or the full awk suite.
- JSON: the 22.7 MB NDJSON task is **unsupported**. `fjq` takes one document up to 1 MiB. The two single-document projections are different workloads.

## Indexed search vs scanning

[FSearch](https://github.com/noahdunnagan/fsearch/tree/4bc11cef48db33c45cff6578037cadb3a22bdd91) uses a persistent index. This is a separate comparison on 4,096 generated Rust source files (7,050,458 bytes, 64 groups). Both Fire CLIs scan without an index. `fgrep -l` receives the paths directly, so discovery time is excluded. All engines return the complete path set, not just a top-k preview. Each set is checked against the generator after sorting.

The one-shot Rust probe opens the existing index using FSearch's library, queries, prints paths and exits. The warm column measures parsing, searching and formatting paths inside a running probe, **excluding** process launch, index open and stdout. It is not CLI latency. Two warmups and 12 samples per query, rotating all six process orders. No daemon or whole-machine indexing.

The runner records three independent builds of an empty index. To estimate when indexing pays for itself on an unchanged tree, divide build time by the time saved per query. This excludes updates and invalidation.

## Reproduce on Apple Silicon

Start with [the native prerequisites](../examples/tools/README.md#native-fire-build-and-command-reference), a bootstrapped `.fire-build/firec`, a verified extracted macOS arm64 portable kit, `rg`, `fd`, `gdu`, `jq`, `awk` and a standalone Python interpreter. The example uses `uv` because Xcode's Python launcher can require an extra process inside the sandbox. Run one benchmark at a time. Allow space for the temporary tree, CSV and Rust build. The scale runs are opt-in and clean up their fixtures separately.

```sh
kit=path/to/extracted/fire-tools-0.1.0-macos-arm64
arena() { uv run --no-project --python 3.13 python -I -B bench/tool_arena.py "$kit" "$@"; }
arena
arena --scale tree
arena --scale log
./examples/tools/build.sh
python3 -I -B bench/compare_fsearch.py "$kit" --native .fire-build/tools
```

[tool_arena.py](tool_arena.py) uses [pinned, checksum-checked Blood releases](tools_blood.py), or `--archives DIR` for local copies. Raw timing and RSS samples, binary hashes, commands and expected-output hashes go to `dist/bench/tool-arena{,-tree,-log}.json`. [compare_fsearch.py](compare_fsearch.py) needs Cargo, Rust and network access to fetch pinned source and locked dependencies. It builds only the upstream snapshot example and a small library probe in temporary storage. Samples and index statistics go to `dist/bench/FSearch.json`.
