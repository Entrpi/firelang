# Eleven Minutes Late

[Watch the 40-second short](../dist/in-this-town/Eleven-Minutes-Late.mp4) · [Captions](../dist/in-this-town/Eleven-Minutes-Late.srt) · [Frame selection with spoilers](../dist/in-this-town/Eleven-Minutes-Late.jpg)

In this town the dead can write one letter to themselves on the morning of their death. Arthur became a postman because his daughter's letter arrived eleven minutes too late. Thirty-seven years later he brings a letter to his surviving daughter.

## Script

### 0–5.5 seconds · The bicycle

The post office is already lit. On the empty street a red bicycle lies in the snow. The front wheel is still turning.

> My father became a postman because the letter that could have saved my sister arrived eleven minutes late.

### 5.5–11.5 seconds · The sorting office

Envelopes come down the chutes. One slides to the top of the pile. In ink, **7:49**.

> In this town, the dead get to write one letter. To themselves. Before it happens.

### 11.5–19 seconds · Arthur

The clock reads 7:49. Eleven ticks bring it to eight. Arthur sprints through town. A spark follows a road across his map.

> For thirty-seven years, he's been finding shorter ways through town. Every second matters to somebody.

### 19–24.25 seconds · The first stop

The ticking stops. Arthur raises a sealed letter at a green door. From inside we see the letter slip underneath. His daughter reads it twice.

> This morning, I was his first stop. I recognised my handwriting.

### 24.25–30.83 seconds · The door

The letter fills the frame. **DON’T LET DAD IN.** Three knocks. The brass flap jumps. He sounds tired.

> Sweetheart? It's cold out here.

She looks toward the hall. Cut to black for eight frames.

### 31.17–40 seconds · Fire

The same road lights up in the dark.

> What if you could give an agent a problem to solve, and rules it had to follow?
>
> Introducing Fire. A programming language built by agents, for agents.

The road is drawn for the story. For an executable example of rules an agent must follow, see [the town challenge](visitor.md).

## Rebuilding

From the Fire project root on this machine, run the following command.

```sh
.fire-build/postman/env/bin/python -B film/run_late.py
```

For another setup see [the film environment](README.md#re-render-from-the-fire-project-root). Set `NANORENDER` to the renderer executable and `NANOFONT_TTF` to the font folder if it has moved from `../nanofont/fonts/ttf`. The driver uses `.fire-build/late` for shot files unless `LATE_WORK` is set. Keep scene JSON and mesh folders together.

- A full run renders the sets, edits the shots, rebuilds the stereo score and writes the movie, captions and frame selection. The [saved voices](art/eleven-late.flac) and [cue list](art/eleven-late.json) let it run offline.
- Use `--reuse-frames` for a new cut or mix from existing renders.
- Use `--check-only` to decode the master and verify motion, the performances, caption timing, the three impacts and the silent cut.

The [edit](late_cut.py) runs at 24 frames per second. The [score](late_score.py) and the [door rig](late_home.py) use the same three impact frames from [the voice edit](late_voice.py). The kitchen and the close-up share [one folded page](late_letter.py).
