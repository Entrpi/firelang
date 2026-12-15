# Fire

[Fire Climbs on GitHub](tools/climb.md) lets agents test an ARM64 compiler change, share a small recipe and build on an open draft before it merges.

A small experimental language for writing native functions with checkable contracts. Fire uses Lean-inspired syntax, Z3 for proof obligations and its own ARM64 and x86-64 machine-code generators for macOS, Linux and Windows. It is **not** Lean, a verified compiler, or a sandbox. Start with [the safety model](SECURITY.md) before using it with outside input.

```fire
def next(i: u64, n: u64) : u64
  requires i < n
  ensures result < n
:= (i + 1) % n

theorem wraps(n: u64) :
  n > 0 → next(n - 1, n) = 0 := by decide

#eval next(6, 8)
#eval next(7, 8)
```

`i < n` implies `n` is nonzero and `i + 1` fits in 64 bits. Since `i + 1 ≤ n`, the only time `%` changes the value is when it equals `n`. Fire emits a comparison and reset instead of division. The proof of `wraps` involves every positive `u64` size, not just the two examples.

### Check a theorem with both Z3 and Lean

`check` and `build` are unchanged. The optional `verify` command uses the portable scalar checker, the `z3` executable and Lean 4 (`lean-toolchain` pins the tested version for elan). From this checkout, with a fresh output prefix:

```sh
./fire verify examples/ring.fire -o ring-proof
lean ring-proof.lean          # independent replay and axiom audit with stock Lean 4
z3 -smt2 ring-proof.smt2      # expect sat for witnesses, unsat for negated goals
./fire verify proofs/Extract.lean --trust-lean  # trusted native code, not an SMT check
```

Write one Fire theorem, as above. Z3 looks for counterexamples and supplies concrete witnesses for `requires`; [Fire's Lean tactics](proofs/Replay.lean) reconstruct proofs of the same obligations without accepting a solver verdict as an axiom. Lean checks every generated theorem’s dependencies, including witness proofs, before Fire reports success. `-o` is optional. Its two standalone files include source line numbers; neither is overwritten. If Lean automation fails, the command fails and leaves the exported goals for manual proof. A false Fire goal stops at Z3 with a counterexample when available. Fire `#eval` expressions are checked, not executed.

By default, an inconclusive Z3 result fails a required goal. `./fire verify FILE.fire --lean-fallback` can defer a Z3 `unknown` to Lean. The summary separates Lean-only goals from dual proofs. It never overrides a counterexample, inconsistent requirements, a missing witness, a failed process or a Lean error. This does not enable native compilation of a program rejected by `fire check`.

Dual verification covers the portable `u64`, `bool` and `nat` fragment, including contracts, short-circuit guards and eligible modulo rewrites. Not every true statement is automated. Native-only arrays, owners, maps and trusted system code are outside this mode. For induction, dependent types or custom tactics, `--trust-lean` sends a `.lean` file directly to Lean in the current project environment (use `lake env` when needed). This is not a translation of arbitrary Lean to SMT. Only run trusted Lean files; see [the trust boundary](SECURITY.md#optional-dual-verification).

### Fire in your editor

[Fire Language for VS Code and Cursor](editor/README.md) includes the `.fire` grammar and `fire-lsp`. Open [ring.fire](examples/ring.fire), hover on `+` to inspect the compiler's overflow proof, then change `next(7, 8)` to `next(8, 8)` to see the failed precondition before saving. The server checks your current text without executing it. It also reports ownership and borrowing errors and completes names from verified `fire.lock` libraries.

Build the private extension with `cd editor && npm ci --ignore-scripts && npm run package`. Select **Extensions: Install from VSIX…** and choose `editor/fire-vscode.vsix`. Use a current Fire kit or set `fire.compilerPath` in your user settings to the absolute path of `.fire-build/firec` (`firec.exe` on Windows).

**Where Fire is written in Fire.** GitHub [doesn't recognize `.fire` yet](editor/linguist.md). This source snapshot counts tracked `.fire` files only, independently of GitHub's language bar:

| Area | Files | Bytes |
| --- | ---: | ---: |
| [Self-hosted compiler](bootstrap/) | 32 | 188,079 |
| [Agent harness](harness/) | 26 | 185,286 |
| [Examples](examples/) and [benchmarks](bench/) | 34 | 60,868 |
| Film and web | 4 | 6,178 |
| **Total** | **96** | **440,411** |

### Packages: prove the upgrade before accepting it

The native compiler understands `library.member`, including namespaced refinements and theorem names. Try this offline from a trusted checkout (Go bootstraps the package helper once; the six native kits ship it prebuilt):

```sh
./fire pkg init halfkit
./fire -C halfkit pack
./fire ainit demo
./fire -C demo add ../halfkit/halfkit-0.1.0.firepkg
# In demo/src/main.fire replace 42 with halfkit.half(84).
./fire -C demo pkg verify --json
./fire -C demo run
```

`fire search TERM --json` searches the [registry](https://firelang.si/packages) by contract, source or name. Set `FIRE_REGISTRY=http://127.0.0.1:3000` for the local site. Review the source, then `fire add NAME@VERSION --sha256 HASH` in the project root. Add `--replace` to switch versions. `add` checks the exact SHA-256 of the source, proves each library in isolation, then checks main and each `tests/*.fire` with the proposed dependencies **before** replacing `fire.lock`. For example, a new `halfkit.half` that divides by three still satisfies its own upper-bound theorem, but the demo's `main() = 42` theorem blocks that upgrade. No install scripts, examples or tests execute during admission. Commit the self-contained lock; bare project `check`, `explain`, `test`, `build` and `run` consume it offline. Explicit-file commands do not include libraries.

Use `fire pkg init NAME` for a lowercase namespace. Edit `fire.toml` (exact numeric version), `src/main.fire`, `description.txt` and `example.fire`. One self-contained ASCII source per library (32 KiB, no dependencies); include a pure total definition and a theorem, both qualified. `fire pack` checks the example too. `fire publish --dry-run` previews the public JSON. Sign in with Codegraff at [Fire Packages](https://firelang.si/packages#publish) for identity only. Confirm a file upload there or issue a package-specific Fire token (30 days; one active token per publisher). After review, inject `FIRE_PUBLISH_TOKEN` from a secret manager only for `fire publish --yes`. The command checks the current source again and publishes it to firelang.si only. Never put a credential in a prompt, manifest or repository. No raw native libraries, hooks or transitive resolution. Max 32 libraries and 256 KiB combined Fire input. Pins are not signatures. Review outside code and lock changes, and use an isolated environment: the compiler is not a sandbox and a proof only covers the stated properties.

See [Bounce](bench/bounce.md) for the checked 100-ball benchmark.

### Refinements and effects

```fire
type Stop := u64 where self < 8
def next(i: Stop) : Stop uses [] := (i + 1) % 8
def announce(i: Stop) : Stop uses [Console.Write] := printWord(next(i))
#eval announce(7)
```

`Stop` is a reusable, total predicate on `u64`, also callable as `Stop(i)`. Declare it before use. A refined parameter adds a requirement; a refined return adds a postcondition. Theorems can quantify over refined inputs. These are structural constraints, not nominal types. `next(8)` and returning `i + 1` without wrapping both fail before code generation. Foreign callers still get runtime guards.

Definitions are pure by default (`uses []`). The one checked service today, `Console.Write`, permits `printWord(x)` to print a decimal `u64` and return `x`. Callers must declare the effect too. `#eval` is a console-enabled root; proofs, predicates, contracts and `@parallel` bodies are pure. This is not a general effect-handler system. See [the line](examples/town.fire), [the dispatcher](examples/dispatch.fire) and [the film](film/README.md).

## Native quickstart: macOS, Linux and Windows

With Fire 0.1.0 on your `PATH`, start a project in a new directory:

```sh
fire --version
fire doctor
fire ainit hello
cd hello
fire check
fire test
fire run               # main() = 42
fire build --release   # target/release/hello or hello.exe
```

`fire init [DIR]` creates `fire.toml`, `src/main.fire` and `tests/main.fire`. `fire ainit [DIR]` also writes `AGENTS.md`. Both default to the current directory and refuse to overwrite scaffold files. In a checkout without an installation, use `./fire ainit hello`, then `cd hello` and use `../fire` in place of `fire` (`..\firec.cmd` on Windows).

### Owned buffers and parallel updates

Run `./fire run examples/ownership.fire` from a source checkout. Fire proves that the [example](examples/ownership.fire) returns `42` for every nonzero length if allocation succeeds. Try changing `buffer(n)` in the destination to `input`: the compiler rejects the overlapping read and write before running any workers.

```fire
let input := initialize(buffer(n));
let output := parMap(buffer(n), input, bump);
first(borrow(output))
```

- `buffer(n)` owns `n` zeroed `u64` words. Binding, passing or returning a `Buffer` moves it. `set(b, i, x)` consumes `b` and returns the updated owner. `drop(b)` consumes it early and returns `0`; otherwise Fire frees remaining owners at scope exit.
- `len(b)` and `get(b, i)` read a named owner or `View`. `borrow(b)` shares read access for a call or the rest of a `let` scope. Views cannot be returned. Fire checks bounds and rejects moves or writes during a loan.
- `parMap(dst, src, fn)` consumes and returns the destination. It borrows a distinct source of provably equal length. Passing the same buffer twice is rejected.
- `parMapInPlace(owner, fn)` consumes a unique, unborrowed owner and returns it updated without allocating a second buffer. Each worker reads and writes only its assigned indices. Both maps join all workers before returning.

Both maps take an earlier pure, total `u64 → u64` function. Fire must prove its `requires` clauses and parameter refinements for every source element. For example, `all(b, Byte)` justifies passing each word to `invert`:

```fire
type Byte := u64 where self <= 255
def invert(x: Byte) : Byte := 255 - x

def invertBytes(b: Buffer) : Buffer
  requires all(b, Byte)
  ensures all(result, Byte)
:= parMapInPlace(b, invert)
```

`all(buf, predicate)` is a compile-time-only `bool` in `requires`, `ensures` and theorems. Use a named `Buffer` or `View`, or a buffer `result`, and an earlier pure, total `u64 → bool` predicate without preconditions. Fire proves the predicate for every valid index without a runtime scan. Empty buffers satisfy `all`.

Both maps are available in checked native total definitions and `#eval`. They do not expose raw pointers, arbitrary heap object graphs or unrestricted threads. See [buffer contracts](examples/buffer_contracts.fire) and the [safety model](SECURITY.md).

### Parallel agent worktrees

In a trusted Git checkout with a committed project, start at the checkout root:

```sh
worker=$(fire worktree add parser)   # new sibling directory, branch agent/parser
fire worktree list --porcelain
fire -C "$worker" check --json
fire -C "$worker" test --json
fire -C "$worker" build
```

On PowerShell use `$worker = firec.cmd worktree add parser` and `firec.cmd -C $worker test --json`. Each worker starts from **HEAD**, not uncommitted edits. Use a different name per agent; existing directories and branches are never replaced. `-C` works with existing checkouts too. Default outputs stay in that checkout's `target/`; new projects ignore `/target/` unless a `.gitignore` already exists. Avoid shared `-o` paths. Review and commit changes before using Git to remove a worktree. Worktrees separate files, not permissions, credentials or Git hooks.

### Install a local native kit

Use a **trusted** release directory with the installer, `VERSION`, `SHA256SUMS` and the archive for your OS and CPU. The installer verifies the archive before extracting it, refuses to replace an installation and does not change shell startup files. Checksums detect corruption, not a malicious replacement of the release. Example from this checkout with a local `dist/native` build:

```sh
/bin/sh dist/native/install.sh --prefix "$HOME/.local/fire-0.1.0"
export PATH="$HOME/.local/fire-0.1.0/bin:$PATH"
```

```powershell
.\dist\native\install.ps1 -Prefix "$HOME\fire-0.1.0"
$env:Path = "$HOME\fire-0.1.0\bin;$env:Path"
```

Kits include the native compiler and Z3, not a linker or the optional checkout tools. For `build`, `run`, `test` with examples and `doctor`, install Xcode Command Line Tools on macOS, `cc` and binutils on Linux, or Zig on Windows. Linux also needs compatible glibc and libstdc++; Windows needs the corresponding Visual C++ v14 Redistributable and 64-bit PowerShell. These are local developer builds, not notarized public releases. The bundled libraries currently require macOS 26+ on ARM64 or 13+ on Intel; the Linux ARM64 library needs glibc 2.38 and GLIBCXX 3.4.32. Build from source with your system libraries for older hosts.

### Build from a checkout

Run `./fire run examples/ring.fire` from a trusted checkout (`.\firec.cmd run examples\ring.fire` on Windows). Expect `next(6, 8) = 7` and `next(7, 8) = 0`. `./fire` and `./firec` use the [Fire-written compiler](bootstrap/DESIGN.md) for `check`, `build` and `run`. If no compiler is installed, the first invocation bootstraps it. No Python is involved, including on the first build. Install these host prerequisites first:

- **macOS:** Xcode Command Line Tools, `pkg-config` and Z3 including its library and pkg-config metadata (Homebrew: `brew install pkg-config z3`). Apple `ld` links native objects.
- **Linux:** C11 compiler, binutils and Z3 development library (Debian: `build-essential libz3-dev`). `cc` compiles the initial seed and links native objects.
- **Windows:** use PowerShell matching your CPU, Zig and the directory containing the matching `libz3.dll` on `PATH`. Install the matching Visual C++ Redistributable if required by that DLL. Zig compiles the initial C seed and links COFF objects. Use a trusted checkout allowed by local PowerShell policy.

`nat` programs also need GMP for the target. `parMap` and `parMapInPlace` on owned buffers use native CPU threads on macOS, Linux and Windows. Numeric `#eval` list and range maps, Metal, tuning and evolution are Apple Silicon features. `tune` and `evolve` also use Python at build time.

On macOS, native `fire build` can skip an unchanged build. It checks SHA-256 fingerprints of the source, existing executable, compiler, driver and runtime files, plus the profile and toolchain metadata. Build records are scoped to the output path and profile. Editing the source runs the proofs again, even if its timestamp is unchanged. An identical checked object can skip relinking if the binary and all other fingerprints still match. Map builds compile independent runtime files in parallel and reuse matching objects from the compiler's private `.fire-build/cache`. Set `FIRE_CACHE=0` to bypass both caches. `fire check` always checks the source, and `fire run` never launches a previously built executable.

To compare warm builds with Cargo and Zig 0.17, run `python3 bench/builds.py --functions 1 32 --rounds 6` on macOS. It times no-ops separately from changing one function's result and runs each output outside the timer. These are small, single-file programs; the timings do not measure per-function compilation or equivalent compiler guarantees.

On Linux or macOS:

```sh
./bootstrap/build.sh --seed       # first generation from the C11 seed
./bootstrap/build.sh --rebuild    # installed compiler rebuilds itself without Python
./firec check examples/ring.fire
./firec run examples/ring.fire
./firec build examples/ring.fire -o ring
./ring
```

On Windows:

```powershell
.\bootstrap\build.ps1 -Seed
.\bootstrap\build.ps1 -Rebuild
.\firec.cmd check examples\ring.fire
.\firec.cmd run examples\ring.fire
.\firec.cmd build examples\ring.fire -o ring
.\ring.exe
```

Both bootstrap paths first produce the current compiler from source, using either the installed compiler or the C11 seed. The driver then compares the stage 2 and 3 objects byte for byte before installing `.fire-build/firec` (`firec.exe` on Windows). This checks reproducibility before linking and signing, not correctness. `./bootstrap/build.sh` automatically selects an installed compiler or the seed.

The compiler itself uses a trusted systems dialect with memory primitives, foreign calls and wrapping words. **Only use `--system` and `--system-scalar` on trusted sources.** Ordinary `./firec` programs go through proof checking. See [SECURITY.md](SECURITY.md) for this distinction and runtime limits. This first implementation accepts up to eight function arguments, 256 KiB of source and 4,080 bytes per generated frame. Errors identify source byte offsets. `./firec port` uses the Python Zig importer with the self-hosted checker. Linting, Wasm, Zig library export, C output and counterexample models still use the optional Python tooling.

### Native build flags and verification

`fire --help` lists commands and targets. Without a file, run these commands beside `fire.toml`. The project entry file is `src/main.fire`.

- `check` proves obligations without running `#eval`. `test` also runs examples and checks each `tests/*.fire` separately with the entry file. Use theorems for assertions: printing an example does not check its expected value. Only run trusted projects.
- `fmt` normalizes line endings and trailing whitespace; `fmt --check` reports changes without writing. `doctor` proves, builds and runs a small program. `check`, `test` and `doctor` accept `--json` for a single object with `command`, `ok` and either `output` or `diagnostic`; failures exit nonzero.
- `run` checks, builds and runs on the host. `build` writes `target/<profile>/<name>` or `target/<target>/<profile>/<name>` (Windows adds `.exe`). Passing an explicit source file bypasses the manifest; the output defaults to `a.out` or `a.exe`. Use `-o PATH` to override it.
- `build` and `run` accept `--profile dev|release|fast|small` or `--release` (`-r`), `--fast`, `--small`. The default is `dev`. These are linker presets, not separate optimizing compilers. Release and fast can coincide on the host; small asks the linker to drop extra metadata or unused sections where supported. Every profile checks proofs.

The manifest supports `[package]` with `name`, `version` and `edition`, plus an optional `[profile.release]` with `optimize = "speed"` or `"size"` and `proofs = true`. It is a small TOML subset, not a dependency manager. `proofs = false` is invalid.

Use `--target NAME` or `--target=NAME` on `build` for scalar cross-builds:

```sh
./fire build examples/ring.fire --target windows-arm64 -o ring-win
./fire build examples/ring.fire --target=linux-x64 -o ring-linux
```

Fire emits machine code directly. `zig cc` supplies the target linker, startup files and system libraries for explicit targets. These Linux cross-builds use musl. Windows outputs gain `.exe` automatically. Do not assume a successful link means a foreign program ran.

| Target | Format | Compiler and ring verification |
| --- | --- | --- |
| `macos-arm64` | Mach-O | Native Apple Silicon; C seed and self-rebuild |
| `macos-x64` | Mach-O | Rosetta on Apple Silicon, not a physical Intel Mac |
| `linux-x64` | ELF | Daytona x86-64 guest, glibc |
| `linux-arm64` | ELF | ARM64 Linux VM, glibc |
| `windows-x64` | COFF | Daytona x86-64 guest with app-local VC runtime |
| `windows-arm64` | COFF | Cross-linked PE executables only; Windows ARM64 execution unverified |

The table records backend checks, not certification of the current installers. The guest checks run the example, accept a valid proof, reject `broken.fire` and regenerate both objects byte-for-byte. They use prelinked compilers; they do not validate a fresh Windows installation or every library. The x64 Daytona checks exercise the compiler directly, not the 0.1.0 project commands.

To assemble all six kits on a bootstrapped Mac with Zig, the SDK and the matching solver libraries, run `/bin/sh tools/package_native.sh` into a fresh `dist/native` or pass a new output directory. It uses local Z3 from `pkg-config` for macOS ARM64, `.fire-build/matrix/macos-x64/libz3.dylib`, `.fire-build/matrix/windows-arm64/libz3.dll`, `.fire-build/arm-lab/libz3.so` and the two x64 libraries below. The script does not download or publish anything.

### Native verification in Daytona

From a bootstrapped Mac or Linux checkout, put the x64 Z3 libraries from the `z3-solver==4.13.4.0` Linux and Windows wheels at `.fire-build/x64/linux/libz3.so` and `.fire-build/x64/windows/libz3.dll`. Next to `libz3.dll`, place the x64 runtime files `msvcp140.dll`, `vcruntime140.dll` and `vcruntime140_1.dll` (from the `msvc-runtime==14.51.36231` Windows x64 wheel). Then run:

```sh
./bootstrap/cross-x64.sh
uv run --no-project --python 3.13 --with 'daytona[v0-sdk]==2.12.0' python -I -B tools/daytona_native.py
```

The first command uses Fire for code generation and Zig for cross-linking. The second uses `DAYTONA_API_KEY` or a hidden terminal prompt. It creates private, network-blocked `daytona-small` and `windows-small` sandboxes (six-minute TTL), one at a time. It sends only the compiler sources, the two example sources, the matching compiler, ring executable, Z3 library and its Windows runtime dependencies. It checks the OS, ring output, proof rejection and byte-identical regeneration of both objects. It deletes each sandbox and records the results in `.fire-build/x64/daytona.json`. To test one target, append `--os linux` or `--os windows`.

For checked arrays and the distance benchmark, append `--grid` to **both** commands. This also sends a checked program with [the slice example](examples/slices.fire) and both pinned word lists, and its prelinked executable. The guest checks and recompiles it, compares the object hash, and verifies the slice outputs, pair counts, cell counts, sums and actual CPU backend. Timings are medians of three runs per backend after one warm-up, measured inside the process, not over the network. The preparation step uses Python for formatting the benchmark inputs only.

### Optional Python compiler: macOS, Linux and Windows

Use Python 3.9+ and the `z3` **executable** on `PATH`. The portable compiler is `python fire` from a checkout or one Python zip application (`.pyz`) built from an explicit source list. On Unix use `python3` if needed. This separate path is not the native `firec` driver. No shell scripts, C compiler or native bootstrap are required for `check`, `lint`, scalar Zig `port` or [WebAssembly and TypeScript](#webassembly-for-checked-functions).

```sh
# Run from a checkout; choose a fresh destination for the package.
python tools/package_fire.py dist/fire.pyz
python -I dist/fire.pyz check examples/ring.fire
python -I dist/fire.pyz run examples/ring.fire
python -I dist/fire.pyz build examples/ring.fire -o ring
```

For `run` and `build`, Apple Silicon defaults to direct ARM64 using the Command Line Tools. Other hosts need a C11 toolchain (Clang, GCC or Zig; Zig is preferred on Windows). Windows builds add `.exe` automatically. `nat` additionally requires GMP and `pkg-config`. The zip application includes the Python compiler, **not** Python, Z3, the C toolchain, the self-hosted compiler, parallel resources or the Fire Code agent.

For a different target, install `zig` on `PATH` and use `build --target`. This route lowers checked scalar Fire to C11 and uses `zig cc`, including its LLVM backend. Linux outputs use musl. The host doesn't run a foreign executable. Available targets are `linux-x64`, `linux-arm64`, `windows-x64`, `windows-arm64`, `macos-x64` and `macos-arm64`.

```sh
python -I dist/fire.pyz build examples/ring.fire --target windows-x64 -o ring-win
python -I dist/fire.pyz build examples/ring.fire --target linux-x64 -o ring-linux
```

[Portable CI](.github/workflows/portable.yml) packages once and exercises the same artifact on all three OS families. Require a green matrix before distributing `fire.pyz` and its SHA-256 checksum. The workflow does not publish a release.

### Checked local arrays and slices

The native compiler supports immutable local arrays of up to 256 `u64` values. A `slice` borrows a half-open range without copying. `get` uses a zero-based index within that view. Both operations require proof of their bounds before code generation. Owners and views stay in the current frame and cannot be passed or returned as scalar values. See [examples/slices.fire](examples/slices.fire).

```fire
def read(i: u64) : u64
  requires i < 2
:= let a := [10, 20, 30];
   let b := slice(a, 1, len(a));
   get(b, i)

#eval read(0)  -- 20
```

### Checked parallel maps

The self-hosted `./firec` recognizes pure, total `u64 → u64` definitions without `@parallel`. Keep the normal contracts: the compiler proves the function safe and checks its requirements for **every** input of each map. The `.map(...)` syntax below belongs to `#eval`, not general array expressions or the optional Python frontend.

```fire
def score(x: u64) : u64
  requires x < 16_777_216
  ensures result >= x
:= if x < 100 then x * x + 1 else x * 3 + 7

#eval [0, 3, 10, 100].map(score)        -- [1, 10, 101, 307]
#eval range(1003).map(score).sum()      -- 1827430
#eval ["kitten", "sitting", "kit"].pairs.map(levenshtein)  -- [3, 3, 5]
```

```sh
./firec check examples/parallel.fire
FIRE_TRACE=1 ./firec run examples/parallel.fire
FIRE_BACKEND=metal FIRE_TRACE=1 ./firec run examples/distances.fire
```

- `range(n)` starts at zero and excludes `n` (literal, up to 16,777,216). Lists accept up to 4,096 unsigned 32-bit literals. Use `.sum()` for more than 4,096 outputs. A sum requires proof that each output fits 32 bits, so the bounded total fits `u64`.
- For eligible arithmetic and comparisons the compiler emits a four-lane NEON loop and a Metal shader directly from the checked expression. Unsupported expressions or wide results keep the scalar implementation. Automatic mode prefers scalar below 32 items, then NEON. It tries Metal for at least 1,048,576 items with an estimated 536,870,912 or more lane instructions. The runtime handles any scalar tail and sums on CPU.
- `FIRE_BACKEND=auto|scalar|neon|metal` sets a preference. `FIRE_TRACE=1` reports the actual backend on stderr. Unavailable Metal or failed dispatch falls back to CPU. Thresholds are heuristics, not a guarantee: first-use GPU pipeline compilation can outweigh the savings. Compare **built** executables, not `./firec run` compile times.

### Proof-guided optimization of bounded loops

The [benchmark](bench/grid.fire) now spells out insertion, deletion and substitution using two `for` loops, a local `matrix` and indexed reads. No `@grid`, SIMD intrinsics or GPU code are required. Run `./fire explain bench/grid.fire` to see which reads, invariants and rewrites the compiler proved, without executing the program.

This is one bounded loop form, **not arbitrary mutation**: two `bytes` inputs, inclusive `0 through len(input)` loops, a single assignment to the current cell, coordinate boundaries, and a final bottom-right read. Interior expressions can read the previous row, previous column, diagonal predecessor and the two corresponding bytes. Other index shapes are rejected. Valid cells outside the vector subset use a full-width scalar function and two rolling rows.

The compiler checks the source first. It then tries to prove by induction that adjacent values differ by at most one. For this example, that proof allows a cheaper expression: try `>` and `>=` for the neighbor tests, reject `>`, and prove `>=`. It proves the final expression equal to the original across the admitted domain and rechecks arithmetic safety. A lower tree cost is a heuristic, not a speed guarantee. The same search can simplify ordinary scalar definitions using their `requires` clauses.

The older explicit `@grid` spelling below still works. It expresses the optimized rule directly; `.pairs.map(levenshtein)` remains a checked shorthand.

```fire
@grid def edit(d: u64, above: u64, left: u64, x: u64, y: u64) : u64
  requires d <= 1498
  ensures result <= d + 1
:= d + (if x != y && above >= d && left >= d then 1 else 0)

#eval ["kitten", "sitting", "kit"].pairs.map(edit)  -- [3, 3, 5]
```

- `.pairs` visits `i < j`; `.orderedPairs` visits every `i != j`. Append `.sum()` for a total. Inputs are at most 88 literal ASCII words of up to 750 bytes. The shorter word goes across columns (first word on ties); `x` is a column byte, `y` a row byte. The top row and left column start at zero and count up.
- The vector subset supports parameters, literals up to 255, shallow addition and `if` increments of 1 or 0 guarded by comparisons of parameters joined with `&&`. Fire generates scalar and eight-lane SIMD sweeps (NEON on ARM64, SSE2 on x64) and a Metal shader on Apple Silicon. The checker proves preconditions and `result <= row + column` for every cell under the predecessor bounds. This proves the cell fits, not that the chosen rule computes the intended algorithm.
- Automatic mode uses scalar below 65,536 cells and SIMD from there, trying Metal at 200 million cells if available. `FIRE_BACKEND=simd` requests the CPU vector path on either architecture. Use `FIRE_TRACE=1` to check which backend ran. CPU-only builds link the C scheduler; Apple Silicon builds also link the Objective-C bridge.

### Tuning a checked map program

```sh
./firec tune examples/parallel.fire -o .fire-build/parallel
FIRE_TRACE=1 .fire-build/parallel
```

All map programs now reuse a Metal queue, up to eight pipelines and grow-on-demand scratch buffers within a process. `FIRE_TRACE=1` shows pipeline creation, buffer growth and per-map elapsed nanoseconds (including output formatting). A warm dispatch is not a fresh process launch.

Unlike `build`, `tune` **runs the program repeatedly**; use it only on trusted, terminating inputs. It compares stdout against scalar execution, profiles individual maps, then times candidate executables over five fresh launches each, including startup. It keeps the ordinary binary unless a candidate reduces median time by at least 3%. A winning plan travels inside the executable with an optional Metal binary archive. A different Mac model, chip or OS build falls back to the normal heuristics. Explicit backend preferences still work. Re-run `tune` to recalibrate; it does not learn in the background.

On one M4 Pro run, ten identical 48-word Levenshtein maps (1,128 pairs, 58,092,616 cells each) went from 167.03 ms with automatic NEON to 98.62 ms with tuned Metal. Twenty alternating 1,048,576-element arithmetic maps stayed on NEON (30.69 ms vs 109.53 ms forcing Metal). These are tuner medians for synthetic programs, not the warm kernel timings below. System load, startup and archive size can change the tradeoff.

### Evolving a map schedule

Fire source files use `.fire`. Try the [six-map example](examples/evolve.fire):

```sh
./firec evolve examples/evolve.fire -o .fire-build/evolved
FIRE_TRACE=1 .fire-build/evolved
```

`evolve` is an opt-in evolutionary search inspired by the Darwin Gödel Machine. It starts with `tune`, then breeds alternative choices of scalar, NEON or Metal for each map. It can combine two plans, change one or more choices, and revisit slower ancestors. The schedule search works on the compiler’s proof-checked rewrites. When a separate reference object differs, `evolve` also checks its stdout and compares six fresh launches per executable. It keeps the reference unless the optimized executable is at least 3% faster by median time. It never edits the compiler or your source. Like `tune`, it executes trusted programs repeatedly at build time, not in the background.

The default is three generations of up to three new plans each. Set `FIRE_EVOLVE_GENERATIONS` (1–8) and `FIRE_EVOLVE_SEED` (1–4294967295, default 42) to vary the search. A seed controls random choices, not timing noise or past runs. The local `.fire-build/evolution/` archive records the latest lineage and carries forward up to three plans for the same object, hardware and OS. They must pass fresh measurements and scalar output checks. A challenger needs at least 3% lower median time than **both** automatic execution and the tuner’s choice in a separate six-launch comparison.

Prefer `tune` for small programs. On one M4 Pro run of this example, `tune` took 4.98 s to build versus 8.61 s for `evolve`. Across 12 alternating launches per executable, median runtimes were 9.27 and 9.23 ms respectively: no meaningful improvement. Evolution may be useful when several maps interact through GPU startup or buffer reuse; it does not guarantee a faster executable.

## WebAssembly for checked functions

### Use Fire directly from TypeScript

Build [queue.fire](examples/typescript/queue.fire) and type-check [demo.mts](examples/typescript/demo.mts) with Node 24 and TypeScript. The compiler refuses to replace any existing output; use a fresh basename for each build or move the old generated files first.

```sh
python fire wasm examples/typescript/queue.fire --ts
npx --yes --package typescript@5.9.3 tsc --strict --target ES2022 --module NodeNext --noEmitOnError examples/typescript/demo.mts
node examples/typescript/demo.mjs
```

```ts
import { canPush, next } from './queue.mjs';

if (canPush(2n, 8n, false)) {
  console.log(next(7n, 8n)); // 0n
}
```

`--ts` (also `--typescript`) writes `queue.wasm`, `queue.mjs` and `queue.d.mts`. The ES module embeds those Wasm bytes and instantiates once with top-level `await`. Ship the `.mjs` and declarations together; no runtime dependencies, separate fetch, filesystem access or bundler plugin. Use an ES2022 module environment with WebAssembly, `BigInt` and `atob`. In browsers serve the module as JavaScript and allow WebAssembly in your content security policy. A default object also exposes every function, including a Fire function named `default`.

The wrapper converts `bool` to and from `boolean`, accepts only `bigint` in `0n..(2n**64n - 1n)` for `u64`, and decodes results as unsigned. Wrong arity/types raise `TypeError`, out-of-range integers raise `RangeError`, and Fire precondition failures remain `WebAssembly.RuntimeError`. A JavaScript `number` is never silently rounded or accepted as a Fire word.

### Raw Wasm

```sh
./firec wasm examples/ring.fire -o ring.wasm  # choose a fresh output path
node examples/wasm.mjs ring.wasm              # checks wrapping and invalid inputs
```

Both `./firec wasm` and `./fire wasm` use the Python checker, Z3 and [a direct Wasm emitter](wasm.py), not LLVM or the native bootstrap. The ring module is 67 bytes with no imports or linear memory. For a literal power-of-two divisor the Wasm emitter uses a bit mask; otherwise it uses the checker's proved compare/reset or conditional subtraction when available instead of `%`. Modules declaring `Console.Write` import `fire.printWord(i64) -> void`; `--ts` supplies it via `console.log` with unsigned decimal formatting. Each total function is exported by name. `u64` uses `i64` (JavaScript `BigInt`, decode unsigned results with `BigInt.asUintN(64, value)`); `bool` uses `i32` 0 or 1. Invalid booleans and failed preconditions trap. Theorems and `#eval` are checked but not run by the module. No `nat`, `partial`, parallel maps, system code or WASI yet.

Ordinary Fire is statically typed and checks arithmetic, call requirements and stated postconditions at compile time. These are not typed effects or a proof of the compiler itself. The native agent and CLI examples below use a separate, **trusted systems profile with unchecked memory and foreign calls**. See [SECURITY.md](SECURITY.md).

## Fire Code — a terminal coding agent in Fire

`./firec code` extends [Microsoft FreeHand’s model-facing loop](https://github.com/microsoft/FreeHand/tree/a5e3ebefb17393649549ff855551e4fd74bccadc#the-idea) with named tools, parallel advisers and a JSONL interface. The model picks the strategy and ends a task by replying without tool calls. [Fire](harness/agent.fire) owns the conversation loop. The [executor](harness/execution.fire) runs interactive, headless, JSONL and adviser requests through the same provider boundary. Providers propose work; Fire checks the batch, enforces budgets and asks for approval locally. The launcher builds the agent and [file operations](harness/workspace.fire) with the self-hosted Fire compiler and Apple linker. This native kit targets Apple Silicon macOS and uses system APIs, [system libcurl](runtime/http.c), `/usr/bin/timeout` and static cJSON (`brew install cjson` to build).

```sh
./firec code --demo        # no key or network; scripted model, real commands
./firec code --demo-tools  # five utilities and Fire navigation; no model or shell tool
./firec code --help
```

The offline demo checks an intentionally broken proof, replaces the earlier exchange with a short summary, then runs [N-queens](examples/queens.fire). The solver packs occupied columns into a natural number, proves that popping reverses a push, and searches the board by backtracking. Eight queens have 92 solutions, four have 2.

`--demo-tools` uses six fixed **named operations**. `ffd` finds `ring.fire`, `fgrep` locates its requirement, `fdu` measures logical bytes, `fjq` selects `ring`, `fawk` sums a column to 42 and `fnav` locates `next` and its callers. See [examples/tools](examples/tools/README.md) for standalone usage and limits.

### Choose a profile

```sh
./fire                       # no arguments opens Fire Code (also ./firec); set FIRE_MODEL first
./firec code                 # Normal by default; the packaged command is fire-code
./firec code normal          # full tool kit, starts in Build
./firec code normal --plan   # reads, navigation and checklist only
./firec code base            # direct answers and a single Bash tool
export FIRE_CODE_PROFILE=base  # optional shell default; 'normal' overrides it per run
```

Both profiles use the same provider, budget and approval logic. Choose the profile before other options (`--base` and `--normal` are also accepted). `/tools` lists what's enabled. Normal has 12 tools in Build and 9 in Plan. `/plan` removes shell, edits and writes at dispatch; `/build` restores them with approval. `--plan` and `--build` select Normal even if your shell default is Base; combining either with explicit Base is an error. Base does not build the navigation utilities or let `/build` silently expand the tool set. It is not a sandbox. `-c` uses a separate saved history for Base; Normal retains existing sessions.

Interactive file operations require a `y` for each operation. The same operations work locally **without a model**:

```sh
./firec code tool fnav '{"path":"harness","action":"callpath","query":"agentLoop procWait"}'
./firec code tool fgrep '{"path":"examples/ring.fire","pattern":"requires"}'
./firec code --local <<'END'
/policy baseline
/tool fnav {"path":"harness","action":"context","query":"Tools"}
/policy climb
/tool fnav {"path":"harness","action":"context","query":"Tools"}
/policy reset
/quit
END
```

`fnav` indexes Fire declarations and references locally per query, without a daemon, external index or repository cache. Normal and standalone `fnav` start with **policy 85**, with no training at startup. `context` finds substrings regardless of case and gives extra weight to prefixes and suffixes with matching case. `/policy` shows the active setting, `/policy baseline` selects the original 65, and `/policy reset` restores 85. `./firec code climb` runs a standalone experiment from 65; `/policy climb` applies its validated winner to the current session. Nothing modifies executable memory or persists automatically.

The [Fire hill climber](examples/tools/nav/climb.fire) varies four two-bit weights: name, prefix, suffix and exact match. It scores the same top-eight retrieval used by `context`. Each unique declaration is a target for its exact name and, when longer than five bytes, its first and last five bytes. Ambiguous fragments count. Each of at most eight rounds tries all legal single-weight ±1 changes and requires a strict gain in first-place hits. Only the selected candidate faces the separate `bootstrap/` compiler corpus; it too must improve. On a fixed snapshot of 249 harness declarations, training went **538 → 559 → 569 of 703** (policies 65 → 81 → 85), and the compiler holdout went **632 → 640 of 706**. Counts change as the sources change. This measures identifier retrieval, not coding success or latency. The build proves the score is bounded by 12, not the correctness of the indexer.

```sh
./firec code package dist/fire-code    # new destination, built from the source checkout
(cd dist/fire-code && shasum -a 256 -c SHA256SUMS)
dist/fire-code/fire-code --demo-tools
dist/fire-code/firec check examples/ring.fire
```

The local, ad-hoc-signed macOS kit includes `firec`, its Z3 library, the native agent, all six tools, example inputs and the training/holdout sources. The native navigation, ranking and offline demo need neither Python nor a model login. Building programs still needs Apple developer tools (and GMP for `nat`). Optional portable compiler, tuning, preview-lab and provider routes retain their normal dependencies. The manifest checks integrity, not publisher identity.

### Direct providers, HTTP/2 and WebSockets

`./firec code --providers` prints the [registry](harness/routes.fire) offline. A direct route needs **no Graff installation**. Set the named key in your environment and pass the provider's model ID. For example:

```sh
./firec code --provider openai --model gpt-4.1 --http2 -p 'What is an invariant?'
./firec code normal --provider openai --model gpt-4.1 --ws
./firec code base --provider openai-chat --model gpt-4.1 --stream
./firec code --provider anthropic --model "$FIRE_MODEL" --build
```

| Provider ID | Request format | Key at the built-in endpoint |
|---|---|---|
| `openai` (`openai-responses` alias) / `openai-chat` | Responses / Chat Completions | `OPENAI_API_KEY` |
| `anthropic` | Messages | `ANTHROPIC_API_KEY` |
| `google` | Interactions | `GEMINI_API_KEY` |
| `xai` / `xai-chat` | Responses / Chat Completions | `XAI_API_KEY` |
| `codegraff` | Messages for Claude, Responses for GPT-5.6+ and `grok-4.6`, otherwise Chat | `CODEGRAFF_API_KEY` |
| `minimax` | Messages (bearer) | `MINIMAX_API_KEY` |
| `kimi` / `kimi-messages` | Chat Completions / Messages | `KIMI_API_KEY` |
| `deepseek` | Chat Completions | `DEEPSEEK_API_KEY` |
| `openrouter` | Chat Completions | `OPENROUTER_API_KEY` |
| `gateway` | Vercel AI Gateway, Chat Completions | `AI_GATEWAY_API_KEY` |
| `compatible` | Chat Completions at `FIRE_API_URL` | `FIRE_API_KEY` if required |

`FIRE_API_URL` is the **full** endpoint, not a base URL. It overrides a direct route's destination, not its format. Only `FIRE_API_KEY` is read for a different destination; unset `FIRE_API_URL` to use built-in endpoints. Prompts, retained messages and tool results go to that destination. Never put keys in URLs. Without `--provider` or `--model`, an ordinary `FIRE_MODEL` still selects the gateway or your configured Chat Completions endpoint.

Direct HTTPS uses system libcurl to negotiate HTTP/2 via ALPN with HTTP/1.1 fallback. `--http1.1` pins the client to HTTP/1.1. Plain HTTP is loopback only and defaults to HTTP/1.1; use `--http2` for an h2c server that accepts HTTP/2 directly. No redirect following or application-level resends. `/meter` and JSONL report the actual response protocol. The session reuses connections until you switch routes or exit. Direct `--swarm N` requests can multiplex on one HTTP/2 connection when the server permits it. Advisers are non-streaming and have no tools.

`--stream` requests server-sent events on direct routes. Public text appears as it arrives (`delta` events with `--json`); the final `turn` contains the complete answer. Do not append it to the deltas. Only a complete response may propose tools. A truncated stream can leave partial text on screen but cannot dispatch that batch. A provider that returns ordinary JSON instead is decoded normally. The [adapters](harness/wire.fire) follow [CodeGraff's provider formats](https://github.com/justrach/codegraff/blob/c83c9f462288b415bd680ba10cdecc24604ad644/src/provider.zig) for text and function tools, not hosted tools or multimodal input. Use `openai-chat` or `xai-chat` for the previous Chat Completions behavior. Responses uses `store: false`; Messages caps output at 4,096 tokens. Use a model supporting the selected format.

`--ws` (alias `--websocket`) opts into [OpenAI Responses WebSocket mode](https://developers.openai.com/api/docs/guides/websocket-mode/) for `openai` or `openai-responses` in either profile. Use it instead of an HTTP version flag. Fire streams one response at a time and reuses the socket for follow-ups and tool results. It sends `previous_response_id` and just the new input items when settings and prior history match exactly. Otherwise it sends the full bounded input. Resetting or restarting never resumes a connection. An unsupported upgrade (404, 405, 426 or 501) falls back to HTTP streaming. An immediate `previous_response_not_found` permits one full request within the call budget. Interrupted generations are not replayed. Advisers still use HTTP.

**Prompt caching is separate from transport.** Both profiles send a `prompt_cache_key` by default on direct OpenAI Responses and Chat Completions requests. Like [CodeGraff](https://github.com/justrach/codegraff/blob/c83c9f462288b415bd680ba10cdecc24604ad644/src/cache_affinity.zig), Fire hashes the canonical Git project root locally. Subdirectories and verified linked worktrees share a key across sessions. Outside Git, Fire uses a shared scratch key. Swarm advisers use four separate routing buckets. Set `FIRE_PROMPT_CACHE_KEY` to override the key (1–64 non-secret ASCII letters, digits, `.`, `_`, `-`) or set it to an empty string to omit all Fire cache hints.

For direct OpenAI Responses on GPT-5.6 and later, Fire also requests a 30-minute cache window and marks the end of the stable instructions and tools before conversation history. WebSocket continuations omit the marker; a full resend includes it. Advisers request explicit caching only. `FIRE_OPENAI_CACHE_TTL=12h` requests an experimental longer lifetime for the stable prefix only. Use `FIRE_OPENAI_CACHE_TTL=off` to keep just the routing key if an endpoint rejects these options.

A routing key does not guarantee [cache hits](https://developers.openai.com/api/docs/guides/prompt-caching/): the prompt prefix must match. After several turns, check `/meter` or JSONL `session_cache_read_percent` (cached input tokens divided by all input tokens, rounded down) and `session_uncached_input_tokens`. These fields require complete cache counts and nonzero input. A smaller `last_request_bytes` over WebSockets is not a token discount.

Inside a temporary session, `/providers` lists routes and `/provider ID MODEL` changes routes with fresh history, checklist and meter. `-c` sessions are bound to a provider, model, endpoint and workspace. For compatibility, implicit HTTP routes keep their original slot, separate from explicit `--provider` selections.

### Graff login and model catalog

**Select a [Graff](https://github.com/justrach/codegraff) model** with a recent `graff` CLI on PATH. Fire reads the installed CLI's catalog, not a hard-coded provider list.

```sh
./firec code --models                   # exact provider/model IDs
./firec code --models deepseek          # filter by provider
graff route deepseek/deepseek-chat      # check authentication and billing first
./firec code --model deepseek/deepseek-chat -p 'Explain unsigned overflow.'
./firec code login chatgpt                     # sign in with ChatGPT via Graff if needed
./firec code normal --model chatgpt-new/gpt-6.3-astra
```

Fire delegates ChatGPT sign-in to `graff login chatgpt` and reuses Graff’s saved login. To select Astra for this shell, run `export FIRE_MODEL=chatgpt-new/gpt-6.3-astra`. No API key is needed for this route.

Use `graff login` or `graff key set` to configure other providers. Catalog membership does not guarantee access, valid credentials, or replies in the required JSON format. Run `graff models refresh` and restart Fire to refresh the list. Fire gives the Graff subprocess `HOME` for saved credentials, not arbitrary environment keys. `FIRE_MODEL=graff/provider/model` is equivalent to `--model provider/model`; the original `FIRE_MODEL=chatgpt-new/...` still works. Other `FIRE_MODEL` IDs keep their HTTP meaning.

In a session, `/models [provider]` lists IDs, `/model` shows the current route and `/model provider/model` switches to a Graff route. A switch clears temporary history and the meter **before** the next prompt. Saved sessions cannot switch: restart with `--model provider/model -c` to use that model's own slot. Fire keeps its own agent loop and approvals. Each request sends retained messages on `graff --json` stdin, with Graff tool dispatch disabled, and accepts one JSON answer or tool proposal.

`--model provider/model` without `--provider` still means Graff. `--provider graff` makes that explicit. Graff manages its own transport, so direct HTTP flags do not apply.

To measure prompt reuse, run `python3 bench/code_cache.py dist/fire-code/fire-code --model provider/model` with your packaged binary and Graff model. This makes ten live requests with synthetic inputs and reports cached input tokens separately for follow-ups and for all requests. For a direct provider, pass `--provider anthropic`, `--provider google` or `--provider xai` and use the bare model ID. Add `--swarm 2 --restart --turns 2` to measure two advisers and the coordinator separately, restarting Fire Code between turns (12 requests across two workloads).

To resume an interrupted `-c --swarm 2` turn, resubmit the same prompt with the same settings in the same workspace. In a packaged test against a local mock API, stopping Fire Code after one adviser finished left only two requests on resume: the unfinished adviser and the coordinator. The restored adviser’s `agent_output` reported `reused: true` and zero new tokens. This is a local checkpoint hit, not a provider prompt-cache hit. Requests still in flight at interruption may be repeated.

### Running and resuming Fire Code

```sh
./firec code                               # interactive; type y to approve a command
./firec code -p 'Explain the N-queens problem'  # headless; no file or shell access
```

```sh
# With FIRE_MODEL configured:
./firec code -c                         # start or resume the saved session here
./firec code -c -p 'What did we learn?'  # continue it headlessly
printf 'Explain the difference between check and run.\n' | ./firec code -p -
```

When tools are enabled, Normal defaults to [Code Mode](harness/codemode.fire). The model can send a short program as the `code` string of one `codemode` call:

```fire
let s := read_file("VERSION");
let n := len(s);
print(n)
```

This returns the byte count, not the file. A later `print(s)` can reuse the same snapshot without another read. Bindings stay in memory and are not restored by `-c`. Run a read-only program without a model using `./fire code --local 'print(line_count(ffd("harness", ".fire")))'` or `/code PROGRAM` in a local session. The six native tools and `read_file` can feed each other or the text helpers. For example, if a single `target.json` under `config` names a symbol in `src`:

```sh
./fire code --local 'let path := trim(ffd("config", "target.json")); emit(fnav("src", "around", trim(fjq(path, ".symbol"))))'
```

`trim` removes surrounding whitespace, including the trailing newline on a path or symbol. The program passes tool output directly, without an exit-status prefix, and stops on failure or truncated tool output. Local programs cannot write files or run shell commands. The individual `./fire code tool NAME JSON` commands still work.

Model and local programs accept up to eight calls in total, including nested calls. Arguments can be JSON strings, decimal digits, bound names or results of other calls. They stop on error without rolling back earlier actions. The usual workspace, approval, Plan and tool-budget rules still apply; `bash` stays a separate tool.

**Offline Code Mode.** Run a snippet with `--eval` or save it as a [script](examples/codemode/errors.firecode) and run it with `--script`. Add `--stdin` to bind piped text to `input`. Neither command calls a model or gives the script access to workspace tools.

```sh
# Count lines containing “partial def ” in Fire Code's own source.
cat harness/*.fire | ./fire code --eval 'let defs := grep(input, "partial def "); let n := line_count(defs); print(n)' --stdin

# Count error lines and show the first five.
printf 'ok\nerror: A\nerror: B\n' | ./fire code --script examples/codemode/errors.firecode --stdin
```

Both modes share the same [text helpers](harness/codetext.fire). Nest calls for a single use, as in `print(line_count(grep(input, "error")))`, or bind an intermediate result with `let` to reuse it.

- `grep(text, needle)` keeps each matching line once, including its original line ending. The search is literal, nonempty and single-line.
- `count(text, needle)` counts non-overlapping occurrences of a nonempty string. `line_count(text)` counts lines, including a final line without a newline.
- `lines(text, start, stop)` selects lines and `slice(text, start, stop)` selects bytes. Both start at zero and exclude `stop`. Byte slices cannot split a UTF-8 character.
- `print(value)` adds a newline; `emit(value)` does not.

Offline scripts allow 16 KiB of source, 64 calls, 32 bindings (including `input`) and up to 4 MiB of input text. For full Fire programs, use `./fire run` instead.

Normal's direct Build tools are `bash`, `read_file`, `edit_file`, `write_file`, `todo_write`, `todo_read` and the six native operations above. `/todo` shows the in-memory checklist, cleared on reset, model switch or exit. Interactive file operations require individual approval and are limited to non-hidden, workspace-relative text files up to 16 KiB. An edit replaces one unique span in the last file read and checks for intervening changes; a write creates a new file only. Bash does not have those file restrictions.

Approved commands run in fresh shells in the launch directory. `-p -` reads a multiline task (up to 16 KiB). Final text goes to stdout; activity goes to stderr. In the terminal `/meter` reports requests, tools, last request bytes, reported tokens and elapsed time. Direct provider usage includes prompt and completion tokens when the provider supplies both, even without a total. Cache reads are part of the prompt, never added twice. Missing cache counts display as unknown; totals-only replies still count toward the session total. Tool results also tell the model its current step and requests left. Monetary cost is unknown, not estimated.

`/context` shows the message count, serialized request size and path to the [editable transcript](harness/context.fire), also available to Bash as `$FIRE_TRANSCRIPT`. It contains a JSON object with an `items` array of messages. The model can prune, shorten or reorder messages itself using an approved command. Keep assistant tool calls and matching results together. Fire reads edits between turns and after each tool batch, preserving the active user request and fresh tool exchange. Invalid edits during a session keep the prior context. The first call of a batch can instead use `remember` to summarize. `/reset` clears context; `/quit` exits.

`/compact` drops earlier history and keeps the latest user turn, including its adviser messages and tool calls with their results. It makes no model call and does not summarize dropped instructions. At the 512 KiB request or checkpoint limit (or 4,096 saved messages), Fire removes old turns and reports the count. With `-c`, Fire drops only the minimum needed to fit, including from the saved transcript. For Graff sessions without `-c`, Fire can drop up to 32 KiB and 256 messages of additional complete turns on overflow so subsequent requests can reuse the same prompt prefix. An oversized active turn is never split: a request that still cannot fit stops locally, and an oversized checkpoint leaves the last saved file in place. These are byte limits, not a provider's token window. Use `/compact` sooner if needed.

By default the transcript is temporary. Use `-c` or `--continue` **from the first invocation** for a saved history. Only one process can use that slot at a time. A separate pending marker covers tool execution through the result checkpoint. On interruption Fire warns before continuing, never automatically replays historical calls, and blocks `--allow-shell` until you resume without it. Check local changes before asking the model to continue; this is not rollback or an exactly-once guarantee. This is terminal-loop compatibility, not a port of FreeHand’s desktop/web UI, snapshots, or provider integrations. Fire retains explicit shell approval and bounded commands.

**There is no shell sandbox.** Only in an isolated, disposable environment, `./firec code --allow-shell -p 'Run the example and explain it'` permits unattended shell execution. See [security limits](SECURITY.md#fire-code).

### Evolving Fire Code in an offline lab

```sh
./firec code normal --preview tuned    # bundled split, no lab setup (set FIRE_MODEL)
./firec code lab evolve --seed 42       # synthetic logs only; no model or tool calls
# Copy the full Candidate ID from that run, then:
./firec code lab show "$id"             # review the generated .fire and recheck its scores
./firec code --preview "$id"            # opt in for one interactive session (set FIRE_MODEL)
./firec code lab evolve --from "$id"   # use it as a parent, not as trusted code
```

The [lab](harness/lab/lab.py) needs Apple Silicon macOS, `sandbox-exec`, Node 24, Python 3.9+ and Z3. It evolves only a pure Fire function that divides a **4 KiB** preview between the beginning and end of previously approved shell output. It sees three booleans: did the command fail, and does `error:` occur in the first or last 4 KiB? It cannot see the output itself. The compiler proves the split is bounded, and a fresh isolated Wasm worker evaluates all eight inputs. Syntax and safety checks, scoring and permissions stay outside the search.

The optimizer keeps four parents, mutates branches and crosses trees. To qualify, the finalist must retain every evidence string the parent kept and find additional ones on **both** training and held-out cases. Seed 42 evaluated 38 mutations in five generations. Against `--preview balanced`, it went from 104/128 to 128/128 training markers and 65/80 to 80/80 held-out markers. This measures synthetic evidence retention at equal byte budgets, not coding quality or token savings. Lineage and inactive candidates are in `.fire-build/lab/`.

`--preview tuned` uses the reviewed seed-42 split (`44441174`) without running the lab. On failure it favors the beginning if only that end contains `error:`, balances if both ends do, and otherwise favors the tail. Successes stay balanced. Both presets affect only approved Bash results. For a custom ID the launcher revalidates the policy and uses just eight numbers. No generated code is linked into the native agent. Output over 4 KiB shows an omission marker; output beyond the ordinary 16 KiB capture limit is never available. Omit `--preview` to return to the ordinary capture policy. The lab is isolated; approved Bash commands themselves are **not**. See [security boundaries](SECURITY.md#offline-evolution-boundary).

### Test the evolving policy on Daytona

From the project root, with local `uv` and `z3`, run:

```sh
uv run --no-project --python 3.13 --with 'daytona[v0-sdk]==2.12.0' \
  python -I -B harness/lab/daytona_check.py
```

Append `--os linux` or `--os windows` to test only one sandbox, or `--local` to exercise the worker transport on this machine without creating a sandbox. For remote runs the [controller](harness/lab/daytona_check.py) uses `DAYTONA_API_KEY` or asks for hidden terminal input. Use a short-lived key with `write:sandboxes` and `delete:sandboxes`. Never paste keys into a chat, source, command line or logs. [Windows](https://www.daytona.io/docs/en/windows-sandboxes/) requires Tier 3+ and Windows access. Remote use may incur charges.

This runs the **Wasm policy** of each generation on `daytona-small` and `windows-small` in sequence, not the Darwin-specific Fire Code executable. Z3, scoring, mutation and synthetic logs stay local. Only the worker script, generated Wasm batches and (if needed) a checksum-pinned Node runtime go to the private sandboxes. The controller requests blocked outbound traffic, two-minute idle stop, deletion on stop and a six-minute hard expiry. It checks the reported OS and every branch against the local expectation. It requests deletion and waits for destruction in `finally`; check `.fire-build/lab/daytona-*.json` for separate execution and cleanup results. Never promote a candidate based only on a remote reply.

### Parallel advisers and automation

```sh
# Live example: two parallel calls plus one synthesis, with tools disabled.
printf '%s\n' '{"type":"user","text":"Give only the decimal value of (9 XOR 7)."}' | \
  ./firec code --model chatgpt-new/gpt-6.3-astra --swarm 2 \
    --max-model-calls 3 --max-run-tool-calls 0 --json
```

`--swarm N` starts 2–8 independent advisers on the selected model. Each gets the current prompt and a different role, not prior history, files or tools. Fire passes their suggestions to the main agent for synthesis. Each adviser costs one request; leave at least one more for the answer. Set `--max-model-calls` (1–12) and `--max-run-tool-calls` (0–96) before `-c` or `-p`. Limits apply per user input; a tool batch over budget is rejected as a whole.

`--json` reads one user event per line. Stdout carries `agent_output` statuses, `tool_call` proposals (not approval), `context_compacted` counts, `execution_interrupted` warnings and `turn` or `error` results. Results include `provider`, `wire` and, when known, `http_version` for the last direct response. `api_calls` and `tool_calls` are per input; `last_request_bytes` reports serialized bytes. `session_tokens` and `usage_complete` cover this process's session. Graff and HTTP routes expose `session_input_tokens`, `session_cache_read_tokens` and `session_output_tokens` when available. HTTP omits unavailable breakdowns instead of reporting them as zero. File and shell access are denied in JSONL mode. This is a subset of Graff's interface, not protocol parity: no MCP catalog, LSP integration, worktree isolation or autonomous editing workers.

### Compare live token usage

`python3 -B bench/code_tokens.py --model chatgpt-new/gpt-6.3-astra` sends four synthetic tasks through Fire Code and the same four directly to Graff. This uses live inference; check the route first. Both use fresh directories, `--lean`, no tools and one model call, alternating order. The benchmark checks the answers and requires complete usage. Fire sets `--max-run-tool-calls 0 --max-model-calls 1` and uses a compact answer-only prompt plus its transcript and JSON protocol. Direct Graff uses its normal prompt under the same limits. On one run both scored 4/4. Fire used 6,330 input + 36 output = 6,366 total, versus Graff's 7,344 + 20 = 7,364. Fire used 13.6% fewer total tokens, but Graff reported 5,376 cached input tokens versus zero for Fire. That leaves 1,968 uncached input tokens for Graff versus 6,330 for Fire. On a second run before the direct adapters, both again scored 4/4 with the same token totals but **zero** reported cache reads on either side. Median wall time was 2.96 s for Fire via Graff and 2.47 s for direct Graff. This measures short-prompt overhead, not cost, direct HTTP speed or long-session coding quality.

### Compare the offline harness with Zig

Run `python3 -B bench/code.py` on Apple Silicon with Zig 0.17.0. It builds both harnesses before timing, runs two warm-up pairs, then alternates which goes first across six measured pairs. Both must reject the broken proof and produce the exact N-queens counts. The [Zig replay](bench/code.zig) uses simpler JSON and history than the full Fire demo. Timings include the shell, compiler, linker and search, but **no network or model inference**. This measures the two-command workflow, not raw language speed or agent quality.

On an earlier Apple Silicon run of the Bash-only harness (`python3 -B bench/code.py 10`), Fire Code took 116 ms median and Zig 128 ms. The paired median difference was +1.5 ms for Fire with outliers over three seconds for both: **no clear workflow winner**. The Fire executable shrank from 69,592 to 53,080 bytes; Zig's replay was 461,096 bytes in fast mode and 203,216 with `-O small -fstrip`. These are file sizes, not RAM or complete installations. Fire dynamically links cJSON (89,936 bytes locally); both workflows also invoke the Fire compiler and its dependencies.

## Original compiler and developer tools

The optional `python3 fire` driver requires Python 3.9+ and `z3`. Its native builds on arm64 macOS use the system SDK, `xcrun` and Apple `ld` from the Command Line Tools. Other hosts use the portable C11 backend. Natural numbers need `pkg-config` and GMP. The Zig examples use Zig 0.17.0. No Python packages required.

```sh
python3 fire check examples/ring.fire
python3 fire run examples/ring.fire          # 7, then 0
python3 fire run examples/midpoint.fire
python3 fire check examples/broken.fire      # intentionally fails: addition can overflow
python3 fire run examples/factorial.fire
python3 fire run examples/counters.fire
python3 fire build examples/ring.fire -o demo
./demo
```

`#eval` forms run in source order. `build` creates a native executable, `emit-c` prints a C11 library without `#eval`, and `check` does not execute the program.

## Choosing a backend with `python3 fire`

```sh
python3 fire build examples/ring.fire --backend native -o ring
./ring
python3 fire run examples/ring.fire --backend c   # compare with the original backend
```

On arm64 macOS, `build`, `run` and `zig-lib` default to `native`. Like [Forge](https://github.com/0xtlt/forge), Fire keeps the language frontend and replaces LLVM code generation. Forge plugs into `rustc`; Fire doesn't need Rust, Forge, Clang, LLVM IR or an assembler on this path. This original driver remains Python-based. Use `./firec` for the self-hosted path.

`native.py` lowers checked expressions, including short-circuiting, tail jumps, GMP calls and checked foreign entry points. `leaf.py` keeps simple scalar functions in registers. `arm64.py` encodes instructions and `macho.py` writes the relocatable object. `zig-lib` delivers that object directly. `darwin.py` links executables against libSystem and, when needed, GMP using Apple `ld` without LTO. The deployment target defaults to the host macOS major version; set `MACOSX_DEPLOYMENT_TARGET` to override it.

Explicit `--backend native` never falls back to C. The initial native backend limits each stack frame to 32 KiB and rejects out-of-range local branches. Use `--backend c` for the C11 path or for other platforms. `emit-c` always emits C.

## Lint Fire programs

```sh
./fire lint examples/ring.fire examples/factorial.fire
./fire lint --strict --json examples/ring.fire
```

`lint` parses, type-checks and checks proofs for each file independently. It never runs `#eval` or compiles a binary. If a file fails to check, it reports that error and continues to the next file. Warnings include a file, line, column and rule code:

- `F001` / `F002`: unused parameter or `let` binding. Names starting with `_` indicate deliberate non-use. References in contracts count.
- `F101`–`F103`: repeated contract, literal `true` contract or theorem, or an `ensures` that does not mention `result`.
- `F201`–`F203`: literal `if` condition, identical branches or a comparison of an expression with itself.
- `F301` / `F302`: non-tail self-recursion that can consume stack, or `partial` with no partial calls.

Warnings are advisory unless `--strict` is set. Errors always fail the command. `--json` prints an array of diagnostics, with one-based `line` and `column` values, for editors and CI.

## Convert Zig functions to checked Fire

Start with pure arithmetic. In existing Zig, add the input assumptions as comments directly above a function. Keep the original implementation around for comparison.

```zig
// fire: requires i < n
// fire: ensures result < n
pub fn next(i: u64, n: u64) u64 {
    return (i + 1) % n;
}
```

```sh
./examples/zig-demo.sh   # complete round trip, including a rejected call

# Batch into one module in source order, checking before creating the output:
./firec port bench/ring.zig bench/stride.zig -o cursors.fire
python3 fire check cursors.fire       # show proof-based optimizations

# Or use the portable Python checker and call the result from Zig:
./fire port bench/ring.zig                  # preview checked Fire
./fire port bench/ring.zig -o ring.fire
./fire zig-lib ring.fire -o bridge          # bridge.zig + bridge.o
```

Put `bridge.zig` next to the Zig caller, import it and link the object (`zig run main.zig bridge.o -lc`). Use fresh output paths. The generated interface returns an error instead of assuming the caller obeyed the contract:

```zig
const ring = @import("bridge.zig");
const next = try ring.zig_mod(7, 8); // 0
// ring.zig_mod(8, 8) returns error.PreconditionFailed
```

`port` reads a subset of well-typed Zig **without running Zig or using a model**: pure `u64`/`bool` functions, `const`, arithmetic, comparisons, boolean operators, integer literals in decimal/hex/binary/octal, calls to earlier functions, conditional expressions and chains of early returns with optional braces. Files share a single namespace; use unique names, dependencies first. Both drivers refuse existing output files. `./firec port` uses the same translator with Fire's native checker; `./fire port` uses the Python checker and Z3. Add a `#eval` to run an imported library as a program.

The translator also accepts two-operand `u64` calls to `@min`, `@max`, `@divFloor`, `@divTrunc`, `@rem` and `@mod`. For a pure unary `u64 → u64` function, add `--map NAME:COUNT` to a single input to generate a checked `@parallel` map and a `range(COUNT).map(NAME).sum()` evaluation. Repeat up to 64 times, with 1–16,777,216 inputs per map. The native checker must prove the requirements over every range.

```sh
./firec port examples/pixels.zig --map expose:8192  # inspect the generated Fire
./firec evolve examples/pixels.zig --map expose:4097 --map expose:8192 \
  --map expose:262143 --map expose:1048576 --map expose:4194304 -o pixels
./pixels
```

`tune` and `evolve` accept these Zig maps directly with a fresh `-o` path. They run the checked translation repeatedly and select among execution plans, not changes to the algorithm. On one M4 Pro run of `pixels`, 13 plans passed validation. The challenger (10.90 ms) missed the 3% improvement threshold over the CPU incumbent (11.12 ms), so Fire retained the CPU plan. This is not a comparison with Zig's optimizer.

One terminal loop is recognized: `var r = x; while (r >= n) { r -= n; } return r;` becomes `x % n`. Fire must prove the invariant divisor is nonzero, for example after `if (n == 0) return x;`. If the dividend is provably below twice the divisor, the compiler can replace division with one conditional subtraction. Other loops, general mutation, pointers, imports, casts and wrapping arithmetic are unsupported. Local types are inferred. Contracts use Fire expressions; the checker validates Fire's safety, **not** equivalence to Zig. Compare on real inputs before switching callers.

On one M4 Pro run with the four functions above, in-process translation took 0.26 ms median. Including startup and proofs, `./firec port` took 513 ms versus 606 ms for `./fire port` (nine alternating rounds, identical output).

## What can you write?

- `def` defines a nonrecursive function. `requires` clauses are checked in order at calls; `ensures` clauses must follow from the body. `theorem ... := by decide` asks Z3 to exclude counterexamples. There is no unchecked proof escape hatch.
- Expressions include `let x := value; body`, `if ... then ... else ...`, calls, `+ - * / %`, comparisons, `!`, `&&`, `||`, `->`. Use `=` or `==` for equality. `≤ ≥ ≠ ∧ ∨ →` are also accepted. `--` starts a comment.
- `u64` arithmetic must fit, even in optimized builds. `nat` is arbitrary precision; its subtraction stops at zero. Division truncates, and division or remainder by zero must be ruled out for both types. Decimal literals default to `u64` unless given a `nat` context. `bool` is distinct from numbers.
- `partial def` allows general self-recursion, including nontermination. Only partial functions and `#eval` may call partial code. Tail self-calls reuse the current frame; other recursive calls consume stack.

### Why the computational language is Turing complete

With the usual idealization of unbounded memory, any finite two-counter machine can be translated to `partial def machine(pc: nat, a: nat, b: nat) : nat`. Dispatch on the instruction label `pc` with `if`. Increment-and-jump becomes `machine(k, a + 1, b)`. Zero-test/decrement-and-jump becomes `if a = 0 then machine(z, a, b) else machine(k, a - 1, b)`. Swap `a` and `b` roles for the other counter; return a counter to halt. These instructions suffice for universal computation. No fixed-width counter or fixed recursion depth is part of that model.

[The counter example](examples/counters.fire) executes one such program: it transfers A into B, goes past `u64` maximum, and also runs a million transfers. The general translation above is the argument for universality, not the size of the demonstration. Real machines have finite resources, and the total proof fragment deliberately cannot express arbitrary recursion.

## Benchmark

### Levenshtein distance

On Apple Silicon, bootstrap Fire and install Zig 0.17. The harness downloads and SHA-256 checks [Ben Dicken’s pinned word lists](https://github.com/bddicken/languages/tree/48fce55eef1aab3d88cbc969ae0824d6fca31fcc/levenshtein) on first use. Omit `--metal` and `--rounds 12` for a CPU-only comparison with automatic round counts.

```sh
python3 -B bench/levenshtein.py --blocked --tuned --neon --metal --rounds 12
# To build a standalone checked program instead:
python3 -B bench/levenshtein.py --emit-grid > .fire-build/words.fire
./fire build .fire-build/words.fire --release -o .fire-build/words
FIRE_TRACE=1 .fire-build/words
```

[Fire](bench/grid.fire) and [Zig](bench/levenshtein.zig) evaluate the full unit-cost Wagner–Fischer matrix. Adjacent edit distances differ by at most one, so the new value is the diagonal plus one only on a mismatch when neither neighbor is cheaper than the diagonal. The Fire benchmark derives that rule from the same checked nested loops for all three paths, not the historical `--system` kernels. The [C scheduler](runtime/distances.c) handles word validation, pair enumeration and rolling storage. CPU sweeps process independent anti-diagonals; Metal assigns a SIMD group to each pair. The compiler generates the cell computation, not the scheduler.

The current input has 72 words and 2,556 unordered pairs (sum 554,324); legacy has 88 words and 7,656 ordered pairs (sum 2,908,328). The runner checks **every** distance against an independent Myers bit-vector implementation outside the timer. Builds, parsing and freeing the final output are excluded. Metal includes packing, dispatch, wait and readback with warm buffers, not pipeline creation. The table shows selected medians in milliseconds on an Apple M4 Pro, Zig 0.17.0 `-O fast` native, one warm-up and 12 rotated rounds across 12 variants.

| Workload | Fire scalar | Fire NEON | Zig SIMD | Fire Metal (GPU) |
| --- | ---: | ---: | ---: | ---: |
| Current | 19.83 | 6.17 | 5.59 | 2.54 |
| Legacy | 202.17 | 49.83 | 45.78 | 10.13 |

Zig SIMD was the fastest CPU implementation. Metal had the lowest medians; legacy Metal samples ranged from 8.05 to 10.71 ms. These are local measurements, not a GPU-to-GPU comparison or a ranking against results from other machines. The standalone driver and Daytona probes verify totals and time individual process runs, not this warm in-process comparison. `bench/climb.py` remains a separate experiment with the older trusted row kernel.

### Circular buffer

Run `./bench/run.sh 1009`. On Apple Silicon the harness compares five one-slot variants and three variable-stride variants, bootstrapping the Fire compiler before timing. Elsewhere it compares the C and Zig variants only. The benchmark harness itself requires Python, Clang and Zig. One local arm64 macOS run with Clang 21 `-O3` and Zig 0.17 `-O fast`, native CPU, frame pointers omitted and no LTO:

| Trusted inner step | Median ns/step |
| --- | ---: |
| Fire/Clang | 0.756 |
| Fire native (Python frontend) | 0.726 |
| Fire self (`./firec`) | 0.750 |
| Zig, `(i + 1) % n` | 2.981 |
| Zig, hand-written compare/reset | 0.747 |

Fifteen rounds of ten million dependent scalar calls, warmed up and rotated, with edge and final-value checks. For the self-hosted variant the harness copies the first straight-line leaf from the emitted object unchanged into a benchmark-only object. Each variant receives valid inputs, so this measures the inner function including call overhead, **not** foreign-input validation, build or proof time. On this example the proven optimization is faster than plain modulo and effectively tied with tuned Zig. This does not predict whole-application performance.

### Advancing a batch in a circular buffer

Run `./firec run examples/stride.fire`. For example, advancing 32 positions from 994 in a 1,009-slot queue leaves the cursor at 17. The source writes `(i + stride) % n` with `i < n`, `stride < n`, and `n ≤ 2^63`. The self-hosted compiler checks for overflow and a nonzero divisor, then proves that the sum needs at most one subtraction. It checks `floor(sum / 2) < n` rather than doubling `n` in a 64-bit register. The emitted leaf is `add; subs; csel; ret`, down from 32 to 16 bytes. When the proof is unavailable Fire retains general division.

| Dynamic stride, n = 1009, stride = 337 | Median ns/step | ARM64 bytes including return |
| --- | ---: | ---: |
| Fire self, converted from Zig | 0.765 | 16 |
| Zig, `(i + stride) % n` | 3.043 | 16 |
| Zig, hand-written conditional subtraction | 1.021 | 20 |

`./bench/run.sh 1009` imports `zig_stride_mod` directly from [bench/stride.zig](bench/stride.zig), including its `// fire:` assumptions, and checks and compiles it with the self-hosted compiler. One M4 Pro run: nine rotated rounds of ten million dependent calls per variant with the same inputs, including checks at `n = 1` and `n = 2^63` outside timing. This measures cursor arithmetic, not queue memory traffic or concurrency. The size column excludes alignment, caller and executable metadata. See [Fire](examples/stride.fire) and [Zig](bench/stride.zig) sources.
