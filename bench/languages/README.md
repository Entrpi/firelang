# Fire against other languages

Fire programs for the four benchmarks of [bddicken/languages](https://github.com/bddicken/languages): `fibonacci`, `loops`, `levenshtein` and `hello-world`, measured against C, C++, Rust, Zig, Java, Go and Node.

**That repository has no licence, so nothing of it is copied here**: no program, no word list, no script. The Fire, Go and Node programs in this directory were written from its written rules. The runner takes the path of a clone, unpacks commit `48fce55` into `.fire-build/languages/` and takes the other programs, their build commands (`languages.sh`), the inputs and the checks of the results (`check-output.sh`) from there. It writes nothing into the clone.

## Run

From the checkout root, after `sh bootstrap/build.sh --seed`:

```sh
# Fire only, no clone needed: results against small Python versions, output, arguments, symbols
python3 -B bench/check_languages.py

git clone https://github.com/bddicken/languages /tmp/languages
python3 -B bench/languages/run.py --languages-dir /tmp/languages --json /tmp/languages.json
python3 -B bench/languages/run.py --languages-dir /tmp/languages --rounds 0   # build and check only
```

A language whose compiler is missing is left out. Upstream's C++ needs `<print>` (GCC 14) and its Zig needs 0.13; `--tools DIR` names a directory to search first. `--variants` adds C and C++ with other flags, `--instructions` counts instructions with callgrind (not for AVX-512 code, Java or Node), `--prefix 'taskset -c 3'` puts a command before each timed one.

Every program must pass upstream's `check-output.sh` before anything is timed. The rounds then go through all programs in turn, every other round backwards.

## Rules

| | One timed call |
|---|---|
| `fibonacci` | `fibonacci(37)` with two recursive calls and an early return for `n < 2`; nothing that memoizes or loops |
| `loops` | 10,000 × 10,000 updates of an array of 32-bit numbers, `a[i] += j % 40`, then `a[i] += r`; `r` is drawn outside the timed part |
| `levenshtein` | the distance of each pair of 72 words once, Wagner-Fischer with two rows, the shorter word across, rows allocated by each call; the sum is taken outside the timed part |
| `hello-world` | the whole process, from its start to its exit |

A program takes `RUN_MS WARMUP_MS INPUT` and prints `mean,std-dev,min,max,times,result` in milliseconds. It calls the function until the times add up to `RUN_MS`, and reads a monotonic clock around the function only.

Upstream has Go and Node programs without a clock inside; `ports/` has versions with one. Their numbers are those of this suite's ports, not of upstream's programs.

## What is like for like

| Fire | Other |
|---|---|
| `Fire` (x86-64 without extensions) | C (`gcc -O3`), Rust, Go; with `--variants` also `C clang` and `C++ no -march` |
| `Fire v3` (`--target linux-x64-v3`) | `C x86-64-v3` (`--variants`) |

Upstream builds C++ with `-march=native -Ofast` and Zig for the CPU it runs on. Java and Node choose instructions while they run. None of these has a Fire counterpart. Fire counts in 64 bits where the C programs use `int`; that is part of the result, above all in `loops`.

## The clock

`Clock.ns()` is the only clock of Fire that counts nanoseconds. It is in `runtime/sys_io.c`, **outside** the three files of `AGENTS.md` rule 2 (`runtime/os.c`, `runtime/heap.c`, `runtime/float.c`): those have seconds only, and upstream's rules need a clock inside the process. It adds one imported symbol, `fire_sys_clock_ns`, and about 11 KB of code to the three timed programs. It is called twice per timed call and never inside one. `hello-world` does not link it.

`run.py` prints `./firec --axioms` for each program and names every symbol from outside the three files. `check_languages.py` fails if there is any but this one.

`fibonacci` is a `partial def`: Fire proves its bounds and effects but not that it ends, and its additions wrap (`Bit.add`), because a `partial def` cannot promise how large its result is.

## Results

Linux x86_64, Intel Xeon at 2.30 GHz nominal (about 3.85 GHz measured), four processors shared with other work, one of them kept for the timed program. Fire `c2051b6`, 2026-12-23, `--variants --rounds 5 --run-ms 600 --warmup-ms 150 --starts 20`. gcc 13.3.0, g++ 14.2.0, clang 18.1.3, rustc 1.97.0, zig 0.13.0, go 1.27.5, OpenJDK 21.0.13.1, node 22.24.0. Milliseconds, mean / minimum. The other work makes the means noisy; compare the minima.

| | fibonacci | loops | levenshtein | hello-world |
|---|---:|---:|---:|---:|
| **Fire** | 162.0 / 156.9 | 270.7 / 261.4 | 109.8 / 101.5 | 0.91 / 0.84 |
| **Fire v3** | 157.8 / 157.2 | 269.3 / 261.4 | 111.8 / 103.5 | 0.93 / 0.85 |
| C | 36.8 / 35.4 | 161.5 / 156.7 | 60.1 / 58.7 | 0.96 / 0.90 |
| C x86-64-v3 | 36.3 / 33.6 | 161.7 / 152.0 | 63.2 / 58.4 | 1.28 / 0.88 |
| C clang | 61.9 / 58.0 | 158.1 / 156.3 | 59.3 / 57.8 | 0.97 / 0.88 |
| C++ | 34.9 / 33.5 | 162.4 / 156.8 | 50.6 / 46.1 | 1.14 / 1.08 |
| C++ no -march | 35.0 / 33.2 | 157.2 / 156.4 | 46.2 / 45.3 | 1.15 / 1.08 |
| Rust | 48.6 / 46.7 | 163.5 / 156.8 | 56.3 / 49.7 | 1.12 / 1.06 |
| Zig | 52.0 / 49.1 | 162.5 / 156.8 | 55.4 / 50.7 | 0.19 / 0.15 |
| Go (port) | 99.1 / 98.4 | 168.9 / 156.9 | 107.8 / 103.7 | 0.78 / 0.67 |
| Java | 76.9 / 75.2 | 169.5 / 157.0 | 105.9 / 93.6 | 36.94 / 31.48 |
| Node (port) | 219.7 / 201.6 | 187.2 / 184.1 | 268.7 / 258.7 | 20.09 / 16.03 |

Millions of instructions of one call (callgrind, with the start of the process):

| | fibonacci | loops | levenshtein |
|---|---:|---:|---:|
| Fire, Fire v3 | 1407 | 1901 | 1635 |
| C | 809 | 700 | 702 |
| C clang | 860 | 575 | 699 |
| C++ no -march | 794 | 701 | 808 |
| Rust | 791 | 576 | 790 |

These are microbenchmarks of generated code, not results of the command line tools (`bench/dropin/`).
