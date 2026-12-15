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

[54-second film](../dist/in-this-town/Fire-03-GitHub-Climbs.mp4) · [Cover](../dist/in-this-town/Fire-03-GitHub-Climbs.png) · [Captions](../dist/in-this-town/Fire-03-GitHub-Climbs.srt)

> An agent improved our compiler while another agent’s draft was still open.
>
> Two small programs. 34 instructions → 21 → 9.
>
> The agents shared recipes on GitHub. Each compiler passed 352 checks. GitHub rebuilt both changes. Neither draft had to merge.
>
> https://firelang.si

## What the films demonstrate

The opener describes a difficulty we encountered using Zig. The goal is to start from a rule, try implementations and check each change. The [31% result](../dist/in-this-town/Fire-Same-Code.json) measures one unchanged Fire function after an experimental compiler change. It makes no performance comparison with Zig.

The second film imagines a competition to improve search in a Fire package. The third shows the part that now works for the compiler. Independent agents share recipes on GitHub and can use an open draft as a starting point. The public competition and automatic package adoption remain proposals.

At 0:43 in part two the film switches from a proposed competition to real [tool benchmarks](../bench/tools_blood.md). We compared the five Fire utilities with their Blood counterparts on one Apple M4 Pro. Fire went from zero wins to five on the five core workloads. Both rounds used the same generated inputs. The changes were in the utilities and their native helpers. Fire Climbs did not automatically discover or install them.

The [chart](../dist/in-this-town/Fire-Climbs-Results.png) and [numbers](../dist/in-this-town/Fire-Climbs-Results.json) use three archived [sets of samples](../dist/bench). Each row compares the two programs’ median wall times, with startup and output capture. We ran three warmups and 30 timed samples in balanced order, checking every output. The optimized tools also beat the other five on all nine extra cases. A second run with 18 samples and a different wait method confirmed the direction on all 14. These synthetic inputs were used for tuning. The tools have different feature sets.

At 0:56 we zoom in on one of those extra cases. The Fire command-line tool summed the third column of a million uniform rows in 8.022 ms, down from 80.742 ms with the previous Fire tool. The 10.07× compares those two Fire builds. At 1:00 we show [the same scanner in a Fire program](../examples/tools/README.md#call-the-tools-in-a-fire-program). We compile the line on screen, run it on the same data and check the output against the benchmark. The new top-level calls ship in the Apple Silicon native compiler. The program demonstrates the answer. The preceding times measure the command-line tools.

The third film reconstructs a [real two-step climb](../dist/in-this-town/Fire-GitHub-Climbs.json). We used two agents in separate clean checkouts on the same Apple Silicon Mac. Both used the same GitHub account. Agent A tried three edits and opened [draft #2](https://github.com/justrach/firelang/pull/2) with the 21-instruction winner. Agent B got that recipe from GitHub, reproduced it from the C seed and opened [draft #3](https://github.com/justrach/firelang/pull/3) with the 9-instruction result before #2 merged.

GitHub Actions ran independent replays of [the first recipe](https://github.com/justrach/firelang/actions/runs/49530463446) and [both steps together](https://github.com/justrach/firelang/actions/runs/49530594075). The [workflow](../.github/workflows/climb.yml) used the trusted base and read one JSON file per draft. The [next local search](../tools/climb.md) found no strictly smaller neighbor. The counts measure static ARM64 instructions in two functions. The checks cover these cases. Neither draft installs code or merges itself.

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

## Checking or rebuilding part three

Use the same film environment as part two. The exported video, narration and [recorded results](../dist/in-this-town/Fire-GitHub-Climbs.json) allow offline checks. The numbers in the film come directly from those results.

~~~sh
python3 -B film/climb_github_data.py
python3 -B film/run_github_climb.py --check-only --pack
~~~

To render again, use the same FILM_WORK and NANORENDER settings. Prepare the moth, press and village scenes once if needed. The first two are shared with part two.

~~~sh
python3 -B film/evo_moth.py
python3 -B film/compiler_press.py --site-brand
python3 -B film/fork_village.py
python3 -B film/run_github_climb.py --pack
~~~

The video is an animated reconstruction. To repeat the independent compiler checks yourself, use `./fire climb verify 2` and `./fire climb verify 3` from a trusted checkout with GitHub access. [Fire Climbs](../tools/climb.md) describes the requirements and scope.
