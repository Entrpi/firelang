# Incremental native proof checks

On POSIX, opt in per invocation. On first use the driver builds a small
native helper with `cc` and SQLite (CommonCrypto on macOS; install the
SQLite and OpenSSL development packages on Linux). The compiler still
links only its usual libraries. If you built it before this option existed, rebuild it first with
`sh bootstrap/build.sh --rebuild`.

```sh
./fire check --incremental example.fire
./fire check --incremental example.fire --json
./fire -C my-project check --incremental --json
```

With no file, project resolution and `fire.lock` composition work as for
`fire check`. The text command prints `proof cache: hits=2 misses=1` on stderr.
JSON keeps the ordinary result and adds a `cache` object once the helper runs:

```json
{"command":"check","ok":true,"output":"checked example.fire","cache":{"hits":2,"misses":1}}
```

A hit skips proof work for one declaration. A miss runs the ordinary checker.
Bypassed declarations count as neither. On a failed proof, `ok` is false,
`diagnostic` replaces `output`, the process exits nonzero and counts include
only declarations reached before failure. No new entries from that run are
published. Use plain `./fire check` to force checking from scratch. Builds,
runs, package admission, tests, the editor and `explain` never use this cache.

## What changes trigger rechecking?

Every invocation still parses and type-checks the complete input, lowers error
handling and scoped cleanup, and checks ownership and service permissions.
Total definitions, refinements and theorems can reuse proofs. This includes
`Buffer` and `View`, local arrays and slices, `Words` and `MutWords`, and
definitions with `uses` or `throws`. For example, run this twice to see hits
for a throwing definition, its wrappers and theorems:

```sh
./fire check --incremental examples/errors.fire
```

The compiler sends the exact parsed bytes from the start of the declaration
through the body or theorem claim, plus the resolved types, operations,
generated literals and callees. There is no second source-file read or Python
parser. Dependencies include `requires`, `ensures`, implicit refinements,
arguments, array elements and slice bounds, error handlers, cleanup and the
callbacks of `all`, `parMap` and `parMapInPlace`. Definitions that use
atomics, `parFor` or `Files.*` are always checked again.

The SHA-256 key covers this length-framed input, the ordered digests of the
callees, compiler and helper binaries, loaded Z3 version and which heap,
word-slice and service preludes are active. If `a` calls `b` and a theorem
calls `a`, changing `b` invalidates all three. Comments between declarations
normally have no effect. Formatting *inside* a declaration can cause a miss.
Moving even an unrelated declaration can renumber an internal error tag;
proofs using that tag and their callers then miss conservatively.

On a hit the compiler still emits the preconditions and original defining
equation for later callers. It recreates fresh symbols for opaque I/O results,
including calls through wrappers. No service is executed and no results,
assumptions or optimized code are imported from SQLite.

`#eval`, partial or attributed declarations, unsupported lowered operations
and declarations exceeding the 256 KiB combined source and lowering-data
budget bypass the cache. So do their transitive callers. Independent proofs
in the same file can still hit. Implicit-grid mode disables reuse for the
input. Small checks may be faster without the helper: it has a startup cost
and a hit does not avoid the frontend.

## Storage and trust

The trusted compiler checkout owns `.fire-build/proof-cache/checks.sqlite3`, not
the project selected by `-C`. It stores digests and matching checksums, not source,
solver scripts or executable code. Treat this directory like the compiler:
checksums detect damage, not a malicious writer with access to your account.
Do not import a cache from another user or a project. An unsafe directory or
symlink, a locked database or an SQLite error produces a warning and disables
further reuse. A broken compiler/helper exchange fails the check. Concurrent
checks take a write lock only to publish successful misses in one transaction.

To clear the cache, stop active checks and remove `.fire-build/proof-cache`
from the compiler checkout. There is no automatic eviction. To exercise the
protocol and invalidation tests after building the compiler, run
`python3 -B bench/check_proof_cache.py`; it uses an isolated temporary store.
