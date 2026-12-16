# Rust core integer workloads on Apple silicon

From the Fire checkout, with the native Fire toolchain, Python 3.9+, Rust 1.94.1
and Zig 0.17.0 on PATH, run

```sh
python3 -B bench/upstream_int/run.py --out .fire-build/upstream-int/results.json
```

Add `--smoke` to check correctness quickly. Smoke timings are too short to report.
The normal run uses four warm-ups and 20 timed rounds. Each sample repeats
the ordered workload 4,000 times. The JSON records the raw elapsed nanoseconds,
medians per call, compiler versions and source fingerprints. A time ratio of
2 means the other implementation took twice as long as Fire.

The two upstream Rust workloads are [integer log10](https://github.com/rust-lang/rust/blob/e408947bfd200af42db322daf0fadfe7e26d3bd1/library/coretests/benches/num/int_log/mod.rs#L4-L57)
and [integer square root](https://github.com/rust-lang/rust/blob/e408947bfd200af42db322daf0fadfe7e26d3bd1/library/coretests/benches/num/int_sqrt/mod.rs#L6-L67).
Both use 800 predictable unsigned inputs. For each byte position from least
to most significant, shift 1 through 100 into that position.

Rust and Zig use their standard libraries. Fire's checked source still uses
a balanced comparison tree for decimal intervals and integer Newton iteration
for square root. ARM64 and x86-64 can replace both after checking their
structure, including in trusted `--system` exports with no contracts. The different algorithms affect the results. These workloads say
little about unrelated programs, random inputs or code that can be inlined.

* For a large tree of ordered thresholds on one u64, the compiler partitions
  inputs by leading zeros. If every partition is constant or has a single
  increment of one, a 1,040-byte table gives a threshold and upper answer
  for each partition, including zero. One integer comparison adjusts the answer.
* For the bounded Newton iteration, the compiler checks the initial upper
  bounds and the exact recursive step. A binary64 square root rounded to
  the nearest integer gives one of two adjacent candidates. An integer
  square comparison corrects overshoot, including a candidate of 2^32.
  This assumes ordinary nontrapping floating-point execution.

The reference backend retains the original code. Test matches and near misses
with `python3 -B bench/check_threshold.py` and `python3 -B bench/check_root.py`.
Both accept `--baseline PATH` to compare fallback objects to an earlier compiler.

All four implementations share one Rust driver. Each kernel is compiled
separately and called indirectly using the same scalar ABI. This adapts the
original Rust benchmark so each timing includes the call, input and output
barriers, loop and checksum. The first implementation rotates each round.
The driver validates all 800 values plus deterministic random inputs, powers
and square boundaries against Python decimal lengths and `math.isqrt`.
Zero is excluded from log10. Every sample must match its expected sum.

Fire runs `./fire check` and compiles in ordinary checked mode. This checks
arithmetic and preconditions. The square root uses `partial def`, so termination
is unproved. The answers are tested, with no claim of formal equivalence.
A temporary Mach-O symbol exposes each kernel to the benchmark driver.
The runner checks the target of the generated evaluation call and verifies
the instruction bytes are unchanged. This private adapter relies on the
current ARM64 object layout and the driver's input guarantees. It provides
no public library ABI or sandbox. Zig ReleaseSafe retains safety checks
with a trap on panic. Rust uses release optimization with panic abort.

## Mixed inputs and equivalent spellings

```sh
python3 -B bench/upstream_int/run.py --mixed --rounds 18 --out .fire-build/upstream-int/mixed.json
python3 -B bench/check_root.py
python3 -B bench/check_threshold.py
python3 -B bench/check_grid_emitter.py
python3 -B bench/compare_edit.py --rounds 12 --out .fire-build/edit-comparison.json
```

The optional mixed run adds Apple Clang and Swift. It uses a separate workload,
not Rust's predictable one. Python's `Random(42)` selects a bit width from 1
through 64 for each of 65,536 inputs, draws that many random bits and replaces
zero with one. Every implementation sees the same array. The harness validates
each result, then times 48 passes per sample. Eighteen rounds rotate all nine
implementations through every position twice. Interpret small differences in
these throughput measurements cautiously; the indirect call and loop count too.

| Fire expression | Variant A | Variant B |
|---|---|---|
| Square root | `y + q` instead of `q + y` | `x <= 1` instead of `x < 2` |
| Log10 | `x <= 9` instead of `x < 10` | `10 > x` instead of `x < 10` |

The driver compiles each variant independently. Rust and Zig use their standard
libraries. The additional C11, C++20 and Swift controls use a bit-length estimate
corrected against powers of ten, and a floating square root corrected with a
full-width integer square. C and C++ compile the same source with Clang `-O3
-mcpu=native -fno-math-errno`; Swift uses `-O`. These are implementation
comparisons, not independent compiler families or a ranking of languages.

The grid check exercises both byte operand orders and verifies that the paired
instruction survives, rather than inferring that from noisy timings. The edit
comparison times the checked recurrence against community Rust and Zig kernels
and a tuned Zig SIMD implementation. All three optimizations still have
eligibility conditions; they do not recognize arbitrary equivalent algorithms.
