"""Opt-in local profiling for fixed, source-ordered checked Fire maps."""
import os
from pathlib import Path
import re
import shutil
from statistics import median
import subprocess
import sys
from time import perf_counter_ns


TRACE = re.compile(rb'^(?:map|pairs): .* used=(scalar|neon|metal) ns=(\d+)$', re.M)


def run(exe, mode='auto', trace=False, expected=None):
    env = dict(os.environ, FIRE_BACKEND=mode)
    env.pop('FIRE_TRACE', None)
    if trace:
        env['FIRE_TRACE'] = '1'
    start = perf_counter_ns()
    result = subprocess.run([exe], cwd=exe.parent, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=30, check=True)
    elapsed = perf_counter_ns() - start
    if expected is not None and result.stdout != expected:
        raise SystemExit(f'firec tune: {mode} output differs from scalar; refusing build')
    samples = [(name[:1].decode(), int(ns)) for name, ns in TRACE.findall(result.stderr)]
    return elapsed, result.stdout, samples


def measure(candidates, expected, rounds):
    # Rotate untraced fresh processes, including startup, I/O, reductions and GPU setup.
    names = list(candidates)
    times = {name: [] for name in names}
    for r in range(rounds):
        k = r % len(names)
        for name in names[k:] + names[:k]:
            wall, _, _ = run(candidates[name][1], expected=expected)
            times[name].append(wall / 1e6)
    return {name: median(values) for name, values in times.items()}


def tune(folder, out, obj, args, evolution=None):
    archive = folder / 'pipelines.metallib'
    machine = b''.join(subprocess.check_output(['/usr/sbin/sysctl', '-n', key]).rstrip(b'\n') + b'\0'
                       for key in ('hw.model', 'machdep.cpu.brand_string', 'kern.osversion'))

    def link(name, plan, use_archive=False, source=obj):
        exe = folder / name
        profile = folder / 'plan'
        profile.write_bytes(plan)
        command = ['/usr/bin/ld', *args, '-sectcreate', '__TEXT', '__fire_plan', profile]
        command[command.index('-o') + 1] = exe
        command[command.index(str(obj))] = source
        if use_archive and archive.is_file():
            command.extend(['-sectcreate', '__TEXT', '__fire_archive', archive])
        subprocess.run(command, check=True)
        return exe

    # Only this disposable probe can write the archive, in its private cwd.
    recorder = link('record', b'!')
    _, expected, maps = run(recorder, 'scalar', trace=True)
    if not maps:
        raise SystemExit('firec tune: no map evaluations')
    reference = None
    if evolution:
        plain = obj.with_name('reference.o')
        if plain.read_bytes() != obj.read_bytes():
            reference = link('reference', machine + b's' * len(maps), source=plain)
            run(reference, 'scalar', expected=expected)
    _, _, gpu = run(recorder, 'metal', True, expected)
    modes = ['scalar', 'neon']
    if any(used == 'm' for used, _ in gpu):
        modes.append('metal')
    probe = link('probe', machine, use_archive=True)
    samples = {mode: [] for mode in modes}
    for r in range(3):
        for mode in modes[r:] + modes[:r]:
            _, _, trace = run(probe, mode, True, expected)
            if len(trace) != len(maps):
                raise SystemExit('firec tune: inconsistent map trace')
            samples[mode].append(trace)

    # CPU-only and mixed proposals use per-map medians. Keep whole-GPU and
    # heuristic candidates too: a slow first call may enable cheap later ones.
    def fastest(choices):
        def cost(mode):
            return median(row[i][1] for row in samples[mode])
        plan = ''
        for i in range(len(maps)):
            best = min(choices, key=cost)
            plan += samples[best][0][i][0]
        return plan

    _, _, standard = run(out, trace=True, expected=expected)
    baseline = ''.join(used for used, _ in standard)
    if len(baseline) != len(maps):
        raise SystemExit('firec tune: inconsistent automatic trace')
    proposals = {'cpu': fastest(['scalar', 'neon'])}
    if 'metal' in modes:
        proposals.update(mixed=fastest(['scalar', 'neon', 'metal']), metal=fastest(['metal']))
    candidates = {'auto': (baseline, out)}
    seen = set() if 'm' in baseline and archive.is_file() else {baseline}

    def admit(name, plan):
        if plan in seen:
            return False
        seen.add(plan)
        exe = link(name, machine + plan.encode(), use_archive='m' in plan)
        _, _, actual = run(exe, trace=True, expected=expected)
        if ''.join(used for used, _ in actual) != plan:
            return False
        candidates[name] = (plan, exe)
        return True

    for name, plan in proposals.items():
        admit(name, plan)
    times = measure(candidates, expected, 5)
    winner = min(times, key=times.get)
    if times[winner] > 0.97 * times['auto']:
        winner = 'auto'
    for name, (plan, _) in candidates.items():
        print(f'  {name:5} {times[name]:8.2f} ms  '
              f'scalar={plan.count("s")} neon={plan.count("n")} metal={plan.count("m")}')
    print(f'firec tune: selected {winner} (median of 5 launches, scalar output checked)', flush=True)
    if evolution:
        # Mutate only to backends that actually executed this exact map.
        choices = [sorted({row[i][0] for rows in samples.values() for row in rows})
                   for i in range(len(maps))]

        def race(names, rounds):
            return measure({n: candidates[n] for n in names}, expected, rounds)

        winner = evolution.search(obj, machine, choices, candidates, times, winner, admit, race)
        if reference is not None:
            candidates['source'] = ('s' * len(maps), reference)
            final = race(['source', winner], 6)
            print(f"  source {final['source']:.2f} ms vs {winner} {final[winner]:.2f} ms "
                  "(median of 6 launches, identical output)")
            if final[winner] > 0.97 * final['source']:
                winner = 'source'
            print(f'firec evolve: kept {winner} after source comparison')
    if winner != 'auto':
        # Use a fresh inode for new signed code, not the just-executed probe.
        # `out` is the driver's private staging path, not the user's destination.
        out.unlink()
        shutil.copy(candidates[winner][1], out)


if __name__ == '__main__':
    try:
        evolution = None
        if sys.argv[1] == 'evolve':
            # -I omits the script directory. Only load the trusted sibling module.
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import evolution
        tune(Path(sys.argv[2]).resolve(), Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[5:], evolution)
    except (OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(f'firec {sys.argv[1]}: {exc}') from exc
