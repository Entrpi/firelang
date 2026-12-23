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

A hit is a question to the solver whose answer was known. A miss was asked and
answered in this run. On a failed proof, `ok` is false, `diagnostic` replaces
`output` and the process exits nonzero; the counts cover the questions before
the failure. The verdict and the message are those of plain `./fire check`,
which never uses this cache. Builds, runs, package admission, tests, the editor
and `explain` never use it either.

## What is remembered

To check a program, the compiler asks Z3 many small questions: can this index be
out of bounds, does this contract hold? Checking `examples/tools/pure/fawk.fire`
takes about 5,000 of them, and nearly all of the time. With `--incremental` the
compiler still parses, type-checks and lowers the whole input and builds every
question. Before it asks Z3, it asks the helper, which keeps two kinds of answer:
proved, and refuted by a counterexample. When Z3 gave up or ran out of time on
something that must hold, nothing is kept. It is kept for an optional rewrite,
which the compiler then leaves out again.

Z3 can settle a claim in one run and give up on it in another, because it learns
from the questions before. An incremental check asks fewer questions, so it may
settle a claim that `./fire check` calls inconclusive, or the other way round.
What it settles is true in both cases. No such claim is known.

The SHA-256 key of a question covers

- its exact text, including solver options, and the logic it is asked in;
- every definition that it uses, directly or not, and what is known about the
  constants among them, such as the length of a string literal;
- every other command in the solver context;
- the compiler and helper binaries and the version number of the loaded Z3. If you
  rebuild Z3 without changing its version, delete the store.

Generated names such as `v2051` end in a source position. The key numbers them in
order of first use instead, so an edit does not change the keys of other
functions. If `a` calls `b`, a change to the contract of `b` changes the questions
about `a`; so does a change to its body if `b` is total. Some code depends on its
position in other ways (error tags, buffer sizes), and is then checked again.

A question is asked in a context with more definitions than the key covers. They
do not matter: a definition of another name cannot change an answer, and neither
can a range or a length of a constant that the question does not use, because some
value always has it. The helper treats only those exact forms this way. Any other
command, and every name in it, is part of all later keys as it is written.

This works for every kind of declaration, because it does not look at declarations.
A first check starts the usual workers once it has met 64 more new questions than
known ones. It takes about as long as a plain check.

## Storage and trust

The trusted compiler checkout owns `.fire-build/proof-cache/checks.sqlite3`, not
the project selected by `-C`. It stores digests and matching checksums, not source,
solver scripts or executable code. Treat this directory like the compiler:
checksums detect damage, not a malicious writer with access to your account.
Do not import a cache from another user or a project. An unsafe directory or
symlink, a locked database or an SQLite error produces a warning and disables
further reuse. A broken compiler/helper exchange fails the check. Concurrent
checks take a write lock only at their end, to add their new answers in one
transaction. Each answer stands on its own, so those of a check that fails are
added too.

To clear the cache, stop active checks and remove `.fire-build/proof-cache`
from the compiler checkout. A store of more than 128 MiB starts over at the next
check; the bundled tools together take about 1 MiB. To exercise the
protocol and invalidation tests after building the compiler, run
`python3 -B bench/check_proof_cache.py`; it uses an isolated temporary store.
