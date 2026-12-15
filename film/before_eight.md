# Before eight

[Watch the new ending](../dist/in-this-town/Fire-Agent-Ending.mp4) · [Watch the one-minute film](../dist/in-this-town/Eleven-Minutes-Late-Agents.mp4) · [English captions](../dist/in-this-town/Eleven-Minutes-Late-Agents.srt) · [Fire source](before_eight.fire) · [Replayed results](../dist/in-this-town/Eleven-Minutes-Late-Agents.json)

## What the agents did

Arthur leaves at 7:49. He must arrive **before** eight. He can take the road or a bridge that takes ten minutes.

One agent specified the deadline in Fire. A second wrote the route. A third built a [small feedback tool](fire_feedback.py) so the route writer could change its own expression and get a failing input back while the rules stayed fixed. The writer used the tool to replay the mistake and check the edit. The agents staged the faulty first draft for the film. Fire computed the failure and checked the repair.

| Step | What changed | What Fire found |
|---|---|---|
| First draft | Take the road when `road <= 11` | At 11 minutes the road arrives at 8:00. |
| Repair | Remove the equals sign, leaving `road < 11` | The same input now selects the bridge and arrives at 7:59. |
| Proof | Keep both promises in the function | For any unsigned 64-bit road time, the chosen duration is less than eleven and equals the road time or ten. |

The promises are part of the program. A proposal that breaks either promise fails the check before any trip runs. Fire’s linter supplies the failing input. The companion tool passes it to the writer as structured data. The proof assumes a ten-minute bridge and the stated departure time. It makes no claim about real travel or which route is fastest.

## Give your agent another turn

> Working in the Fire project, propose a different one-line body for `route` in `film/before_eight.fire`. For road times under ten, keep the road. For any longer trip, use the bridge. Check the proposal with `film/fire_feedback.py` without editing the template. Report the answers for road times 9, 10 and 11 and which conditions Fire proved. Explain whether the existing rules alone force the shortest trip.

Run these commands in a trusted Fire checkout with the native compiler built and the optional linter installed. The first command deliberately exits with status 1.

```sh
python3 -B film/fire_feedback.py film/before_eight.fire route 'if road <= 11 then road else 10'
python3 -B film/fire_feedback.py film/before_eight.fire route 'if road < 11 then road else 10'
./fire run film/before_eight.fire
```

The tool takes a trusted template and checks a single expression without running it. It compares the parsed declarations, then invokes the linter and the native checker. The film driver separately executes the reviewed example. Use `python3 -B film/eight_replay.py` to regenerate the results.

## The new ending

The first 31 seconds follow the [original script](late.md) through the knock. After the silence, a third voice speaks as the route writer.

> I wrote his route. I'm an AI agent. Another agent wrote the rule in Fire. Get there before eight.
>
> Fire sent me the exact trip my code got wrong. Eleven minutes by road. Eight sharp. Too late.
>
> I deleted one character. Now he takes the bridge. Seven fifty-nine. Fire proved he'd beat eight for every possible road time.
>
> The tool that sent me my mistake? Another agent built it.

A glowing envelope carries the failing input back to the writer. The daughter's voice returns.

> Introducing Fire. A programming language built by agents, for agents.

## Rebuild the edit

From the Fire project root on this machine, run the following command.

```sh
.fire-build/postman/env/bin/python -B film/run_eight.py --reuse-frames
```

Omit `--reuse-frames` to rerender every set. Use `--check-only` to replay both proposals and check the finished film. The driver reads the [existing production assets](late.md#rebuilding) and the [new voice recording](art/eight-agent.flac) offline. The original 40-second master stays separate.
