# AGENTS.md — Engineering, Compiler & Benchmarking Rules for Fire

These rules are mandatory for every agent and contributor working on this repository. They exist to prevent overfitted compiler fast paths, C-driver masquerading, non-comparable benchmarks, and stale repository artifacts.

## 1. No Benchmark-Shape Compiler Matchers
- **Never** add AST matchers, pattern recognizers, or raw machine-code emitters in `bootstrap/` (including `bootstrap/neon_bytes.fire`) specialized for specific application/benchmark functions or data shapes — e.g., 1/2-level compact JSON schemas, fixed-stride uniform CSV/row tiles, fixed-width digit-sum loops, or fixed-length grep needles.
- Compiler optimizations must be **general**: register allocation, bounds-check elimination, generic libc-equivalent byte slice idioms (`byteFind`, `byteFind2`, `byteCopy`, `byteEqual`), or first-class checked SIMD primitives usable by any Fire program.

## 2. Pure Fire Programs, Thin Generic OS Shim Only
- Standalone Fire CLI tools and benchmarked apps must keep `main()`, argument/flag parsing, streaming I/O, directory traversal, error handling, and `parFor` orchestration in **checked Fire** — **not** inside multi-thousand-line C drivers (`examples/tools/core/tools_os.c` pattern).
- Any C runtime shim in `runtime/` must strictly wrap thin, generic standard POSIX / Darwin / Windows syscalls (`~<= 400` lines), with:
  - **Zero** tool-specific business logic,
  - **Zero** undocumented or private OS SPIs (no `__getdirentries64`),
  - **Zero** external C libraries (no `cJSON`) masquerading as Fire.

## 3. Path 2 Commitment (Pure-Fire Drop-In CLIs)
- Fire's five core CLI utilities (`fdu`, `ffd`, `fgrep`, `fjq`, `fawk`) have landed as **true standalone pure-Fire drop-in replacements** compiled directly via `fire build` on top of a thin generic OS runtime (`runtime/`), off the transitional `--lib` + `tools_os.c` driver and narrow subset behavior; keep all new and changed CLI work pure Fire.

## 4. True Drop-In CLI Parity — Zero Test-Harness Normalization Hacks
- Any CLI compared against upstream reference tools (`rg`, `fd`, `du`/`gdu`, `jq`, `awk`) or another language's drop-ins (`bgrep`, `bfd`, `bdu`, `bjq`, `bawk`) must accept identical standard flags and syntax and emit **byte-for-byte compatible stdout and exit codes**:
  - `fdu`: tab separator (`<size>\t<path>\n`), directory sizes, hardlink deduplication, standard flags (`-s`, `-k`, `-a`, `-c`, `-d N`, `-b`).
  - `fjq`: `null` on missing keys or out-of-range array indexes (not error exit), documents > 1 MiB, NDJSON streaming, standard filters/flags (`-r`, `-c`, `-e`, `-s`, `-n`, `-S`, `select`, `map`, `length`, `keys`, `type`, `has`, constructors).
  - `fawk`: POSIX awk syntax + float, negative-number, and non-numeric string-to-0 coercion semantics (`-F`, `-v`, `-f`, `BEGIN`/`END`, pattern-action rules, associative arrays, `printf`, string built-ins).
  - `fgrep`: regular expressions + `-F` fixed-string mode, standard flags (`-i`, `-v`, `-w`, `-x`, `-c`, `-l`, `-n`, `-o`, `-q`, `-m`, `-A/-B/-C`, `-r`, `-e`, `--`, stdin `-`), and standard exit codes (`0` match, `1` no match, `2` error).
  - `ffd`: `-H`/`--hidden`, `-I`/`--no-ignore`, `-t f|d|l`, `-e`, `.gitignore` filtering, and regex search.
- **No output-rewriting normalizers** in benchmark or test harnesses (never rewrite `\t` to space or swap `du` for `find + stat + awk`). Sorting unordered parallel file output is the **only** allowed normalization, and only when both compared tools emit unordered output.

## 5. Matched Concurrency
- Single-file sequential workloads (`awk`, single-file `grep`) **must** be benchmarked **1-thread vs. 1-thread**, unless both tools explicitly accept and run with matched `-j N` worker counts. Never pit an implicit multi-threaded worker fan-out against a single-threaded reference invocation.

## 6. Held-Out, Realistic, Non-Uniform Corpora (Anti-"Invisible Spark" Rule)
- **Never** tune on or publish headline wins from synthetic uniform fixtures (e.g., `sensor,21\nsensor,20\n`, compact single-key JSON arrays, flat uniform-size file trees).
- Every benchmark suite must include **held-out, non-uniform, real-world inputs** (variable-width logs, pretty-printed and mixed-key-order multi-MB JSON/NDJSON, mixed source corpora with short and long literals plus regexes, nested trees with symlinks/hardlinks/`.gitignore`) and differential correctness checks against reference tools.
- **Development vs. held-out corpus split:** Tune **only** on development inputs and publish benchmark numbers **solely** on a separate held-out public corpus where **no process sees the same file twice in a single timed run**.

## 7. Honest Artifact Labeling & Repo Hygiene
- **Never** present portable Go archives (`tools/portable/`) as native Fire benchmark results.
- Delete dead `.s` and legacy files once verified unused via `git grep`, and keep documentation synchronized with `examples/tools/build.sh` and `bootstrap/build.sh`.

## 8. Compiler Verification Gate
- Every change under `bootstrap/` must satisfy **all** of the following before commit/merge:
  1. Keep `LC_ALL=C sed '/^[[:blank:]]*--/d' bootstrap/*.fire | wc -c` under **512 KiB** (524,288 bytes).
  2. Pass `sh bootstrap/build.sh --seed` with **byte-identical** stage 2 and stage 3 compiler objects.
  3. Pass `bench/check_*.py` (differential, ABI, proof, and safety checks).

## 9. Anti-Weak-Contract / Mutation-Check Rule
- **Never** get a passing `fire check` by weakening `ensures`, strengthening `requires`, deleting `theorem`s, switching total code to `partial def` or `--system`, or otherwise dropping proof coverage unless explicitly requested. If a proof fails, fix the implementation or reconcile the specification explicitly.
- **Mutation check ("invisible spark" discipline):** Verify nontrivial contracts by deliberately breaking the function body (e.g., returning a wrong constant, dropping a boundary guard, or flipping an edge-case branch) — or adding an edge-case `theorem` — and confirming `fire check` rejects the broken version before restoring the fix.

## 10. Trust / Axiom Transparency Rule
- Whenever native C shims (`runtime/` or C drivers) or `--system` / `--system-scalar` / `--lib` code are linked, document every foreign symbol in the trust manifest (`--axioms`: `./firec --axioms FILE.fire`).
- **Never** present unverified C/FFI code, C-hosted `--lib` drivers, or `--system` binaries as formally proved Fire; explicitly distinguish proof-checked Fire functions from unproved foreign axioms.
