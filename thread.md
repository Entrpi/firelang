# Fire on X

[A Darwinian language](https://firelang.si/blog/manifesto) · [Introducing Fire Code](https://firelang.si/blog/manifesto#fire-code) · [Source](https://github.com/justrach/firelang)

## 1 · Introducing Fire

Film · 60 seconds · [Warm rebuild measurements](film/art/fire-rebuilds.txt) · [Benchmark script](bench/builds.py)

> 16.3× as fast as Zig\
> 1.5× as fast as Rust (Cargo)
>
> Fire rebuilt one edit in 64.51 ms on our M4 Pro. That’s the median of 30 warm builds.
>
> What if we could use natural selection to build a programming language anyone could improve?
>
> We built Fire to find out.
>
> Here's how..

## 2 · From three losses to three wins

Film · 60 seconds · [Runtime results and methodology](dist/in-this-town/benchmarks/Results.md)

> 3.34× as fast as Rust on integer square root\
> 1.99× as fast as Rust on integer log10\
> 1.18× as fast as tuned Zig SIMD on edit distance
>
> We lost all three runtime tests at first. Then we hill-climbed Fire’s compiler and reran the same code on our M4 Pro.
>
> Who checks the work?

## 3 · Two agents, one open draft

Film · 64.5 seconds · [How the agents shared changes](tools/climb.md) · [Replay results](dist/in-this-town/Fire-GitHub-Climbs.json)

> Our first agent got two functions down from 34 instructions to 21 and opened a draft on GitHub.
>
> Before we merged anything, a second agent picked up the recipe and got us down to 9.
>
> Each compiler passed 352 checks. GitHub replayed both.
>
> Watch the sparks at the end.

## 4 · The manifesto and Fire Code

[The manifesto](https://firelang.si/blog/manifesto) · [Fire Code demo](https://firelang.si/blog/manifesto#fire-code) · [Share image](web/public/manifesto/cover.png) · [Teaser](web/public/manifesto/preview.mp4)

> The sparks run on Fire. WebGPU draws them.
>
> We built our coding agent, Fire Code, in Fire too. With the same 4,096 bytes per log, it went from keeping 65 of 80 clues to all 80 across 40 synthetic build logs.
>
> Try both experiments in our first post.
>
> https://firelang.si/blog/manifesto

## Bonus reply · The rematch

Race · 16 seconds · [Edit distance results](dist/in-this-town/benchmarks/Results.md)

> We entered Fire twice, before and after tuning the compiler.
>
> In 100 simulated milliseconds, old Fire finished 14 laps, Zig SIMD finished 16 and new Fire finished 18.
>
> 2,556 word pairs per lap. Seven lanes. No overlapping balls.

## Optional reply · How Fire Code searches

[Search experiment](examples/tools/nav/climb.fire)

> Fire Code tried different ways to rank search results using its own source code.
>
> let winner := navAscend(seed, initial, 8);
>
> We tested the winner on the compiler. It put the right function first on 1,108 of 1,340 searches, up from 1,071.
>
> ./fire code climb

## Experiment notes

The first post compares warm rebuilds. The first two films compare program runtimes. The last 10.5 seconds of film three show the website renderer. Fire controls the sparks via WebAssembly. WebGPU draws them on supported devices, with Canvas 2D as a fallback.

The Fire Code example in the article uses a 4,096-byte preview. After 38 trials in five generations, the winning rule kept both the build target and the outcome in all 40 held-out synthetic logs. Reproduce the experiment with `./fire code lab evolve --seed 42` after following the [lab setup](https://github.com/justrach/firelang#evolving-fire-code-in-an-offline-lab). The optional search reply describes a separate experiment.

## Build times in post 1

We changed one of 32 helper functions in equivalent single-file programs. Across two runs of 18 and 12 warm development rebuilds, the median was **64.51 ms for Fire**, **96.99 ms for Rust via Cargo** and **1,051.02 ms for Zig**. The headline divides each competitor’s median by Fire’s. We pooled the individual edit times. We left out the initial build, unchanged builds and the separate one-helper test.

These figures measure the wait from starting the build command to getting a new executable on one Apple M4 Pro. We ran and checked the output after every build, outside the timer. The tools differ in debug information, libraries, optimization and proof checks. The comparison covers this small edit. Post 2 measures how quickly programs run.

## Runtime notes for posts 1 and 2

Median times on one Apple M4 Pro. Lower is better.

| Test | Opponent | Fire before | Opponent before | Fire after | Opponent after | Time saved in rematch |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Edit distance, 2,556 pairs | Tuned Zig SIMD | 6.94 ms | 6.24 ms | 5.29 ms | 6.24 ms | 15.3% |
| Integer log10, per call | Rust | 2.06 ns | 1.67 ns | 0.92 ns | 1.84 ns | 49.8% |
| Integer square root, per call | Rust | 5.37 ns | 3.57 ns | 1.19 ns | 3.98 ns | 70.0% |

The edit-distance comparison used the same 2,556 word pairs over 16 rounds. The race animates the medians on a simulated clock. Rust and Fire were timed together in each integer session. The earlier session used 20 rounds and the rematch used 32. The workloads and timing harness stayed the same. Ratios and percentages use unrounded median times.
