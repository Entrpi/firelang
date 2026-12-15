# Fire on X with tool benchmarks

## 1 · From scratch

[58-second film](../dist/in-this-town/Fire-01-From-Scratch.mp4) · [Cover](../dist/in-this-town/Fire-01-From-Scratch.png) · [Captions](../dist/in-this-town/Fire-01-From-Scratch.srt)

> What if we could use natural selection to build a programming language?
>
> Zig’s been great for us. But how do you safely improve a function nobody’s written yet?
>
> In one Fire compiler trial, the same rule ran in 31% less time.
>
> Next ↓ Can agents speed up search?

## 2 · Fire Climbs and the five tool benchmarks

[71-second film](../dist/in-this-town/Fire-02-Climbs-in-Fire.mp4) · [Cover](../dist/in-this-town/Fire-02-Climbs-in-Fire.png) · [Captions](../dist/in-this-town/Fire-02-Climbs-in-Fire.srt)

> We lost all five tests.
>
> We changed the code, checked every answer and ran them again. Five wins on our M4 Pro.
>
> One million rows. Same sum. Fire went from 80.74 ms to 8.02 ms.
>
> Now it’s one line of Fire.
> #eval tools.sumColumn("rows.txt", 3)
>
> Next ↓ Who checks the work?

## 3 · GitHub

[54-second film](../dist/in-this-town/Fire-03-GitHub.mp4) · [Cover](../dist/in-this-town/Fire-03-GitHub.png) · [Captions](../dist/in-this-town/Fire-03-GitHub.srt)

> If your AI finds faster code, why should I trust it?
>
> We’d each run the challenge locally and share proposals on GitHub.
>
> We tested one piece with Fire’s compiler. GitHub and our Mac picked the same winner. We changed one digit. Fire rejected the copy.
>
> https://firelang.si

## What the films demonstrate

The opener describes a difficulty we encountered using Zig. The goal is to start from a rule, try implementations and check each change. The [31% result](../dist/in-this-town/Fire-Same-Code.json) measures one unchanged Fire function after an experimental compiler change. It makes no performance comparison with Zig.

The second film proposes a way for contributors to improve each other's work. The third film shows how the search could happen on independent computers. GitHub would host the shared challenge, forks, proposals and review. Anyone with access could try an idea in their own copy while review was pending. The public competition and package adoption flow remain proposals.

At 0:43 in part two the film switches from a proposed competition to real [tool benchmarks](../bench/tools_blood.md). We compared the five Fire utilities with their Blood counterparts on one Apple M4 Pro. Fire went from zero wins to five on the five core workloads. Both rounds used the same generated inputs. The changes were in the utilities and their native helpers. Fire Climbs did not automatically discover or install them.

The [chart](../dist/in-this-town/Fire-Climbs-Results.png) and [numbers](../dist/in-this-town/Fire-Climbs-Results.json) use three archived [sets of samples](../dist/bench). Each row compares the two programs’ median wall times, with startup and output capture. We ran three warmups and 30 timed samples in balanced order, checking every output. The optimized tools also beat the other five on all nine extra cases. A second run with 18 samples and a different wait method confirmed the direction on all 14. These synthetic inputs were used for tuning. The tools have different feature sets.

At 0:56 we zoom in on one of those extra cases. The Fire command-line tool summed the third column of a million uniform rows in 8.022 ms, down from 80.742 ms with the previous Fire tool. The 10.07× compares those two Fire builds. At 1:00 we show [the same scanner in a Fire program](../examples/tools/README.md#call-the-tools-in-a-fire-program). We compile the line on screen, run it on the same data and check the output against the benchmark. The new top-level calls ship in the Apple Silicon native compiler. The program demonstrates the answer. The preceding times measure the command-line tools.

The third film changes from illustration to a recorded experiment at 29 seconds. A private draft pull request submitted one 142-byte data file for an ARM64 compiler rule. The automated check recreated the expected change from the base revision. A local replay agreed. A local copy pointing to setting 7 failed because the replay chose 6. Both passed the correctness cases and tied on size. The trial kept the earlier winner. A maintainer still decides whether to accept a proposal. Accepting the data file does not install it.

See the [workflow](../.github/workflows/evolution.yml). The figures and animated reconstruction omit private repository details.

## Checking or rebuilding part two

Use the [film environment](README.md) on an Apple Silicon Mac. Set `NANOFONT_TTF` to the Nanosans TTF directory, normally in the adjacent nanofont checkout. With Python 3.12, OpenCV, Pillow, NumPy, SciPy, SoundFile, FFmpeg and ffprobe installed, this command verifies the existing export and bundles the three posts with their covers and captions. No generation keys or rendered scene cache are needed for verification.

```sh
python3 -B film/run_tool_race.py --check-only --pack
```

For a new render, set `NANORENDER` to the CLI binary. The dry narration is included. Prepare the following scenes once, skipping any already present in `FILM_WORK`. The exporter checks the benchmark hashes, compiles and executes the one-line example, renders the second film, checks the audio and frames, and bundles the posts.

```sh
export FILM_WORK="$PWD/.fire-build/late"
./bootstrap/build.sh --seed
python3 -B film/valley3d.py
python3 -B film/evo_lanterns.py
python3 -B film/simple_bridge.py
python3 -B film/climb_letters.py
python3 -B film/evo_moth.py
python3 -B film/compiler_press.py --site-brand
python3 -B film/run_tool_race.py --pack
```
