# Five Fire utilities and a source navigator

## Download the five standalone tools

Choose a `fire-tools` archive from the [release assets](https://github.com/justrach/firelang/releases) or the [Fire downloads workflow](../../.github/workflows/downloads.yml). Each contains **`fgrep`, `ffd`, `fdu`, `fjq` and `fawk`**. Pick `x64` for Intel/AMD x86-64 or `arm64` for Apple Silicon and other 64-bit ARM machines.

| OS | Archive (replace `VERSION` and `CPU`) |
|---|---|
| Linux | `fire-tools-VERSION-linux-CPU.tar.gz` |
| macOS | `fire-tools-VERSION-macos-CPU.tar.gz` |
| Windows | `fire-tools-VERSION-windows-CPU.zip` |

Compare the archive's SHA-256 with the entry in a trusted release `SHA256SUMS` before extracting it. Use `sha256sum FILE` on Linux, `shasum -a 256 FILE` on macOS or `Get-FileHash FILE -Algorithm SHA256` in PowerShell. Each archive unpacks to one directory named after the archive without its extension, containing five independent binaries (`.exe` on Windows), `VERSION`, `LICENSE`, an optional dependency notice (`LICENSE-Go.txt` on non-native Go kits) and a second `SHA256SUMS` for the contents. Run the tools in place or copy just the commands you need. Use explicit paths if your system already has an `fgrep`.

```sh
# Linux x64 example, from the directory containing the verified download
tar -xzf fire-tools-0.1.0-linux-x64.tar.gz
printf 'ring,17\nstride,25\n' | ./fire-tools-0.1.0-linux-x64/fawk -F , 'sum($2)'  # 42
```

```powershell
# Windows x64 example
Expand-Archive .\fire-tools-0.1.0-windows-x64.zip -DestinationPath .
'{"items":[{"name":"ring"}]}' | .\fire-tools-0.1.0-windows-x64\fjq.exe -r '.items[].name'
```

The release workflow builds the Apple Silicon macOS kit from these Fire sources, with ARM64 helpers and pure Fire JSON parsing. The other five targets use [portable Go implementations](../../tools/portable). Releases through 0.0.3.2 used Go for all six. No Fire, Go or external C JSON installation is needed to run either kit. Windows paths use native separators; the walkers skip reparse points, including junctions. The Go `fjq` uses double precision, whereas the native Fire `fjq` keeps exact JSON number tokens for serialization while checking IEEE-754 double overflow bounds. `fnav` and the compiler's `tools.*` operations are not part of the kit.

### Build or test the archives

With a local Go 1.24+ toolchain and Python 3.9+ (standard libraries only), run from the repository root:

```sh
./tools/package_tools.sh dist/portable-tools --macos-arm64 go
(cd dist/portable-tools && shasum -a 256 -c SHA256SUMS)  # or sha256sum -c SHA256SUMS
```

On Windows, use `py -3 -I tools/portable/package.py dist/portable-tools`. Go builds run offline with cgo disabled. The packager requires a **new** output directory and writes six archives, `VERSION` and `SHA256SUMS`.

On Apple Silicon, the default is `--macos-arm64 fire`. Install the compiler dependencies and Xcode command line tools, then run `sh bootstrap/build.sh --seed` and `sh tools/package_tools.sh dist/utilities --macos-arm64 fire`. The native binaries target the build host's macOS major version. Other hosts default to Go and cannot request the Fire build.

To compare extracted kits, run `python3 bench/scale_tools.py OLD_DIR NEW_DIR`. It checks the answers on 100 MB and 1 GB inputs, a 100,000-file tree and a JSON document just under the 1 MiB limit. Use `--quick` for smaller fixtures. With limited disk space, `--stream-largest` pipes ten copies of the smaller text file through `cat` for the larger run. The reported pipe times include the producer and are not regular-file read times.

After extracting the archive for your machine, run `python3 -I tools/portable/smoke.py EXTRACTED_DIR` (or `py -3 -I` on Windows) to check its manifest and exercise all five tools. On Unix, the `examples/tools/test_*.py` suites also accept the extracted directory as their first argument.

For x64 Linux or Windows guest checks, [the Daytona runner](../../tools/daytona_tools.py) takes the archives in `dist/portable-tools`, verifies the checksums, and sends only the five executables and synthetic fixtures to private, network-blocked sandboxes. It checks for sandbox destruction and writes a sanitized report to `.fire-build/portable-tools/daytona.json`. This is optional and may incur compute charges. Use the hidden terminal prompt or `DAYTONA_API_KEY`, never a key in the command line. Omit `--os windows` to run both guests.

```sh
uv run --no-project --python 3.13 --with 'daytona[v0-sdk]==2.12.0' python -I -B tools/daytona_tools.py --os windows
```

### Measure the portable tools

See the [head-to-head benchmark and reproduction commands](../../bench/tool_arena.md) for the standalone binaries, native Fire, Blood, standard CLI tools and indexed FSearch. The newer portable `fgrep -c` uses up to ten workers on a single large regular file, splits only after newlines and falls back to streaming if it cannot read stable, complete sections.

On a POSIX host, compare two or more **extracted** kits of the same architecture with `python3 -B bench/climb_tools.py OLD_DIR CANDIDATE_DIR --rounds 12`. The [runner](../../bench/climb_tools.py) alternates launch order, discards two warmups, checks output and requires a 3% reduction in median time to replace the incumbent per tool. Only the final choice is compared against the baseline on separate workloads. No system reference programs or downloads are required.

`fdu` uses up to four lanes for unrestricted top-level batches; workspace walks remain serial. On Unix, `ffd` uses the faster directory-entry path only with Go 1.26.3 or newer.

## Native Fire build and command reference

Build on Apple Silicon (with macOS Command Line Tools) or Linux (`x86_64` / `aarch64`) using the bootstrapped compiler (no external JSON C library required). From the repository root:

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

These are transitional focused utilities, not yet drop-in replacements for the full tools below. Under `examples/tools/build.sh` (and `examples/tools/build_linux.sh`), `fgrep`, `ffd`, `fdu`, `fjq` and `fawk` compile their core logic as Z3-proved checked Fire `--lib` modules (`examples/tools/core/*.fire`) linked against the transitional C11 OS/driver wrapper `examples/tools/core/tools_os.c` (no external cJSON library). Only `fnav` still uses the trusted `--system` profile with [shared Fire helpers](../../harness/base.fire), `runtime/tools/sys_*.fire`, `fault.fire`, `tree.fire`, and `nav/*.fire`. Fire is migrating the five CLI utilities under **Path 2** (see [`AGENTS.md`](../../AGENTS.md)) to true standalone pure-Fire drop-in replacements compiled directly with `fire build` on a thin generic OS runtime, retiring `tools_os.c` and narrow subset modes.

- `fgrep [-cln] [--] PATTERN [FILE ...]` searches for one byte literal, not a regular expression. No file or `-` reads stdin. List matching files (`-l`), count matching lines (`-c`) or number lines (`-n`). Exit status: 0 match, 1 no match, 2 error.
- `ffd [LITERAL] [DIR]` matches substrings of regular file names, not the whole path. Run `ffd` without arguments to list all regular files under `.`. `fdu [DIR]` sums logical bytes per regular file entry, not allocated blocks. Both include hidden entries, skip symlink entries and limit recursion depth to 64. Use a trusted root path.
- `fjq [-r] FILTER [FILE|-]` selects from **one** JSON value using `.key`, `[0]` and array iteration `[]`. `-r` emits unquoted strings. Missing keys and invalid indexes are errors. Input is limited to 1 MiB and 64 nested containers. Strictly validates RFC 8259 UTF-8, UTF-16 surrogates, `\u0000` rejection and IEEE-754 double overflow while preserving exact integer slices.
- `fawk [-F CHAR] '{print $N}' [FILE|-]` prints a field. Use `'sum($N)'` to add unsigned decimal integers instead. `$1` is the first field; `$0` is the entire line. Missing or empty fields print blank and add zero. Split on whitespace runs or a literal byte with `-F`; no CSV quoting, regex or general awk expressions. Invalid or overflowing sums fail.
- `fnav ACTION DIR QUERY` (native build only) builds a fresh in-memory index of `.fire` declarations and same-line calls, ignoring strings and `--` comments. `around` shows matching declarations and callers, one location per caller (32 results). `callpath` finds a shortest path between unambiguous names. `context` ranks up to eight matching declarations and their callers by identifier fragment. `status` accepts an empty query. This is lexical navigation, not type resolution. Duplicate names are left out of the graph, so choose a narrower directory when needed.

`fnav` and the agent-specific `--workspace` forms of `ffd` and `fdu` skip hidden names, dependency/output directories and links. The agent sends file snapshots to the other tools on stdin. See [Fire Code](../../README.md#fire-code--a-terminal-coding-agent-in-fire) for the ranking experiment and approval rules.

## Call the tools in a Fire program

With the native compiler on Apple Silicon or Linux (`x86_64` / `aarch64`), run `./bootstrap/build.sh --seed` once after updating the checkout. Try `./fire run examples/tools/use.fire` from the repository root. Each top-level evaluation prints its result in source order. You can build a standalone executable with `./fire build examples/tools/use.fire -o /tmp/fire-tools-demo`.

```fire
#eval tools.sumColumn("rows.txt", 3)
#eval tools.sumCsv("examples/tools/sample.csv", 2)
#eval tools.countLines("examples/tools/sample.csv", "ring")
#eval tools.findFiles("examples/tools", "sample.")
#eval tools.fileBytes("examples/tools/nav")
#eval tools.selectJson("examples/tools/sample.json", ".items[].name")
```

The first line sums the third whitespace-separated field. To reproduce the film's [million-row example](million.fire) without writing into your project, run this from the checkout root.

```sh
demo=$(mktemp -d)
./fire build examples/tools/million.fire -o "$demo/sum"
(cd "$demo" && python3 -c 'open("rows.txt", "wb").write(b"north 11 21\nsouth 40 20\n" * 500000)' && ./sum)
# 20500000
```

The two sums use one-based columns and unsigned integer fields. `sumCsv` splits on literal commas without CSV quoting. The other calls count lines containing a literal, list matching regular file names, total logical bytes, and print JSON selections with raw strings. The scanner and JSON limits below apply. File order is unspecified.

The compiler checks literal arguments and links just the requested native routines. These are output operations for top-level `#eval` only. No file contents enter a proof. Checking and compiling do not open the named data files. The resulting program reads them at **run time** relative to its working directory. Run code you trust or isolate its input directory. Visible relative paths only, with `"."` allowed for directory walks. The runtime refuses links in input paths and skips links and hidden entries while walking. A missing file, invalid record or overflow exits with status 2.

Run `python3 -B bench/test_tool_evals.py` to exercise the compiler and a standalone program with changing input data.

### As checked functions

Seven of the operations are also ordinary checked functions that return a `u64` to your code, so you can combine, test and handle their results anywhere in a total definition. Run `./fire run examples/tools/library.fire`.

```fire
def ringRows() : u64 uses [Files.Read]
  throws [Files.Missing, Files.Denied, Files.Invalid, Files.Failure]
:= let path := bytes("examples/tools/sample.csv");
   let word := bytes("ring");
   try Files.countLines(borrow(path), borrow(word))
```

| Function | Returns | Errors |
| --- | --- | --- |
| `Files.countLines(path, literal)` | lines containing a byte literal | Missing, Denied, Invalid, Failure |
| `Files.sumColumn(path, column)` | sum of a whitespace-separated column | Missing, Denied, Invalid, Failure |
| `Files.sumCsv(path, column)` | sum of a comma-separated column | Missing, Denied, Invalid, Failure |
| `Files.fileBytes(dir)` | logical bytes of regular files below `dir` | Missing, Denied, Failure |
| `Files.countFiles(dir, substring)` | regular files whose name contains `substring` | Missing, Denied, Invalid, Failure |
| `Files.jsonCount(path, filter)` | JSON values matching `filter` | Missing, Denied, Invalid, Failure |
| `Files.jsonSum(path, filter)` | sum of `u64` JSON integers matching `filter` | Missing, Denied, Invalid, Failure |

- Every caller up to `#eval` declares `uses [Files.Read]`. `parFor` workers may combine `uses [Atomic, Files.Read]` when they catch all `Files.*` errors locally and the caller also declares `Files.Read`; library builds avoid `strerror` so concurrent callers and threads stay race-free. Paths, literals and substrings are borrowed `View`s of byte words, for example `borrow(bytes("rows.txt"))`. Column numbers are words, and the compiler must prove they are at least 1.
- Each call returns a value or one of the reserved errors, which the caller must `catch` or declare in `throws`. The program keeps running either way. Nothing is printed. `fileBytes` cannot report `Files.Invalid`, so declaring or catching it there is rejected.
- `Files.Missing`: a path component does not exist. `Files.Denied`: an empty, hidden (`.name`) or absolute component, a control byte or a word above 255 in the path, a symbolic link, the wrong kind of file, or a permission error, including one found deep in a walk. `Files.Invalid`: a literal containing LF or a word above 255, a substring containing NUL, or a malformed number, NUL byte or `u64` overflow in a summed column. `Files.Failure`: any other I/O error, or directories nested deeper than 64.
- These use the same scanners as the command-line tools, including the parallel reads, vector line counter and bulk directory scan, under the same limits. Hidden entries are skipped and links are never followed. `"."` names the working directory for the two directory walks. Allocation failure still ends the process.
- `findFiles` and `selectJson` remain top-level `#eval` printers.
- Apple Silicon and Linux (`linux-x64`, `linux-arm64`): macOS x64 and Windows targets reject `Files.*` when compiling to native code. `bench/check_files.py` checks the rejected programs, answers on generated trees (including the parallel paths), every error, an error from a worker thread, and that repeated failures leak no descriptors.

## Transitional paths on Apple Silicon and Linux

The transitional tools keep the stream and workspace interfaces while Fire migrates them to Path 2 pure-Fire drop-in CLIs ([`AGENTS.md`](../../AGENTS.md)). The [three-way comparison](../../bench/tools_blood.md) is **retired as a historical synthetic experiment** (see the notice at the top of that file for why it was not apples-to-apples).

- `fgrep` uses generic checked `Bytes` scan kernels (`byteFind` / `byteFind2`, vectorized via ARM64 NEON) inside `examples/tools/core/grep.fire` with transitional file/thread dispatch in `tools_os.c`.
- `ffd` and `fdu` share `examples/tools/core/tree.fire` and transitional OS batch scanning in `tools_os.c`, retaining the separate restricted walk for `--workspace`.
- `fjq` uses the pure Fire RFC 8259 parser with 64 KiB slab allocation in `examples/tools/core/jq.fire` for escapes, non-ASCII text, UTF-16 surrogates, exact integer slices and filter evaluation.
- `fawk` uses `examples/tools/core/awk.fire` for field projection and unsigned decimal column reduction, with scalar overflow checking and line-number reporting.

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
