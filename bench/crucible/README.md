# Crucible

Crucible asks one question: **when a model writes a program in this language, how often is the result right, and how often is it wrong without anyone being told?** It also measures the speed, build time and size of the programs.

The 16 tasks were written for this benchmark. Each is a stdin to stdout program with an exact byte-for-byte answer and a specification of one page. Ordinary tests miss the likely mistakes on purpose: joins between read chunks, sums above 2^64, equal timestamps, wrapped intervals, empty groups, races.

Languages: Fire, Rust, Zig, Go, and Rattle when its compiler is available.

## Rules, fixed before the first measurement

This section was committed before any model was run or any language was scored. Later changes are listed at the end with the reason.

1. **Specifications do not name a language**, and no task was picked or dropped for how a language does on it. A task is removed only if its reference is shown to be wrong, and then for all languages.
2. **Tasks are validated without the author.** A second agent sees only `spec.md` and writes its own solution. It must agree with `ref.py` on all generated cases. Each of the 8 mutants in `mutants.json`, a plausible mistake, must fail at least one hidden case.
3. **Hidden cases use a new random seed** drawn at grading time, after all submissions exist. The report records it.
4. **No output normalization.** Exit status 0 and identical bytes, or the case fails.
5. **Release builds** as each project documents them: `fire build --release`, `rustc -C opt-level=3` (edition 2024), `zig build-exe -O ReleaseFast`, `go build`, `rattle build -O3`. The seeded-bug track also builds Rust with `overflow-checks=on` and Zig with `ReleaseSafe`, because those are the settings a careful user would pick there.
6. **Every result is published**, including the ones Fire loses. There is no combined score. A combined score needs weights, and whoever picks the weights picks the winner.

## Track A: models

A contestant is one model with one language. It gets the specifications, the documentation that ships with the toolchain, and one tool, `attempt.py`, which builds a program and runs it on the examples from the specification. It is told to stop when it believes that the program is right for every valid input. It does not see hidden cases, `ref.py`, `gen.py` or `mutants.json`. Run folders are outside the repository, and transcripts are searched for reads of those files. A run that read them is void.

The numbers come from the log of `attempt.py` and from grading, not from what the model says:

| Metric | Definition |
|---|---|
| **solved** | final program passes every hidden case and the large case in time |
| **first try** | the first program sent to `attempt.py` is already solved |
| **escaped** | final program builds and passes the examples, but fails a hidden case: wrong, and nothing said so |
| **caught** | final program does not build, or fails an example: wrong, and the model knows |
| **attempts** | calls of `attempt.py` for a task (median) |

*Escaped* is the number to look at for generated code. *Solved* is reported next to it, because a language could avoid escapes by rejecting everything.

Each figure has a 95% Wilson interval. Differences inside the intervals are called differences inside the intervals.

## Track B: planted bugs

The same mistake is put into a correct program in each language, one edit at a time. For each we record who notices: the compiler, the program at run time (a trap or panic), or nobody. The correct program is the control: a checker that also rejects it earns nothing.

Fire programs are used twice: with only the contracts that Fire demands for a build, and with a contract for the property. The first is what the language gives for free. The second is what it can give, and it costs work, so its lines of contract are reported.

## Track C: speed, build time and size

- `perf` cases of the tasks, using programs that solved the task in every compared language and came from the same model with the same instructions. Languages are interleaved, 1 warmup and 5 timed runs, median.
- [hbench](https://github.com/hlangdev/hbench) kernels, which are not ours, under that project's protocol.
- Tasks from [gungnir](https://github.com/GustavoWidman/gungnir), also not ours, against its published Rust, Zig and Go references.

These are three separate tables. Timings are from a shared virtual machine, so differences under 5% mean nothing.

## Not claimed

Crucible is not the first multi-language benchmark for generated code (gungnir predates it), 16 tasks are few, all authors here are models, and the makers of this benchmark also work on Fire. Fire was changed while the tasks were being written, by the same people. Those changes (loop contracts, promises of opaque calls, error positions, `byteSlice`, a complete stdin example, code generation) came from an audit of Fire and from hbench, not from attempts at these tasks. Nobody improved the other languages or their documentation for this occasion. The compiler is frozen before the first model runs, and its commit is in the report.

A proof in Fire covers the contract that was written, not the specification in `spec.md`.

## Running it

```sh
python3 bench/crucible/validate.py                  # references against mutants
python3 bench/crucible/grade.py SUBMISSIONS --json report.json
```

`SUBMISSIONS/LANG/TASK.EXT` holds the programs. `attempt.py` is the contestant's tool; it needs a `run.json` with `lang` and `tasks` in the run folder.

## Changes after the first measurement

None.
