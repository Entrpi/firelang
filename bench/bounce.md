# Bounce

Run from the repository root with the native Fire toolchain:

```sh
./fire run bench/bounce.fire    # bounce() = 1331
python3 -B bench/bounce.py      # check every result and measure nine rounds
```

On Windows use `firec.cmd run bench/bounce.fire` and `py -3 bench/bounce.py`.
The timer builds once in release mode, warms up one batch, then times nine
processes with 2,000 complete runs each. Each run restarts the random generator.
Every result must be 1,331 and every batch checksum 2,662,000. The median wall
time per run includes an amortized process launch, checksum and output; it
excludes compilation and the warm-up. The simulation and batch loop are Fire;
Python launches the executable, checks its output and reads the wall clock.

## What matches the reference

This adapts [Are We Fast Yet? Bounce](https://github.com/smarr/are-we-fast-yet/blob/master/benchmarks/JavaScript/bounce.js)
and its [SOM random generator](https://github.com/smarr/are-we-fast-yet/blob/master/benchmarks/JavaScript/som.js).
It starts at seed 74,755, takes four draws per ball in x, y, vx, vy order and
performs all 100 × 50 updates. A ball bounces only after *crossing* a wall.
Each crossed axis clamps to the wall and reverses velocity. A corner counts
once even when both axes cross in the same step.

Fire currently restricts owned buffers to total definitions. Instead of an
array of objects, `simulate` keeps one ball in scalar arguments and finishes
its 50 steps before drawing the next. The balls never interact and motion
uses no random draws. This preserves the trajectories and count, not the
reference's allocation or memory-access pattern. It's not a timing comparison
with JavaScript or a run of the full upstream harness.

Velocities use a +150 bias so all arithmetic stays in `u64`. Fire checks
position and velocity ranges at recursive calls, checks the remaining hit
budget and proves that reflection points inward. `simulate` is partial:
termination and the specific result 1,331 are not proved by these contracts.

## Upstream notice

This code is derived from the SOM benchmarks, see [AUTHORS.md](https://github.com/smarr/are-we-fast-yet/blob/master/AUTHORS.md).

Copyright (c) 2015-2016 Stefan Marr <git@stefan-marr.de>

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the 'Software'), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED 'AS IS', WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
