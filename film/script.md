# Eleven Minutes Early

**Fire · 55 seconds · folk horror · 1920 × 1080 · 24 fps**

A village has lived with a dead postman for thirty-seven years. The first morning anyone is frightened is the morning he gets ahead of time.

## Direction for the movie agent

Use the [55-second cut](../dist/in-this-town/Eleven-Minutes-Early.mp4) for timing and the [original plates](art/) for character continuity. Keep the recorded words and pauses. The acting notes below are for the **next animation pass**. All times are seconds from the first frame. Only the postmaster speaks. Only the lines in blockquotes are spoken.

The postmaster knows every handwriting in town. She tells this story as if she were correcting a small error in a ledger. She can say *dead* without flinching. The word that costs her something is *mine*.

### 00.00–04.99 · EXT. VALLEY — BEFORE DAWN

A red light burns on the radio mast. Below it, a hundred little windows glow amber. A few televisions are still on. Fog drifts between the roofs. Push slowly toward the one building where all the lights are on.

> **00.32–04.85 · POSTMASTER (V.O.)** In this town, the postman's been dead for thirty-seven years.

Wind in the wires. Let the town look quite safe.

### 04.99–09.08 · INT. POST OFFICE — CLOCK

Eight o'clock. The minute hand clicks **backwards**. Eleven individual clicks. The hour hand gives a little with each one. Hold on **7:49** long enough to do the arithmetic.

> **05.30–08.70 · POSTMASTER (V.O.)** This morning, he was eleven minutes early.

### 09.08–12.37 · ARTHUR'S PORTRAIT

Arthur in his peaked cap, wire spectacles and knitted scarf. Almost all the colour has gone out of the photograph. Pull back. Dust floats past the glass.

> **09.50–12.25 · POSTMASTER (V.O.)** We buried Arthur with his satchel.

At **11.60**, just after the voice stops, Arthur's eyes move from the edge of the frame to meet ours. His chin follows by a fraction. His shoulders, the shelves and the dust do not follow. Hold his gaze into the fade. No sting.

### 12.37–18.03 · THE MAP

A creased survey of the village lies on a desk. Nobody sits there.

> **12.92–14.63 · POSTMASTER (V.O.)** We kept his map.

A tiny bead of light gathers in the ink. It feels its way along a lane, hesitates at a junction, then crosses the bridge. Follow the leading tip.

> **15.30–17.95 · POSTMASTER (V.O.)** Every night, the ink moves.

### 18.03–24.02 · THE ROUND

Rise over a miniature of the same town. The line touches every doorstep and returns to its starting pin. Two stretches cross. On the next tick they uncross. The distance falls; the house count stays at **100 / 100**.

> **18.68–21.20 · POSTMASTER (V.O.)** It tries a different route.

> **21.82–23.66 · POSTMASTER (V.O.)** Keeps the shorter one.

### 24.02–30.99 · THE WRONG HILL

The thread climbs a felt hill and stops at a little flag. Pull back to reveal a much higher hill, a single lit house on its summit. The ticking stops.

> **24.16–25.68 · POSTMASTER (V.O.)** When it gets stuck…

Old rounds lie in a stack like photographs. One slips free. The ink takes a different turn this time. The ticks come twice as fast. The new round beats the old best: **9,743 → 9,194** distance units.

> **26.14–29.76 · POSTMASTER (V.O.)** it goes back to an old one and starts again.

> **30.18–31.79 · POSTMASTER (V.O.)** A hundred houses.

### 30.99–35.23 · INT. POST OFFICE — THE RULE

Carry her count across the cut. The lit route lifts off the board, passes over the Fire source and folds itself into an envelope.

> **31.94–33.29 · POSTMASTER (V.O.)** One letter each.

At **33.43**, cut to the woman behind the counter. For the first time we see who's speaking. Her eyes lift from the ledger line to us. One quick blink. Her lips and jaw form the words; on *rule* her chin dips and her glasses settle a beat later.

> **33.58–34.98 · POSTMASTER (ON CAMERA)** That was the rule.

She glances toward the door before her head turns. Cut on the glance.

### 35.23–42.68 · INT. POSTMASTER'S HOUSE — THE LETTER

A wax-sealed envelope lies just inside a dark green door. A thin bar of sunlight runs underneath. Creep down to the seal.

> **35.61–39.29 · POSTMASTER (V.O.)** This morning, mine came in my own handwriting.

At **38.56**, cut straight to the unfolded paper. Give the audience time to read it before she speaks again. In her hand, on two lines:

**Don't open**  
**the door.**

> **40.17–42.58 · POSTMASTER (V.O.)** I haven't written it yet.

Do not read the warning aloud. Let the rising bell and the wind die away.

### 42.68–46.90 · THE DOOR

Back to the strip of sunlight. Two shadows enter it, one after the other. They stop on the other side of the door.

- **43.48** — A knock. The brass letter slot jumps in its frame.
- **44.05** — A second, softer knock. Move closer to the latch.
- **45.29** — The third knock is right in the room with us. **Cut to black at 45.30.**

Let the wood ring out in the dark. No footsteps leaving. Never open the door.

### 46.90–55.00 · END CARD — NO VOICE

On black, fade in the following lines separately. A quiet note returns after the wordmark appears.

| In | On screen |
| ---: | --- |
| 46.90 | **fire** |
| 47.87 | *Write the rules. Let the route evolve.* |
| 49.00 | A programming language with an experimental evolutionary compiler. |

Hold. Fade from **53.96** to **54.89**. End on black.

## Continuity and delivery

- **Performance:** Keep Arthur (`art/reply.png`) and the postmaster (`art/postmaster.png`) recognisable. Pose the puppets on twos, holding each pose for two frames. Move eyes, brows, chin and cloth independently of the camera. Keep the postmaster's mouth in sync with [her dry voice](art/eleven.flac). Arthur never speaks.
- **Type:** Use [justrach/nanofont](https://github.com/justrach/nanofont) Nanosans SemiBold for warm-white captions, Nanosans Mono Medium for route figures and code, and Nanosans Italic and Regular for the two lines below the orange Fire wordmark. Preserve the handwritten warning in `art/warning.png`. Keep captions clear of the ink and the seal.
- **Timing:** [eleven.py](eleven.py) and the [English SRT](../dist/in-this-town/Eleven-Minutes-Early.srt) give caption windows, not mouth-open durations. Keep `[Three knocks]` in the subtitle track only. Use [horror.py](horror.py) for the cut, [toll.py](toll.py) for sound and [night.py](night.py) for the real route replay. The distance figures describe the route, not compiler speed.
- **Output:** Keep the reference master intact. Deliver the animated pass separately as `dist/in-this-town/Eleven-Minutes-Early-Animated.mp4` with stereo audio and matching English SRT. Check the gaze shift, the spoken close-up and all three knocks at playback speed.
