# The Visitor

[Watch the 38-second launch film](../dist/in-this-town/Fire-Visitor.mp4) · [English subtitles](../dist/in-this-town/Fire-Visitor.srt) · [Compiler results](../dist/in-this-town/Fire-Visitor-proof.json)

A dead postman keeps finding a shorter way to your door. How much freedom would you give him to rewrite his route?

## Give your agent the eight-house challenge

Start in a [Fire checkout with the compiler set up](../README.md). The example uses Python 3, Z3, Node and the native Fire compiler. Give your coding agent the following prompt.

> Eight houses are numbered 0 through 7. Write a smaller version of the next-stop function. It must advance one stop at a time and return to 0 after stop 7. Start with `let j := i + 1; if j = 8 then 0 else j`. Change only the expression. Try `i + 1` first and explain the counterexample. Then propose a fix. Run each attempt with `python3 -B film/agent_route.py --body 'EXPRESSION'`. Report which checks passed and the change in WebAssembly bytes. Leave the rules unchanged.

The driver substitutes the expression in a temporary copy of [town.fire](../examples/town.fire). It leaves the example and film untouched. Use it with code you trust, as you would the local compiler.

## What Fire checks

The first rule bounds the result. The other two describe the whole round.

```fire
type Stop := u64 where self < 8
def next(i: Stop) : Stop uses [] := (i + 1) % 8

theorem wraps() : next(7) = 0 := by decide
theorem advances(i: Stop) : i < 7 → next(i) = i + 1 := by decide
```

The shortcut `i + 1` fails at stop 7 because 8 lies outside the allowed range. Returning 0 every time would satisfy the wrap rule and violate the advance rule. The corrected expression passes both proofs.

Run the film's two proposals in order with `python3 -B film/agent_route.py`. The driver compiles each accepted version, checks all eight inputs, and verifies that calling the exported function with 8 traps. In this build the module shrank from 88 to 74 bytes. The figures measure file size. The film animates a recorded sequence of edits and real compiler results. No live model is invoked during replay.

## Rebuild the film

Use the [film setup](town3d.md) from the Fire root.

```sh
.fire-build/postman/env/bin/python -B film/run_visitor.py
```

Add `--check-only` to verify the existing movie. Use `--reuse-frames` for a fresh mix, proof run and composite with the existing 3D renders. The voice is saved in [visitor-gacrux.flac](art/visitor-gacrux.flac). Rendering and checking work offline. Only an explicit `film/visitor_voice.py --takes` request can generate uncached speech.

The shortcut at the door is fiction. The eight-stop example is separate from the [100-house search](postman.fire) in the longer film.
