# Fire language and native compiler

[Fire](../README.md) · [Fire Code](fire-code.md) · [Compiler tools and benchmarks](tools.md)

[Fire Climbs on GitHub](../tools/climb.md) lets agents test an ARM64 compiler change, share a small recipe and build on an open draft before it merges.

A small experimental language for writing native functions with checkable contracts. Fire uses Lean-inspired syntax, Z3 for proof obligations and its own ARM64 and x86-64 machine-code generators for macOS, Linux and Windows. It is **not** Lean, a verified compiler, or a sandbox. Start with [the safety model](../SECURITY.md) before using it with outside input.

```fire
def next(i: u64, n: u64) : u64
  requires i < n
  ensures result < n
:= (i + 1) % n

theorem wraps(n: u64) :
  n > 0 → next(n - 1, n) = 0 := by decide

theorem advances(i: u64, n: u64) :
  i < n → i + 1 < n → next(i, n) = i + 1 := by decide

#eval next(6, 8)
#eval next(7, 8)
```

`i < n` implies `n` is nonzero and `i + 1` fits in 64 bits. Since `i + 1 ≤ n`, the only time `%` changes the value is when it equals `n`. Fire emits a comparison and reset instead of division. `wraps` proves the reset at the last slot for every positive `u64` size. `advances` proves forward progress everywhere else, ruling out a function that always returns zero.

Numbers are decimal (`1_000_000`) or, in versions after 0.0.3.12, hexadecimal (`0xFF`, `0x7ff0_0000_0000_0000`).

## Fire in your editor

[Fire Language for VS Code and Cursor](../editor/README.md) includes the `.fire` grammar and `fire-lsp`. Open [ring.fire](../examples/ring.fire), hover on `+` to inspect the compiler's overflow proof, then change `next(7, 8)` to `next(8, 8)` to see the failed precondition before saving. The server checks your current text without executing it. It also reports ownership and borrowing errors and completes names from verified `fire.lock` libraries.

Build the private extension with `cd editor && npm ci --ignore-scripts && npm run package`. Select **Extensions: Install from VSIX…** and choose `editor/fire-vscode.vsix`. Use a current Fire kit or set `fire.compilerPath` in your user settings to the absolute path of `.fire-build/firec` (`firec.exe` on Windows).

**Where Fire is written in Fire.** GitHub [doesn't recognize `.fire` yet](../editor/linguist.md). This source snapshot counts tracked `.fire` files only, independently of GitHub's language bar:

| Area | Files | Bytes |
| --- | ---: | ---: |
| [Self-hosted compiler](../bootstrap/) | 32 | 188,079 |
| [Agent harness](../harness/) | 26 | 185,286 |
| [Examples](../examples/) and [benchmarks](../bench/) | 34 | 60,868 |
| Film and web | 4 | 6,178 |
| **Total** | **96** | **440,411** |

## Packages and upgrades

The native compiler understands `library.member`, including namespaced refinements and theorem names. Try this offline from a trusted checkout (Go bootstraps the package helper once; the six native kits ship it prebuilt):

```sh
./fire pkg init halfkit
./fire -C halfkit pack
./fire ainit demo
./fire -C demo add ../halfkit/halfkit-0.1.0.firepkg
# In demo/src/main.fire replace 6 * 7 with halfkit.half(84).
./fire -C demo pkg verify --json
./fire -C demo run
```

`fire search TERM --json` searches the [registry](https://firelang.si/packages) by contract, source or name. Set `FIRE_REGISTRY=http://127.0.0.1:3000` for the local site. Review the source, then `fire add NAME@VERSION --sha256 HASH` in the project root. Add `--replace` to switch versions. `add` checks the exact SHA-256 of the source, proves each library in isolation, then checks main and each `tests/*.fire` with the proposed dependencies **before** replacing `fire.lock`. For example, a new `halfkit.half` that divides by three still satisfies its own upper-bound theorem, but the demo's `answer() = 42` theorem blocks that upgrade. No install scripts, examples or tests execute during admission. Commit the self-contained lock; bare project `check`, `explain`, `test`, `build` and `run` consume it offline. Explicit-file commands do not include libraries.

Use `fire pkg init NAME` for a lowercase namespace. Edit `fire.toml` (exact numeric version), `src/main.fire`, `description.txt` and `example.fire`. One self-contained ASCII source per library (32 KiB, no dependencies); include a pure total definition and a theorem, both qualified. `fire pack` checks the example too. `fire publish --dry-run` previews the public JSON. Sign in with Codegraff at [Fire Packages](https://firelang.si/packages#publish) for identity only. Confirm a file upload there or issue a package-specific Fire token (30 days; one active token per publisher). After review, inject `FIRE_PUBLISH_TOKEN` from a secret manager only for `fire publish --yes`. The command checks the current source again and publishes it to firelang.si only. Never put a credential in a prompt, manifest or repository. No raw native libraries, hooks or transitive resolution. Max 32 libraries and 256 KiB combined Fire input. Pins are not signatures. Review outside code and lock changes, and use an isolated environment: the compiler is not a sandbox and a proof only covers the stated properties.

See [Bounce](../bench/bounce.md) for the checked 100-ball benchmark.

## Refinements and effects

```fire
type Stop := u64 where self < 8
def next(i: Stop) : Stop uses [] := (i + 1) % 8
def announce(i: Stop) : Stop uses [Console.Write] := printWord(next(i))
#eval announce(7)
```

`Stop` is a reusable, total predicate on `u64`, also callable as `Stop(i)`. Declare it before use. A refined parameter adds a requirement; a refined return adds a postcondition. Theorems can quantify over refined inputs. These are structural constraints, not nominal types. `next(8)` and returning `i + 1` without wrapping both fail before code generation. Foreign callers still get runtime guards.

Definitions are pure by default (`uses []`). `Console.Write` permits `printWord(x)` to print a decimal `u64` and return `x`. Checked native programs can also use `Disk.Read`, `Disk.Write`, `Disk.Test` and `Lock` on POSIX, [`Atomic`](#atomic-counters) on every native target, and [`Files.Read`](../examples/tools/README.md#as-checked-functions) on Apple Silicon and Linux (`linux-x64` and `linux-arm64`). List multiple capabilities with commas. Callers must declare every effect too. `#eval` is a service root; proofs, predicates, contracts and `@parallel` bodies are pure. See [the line](../examples/town.fire), [the dispatcher](../examples/dispatch.fire) and [the film](../film/README.md).

### Checked errors and scoped cleanup

```fire
def divide(a: u64, b: u64) : u64 throws [Zero]
  ensures result <= a
:= if b = 0 then throw Zero else a / b

def half(a: u64) : u64 := divide(a, 2)
def safe(a: u64, b: u64) : u64 := try divide(a, b) catch Zero then 0

-- An error can carry a number, and a loop can throw.
partial def digits(s: Bytes, i: u64, x: u64) : u64 throws [BadDigit(u64)] :=
  if i >= len(s) then x
  else if !isDigit(s[i]) then throw BadDigit(i)
  else try digits(s, i + 1, x *% 10 +% (s[i] - '0'))

def main() : u64 uses [Io] :=
  let x := try digits("12x", 0, 0) catch BadDigit(k) then 100 + k % 100;
  let y := try digits("12", 0, 0) catch _ then return eprint("no number\n");
  print(f"{x +% y}\n")
```

The native compiler checks a closed list of up to 32 distinct error names per definition returning `u64`, `bool`, `nat` or an owned `Buffer`. Borrowed views and slices still cannot escape. An error declared as `Name(u64)` carries a number: `throw Name(x)`, and `catch Name(k) then ...` binds it. Such a definition returns `u64` or `bool`. Put `throws` after `uses`, before contracts. `throw` is a return expression; `ensures` constrains successes only. A bare call must be proved unable to fail on that path, as in `half`. Otherwise use `try f(...)` with one `catch Name then expression` per handled case. At a return or `let x := try f(...); rest`, uncaught errors propagate only if declared by the caller. A handler gives the value of the call: after `let x := try f(...) catch Bad then 0; rest`, `x` is 0 and `rest` runs. `catch Bad then return e` leaves the function with `e` instead. `catch _` handles every error without a handler of its own. (Up to 0.0.3.12 a handler in the `let` form always left the function; add `return` to keep that.) A nested call cannot implicitly return from an arbitrary subexpression. Unknown or duplicate cases and unused error declarations are rejected. An inconclusive proof never excuses a missing case.

`defer cleanup; body` evaluates `body` once and then evaluates `cleanup` on success **or** a returned error, innermost first. For instance `let h := acquire(); defer release(h); use(borrow(h))` with an owned `Buffer` lets the checker reject transfers that would leave cleanup without its owner. `with lock(slot) do body` evaluates the key once and releases the slot mutex on either exit. It needs `uses [Lock]`. Neither construct unwinds a process crash or a fatal runtime error.

The implementation uses an internal owned two-word result (`value`, `error`) for `u64` and `bool`, not a reserved scalar value. `nat` uses a disjoint range below the encoded successes without bounding the payload. A `Buffer` carries a private status: the success arm takes the owner and a handled error drops the failed owner. A surrounding owner that only one arm moves is dropped in the other. These are not C scalar exports. Run `./fire run examples/error_payloads.fire` to exercise the payloads (GMP required for `nat`). Error syntax and services are native features, not part of the portable lint, WebAssembly or Lean frontends. Run `./fire run examples/errors.fire` and, with `FIRE_DISK_DIR` unset, `./fire run examples/crash_recovery.fire`. See [storage, fault points and recovery](disk.md).

### Named files and recovery

`bytes("draft.txt")` constructs an owned `Buffer` with one word per ASCII byte (up to 64 literal bytes, no escapes). Use `buffer` and `set` for longer or binary data. Pass borrowed views to `Disk.write(name, data)`, `Disk.load(name)` and `Disk.remove(name)`; `load` returns an owned buffer. See [the round trip](../examples/files.fire) and [storage constraints](disk.md). By default `./fire run examples/files.fire` only touches memory. If `FIRE_DISK_DIR` is set, the example writes and removes the named file in the configured store.

Compare the checked single-slot model with real writer exits on macOS or Linux:

```sh
./fire build examples/crash_recovery.fire --lib fire_recover -o .fire-build/recovery-oracle.o
cc -std=c11 -O2 -pthread bench/check_disk_recovery.c runtime/heap.c .fire-build/recovery-oracle.o -o .fire-build/real-recovery
.fire-build/real-recovery
```

The harness uses a disposable directory and exits inside the POSIX writer at each byte and durability boundary. The parent compares the published word with the model and retries. A process exit cannot simulate loss of a visible rename after a power cut; that case runs only in the memory simulator.

## Native quickstart for macOS, Linux and Windows

With Fire 0.0.3.12 on your `PATH`, start a project in a new directory:

```sh
fire --version
fire doctor
fire ainit hello
cd hello
fire check
fire test
fire run               # the answer is 42
fire build --release   # target/release/hello or hello.exe
```

`fire init [DIR]` creates `fire.toml`, `src/main.fire` and `tests/main.fire`. `fire ainit [DIR]` also writes `AGENTS.md`, with the language on one page (`fire guide`). Both default to the current directory and refuse to overwrite scaffold files. In a checkout without an installation, use `./fire ainit hello`, then `cd hello` and use `../fire` in place of `fire` (`..\firec.cmd` on Windows).

### Lint and rules

`fire lint` checks `src/main.fire` and each `tests/*.fire` with main in scope. Explicit files (`fire lint a.fire b.fire`) are checked independently. Use `fire -C hello lint --strict --json` for a JSON diagnostic array and a failing exit status on warnings. Without `--strict` only errors fail. Lint uses the portable scalar checker, not the full native language or dependency resolver. Use `fire check` for native-only constructs and projects with `fire.lock`.

`fire rules` lists all ten warnings. `fire rules F301` explains one, and `fire rules --json` exposes the catalog to editors. The rules cover unused parameters and bindings, incomplete or redundant contracts, suspicious conditions and recursion. No source is executed. These two commands require Python 3.9+; release kits bundle the Z3 executable for lint. A checkout or standalone `fire.pyz` needs `z3` on `PATH`.

### Statements and loops

A body is one expression, or statements in braces that end with a value:

```fire
def colon(s: Bytes) : u64 := {
  for i in 0..len(s) {
    if s[i] = ':' { return i; }
  }
  len(s)
}

def digits(s: Bytes) : u64 := {
  let n := 0;
  let i := 0;
  while i < len(s) {
    if s[i] >= '0' && s[i] <= '9' { n += 1; }
    i += 1;
  }
  n
}
```

| Statement | Meaning |
|---|---|
| `let x := e;` | begins the name `x`, which ends with its block. It may hide an `x` from outside. If the block then never uses the new one, that is an error, because `x := e;` was probably meant |
| `x := e;` or `x = e;` | changes a name that exists already |
| `x += e;` `-=` `*=` `/=` `%=` | the same with an operator; `+= -= *=` wrap at 2^64 like `+% -% *%` |
| `push(b, 1);` | changes `b`: a call that takes a `ByteBuf` first and returns one gives it back to the same name |
| `if c { } else if d { } else { }` | without a value; `if c then a else b` is a value |
| `while c { }` | |
| `for line in lines(s) { }` | every line without its `\n`, as a part of `s`; also `words(s)`, and `split(s, c)` for the parts between the bytes `c` |
| `for x in items(xs) { }` | every number of a list; `bytes(s)`: every byte of a text |
| `let a, b := words(s);` | names the first words; also `split(s, c)`, `lines(s)`, `items(xs)` and `bytes(s)`. What is not there is `""` or 0, what is left over is ignored |
| `for i in a..b { }` | `i` from `a` to `b - 1`; `b` is read once; `i += 1;` in the body skips one |
| `break;` `continue;` `return e;` `throw E;` | `return` and `throw` leave the function |
| `s += try f(x);` | a `try` may stand inside of a value; without `catch`, its error leaves the function |

`f"{n}: {name}\n"` builds a text: a new `ByteBuf` with the parts one after the other. A value in braces is a `u64`, which is written in decimal, or `Bytes` or a `ByteBuf`. A width follows a colon: `{n:6}` puts spaces in front of a number, `{n:06}` zeros, and `{name:20}` puts spaces behind a text. `{{` and `}}` stand for braces. `append(b, f"...")` writes the parts to `b` without a buffer in between.

There are no variables underneath. The compiler turns each loop into a `partial def` that calls itself, an assignment into a `let` that uses the name again, and an `if` with blocks into one value for each name that it changes ([`bootstrap/stmt.fire`](../bootstrap/stmt.fire)). Proofs, ownership and the code generators work on that, so everything on this page about loops as definitions holds for these as well. What follows from it:

- Inside a loop the solver knows its condition, the tests around the place, and what held for names that the loop does not change. `for i in a..b` gives `a <= i && i < b`. Behind `while c` it knows that `c` is false, if `c` compares names, numbers and lengths and neither `break` nor `return` leaves the loop.
- About a name that the loop changes, the compiler finds these facts by itself, and the solver proves them:
  - a counter that goes up stays between its start and the limit: `let j := i; while j < len(s) && ... { j += 1; }`. So `s[i..j]` needs no test behind the loop. Steps of more than one need the room in the test: `while i + 1 < len(s) { ... i += 2; }`;
  - a counter that goes down, `while i > 0 { i -= 1; ... }`, stays below its start;
  - a name that only gets values with a ceiling, like `a = (a + x) % 65521;` or `c & 255`, stays below it;
  - two ends that move towards each other, `while i < j`, and binary search with `(lo + hi) / 2`, stay between their starts.
- The limit of a `for` is known in its body, `for j in i..i + w` behind a test `i + w <= n`, and so are the length of a text such as `let d := "0123456789abcdef";` and that `max(w, 1)` is not 0. For other facts about a changed name, test it, or write the loop as a definition with `requires` and `ensures`. The programs in [`tests/language/bounds.fire`](../tests/language/bounds.fire) show what is proved, and [`rejected/bounds.txt`](../tests/language/rejected/bounds.txt) what is not.
- A loop can use sixteen names from outside of it, among them those that it changes, and a function can have sixteen parameters. Up to eight they stay in registers; put the inner part of a larger loop that has to be fast into a function.
- A part of a text (`Bytes`) cannot be changed in a loop. Keep the numbers `i` and `j`, and take `s[i..j]` inside.
- `for line in lines(s)` is a `while` loop with `lineEnd`, `words` with `skipSpace` and `wordEnd`, `split` with `find`. `for x in items(xs)` asks for `count(xs)` in every round, so it also visits what the body appends to `xs`.
- `fire explain` shows the plan of a loop like that of a definition.
- `fire lint`, `fire wasm` and `fire verify` are separate tools in Python. They read the form with expressions only, no statements in braces.

A **definition as a loop** is the form with a contract: a `partial def` that calls itself in tail position. The compiler turns the call into a jump, so it uses no stack. A buffer that was made for one round is freed before the jump. Only a call that lends a buffer of this round to the next one, as in `go(i - 1, b[0..])`, is a real call, because the buffer has to outlive it. `partial` means that Fire does not prove that the loop ends.

```fire
partial def find(b: Bytes, i: u64, c: u64) : u64
  requires i <= byteLen(b)
  ensures i <= result && result <= byteLen(b)
  ensures result = byteLen(b) || byteGet(b, result) = c
:= if i = byteLen(b) then i
  else if byteGet(b, i) = c then i
  else find(b, i + 1, c)
```

- `requires` is the loop invariant. Fire proves it for the first call and for every recursive call, and may use it in the body. Here it makes `byteGet(b, i)` and `i + 1` safe without extra tests.
- `ensures` states what holds **if the loop returns**. Fire proves it on each return path and may use it for the recursive calls on that path. Callers get it too: after `let i := find(b, 0, 58)`, the test `i < byteLen(b)` is enough for `byteGet(b, i)`. Without `ensures`, a caller knows nothing about the result.
- State it for a returned buffer as well, such as `ensures byteBufLen(result) = n`. It saves the caller a length test.
- A loop that throws is slower than one that does not (about 2 times in a loop over bytes), because the result travels with an error word. In a hot loop, return the place of the problem and throw outside.
- A partial definition cannot be called in a contract or theorem, and one with a `MutByteBuf` or `MutStat` parameter cannot have `ensures`. Contracts cannot read the bytes of a `MutBytes`.

A definition may be used above the place where it is defined; the order in the file does not matter. Definitions that call each other in a circle are rejected: write one `partial def` with a parameter that says which of them runs. A plain `def` may call a `partial def`. It then counts as partial itself, because the call might never return: theorems and contracts cannot use it, and its callers know only its `ensures`.

A loop can take and return a `Buffer`, and can take a `View` or `Atomics`.

A program that reads input is a loop too. See [`examples/stdin.fire`](../examples/stdin.fire) and [`examples/lines.fire`](../examples/lines.fire). [`examples/cookbook`](../examples/cookbook) has an array, sorting, hash map, priority queue, ordered map and 128-bit arithmetic to copy.

### Expressions, texts and the standard library

`fire guide` prints the language on one page: [`std/guide.md`](../std/guide.md). The rules behind it:

- The body of a definition is one expression; braces with statements are one too. `let x := e; rest` binds a name, which may be a name that is in use: the new one hides the old one up to the end of `rest`. `let x: u64 := e; rest` checks the type too. `e; rest` runs `e` and goes on. It binds weaker than `if`, and inside the value of a `let` the first `;` ends that value: `let x := (print(s); 3); x`.
- `"text"` is a `Bytes` and `'a'` is the number of one byte. `len(x)`, `x[i]` and `set(x, i, v)` work on every text and buffer, `x[i..j]` and `x[i..]` on texts. A `ByteBuf` with a name can be passed where `Bytes` is expected: it is lent for the call. So can the result of a call, `f(push(b, 1))`; it is freed after the call. An `if` works the same way when both branches make a new buffer; when only one of them does, give the buffer a name first.
- `+ - *` are proved to stay in range. `+% -% *%` wrap at 2^64. `& | ^ << >>` are the operators for `Bit.and`, `Bit.or`, `Bit.xor`, `Bit.shl` and `Bit.shr`, with the precedence of Rust; a shift distance is proved to be below 64.
- `push`, `append` and `push64` do not ask for a proof that the buffer stays below 2^44 bytes. The runtime stops the program there, as it does when memory runs out.

[`std/std.fire`](../std/std.fire) is the standard library, about 330 lines of checked Fire: input and output, numbers as text, search, lists of numbers, sorting, and maps from texts to numbers. Every program can use it without an import; `fire std` lists it. Fire checks and compiles only the functions that a program uses. A definition of your own with the same name wins, and `std.NAME` still means the one of the library. No function in it asks its caller for a proof. A place outside a text or a list reads as 0. Library packages and `--system` code do not get it. The hash of its maps is fixed, so someone who chooses the keys can make them slow.

Changes after 0.0.3.12 that can affect old programs: a handler after `let` gives a value (add `return` to leave the function), and names of the library are known everywhere, so a misspelled name can mean one of them. Nothing changes for a `def` that is total: only a `def` that calls a loop, which was refused before, counts as partial.

Up to 0.0.3.12 a loop that lent a buffer parameter to its own next round freed the buffer first, so the next round read memory that was gone, in a program that had passed all checks. Such programs should be compiled again.

An error of the compiler comes with its place and, for the common ones, with help from [`std/help.txt`](../std/help.txt): what the message means, the names closest to an unknown one, and the type of the function in question. `fire check --json` has the same text in `diagnostic`.

### Owned buffers and parallel updates

Run `./fire run examples/ownership.fire` from a source checkout. Fire proves that the [example](../examples/ownership.fire) returns `42` for every nonzero length if allocation succeeds. Try changing `buffer(n)` in the destination to `input`: the compiler rejects the overlapping read and write before running any workers.

```fire
let input := initialize(buffer(n));
let output := parMap(buffer(n), input, bump);
first(borrow(output))
```

- `buffer(n)` owns `n` zeroed `u64` words. Binding, passing or returning a `Buffer` moves it. `set(b, i, x)` consumes `b` and returns the updated owner. `drop(b)` consumes it early and returns `0`; otherwise Fire frees remaining owners at scope exit, or before the self-call that ends the scope. If only one branch of an `if` moves an owner, the other branch drops it, so it is gone after the `if` either way. `&&` and `||` cannot move an owner. An owner that stands alone among the arguments moves at the call, after all arguments are evaluated: `f(b, len(b))` is fine, `f(set(b, 0, 1), len(b))` is not.
- `len(b)` and `get(b, i)` read a named owner or `View`. `borrow(b)` shares read access for a call or the rest of a `let` scope. Views cannot be returned. A loan that a `let` holds ends after the last expression that mentions the view, or a slice made from it: `let v := borrow(b); let x := get(v, 0); set(b, 1, x)` is fine. Fire checks bounds and rejects moves or writes during a loan.
- `parMap(dst, src, fn)` consumes and returns the destination. It borrows a distinct source of provably equal length. Passing the same buffer twice is rejected.
- `parMapInPlace(owner, fn)` consumes a unique, unborrowed owner and returns it updated without allocating a second buffer. Each worker reads and writes only its assigned indices. Both maps join all workers before returning.

Both maps take a pure, total `u64 → u64` function. Fire must prove its `requires` clauses and parameter refinements for every source element. For example, `all(b, Byte)` justifies passing each word to `invert`:

```fire
type Byte := u64 where self <= 255
def invert(x: Byte) : Byte := 255 - x

def invertBytes(b: Buffer) : Buffer
  requires all(b, Byte)
  ensures all(result, Byte)
:= parMapInPlace(b, invert)
```

`all(buf, predicate)` is a compile-time-only `bool` in `requires`, `ensures` and theorems. Use a named `Buffer` or `View`, or a buffer `result`, and a pure, total `u64 → bool` predicate without preconditions. Fire proves the predicate for every valid index without a runtime scan. Empty buffers satisfy `all`.

Both maps are available in checked native definitions and `#eval`. They do not expose raw pointers, arbitrary heap object graphs or unrestricted threads. See [buffer contracts](../examples/buffer_contracts.fire) and the [safety model](../SECURITY.md).

### Parallel loops over rows and sums

`parRows` splits a `ByteBuf` into rows and gives each row to one worker, so no two threads can write the same byte. `parSum` adds up what the workers return. Run `./fire run examples/rows.fire` from a source checkout.

```fire
partial def brighter(y: u64, row: MutBytes, picture: Bytes, more: u64) : u64
  requires y < 480 && byteLen(picture) = 307200 && byteLen(row) = 640 && more <= 255
:= brighten(row, picture, more, y * 640, 0)

let b := parRows(byteBuf(307200), 480, 640, brighter, byteBufBytes(a), 100);
let white := parSum(307200, isWhite, byteBufBytes(b));
```

- `parRows(owner, count, width, worker, shared...)` consumes a `ByteBuf` that nobody reads, calls `worker(i, row, shared...)` for every `i < count`, and returns the owner. `row` is a `MutBytes` over the bytes from `i * width` up to `i * width + width`. Fire proves that `count * width` does not overflow and fits the buffer, and the worker's `requires` for every index and every row of that width. In the caller's proofs the buffer keeps its length; its bytes are unknown until you read them.
- `parSum(count, worker, shared...)` calls `worker(i, shared...)` for every `i < count` and returns the sum of the results modulo 2^64. The sum is the same for any number of threads. Its value is unknown to the prover.
- Up to four shared values follow the worker's name, here and in `parFor`. They are `u64`, `Bytes` or `View`. All workers read the same ones. Fire rejects a shared value that reads the owner itself.
- Workers are ordinary definitions, with the rules of `parFor` below: they use at most `Atomic`, `Files.Read`, `Io` and `Dir`, and the caller declares what they use. Threads start only if work remains after 50 microseconds.

`bench/check_parallel.py` checks the rejected programs, breaks accepted ones on purpose, and compares results with a Python model on x86-64, ARM64 and Windows.

### Atomic counters

When workers need to share words, `parFor` lends one owner to every worker as `Atomics`. Run `./fire run examples/atomics.fire` from a source checkout for a histogram, a running maximum and a first-writer-wins claim.

```fire
def tally(i: u64, counts: Atomics) : u64 uses [Atomic]
  requires len(counts) = 16
:= atomicAdd(counts, i % 16, 1)

def histogram(n: u64) : Buffer uses [Atomic]
  ensures len(result) = 16
:= parFor(buffer(16), n, tally)
```

- `parFor(owner, n, worker, shared...)` consumes a unique, unborrowed owner, calls `worker(i, counters, shared...)` for every `i < n`, and returns the owner when all have finished. The calling thread starts alone and hands out blocks to as many threads as there are processors (at most 16) only if work remains after 50 microseconds, or on Linux if the pace so far predicts 40 more, so a small loop costs no threads and items may take very different times. On Linux these threads are reused by later loops. A loop inside a worker runs on that worker. A worker must not wait for another one: they may run one after the other. Pure ARM64 workers without shared values compile inline to frame-free `RangeFn` loops via `fire_heap_for_range`. The worker is a `(u64, Atomics, shared...) → u64` definition: a `def`, or a `partial def` with loops of its own. It uses at most `Atomic` and `Files.Read`, handles all `Files.*` errors locally, and requires the caller to declare every service the worker uses. Fire proves its requirements for every index below `n`.
- `atomicAdd(c, i, x)`, `atomicSub(c, i, x)`, `atomicAnd(c, i, x)`, `atomicOr(c, i, x)`, `atomicXor(c, i, x)`, `atomicMax(c, i, x)`, `atomicMin(c, i, x)` and `atomicSwap(c, i, x)` update word `i` and return its previous value. Addition and subtraction wrap modulo 2^64. `atomicStore(c, i, x)` atomically stores `x` at word `i` and returns `x`. `atomicCas(c, i, expected, desired)` stores `desired` only if the word equals `expected` and returns the previous value, so it succeeded exactly when that equals `expected`. `atomicLoad(c, i)` reads the word. Every index needs a proof that `i < len(c)`.
- `len(c)` and passing `c` to another `(…, Atomics)` function are allowed. `get`, `set`, `borrow`, storing or returning `Atomics`, and atomics in contracts or theorems are rejected. Every caller up to `#eval` declares `uses [Atomic]`.
- Each operation compiles inline (and frame-free in registers on ARM64 when scalar) to sequentially consistent hardware instructions with no lock or runtime call: `LDADDAL`, `LDCLRAL`, `LDSETAL`, `LDEORAL`, `LDUMAXAL`, `LDUMINAL`, `SWPAL`, `CASAL`, `LDAR` and `STLR` on Apple Silicon (using zero-register writeback `xzr` on single pure discarded constant-index RMW workers), an `LDAXR`/`STLXR` loop (`STLR` for stores) on other ARM64 targets, and `XCHG`, `LOCK XADD` or `LOCK CMPXCHG` on x86-64.
- The prover treats every atomic result as unknown, because other workers can change the word at any time. Two loads of the same word are different values. The owner returned by `parFor` keeps its length, but its words are unknown until you read them.

`bench/check_atomics.py` checks the rejected programs, exact totals under contention and the instructions emitted for each target.

### Wrapping `Bit.*` operations

Checked `+`, `-` and `*` on `u64` must prove they stay in range. `Bit.add`, `Bit.sub` and `Bit.mul` are wrapping modulo 2^64 (SMT `bvadd` / `bvsub` / `bvmul`) and compile to `ADD`/`SUB`/`MUL` (ARM64) or `add`/`sub`/`imul` (x64). They sit next to the bitwise ops:

- `Bit.and`, `Bit.or`, `Bit.xor`
- `Bit.shl`, `Bit.shr` (logical; a constant distance below 64 becomes UBFM / SHR)
- `ctz` (count trailing zeros; 64 when the word is 0)

On x64 the scalar backend keeps the left operand in `RAX` and the right operand in `R8+r` with REX.B, so `Bit.mul` is `IMUL RAX, r8` — never `IMUL RAX, RAX`. `bench/check_bit_wrap.py` checks wraparound identities for `Bit.add` / `Bit.sub` / `Bit.mul` and that a frame-free `Float.sqrt` loop emits a legal `fsqrt` (not the unallocated 1-source encoding `0x1E62C000`).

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
/bin/sh dist/native/install.sh --prefix "$HOME/.local/fire-0.0.3.12"
export PATH="$HOME/.local/fire-0.0.3.12/bin:$PATH"
```

```powershell
.\dist\native\install.ps1 -Prefix "$HOME\fire-0.0.3.12"
$env:Path = "$HOME\fire-0.0.3.12\bin;$env:Path"
```

Kits include the native compiler, Z3 and the portable linter, not a linker. For `build`, `run`, `test` with examples and `doctor`, install Xcode Command Line Tools on macOS, `cc` and binutils on Linux, or Zig on Windows. Linux also needs compatible glibc and libstdc++; Windows needs the corresponding Visual C++ v14 Redistributable and 64-bit PowerShell. macOS kits are ad-hoc signed, not notarized. Release builds use pinned Z3 4.15.4 archives; Linux x64 targets glibc 2.39 and ARM64 targets glibc 2.34. Build from source with your system libraries for older hosts.

### Build from a checkout

Run `./fire run examples/ring.fire` from a trusted checkout (`.\firec.cmd run examples\ring.fire` on Windows). Expect `next(6, 8) = 7` and `next(7, 8) = 0`. `./fire` and `./firec` use the [Fire-written compiler](../bootstrap/DESIGN.md) for `check`, `build` and `run`. If no compiler is installed, the first invocation bootstraps it. No Python is involved, including on the first build. Install these host prerequisites first:

- **macOS:** Xcode Command Line Tools, `pkg-config` and Z3 including its library and pkg-config metadata (Homebrew: `brew install pkg-config z3`). Apple `ld` links native objects.
- **Linux:** C11 compiler, binutils and Z3 development library (Debian: `build-essential libz3-dev`). `cc` compiles the initial seed and links native objects.
- **Windows:** use PowerShell matching your CPU, Zig and the directory containing the matching `libz3.dll` on `PATH`. Install the matching Visual C++ Redistributable if required by that DLL. Zig compiles the initial C seed and links COFF objects. Use a trusted checkout allowed by local PowerShell policy.

`nat` programs also need GMP for the target. `parMap`, `parMapInPlace`, `parFor`, `parRows` and `parSum` use native CPU threads on macOS, Linux and Windows. Numeric `#eval` list and range maps, Metal, tuning and evolution are Apple Silicon features; `#eval tools.*` runs on Apple Silicon and Linux (`linux-x64` and `linux-arm64`). `tune` and `evolve` also use Python at build time.

On Linux, `fire build` and `fire run` always check and link the program, but compile the C runtimes it needs (`runtime/*.c`) once. The objects stay in the compiler's private `.fire-build/cache`, under a SHA-256 key of the runtime sources and headers, the compiler flags and the C compiler. `FIRE_CACHE=0` compiles them each time.

On macOS, native `fire build` can skip an unchanged build. It checks SHA-256 fingerprints of the source, existing executable, compiler, driver and runtime files, plus the profile and toolchain metadata. Build records are scoped to the output path and profile. Editing the source runs the proofs again, even if its timestamp is unchanged. An identical checked object can skip relinking if the binary and all other fingerprints still match. Map builds compile independent runtime files in parallel and reuse matching objects from the compiler's private `.fire-build/cache`. Set `FIRE_CACHE=0` to bypass both caches. By default `fire check` always checks the source, and `fire run` never launches a previously built executable. For eligible declarations, including throwing functions, buffers and service wrappers, opt into [incremental checking](proof-cache.md) with `fire check --incremental --json`.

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

The compiler itself uses a trusted systems dialect with memory primitives, foreign calls and wrapping words. **Only use `--system` and `--system-scalar` on trusted sources.** In that dialect, `while cond { stmts }; rest` desugars to a tail-recursive helper. Inside the body, `x := e` introduces or rebinds a local, `x += e` (and `-=`, `*=`, `/=`, `%=`) updates in place, `e[i]` / `e[[i]]` are byte / word indexing, `return e` exits, and parameter and result `: u64` annotations may be omitted. Use assignment, not `let`. Ordinary `./firec` programs go through proof checking. See [SECURITY.md](../SECURITY.md) for this distinction and runtime limits. This first implementation accepts up to eight function arguments, 512 KiB of source (in both checked and trusted system modes) and 4,080 bytes per generated frame. Errors identify source byte offsets; on macOS and Linux the driver also prints `FILE:LINE:COLUMN`, the source line and a caret. `./firec port` uses the [Zig and Rust translator](tools.md#port-rust-and-zig-functions-to-checked-fire) with the self-hosted checker on Unix; on Windows, pass `--native-check`. Linting, Wasm, Zig library export, C output and counterexample models still use the optional Python tooling.

#### A newer Z3 on Linux

Fire works with the Z3 4.8.12 of Ubuntu 24.04, but large programs take much longer to check. `examples/tools/pure/fgrep.fire` took 34 s with it and 8 s with 4.15.4, and one 300-line program 140 s against 0.4 s, and one of 240 lines did not end at all, past the time limit that Fire sets, against 0.04 s. To build Fire with the Z3 from PyPI:

```sh
python3 -m venv ~/.z3
~/.z3/bin/pip install z3-solver==4.15.4.0
Z=$(echo ~/.z3/lib/python3*/site-packages/z3)
export LIBRARY_PATH=$Z/lib LD_RUN_PATH=$Z/lib
./bootstrap/build.sh --seed
```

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

For checked arrays and the distance benchmark, append `--grid` to **both** commands. This also sends a checked program with [the slice example](../examples/slices.fire) and both pinned word lists, and its prelinked executable. The guest checks and recompiles it, compares the object hash, and verifies the slice outputs, pair counts, cell counts, sums and actual CPU backend. Timings are medians of three runs per backend after one warm-up, measured inside the process, not over the network. The preparation step uses Python for formatting the benchmark inputs only.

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

[Portable CI](../.github/workflows/portable.yml) packages once and exercises the same artifact on all three OS families. Require a green matrix before distributing `fire.pyz` and its SHA-256 checksum. The workflow does not publish a release.

### Checked local arrays and slices

The native compiler supports immutable local arrays of up to 256 `u64` values. A `slice` borrows a half-open range without copying. `get` uses a zero-based index within that view. Both operations require proof of their bounds before code generation. Owners and views stay in the current frame and cannot be passed or returned as scalar values. See [examples/slices.fire](../examples/slices.fire).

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

The [benchmark](../bench/grid.fire) now spells out insertion, deletion and substitution using two `for` loops, a local `matrix` and indexed reads. No `@grid`, SIMD intrinsics or GPU code are required. Run `./fire explain bench/grid.fire` to see which reads, invariants and rewrites the compiler proved, without executing the program.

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
- Automatic mode uses scalar below 65,536 cells and SIMD from there, trying Metal at 200 million cells if available. From 1,048,576 cells, SIMD sweeps spread across up to 16 CPU cores on macOS and Linux. Scalar sweeps, scalar cells and Windows builds stay on one core. `FIRE_BACKEND=simd` requests the CPU vector path on either architecture. Use `FIRE_TRACE=1` to check which backend ran. CPU-only builds link the C scheduler; Apple Silicon builds also link the Objective-C bridge.

### Profiling explicit Metal dispatches

On macOS 26 with Metal 4, a program using the `Metal` capability can record GPU timestamps inside a batch. Allocate a different index `i < 64` for each marker. The first marker allocates a counter heap on the context.

| Call | Behavior |
|---|---|
| `Metal.stat(ctx, 64 + i)` | Encode a precise GPU timestamp after preceding work. Returns 1 on success, 0 on failure or reuse before sync. |
| `Metal.sync(ctx)` | Wait for the batch and make its recorded timestamps available. |
| `Metal.stat(ctx, 128 + i)` | Read the completed device timestamp in nanoseconds. Returns 0 for an absent, pending or unavailable sample. |

For example, mark indices 0, 1 and 2 around two phases. Sync once at the end and read selectors 128, 129 and 130. Check for nonzero, ordered values before subtracting adjacent timestamps. The first successful marker after a sync clears the previous samples. The device clock has its own origin, so compare only values from the same context.

Keep `Metal.barrier` between dependent dispatches. Precise timestamps can perturb scheduling. Use them for diagnosis and time uninstrumented runs separately for throughput. Dispatches that fill the parameter arena automatically commit and continue in a new command buffer. The queue waits for the previous GPU work at that boundary without requiring an extra CPU sync.

Run the [timestamp](../tests/metal_timestamps.fire) and [rollover](../tests/metal_rollover.fire) probes from the checkout root. Each prints a result of 42 on success.

```sh
./fire run tests/metal_timestamps.fire
./fire run tests/metal_rollover.fire
./fire axioms tests/metal_timestamps.fire
./fire axioms tests/metal_rollover.fire
```

Fire checks the caller's contracts. The Objective-C service, Metal shader, driver and GPU results remain trusted. These probes use the existing `fire_sys_metal_stat` service symbol.

### Tuning a checked map program

```sh
./firec tune examples/parallel.fire -o .fire-build/parallel
FIRE_TRACE=1 .fire-build/parallel
```

All map programs now reuse a Metal queue, up to eight pipelines and grow-on-demand scratch buffers within a process. `FIRE_TRACE=1` shows pipeline creation, buffer growth and per-map elapsed nanoseconds (including output formatting). A warm dispatch is not a fresh process launch.

Unlike `build`, `tune` **runs the program repeatedly**; use it only on trusted, terminating inputs. It compares stdout against scalar execution, profiles individual maps, then times candidate executables over five fresh launches each, including startup. It keeps the ordinary binary unless a candidate reduces median time by at least 3%. A winning plan travels inside the executable with an optional Metal binary archive. A different Mac model, chip or OS build falls back to the normal heuristics. Explicit backend preferences still work. Re-run `tune` to recalibrate; it does not learn in the background.

On one M4 Pro run, ten identical 48-word Levenshtein maps (1,128 pairs, 58,092,616 cells each) went from 167.03 ms with automatic NEON to 98.62 ms with tuned Metal. Twenty alternating 1,048,576-element arithmetic maps stayed on NEON (30.69 ms vs 109.53 ms forcing Metal). These are tuner medians for synthetic programs, not the warm kernel timings below. They predate multi-core pair sweeps, which narrow the gap to Metal. System load, startup and archive size can change the tradeoff.

### Evolving a map schedule

Fire source files use `.fire`. Try the [six-map example](../examples/evolve.fire):

```sh
./firec evolve examples/evolve.fire -o .fire-build/evolved
FIRE_TRACE=1 .fire-build/evolved
```

`evolve` is an opt-in evolutionary search inspired by the Darwin Gödel Machine. It starts with `tune`, then breeds alternative choices of scalar, NEON or Metal for each map. It can combine two plans, change one or more choices, and revisit slower ancestors. The schedule search works on the compiler’s proof-checked rewrites. When a separate reference object differs, `evolve` also checks its stdout and compares six fresh launches per executable. It keeps the reference unless the optimized executable is at least 3% faster by median time. It never edits the compiler or your source. Like `tune`, it executes trusted programs repeatedly at build time, not in the background.

The default is three generations of up to three new plans each. Set `FIRE_EVOLVE_GENERATIONS` (1–8) and `FIRE_EVOLVE_SEED` (1–4294967295, default 42) to vary the search. A seed controls random choices, not timing noise or past runs. The local `.fire-build/evolution/` archive records the latest lineage and carries forward up to three plans for the same object, hardware and OS. They must pass fresh measurements and scalar output checks. A challenger needs at least 3% lower median time than **both** automatic execution and the tuner’s choice in a separate six-launch comparison.

Prefer `tune` for small programs. On one M4 Pro run of this example, `tune` took 4.98 s to build versus 8.61 s for `evolve`. Across 12 alternating launches per executable, median runtimes were 9.27 and 9.23 ms respectively: no meaningful improvement. Evolution may be useful when several maps interact through GPU startup or buffer reuse; it does not guarantee a faster executable.

### Checked systems runtime and standalone CLIs

Ordinary checked Fire now includes a capability-gated systems runtime for building standalone native CLIs and systems programs directly via `./firec build` (no `--system` or `--lib` driver required):

- **Owned & stack buffers**: `ByteBuf` (affine owned byte buffer, allowed in `def` and `partial def`, auto-dropped on scope exit), `MutByteBuf` (`mutBuf(b)` exclusive borrow), `Stat` (8-word stack-local stat record), `MutStat` (`mutStat(st)`), and `lit("...")` (zero-alloc static ASCII byte slices with exact `byteLen`).
- **OS services (`uses [Cli, Io, Dir]`)**: `Cli.{argc,arg,argCopy,exit}`, `Io.{open,openat,close,read,pread,write,mapFile,getcwd,fstat,lstat,fstatat,isatty}`, and `Dir.{opendir,fdopendir,dirfd,readdir,readbulk,closedir}` with typed `try ... catch` error handling (`Io.Missing`, `Io.Denied`, `Io.Invalid`, `Io.Failure`).
- **Handle-based Store, Clock, F32, and Metal 3/4 services**:
  - `Store.*` (`uses [Store]`): bounds-checked byte/word store handles (`Store.{alloc,free,len,lit,u8,setU8,u16,setU16,u32,setU32,u64,setU64,word,setWord,word32,setWord32,copy,cmp,fromView,cmpView,copyView,crc32,adler32,base64,fnv1a64}`), plus `Files.{mmapOpen,mmapLen,mmapCopy,mmapU64,mmapClose,readStore,exists,decodeImageStore}` (up to 256 concurrent mmaps) and `Disk.{openWrite,writeStore,closeWrite,mkdirs}`.
  - `Clock.ns()` (`uses [Clock]`): monotonic nanosecond timestamp.
  - `F32.*`: IEEE-754 binary32 bit operations (`F32.{add,sub,mul,div,sqrt,rsqrtU32Bits,rsqrtProdBits,sin,cos,tan,atan2,acos,pow,exp,floor,abs,neg,min,max,lt,le,fromI64,fromU64,toI64,toU64,f16Bits}`) plus Store-backed `F32.parseStoreBits` and `F32.formatStore`.
  - `Metal.*` (`uses [Metal]`, macOS 26.0+ Apple Silicon): Metal 3.2 / Metal 4.0 compute, textures, and hardware raytracing (`Metal.{open,loadLib,pipeline,alloc,mmapBuf,zero,writeU32,writeU64,readU32,upload,download,setBuf,setParam,dispatch,barrier,sync,stat,info,close,errorStore,deviceNameStore,freeBuf,bufGpuAddr,texAllocRgba8,texUploadRgba8,setTex,texFree,accelBuildTriangles,accelBuildInstances,setAccel,accelFree}`). Z3 proves shader version (`3` or `4`), buffer/accel slot `< 11`, texture slot `< 8`, and param index `< 16`. `Metal.loadLib` compiles `.metal` sources or loads precompiled `.metallib` archives directly when the path ends with `.metallib`. Limits: 32 libraries, 512 PSOs, 8,192 buffers per context. `Metal.info(ctx, which)` queries GPU family (`0`), raytracing (`1`), Apple7+ (`2`), `recommendedMaxWorkingSetSize` (`3`), `hasUnifiedMemory` (`4`), live `currentAllocatedSize` (`5`), and `maxThreadsPerThreadgroup.width` (`6`). `Metal.stat(ctx, which)` queries M3/M4 dispatches (`0`/`1`), barriers (`2`), commits (`3`), tracked VRAM bytes (`4`), `maxBufferLength` (`5`), triggers an async non-blocking commit (`6`), or polls GPU completion without blocking (`7`).
- **Metal 4 compute primitives (`uses [Metal]`, macOS 26+)**: `Metal.allocPrivate(ctx, bytes)` allocates GPU-private (`MTLResourceStorageModePrivate`) buffers (CPU `readU32`/`writeU32`/`writeU64`/`upload`/`download` safely return `0`), `Metal.copyBuf(ctx, dst, dstOff, src, srcOff, bytes)` encodes inline `MTL4ComputeCommandEncoder` buffer copies, `Metal.zero` encodes GPU `fillBuffer` on private buffers or open encoders, `Metal.setParams(ctx, store, off, len)` uploads up to 256 bytes (64 `u32` words; `Metal.setParam` accepts index `< 64`), `Metal.dispatchIndirect(ctx, pso, indBuf, indOff, tx, ty, tz)` encodes indirect threadgroup dispatches (`Metal.stat(ctx, 8)` counts them), and `Metal.barrier` synchronizes `MTLStageDispatch | MTLStageBlit` when a GPU copy or fill precedes the barrier and always orders before both stages.
- **Pure word/byte/float primitives**: `byteGet64`/`byteSet64`/`byteGet32`/`byteSet32`, `Float.*` (IEEE-754 binary64 bits with hardware-inlined ARM64/SSE2 ops), and the [wrapping `Bit.*` / `bit*` / `ctz` ops](#wrapping-bit-operations) (`bitAnd`/`Bit.and` through `bitAdd`/`Bit.add`, `bitSub`/`Bit.sub`, `bitMul`/`Bit.mul`, with Z3 `b < 64` shift obligations and exact 6-step `fire_ctz`).
- **Standalone entry & trust manifest**: A checked program with a 0-argument `main() : u64` and no `#eval` compiles directly to a standalone executable whose exit status is `main()`'s return value. Run `./firec --axioms FILE.fire` (or `fire axioms`) to verify proofs and print every imported external runtime symbol (`runtime/os.c`, `runtime/float.c`, `runtime/heap.c`, etc.).

These checked Fire programs are **proved by Z3** on top of thin, **unproved** generic C11 OS/float/heap shims (`runtime/os.c`, `runtime/float.c`, `runtime/heap.c`), distinct from trusted `--system` mode (used by the self-hosted compiler and `fnav`). See the [native CLI runtime specification](native-cli-runtime.md) and [standalone drop-in CLIs](../examples/tools/README.md).

## WebAssembly for checked functions

### Use Fire directly from TypeScript

Build [queue.fire](../examples/typescript/queue.fire) and type-check [demo.mts](../examples/typescript/demo.mts) with Node 24 and TypeScript. The compiler refuses to replace any existing output; use a fresh basename for each build or move the old generated files first.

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

Both `./firec wasm` and `./fire wasm` use the Python checker, Z3 and [a direct Wasm emitter](../wasm.py), not LLVM or the native bootstrap. The ring module is 67 bytes with no imports or linear memory. For a literal power-of-two divisor the Wasm emitter uses a bit mask; otherwise it uses the checker's proved compare/reset or conditional subtraction when available instead of `%`. Modules declaring `Console.Write` import `fire.printWord(i64) -> void`; `--ts` supplies it via `console.log` with unsigned decimal formatting. Each total function is exported by name. `u64` uses `i64` (JavaScript `BigInt`, decode unsigned results with `BigInt.asUintN(64, value)`); `bool` uses `i32` 0 or 1. Invalid booleans and failed preconditions trap. Theorems and `#eval` are checked but not run by the module. No `nat`, `partial`, parallel maps, system code or WASI yet.

Ordinary Fire is statically typed and checks arithmetic, call requirements and stated postconditions at compile time. These are not typed effects or a proof of the compiler itself. The five standalone drop-in CLIs (`fdu`, `ffd`, `fgrep`, `fjq`, `fawk`) use checked Fire on top of thin unproved generic C11 shims (`runtime/os.c`, `runtime/float.c`, `runtime/heap.c`); only `fnav` and the self-hosted compiler use the separate, **trusted `--system` profile with unchecked memory and foreign calls**. See [SECURITY.md](../SECURITY.md).
