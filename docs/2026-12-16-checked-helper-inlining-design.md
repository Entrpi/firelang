# Inline small proven helpers in checked ARM64 builds

## Problem

A checked self-tail loop that calls any helper leaves the register loop path
(`loop.fire`: "No calls") and falls back to the stack-frame backend. Every loop
variable then lives in memory and the helper is reached through `bl`.

Measured on an Apple M5 Max, 500,000,000 iterations of the README ring cursor
(`next(i, n) = (i + 1) % n`, proved to need no division):

| Build | Time |
| :-- | --: |
| Fire, before | 1,459 ms |
| C, `clang -O3` | 1,486 ms |
| Rust, `rustc -O` | 359 ms |

`next` itself is four instructions (`add`, `cmp`, `csel`, `ret`). The loop
around it spills four variables per iteration and reloads the result twice, so
the proved remainder buys nothing where it matters.

## Change

After every proof has passed, copy very small pure word helpers into small
callers, in ordinary checked builds. Reuse `foldInline`, which already does
this for named `--system` exports:

- Helper: at least one `u64` parameter, body of at most five nodes drawn from
  literals, parameters, arithmetic and comparisons. No bindings, branches,
  calls, memory or `nat`.
- Call site: every argument is a literal or a variable, so nothing is
  duplicated or reordered.
- Caller: an ordinary `def` or `partial def` under the existing 161-node
  budget, with no heap, `nat`, map, grid or matrix role.

Each copied node keeps its `E[8]` remainder lowering. That flag was proved
under the helper's `requires`, which the call site has already discharged.

## What does not change

- Proofs. The pass runs in `generate`, after `proveAll`. Callers are still
  proved against the source definition.
- `--check`, `--explain`, `--reference`, `--grid` and both system modes.
- The helper. It is still emitted and still callable from `#eval`.
- x86-64 targets. Not enabled there: this host cannot run x86-64 code, so the
  change would ship untested.

## Verification

- Stage 2 and stage 3 compiler objects stay byte-identical.
- `bench/check_inline.py`: optimized and `--reference` executables print the
  same values; the loop no longer contains a call or a stack access.
- Differential fuzzing against an independent evaluator, with helper calls in
  straight-line code and in loops.
- Objects for programs with no eligible call are byte-identical to the
  previous compiler.
