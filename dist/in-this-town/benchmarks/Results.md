# Fire on Rust and Zig workloads

These are measurements of specific implementations on one Apple M4 Pro running macOS 27.2.1, Fire 0.1.0, Rust 1.94.1 and Zig 0.17.0. The harnesses use the same inputs for each implementation and rotate their order. Figures are medians. Lower is better. Algorithms, safety guarantees and build options differ. These experiments do not isolate compiler quality or measure a change between Fire versions.

## Zig’s checksum workload

| Adler-32, 128 MiB | Time |
| --- | ---: |
| Fire, trusted system mode | 20.16 ms |
| Zig standard library, fast | 40.90 ms |
| Zig standard library, safe | 40.82 ms |
| Rust, local scalar reference | 43.73 ms |

Fire took 50.7% less time than Zig fast. It used a four-lane implementation with trusted pointer reads. Rust is a local comparison here. The workload comes from Zig 0.17.0's installed lib/std/hash/benchmark.zig. The shared driver uses seed 0 and 2,048 updates of 64 KiB. The checksum matched Zig's separate run and zlib (0x99c7e300). Each version also passed 80 edge checks. Three warmups, 24 measured permutations. Timings exclude allocation, input generation and validation.

## Rust’s integer workloads

| Median time per call | Integer log10 | Integer square root |
| --- | ---: | ---: |
| Rust standard library | 1.84 ns | 3.98 ns |
| Checked Fire | 0.92 ns | 1.19 ns |
| Zig fast | 1.96 ns | 15.25 ns |
| Zig safe | 1.99 ns | 15.92 ns |

Fire took 49.8% less time for log10 and 70.0% less for square root than Rust. We adapted the [log10](https://github.com/rust-lang/rust/blob/e408947bfd200af42db322daf0fadfe7e26d3bd1/library/coretests/benches/num/int_log/mod.rs#L4-L57) and [square root](https://github.com/rust-lang/rust/blob/e408947bfd200af42db322daf0fadfe7e26d3bd1/library/coretests/benches/num/int_sqrt/mod.rs#L6-L67) workloads to a common driver. Each sample includes the loop, indirect call and checksum overhead for 800 predictable inputs repeated 4,000 times. Four warmups, 32 measured rounds. Times reflect average throughput per call in a loop. Per implementation, 12,312 log10 results and 12,313 square roots were checked. The private Fire adapter exposes the existing instructions via a benchmark symbol. Fire checks preconditions and arithmetic. The square root uses a partial function, so termination is unproved.

### Why these numbers changed

The source hashes for the original Fire programs, Rust and Zig kernels and shared timing harness match the previous experiment. Only Fire’s compiler changed. In a separate 20-round repeat, Fire took 0.87 ns and Rust took 1.78 ns for log10. Square root took 1.14 ns and 3.85 ns respectively. Fire led each paired round in both runs. The previous compiler’s measurements are in int-prior-compiler.json and came from a separate session.

* Integer log10 uses a 1,040-byte lookup table generated from the checked comparison tree. Fire groups numbers by their leading zero count and adjusts the result with one comparison. Other decision trees can use the same optimization when each group needs at most one threshold with a unit increment.
* Integer square root uses a hardware square root followed by an exact integer correction. The compiler checks the initial bounds and recursive Newton step before choosing this path. This assumes the standard nontrapping floating-point environment.
* The reference path is unchanged. The regression tests covered 370,103 integer roots, 4,383 threshold outputs and 19 near matches that retained their original compiled objects. These results apply to two specific workloads on ARM64.

## Community edit-distance benchmark

| Levenshtein implementation | Current, 2,556 pairs | Legacy, 7,656 pairs |
| --- | ---: | ---: |
| Rust scalar | 43.23 ms | 466.09 ms |
| Zig fast scalar | 42.99 ms | 475.47 ms |
| Zig safe scalar | 38.49 ms | 399.19 ms |
| Fire scalar | 22.19 ms | 223.29 ms |
| Fire SIMD before | 6.94 ms | 54.50 ms |
| Tuned Zig SIMD | 6.24 ms | 51.31 ms |
| Fire SIMD now | 5.29 ms | 38.63 ms |
| Fire Metal GPU | 1.86 ms | 6.85 ms |

The [community suite](https://github.com/bddicken/languages/tree/48fce55eef1aab3d88cbc969ae0824d6fca31fcc/levenshtein) is independent of the language projects. Tuning cut Fire SIMD time by 23.7% on the current dataset and 29.1% on the legacy dataset. Compared with the tuned Zig SIMD control, Fire SIMD took 15.3% and 24.7% less time respectively. The GPU uses a separate hardware path.

### How the compiler changed

The Fire source, grid scheduler and inputs stayed fixed. The ARM64 compiler now recognizes a checked calculation by its operations and arguments. It compares the bytes before widening, combines two neighbor checks using their minimum, and processes 16 cells together. Short diagonals finish in groups of eight and single cells. Other expressions retain the original compiler path.

The local search started with the old compiler's generic SIMD implementation. On each step, it built the competing compilers and checked all distances against an independent reference. It timed 24 alternating rounds on the current input. A change needed to lower median time by more than 2.5% to replace its parent. The eight-cell and sixteen-cell implementations advanced. Wider loops fell short of that threshold. This is a bounded search among implementation choices built for this operation.

The rebuilt compiler reached a fixed point from the C seed. The original grid search is preserved in climb.json. The fresh run of edit.json reproduced the generic and winning grid objects byte for byte with the updated compiler. The 7,656-pair dataset was reserved for the final comparison. A direct Fire CLI run with the SIMD backend returned 554,324 and 2,908,328. Each kernel passed 12,681 additional distance checks and nine input rejections. The raw sweep tests covered 7,510 calls across widths 0–750. Eight similar expressions kept their original compiled objects byte for byte.

The adapters call the pinned Rust and Zig u32 kernels unchanged. Fire uses its checked grid program with the native grid runtime. All eight variants compute every pair. The current corpus uses unique pairs and the legacy one uses ordered pairs. Every result was checked against a separate bit-vector implementation after every run. The clock covers a complete warmed batch including output allocation, and for Metal includes dispatch and waiting for the result. It excludes compilation, initial GPU setup, file I/O, output validation and freeing the result. One warmup, 16 rotated rounds. The timed runs finished before the video export.

## Safety

The default, release, fast and small profiles each rejected the ten intended invalid programs for the expected reasons. All four ran the guarded control. Four syntax failures are excluded from the 40 rejections. Fire's ordinary checks operate at compile time. [Zig safe](https://ziglang.org/documentation/master/#Illegal-Behavior) includes runtime checks. Trusted Fire system builds skip the proof pass and allow pointers and foreign calls. These tests establish neither isolation nor general security. Use trusted code and review SECURITY.md in the Fire checkout.

## Release checks

The timings were recorded in a working checkout that also contained unrelated edits. Those edits are excluded from this release, so the full compiler hashes differ. A clean build of the published sources produced identical object bytes for the four Fire benchmarks and reproduced all four PNGs exactly. See [the checksums](Measurements/publication.json). The timing reports preserve the original measurements.

## Reproduce

From the Fire checkout on Apple silicon with a bootstrapped native compiler, the same versions of Rust, Cargo and Zig, the macOS command line tools and Python 3, run the following commands separately. The edit runner downloads the pinned sources and inputs on first use and verifies their hashes. Measurements contains the original JSON files with samples, source fingerprints and build details.

```sh
mkdir -p .fire-build/recheck/Measurements
sh bootstrap/build.sh --seed
python3 -B bench/upstream_adler/run.py --out .fire-build/recheck/Measurements/adler.json
python3 -B bench/upstream_int/run.py --rounds 32 --out .fire-build/recheck/Measurements/int.json
python3 -B bench/upstream_int/run.py --out .fire-build/recheck/Measurements/int-repeat.json
python3 -B bench/check_root.py > .fire-build/recheck/Measurements/roots.json
python3 -B bench/check_threshold.py > .fire-build/recheck/Measurements/thresholds.json
python3 -B bench/climb_edit.py --out .fire-build/recheck/Measurements/climb.json
python3 -B bench/check_edit_batches.py > .fire-build/recheck/Measurements/batches.json
python3 -B bench/check_grid_emitter.py > .fire-build/recheck/Measurements/emitter.json
python3 -B bench/compare_edit.py --baseline --metal --out .fire-build/recheck/Measurements/edit.json
python3 -B bench/check_fire_profiles.py > .fire-build/recheck/Measurements/profile-check.json
```

The search reports its winner locally. It never installs a candidate. For byte-level fallback checks, pass --baseline with the corresponding previous compiler path to check_grid_emitter.py, check_root.py and check_threshold.py.

To redraw the cards and motion graphic, place the NanoFont repository next to the Fire checkout so the Nanosans and Nanosans Mono faces are available at ../nanofont/fonts/ttf. Install Pillow, NumPy and FFmpeg. To redraw the published run, replace the output folder below with a copy of dist/in-this-town/benchmarks.

```sh
python3 -B bench/share_comparison.py .fire-build/recheck --video
```
