# Eleven Minutes Early in 3D

[Full film](../dist/in-this-town/Eleven-Minutes-Early-3D.mp4) · [Preview with sound](../dist/in-this-town/Eleven-Minutes-Early-3D-Preview.mp4) · [Captions and sound cues](../dist/in-this-town/Eleven-Minutes-Early-3D.srt) · [Frame selection](../dist/in-this-town/Eleven-Minutes-Early-3D.jpg)

![A push through the village, Arthur's glance, the postmaster and the door](../dist/in-this-town/Eleven-Minutes-Early-3D-Preview.gif)

## Run from the Fire project root

Activate the film Python environment, then run:

```sh
python -B film/run_town3d.py
```

On a fresh setup, follow the [film dependencies](README.md#re-render-from-the-fire-project-root) and set `NANORENDER` to the renderer executable. The fonts live in `../nanofont/fonts/ttf`. Set `NANOFONT_TTF` if the directory has moved.

The driver mixes the saved performance first. It runs the Fire search, checks the route archive, renders the town and close-ups, composites 1,320 frames and encodes the 55-second film. It checks the frames, captions, audio timing and motion, then creates the two short previews. All stages run headlessly. The master and previews use the `Eleven-Minutes-Early-3D` prefix in `dist/in-this-town`. Earlier cuts stay separate.

- Add `--check-only` to check an existing MP4 and SRT. The check rebuilds the reference mix in a temporary directory and compares every line with the decoded film.
- Add `--reuse-frames` to remix and export after a change to the composite. Render again after changing a model, camera, lighting or acting.
- The default working directory is `.fire-build/town3d`. Set `TOWN3D_WORK` to change it. Keep the generated meshes beside their scene JSON files.

## Voice and acting

[The narration](art/eleven-gacrux.flac) contains a full take through “One letter each” followed by a slower reading of the final three lines. [The edit list](art/eleven-gacrux.json) records the voice, source hashes, timing and speed of each line. Rebuilds use the saved performance offline. A missing or changed recording stops the build.

Only `film/town_voice.py --takes` requests speech for uncached prompts. This separate operation needs `GEMINI_API_KEY` or `GOOGLE_API_KEY` and may incur charges. Set `FILM_WORK="$PWD/.fire-build/town3d"` when running individual scene or recording scripts. The take cache is under `narration`. The `--edit` option checks both recordings against the reviewed hashes before applying the existing trims. Review the new timings and mouth poses before substituting another performance.

At 11.6 seconds Arthur looks up from the edge of the portrait. At 33.46 seconds the postmaster looks up from her desk. [The performance script](perform3d.py) samples her voice for each two-frame pose. Look for her chin and glasses settling on “rule” before she turns. At 43.48, 44.05 and 45.29 seconds, the knocks move the brass flap. The last impact rings over black.

## Picture

[The valley](valley3d.py) uses depth from the moving camera for the mist. [The clock](timepiece.py) steps back eleven minutes. Both puppets share [a sorting room](office3d.py). The drawings of the survey and handwritten warning are textures on [folded paper](rounds3d.py) and [the letter](door3d.py). The route graphics, captions and end card are composited in screen space.

The route replay starts with 100 stops and keeps all 100. The distance falls to 9,743 at the first plateau and to 9,194 after returning to earlier routes. These are distances in the miniature world.
