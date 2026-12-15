# A compiler with a family tree

[Watch the film](../dist/in-this-town/Fire-Evolution.mp4) · [Subtitles](../dist/in-this-town/Fire-Evolution.srt) · [Recorded generations](../dist/in-this-town/Fire-Evolution.json) · [Live session](../dist/in-this-town/Fire-Live.json)

Fire is a programming language with rules the compiler can check. In the route program the rule is `ensures result < 11`. An agent can try different implementations and get feedback when it misses the deadline. The compiler is itself written in Fire. That lets an agent work on the language's implementation in the same language it uses to write applications.

## Where Darwinian selection enters

The experiment starts with one [agent-written optimization](compiler_select.patch). For a simple choice between values a processor can sometimes pick the answer in registers and skip a trip to memory. There are three switches that control whether the compiler tries this when choosing between two parameters, a parameter and a literal, or two literals.

1. **Variation.** Make three children of the current compiler. Each flips a different switch. A child can gain a behavior or lose it.
2. **Selection.** Rebuild each distinct compiler and check its answers on 352 cases. Only passing compilers compete. We count instructions across [a route](before_eight.fire) and [a postage calculation](stamps.fire), including the returns.
3. **Inheritance.** The smallest correct implementation becomes the next parent. Its children start with that parent's settings. When no child improves on the parent, the search stops.

| Round | Parent | Three children | Result |
| --- | ---: | --- | --- |
| 1 | 34 | 34, 21, 22 | 21 wins. The route improves. |
| 2 | 21 | 21, 34, 9 | 9 wins. Postage improves too. |
| 3 | 9 | 9, 22, 21 | A tie keeps the parent. |

These are static ARM64 instruction counts for two functions. The search explores a small, predefined space of compiler changes. People and agents still supply the language design, the candidate optimization, tests and goal. This run evolved when the compiler applies the optimization. Syntax stayed fixed.

## What changed while the session was running

The [live experiment](evolution_live.py) tests alternatives on a background thread while the foreground keeps compiling and executing a third program. It never uses the third program to pick a winner.

```fire
def lanterns(hour: u64) : u64
  ensures result = 1 || result = 2
:= if hour > 17 then 2 else 1

#eval lanterns(19)
```

The film replays a real 11.399-second session at normal speed starting at 51.79 seconds. Build 24 was already in flight when the second winner took over. It finished with the previous compiler. Build 25 used the new one. Both returned two lanterns. All 28 builds agreed. The winner needed five instructions for this function, down from seventeen.

Promotion changes the compiler used for future builds in this opt-in session. Existing binaries keep running as built. The temporary compilers disappear at session close. The installed compiler stays unchanged. Fire's separate `firec evolve` command searches execution plans at build time. The film demonstrates the experimental session driver.

## Try it

From the Fire root on an Apple silicon Mac with the trusted bootstrap compiler at `.fire-build/firec`, run any of these commands.

```sh
python3 -B film/evolution_trial.py
python3 -B film/evolution_live.py
python3 -B film/evolution_live.py --interactive
```

In interactive mode enter hours from 0 to 23. Try 17 and 18. Type q to finish. New runs save to `.fire-build/compiler-generations.json` and `.fire-build/lantern-session.json`. The number of foreground builds depends on the machine. The film keeps its original measurements.

## Render and verify

Use the [film environment](README.md#re-render-from-the-fire-project-root) with the Fire website assets in this checkout. The [identity](evo_identity.py) uses the header font and the 16 × 18 pixel flame from [the site](https://firelang.si/). The sound mix uses the reviewed [voice](art/evolution.flac) and requires no network access.

```sh
py=.fire-build/postman/env/bin/python
"$py" -B film/run_evolution.py --check-only
"$py" -B film/run_evolution.py --reuse-frames
FILM_WORK="$PWD/.fire-build/late" "$py" -B film/evo_cards.py
```

Omit `--reuse-frames` for fresh 3D renders. The original compiler film and its press frames stay separate. The [picture edit](evo_cut.py) reads score, build counts and promotion timing from the saved records.
