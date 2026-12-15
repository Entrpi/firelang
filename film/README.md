# Fire films

## Fire in three short films

[1 · From scratch](../dist/in-this-town/Fire-01-From-Scratch.mp4) · [2 · Fire Climbs and the five tools](../dist/in-this-town/Fire-02-Climbs-in-Fire.mp4) · [3 · Two agents, one open draft](../dist/in-this-town/Fire-03-GitHub-Climbs.mp4)

Part two starts with a search for a misspelled word. At 0:43 it shows how we improved five real utilities. At 1:00 it runs [one line of Fire](../examples/tools/million.fire) on a million rows. See the [captions, post copy and experiment notes](tool_race_thread.md) or the [benchmark chart](../dist/in-this-town/Fire-Climbs-Results.png).

Part three follows two agents through [a real Fire Climb on GitHub](../tools/climb.md). The second agent built on an open draft. Both independent replays agreed with the [recorded instruction counts](../dist/in-this-town/Fire-GitHub-Climbs.json).

## What if we could use natural selection to build a programming language?

[![Three copper moths beneath the Fire logo](../dist/in-this-town/Fire-Cover.png)](../dist/in-this-town/Fire-Evolution.mp4)

[Watch the 75-second film](../dist/in-this-town/Fire-Evolution.mp4) · [Captions](../dist/in-this-town/Fire-Evolution.srt) · [Try the live experiment](evolution.md) · [Read the launch thread](../dist/in-this-town/Fire-Launch.md)

Fire's compiler is written in Fire. In this experiment an agent changes one compiler rule three ways. Each version has to pass 352 tests. The version that produces the smallest correct code becomes the starting point for the next round. Meanwhile we keep building a program that switches on two lanterns.

## One compiler change, two smaller functions

[Watch the 45-second introduction to Fire](../dist/in-this-town/Fire-Compiler.mp4) · [Repeat the experiment](compiler.md) · [See the instructions](../dist/in-this-town/Fire-Compiler.json)

Fire is a programming language whose compiler is also written in Fire. An AI agent changed the way the compiler handles a simple choice. We compiled two unchanged programs and counted how many instructions each version produced.

## The Postman

[Film](../dist/in-this-town/The-Postman.mp4) · [Frame selection](../dist/in-this-town/preview.jpg) · [English subtitles](../dist/in-this-town/The-Postman.srt) · [Draft post](post.txt)

Arthur gets slower every year. By Friday, he has time to go fishing. In between, his route tries a few things while he sleeps.

## Eleven Minutes Late

[Watch the 60-second agent cut](../dist/in-this-town/Eleven-Minutes-Late-Agents.mp4) · [Try the edit in Fire](before_eight.md)

At 7:49, an agent has eleven minutes to get a letter to the door. Eight sharp is too late. Watch Fire catch the mistake, then try changing the route yourself.

[Watch the 40-second film](../dist/in-this-town/Eleven-Minutes-Late.mp4) · [Read the script or rebuild the film](late.md)

In this town, the dead can send a letter to themselves. Arthur became a postman because one arrived eleven minutes late.

## The Visitor

[Watch the 38-second launch film](../dist/in-this-town/Fire-Visitor.mp4) · [Give your agent the eight-house challenge](visitor.md)

A postman tries a shortcut. Fire finds the address where it fails. Try the same two edits against a real Fire program.

## Eleven Minutes Early in 3D

[Watch the new cut](../dist/in-this-town/Eleven-Minutes-Early-3D.mp4) · [18-second preview](../dist/in-this-town/Eleven-Minutes-Early-3D-Preview.mp4) · [Rebuild and check the film](town3d.md)

The postmaster tells her story from inside the sorting room. This version has a new voice performance, articulated characters and miniature sets.

## Eleven Minutes Early — alternate cut

[Film](../dist/in-this-town/Eleven-Minutes-Early.mp4) · [Preview](../dist/in-this-town/Eleven-Minutes-Early.jpg) · [Subtitles](../dist/in-this-town/Eleven-Minutes-Early.srt) · [Script](eleven.py)

The postmaster tells the story of a route that outlived its postman. The route archive is the same; the eleven minutes are fiction. After creating the atlas and JSON files as below, run `"$py" -B film/rewind.py` for the alternate NanoRender clock, then `"$py" -B film/horror.py` for the 55-second cut, score and decoded preview. The dry narration is `art/eleven.flac` (`bf_emma`); `"$py" -B film/eleven.py` regenerates it with the optional voice setup described below. The original movie and soundtrack are separate.

## What actually ran

The orange route on the miniature board replays a deterministic search written in [native Fire](postman.fire). It visits 100 addresses once each and returns to the start. One leg costs `floor(10 × Euclidean distance)` in fictional map units. The clock, the two hills and the fishing line are storytelling, not measurements of compiler performance.

- The first round accepts segment reversals that reduce distance. It drops from **25,611 to 9,743** in 154 moves. No single reversal improves that last route.
- The search keeps past routes. The first new branch picks archived route 135 (11,387), perturbs it, and climbs to **9,445**, beating the first plateau. Across 48 branches the best result was **9,194**, on branch 37. This is not a claim of global optimality.
- [sim.py](sim.py) checks all 1,835 recorded tours for coverage and cost, and checks each local optimum against every eligible reversal. The search also rejects an all-zero route. The archive is `dist/in-this-town/routes.json`. The optimizer uses Fire’s trusted system dialect with runtime checks; it is not a formally verified solver.

The final title shows a **separate** check on [a tiny pure Fire function](../examples/town.fire). [route.py](route.py) proposes rewrites, asks Fire to prove the contracts, runs each accepted Wasm module on all eight inputs and tests that input 8 traps. Four rewrites failed proofs. Accepted modules were **88 → 85 → 74 bytes**. Native evaluation gave `next(6) = 7` and `next(7) = 0`. See `dist/in-this-town/proof.json`. These sizes are not speedups. Neither demo changes the running compiler binary. Fire’s experimental `firec evolve` searches execution plans separately.

## Re-render from the Fire project root

This production setup uses Apple Silicon macOS with the bootstrapped compiler (`.fire-build/firec`), Node, FFmpeg with libx264, Python 3.12 and the system Baskerville, Menlo and Avenir Next fonts. Use NanoRender CLI from [revision 561585f](https://github.com/justrach/nanorender/tree/561585f20b16bebe1e2a772c0094dc3710444cba), built there with `zig build -Doptimize=ReleaseFast -Dmetallib=false` (Zig 0.17.0). Put `nanorender` on PATH or set `NANORENDER` to the binary.

```sh
set -eu
export FILM_WORK=.fire-build/postman
mkdir -p "$FILM_WORK/clock" "$FILM_WORK/atlas"
uv venv --python 3.12 "$FILM_WORK/env"
py="$FILM_WORK/env/bin/python"
uv pip install --python "$py" numpy==2.5.5 scipy==1.18.1 soundfile==0.14.0 pillow==13.0.0 opencv-python-headless==5.1.0.95
"$py" -B film/sim.py "$FILM_WORK"
python3 -B film/route.py
for scene in clock atlas; do
  "${NANORENDER:-nanorender}" render "film/$scene.nr" --anim "$PWD/$FILM_WORK/$scene" \
    --size 1920x1080 --samples 24 --fps 12 --ray-tracing quick --frame-format png
done
"$py" -B film/score.py
"$py" -B film/render.py
```

The generated puppet and scenery plates are in `art/`. [puppets.py](puppets.py) keys, poses and composites them. NanoRender supplies the animated brass clock and 100-house crane shot; [night.py](night.py) projects the route onto the brass pins and transforms it into an envelope. Frame holds and character motion are on twos, with camera moves and light effects at 24 fps. FFmpeg encodes a 1920×1080 H.264 MP4 with stereo AAC and burned-in English captions. The final step decodes every frame and makes the preview from the encoded movie.

[voices.py](voices.py) contains the timed script. The included `art/dialogue.flac` is a dry synthetic voice stem (Kokoro `bm_george`, `bf_emma`, `bm_lewis`). No voice download is necessary to re-render. To change the lines, install `kokoro-onnx==0.6.1` in the same environment and run `"$py" -B film/voices.py "$FILM_WORK"` before the score step with `kokoro-v1.0.int8.onnx` and `voices-v1.0.bin` from [model-files-v1.0](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0) in `$FILM_WORK`. The music, clock ticks, bicycle bell and other Foley are synthesized by [score.py](score.py).
