# Eleven Minutes Early

[Watch the film](../dist/in-this-town/Eleven-Minutes-Early-Animated.mp4) · [English subtitles](../dist/in-this-town/Eleven-Minutes-Early-Animated.srt) · [Cast motion study](../dist/in-this-town/Eleven-Minutes-Early-Cast.mp4)

![Arthur and the postmaster turn to face one another](../dist/in-this-town/Eleven-Minutes-Early-Cast.gif)

## Watch the three cues

- **11.58 s**. Watch Arthur’s pupils move while the shoulders stay still. His head follows, then the peaked cap settles.
- **33.46 s**. The postmaster lifts her face and blinks. She rounds her mouth on “rule.” Her gaze leads the turn to the door.
- **43.48, 44.05 and 45.29 s**. Two boots interrupt the light. The brass flap catches the first two blows. The third rings out over black.

## Run the whole film

Use the Python environment and renderer from the [film setup](README.md). Set `NANOFONT_TTF` to the directory containing Nanosans and Nanosans Mono if it is outside `../nanofont/fonts/ttf`. With the current production environment, run these commands from the Fire root.

```sh
py=.fire-build/postman/env/bin/python
export NANORENDER="${NANORENDER:-nanorender}"
"$py" -B film/run_animated.py
```

To check the existing exports, append `--check-only`. The build uses `.fire-build/animated` by default. It preserves the original movie and subtitles, and uses the local recording in `art/eleven.flac`. The film and the six-second silent loop are in `dist/in-this-town`. The MP4 already displays the dialogue. The separate SRT adds the knock cue.

## Change the motion

[cast.py](cast.py) controls both rigs. Pose numbers run at 12 per second, with two film frames per pose. The portrait starts at frame 218 and the counter shot at 803. Edit the head and gaze curves in `perform`, the closed and rounded mouth shapes in `wide` and `gap`, or the accessory joints in [wardrobe.py](wardrobe.py). The head turns around the neck. The eyes, brows, jaw, glasses and cloth have their own tracks. [double_take.py](double_take.py) uses the same models and a separate set of poses for the loop.

For one preview or a faster revision after the first build, keep the same shell variables and use the following commands.

```sh
export FILM_WORK="$PWD/.fire-build/animated"
"$py" -B film/cast.py --character postmaster --proof 13
"$py" -B film/cast.py --character postmaster --samples 32
"$py" -B film/animated.py
"$py" -B film/run_animated.py --check-only
```

The working folder contains the editable scenes `arthur.json` and `postmaster.json`. Keep the mesh folders beside them. The builds use absolute asset paths, so regenerate the scenes after moving the project.

## What the map shows

The build runs [postman.fire](postman.fire) in an isolated output directory. It checks every route and compares the result with the archive used for the animation. At 22.50 seconds the crossed segments uncross and the distance falls from 9,924 to 9,743. Revisiting earlier tours eventually finds 9,194 while keeping all 100 stops. The numbers measure route length.
