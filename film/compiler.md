# Fire · One compiler change, two smaller functions

[Watch the 45-second film](../dist/in-this-town/Fire-Compiler.mp4) · [Captions](../dist/in-this-town/Fire-Compiler.srt) · [Frames](../dist/in-this-town/Fire-Compiler.jpg) · [Measured results](../dist/in-this-town/Fire-Compiler.json)

**Fire is a programming language.** You can put a rule in your code and ask an AI agent to write a function that obeys it. Fire checks whether the function keeps that promise. Its compiler translates the code into instructions your computer runs.

In [Arthur's program](before_eight.fire), the trip must take **less than eleven minutes**. The road takes eleven today. The bridge takes ten.

```fire
def route(road: u64) : u64
  ensures result < 11
  ensures result = road || result = 10
:= if road < 11 then road else 10
```

If an agent changes the decision to `road <= 11`, Arthur can arrive too late. Both versions of Fire reject that edit.

## How an agent improved the compiler

The compiler itself is written in Fire. An agent can read that code, change how it translates a common expression and rebuild the compiler to test the idea. Here the original compiler saved the chosen value to memory and immediately read it back. The [agent's patch](compiler_select.patch) lets the processor choose directly between two values it already has in registers.

The [postage program](stamps.fire) asks an unrelated question. Does a 25-gram letter need a second stamp? Its code uses the same kind of choice, so it benefits from the same compiler change. Both programs kept their original source and returned the same answers on both builds.

| Function | Answer | Original ARM64 code | Experimental ARM64 code |
| --- | --- | --- | --- |
| `route(11)` | 10 minutes | 17 instructions, 68 bytes | 4 instructions, 16 bytes |
| `stamps(25)` | 2 stamps | 17 instructions, 68 bytes | 5 instructions, 20 bytes |

Each illuminated mark in the film represents one instruction in the compiled function, including its return. These measurements describe the size of the two functions. Execution time and total application size were outside the experiment.

The new rule handles simple comparisons of an unsigned parameter against a small constant when both choices are parameters or literals. The compiler can safely consider both choices because neither does any work with side effects. More complicated expressions keep their existing translation.

## Repeat the experiment

On an Apple silicon Mac with the local Fire compiler built at `.fire-build/firec`, run this from the Fire project root.

```sh
python3 -B film/compiler_trial.py
```

The [trial](compiler_trial.py) builds two compilers in a temporary directory. It applies the patch only to the second copy. Each compiler rebuilds itself and must reproduce the same object byte for byte. The trial runs both example programs, counts instructions in the two functions and checks 352 cases per compiler. These cover all six comparisons, boundary inputs, register choices and fallback behavior. Other target checks only compare generated objects.

The report includes the assembly, hashes, test groups and deadline diagnostic. Tests cover these cases without establishing general compiler correctness. The patch is experimental. Running the trial leaves the installed compiler and the source tree under `bootstrap/` unchanged. Fire does not automatically install improvements.

## Rebuild or verify the film

Use the [film environment](README.md#re-render-from-the-fire-project-root). The saved [performance](art/compiler-narration.flac) and [timing](art/compiler-narration.json) allow offline rendering. On this machine, the following commands rebuild the cut from the existing 3D frames and check the export independently.

```sh
py=.fire-build/postman/env/bin/python
"$py" -B film/run_compiler.py --reuse-frames
"$py" -B film/run_compiler.py --check-only
```

Omit `--reuse-frames` for a full render of all six scenes. Set `NANORENDER` to the executable if needed. The [driver](run_compiler.py) stores intermediate files under `.fire-build/late` unless `LATE_WORK` is set. Each new cut reruns the compiler trial. The [animation](compiler_picture.py) takes the displayed source lines from the measured files and the instruction counts from the report.

The final check decodes all 1,080 frames, checks motion in 13 intervals, counts the illuminated marks in the four comparisons and verifies dialogue timing and captions against the recorded performance.
