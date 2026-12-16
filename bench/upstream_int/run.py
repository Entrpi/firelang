"""Rebuild and compare native integer kernels on two Rust core workloads."""
import argparse
import hashlib
import json
import math
import platform
import random
import statistics
import struct
import subprocess as sp
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILD = ROOT / ".fire-build" / "upstream-int"
FIREC = ROOT / ".fire-build" / "firec"
REVISION = "e408947bfd200af42db322daf0fadfe7e26d3bd1"
BASE = f"https://github.com/rust-lang/rust/blob/{REVISION}/library/coretests/benches/num"
TASKS = {
    "u64_log10_predictable": f"{BASE}/int_log/mod.rs#L4-L57",
    "u64_sqrt_predictable": f"{BASE}/int_sqrt/mod.rs#L6-L67",
}
NAMES = ("Fire", "Rust", "Zig ReleaseFast", "Zig ReleaseSafe")
FLAGS = ["--edition=2021", "-Copt-level=3", "-Ctarget-cpu=native", "-Cpanic=abort"]


def text(*args):
    return sp.check_output(args, cwd=ROOT, text=True).strip()


def export_fire(path, symbol, helper_count, dest):
    """Repoint _main to the #eval target. No instruction edits or system profile."""
    text("./fire", "check", path)
    obj = bytearray(sp.check_output([FIREC], input=path.read_bytes(), cwd=ROOT, timeout=30))
    if obj[104:110] != b"__text" or struct.unpack_from("<I", obj, 208)[0] != 2:
        raise ValueError("Unsupported Fire Mach-O layout")
    size, offset, _, reloc, count = struct.unpack_from("<QIIII", obj, 144)
    original = obj[offset:offset + size]
    syms, nsyms, strings, _ = struct.unpack_from("<4I", obj, 216)
    for where in range(syms, syms + 16 * nsyms, 16):
        index, kind, sect, _, main = struct.unpack_from("<IBBHQ", obj, where)
        name = strings + index
        if kind == 15 and sect == 1 and obj[name:name + 6] == b"_main\0":
            break
    else:
        raise ValueError("Missing _main")
    # Current bootstrap emits helpers, benchmark, #eval, main in source order.
    words = [w for w, in struct.iter_unpack("<I", original[:main])]
    ends = [4 * (i + 1) for i, w in enumerate(words) if w == 0xd65f03c0]
    if len(ends) != helper_count + 2 or ends[-1] != main:
        raise ValueError("Unsupported function layout")
    entry = ([0] + ends)[helper_count]
    evaluate = ends[-2]
    targets = [4 * (i + (w & 0x03ffffff) - 0x04000000)
               for i, w in enumerate(words) if i * 4 >= evaluate and w >> 25 == 75]
    if targets != [entry] or any(struct.unpack_from("<I", obj, reloc + 8*i)[0] < evaluate
                                  for i in range(count)):
        raise ValueError("Unexpected #eval or kernel relocation")
    obj[name:name + 5] = ("_" + symbol).encode()
    struct.pack_into("<Q", obj, where + 8, entry)
    if original != obj[offset:offset + size]:
        raise ValueError("Changed machine code")
    dest.write_bytes(obj)


def mixed_objects(directory):
    # Keep validating that a literal source edit took place. These are
    # ordinary checked compilations, not aliases of the original symbols.
    objects = []
    for stem, symbol, before, after in [
        ('ilog10', 'mlog', 'x < 10 then', 'x <= 9 then'),
        ('ilog10', 'blog', 'x < 10 then', '10 > x then'),
        ('isqrt', 'msqt', 'q + y', 'y + q'),
        ('isqrt', 'bsqt', 'x < 2 then', 'x <= 1 then'),
    ]:
        source = (HERE / (stem + '.fire')).read_text()
        if source.count(before) != 1:
            raise ValueError(f'Update equivalent variant {symbol}')
        path = directory / (symbol + '.fire')
        path.write_text(source.replace(before, after))
        obj = path.with_suffix('.o')
        export_fire(path, symbol, int(stem == 'isqrt'), obj)
        objects.append(obj)
    for lang, standard in [('c', 'c11'), ('c++', 'c++20')]:
        obj = directory / (lang + '.o')
        text('xcrun', 'clang', '-x', lang, '-std=' + standard, '-O3', '-mcpu=native',
             '-fno-math-errno', '-c', HERE / 'controls.c', '-o', obj)
        objects.append(obj)
    swift = directory / 'swift.o'
    text('xcrun', 'swiftc', '-O', '-parse-as-library', '-emit-object', HERE / 'controls.swift', '-o', swift)
    return [*objects, swift]


def build(directory, mixed=False):
    objs = [directory / f"{s}.o" for s in ["flog", "fsqt", "rust", "fast", "safe"]]
    export_fire(HERE / "ilog10.fire", "flog", 0, objs[0])
    export_fire(HERE / "isqrt.fire", "fsqt", 1, objs[1])
    text("rustc", *FLAGS, "--crate-type=lib", "--emit=obj", HERE / "kernels.rs", "-o", objs[2])
    safe = directory / "safe.zig"
    zig = HERE / "kernels.zig"
    safe.write_text(zig.read_text().replace("fn zlog", "fn slog").replace("fn zsqt", "fn ssqt"))
    for source, mode, obj in [(zig, "ReleaseFast", objs[3]), (safe, "ReleaseSafe", objs[4])]:
        text("zig", "build-obj", source, "-O", mode, "-mcpu=native", "-fllvm", f"-femit-bin={obj}")
    driver = directory / "bench"
    flags = []
    if mixed:
        objs.extend(mixed_objects(directory))
        flags = ['--cfg', 'mixed', '-L', 'native=/usr/lib/swift', '-l', 'swiftCore']
    text("rustc", *FLAGS, *flags, HERE / "harness.rs", *(f"-Clink-arg={o}" for o in objs), "-o", driver)
    return driver


def oracle(x):
    return len(str(x)) - 1, math.isqrt(x)


def inputs():
    cases = [i << shift for shift in range(0, 64, 8) for i in range(1, 101)]
    expected = [sum(column) for column in zip(*map(oracle, cases))]
    if expected != [7594, 192260759478]:
        raise ValueError("Unexpected workload")
    rng = random.Random(42)
    extra = {rng.getrandbits(64) for _ in range(8192)}
    boundaries = [10**n for n in range(20)] + [2**n for n in range(65)]
    boundaries += [rng.getrandbits(32)**2 for _ in range(1024)] + [(2**32 - 1)**2]
    extra.update(x + d for x in boundaries for d in (-1, 0, 1) if 0 <= x + d < 2**64)
    rows = ["{} {} {}\n".format(x, *oracle(x)) for x in cases + sorted(extra)]
    return "".join(rows), expected, len(rows)


def run(args):
    tasks, names = TASKS, NAMES
    if args.mixed:
        rng = random.Random(42)
        cases = [max(1, rng.getrandbits(rng.randrange(1, 65))) for _ in range(65536)]
        vectors = ''.join('{} {} {}\n'.format(x, *oracle(x)) for x in cases)
        sums = [sum(column) for column in zip(*map(oracle, cases))]
        n = width = len(cases)
        tasks = {'u64_log10_mixed': None, 'u64_sqrt_mixed': None}
        names += ('Fire variant A', 'Fire variant B', 'C', 'C++', 'Swift')
    else:
        vectors, sums, n = inputs()
        width = 800
    calls = width * args.repeats
    BUILD.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as path:
        driver = build(Path(path), args.mixed)
        command = [driver, str(args.warmups), str(args.rounds), str(args.repeats)]
        data = sp.check_output(command, input=vectors, text=True, timeout=300)
    samples = {task: {name: [] for name in names} for task in tasks}
    for row in data.splitlines():
        r, task, variant, elapsed, result = map(int, row.split())
        times = samples[list(tasks)[task]][names[variant]]
        if len(times) != r or elapsed <= 0 or result != sums[task] * args.repeats:
            raise ValueError(f"Invalid timing or checksum {row}")
        times.append(elapsed)
    for variants in samples.values():
        for name, times in variants.items():
            if len(times) != args.warmups + args.rounds:
                raise ValueError("Incomplete timing")
            costs = [t / calls for t in times[args.warmups:]]
            variants[name] = dict(warmup_ns=times[:args.warmups], samples_ns=times[args.warmups:],
                                  samples_ns_per_call=costs, median_ns_per_call=statistics.median(costs))
        fire = variants["Fire"]["median_ns_per_call"]
        for item in variants.values():
            item["median_time_divided_by_fire"] = item["median_ns_per_call"] / fire
    return dict(
        benchmarks=samples, upstream={} if args.mixed else TASKS, sums_per_pass=dict(zip(tasks, sums)),
        inputs=('65536 nonzero words, random bit lengths 1..64, seed 42' if args.mixed else
                'i << shift for shift in range(0, 64, 8) for i in range(1, 101)'),
        comparisons_per_variant=dict(log10=n if args.mixed else n-1, sqrt=n), smoke=args.smoke,
        rounds=args.rounds, warmups=args.warmups, repeats=args.repeats, calls_per_sample=calls,
        cpu=text("sysctl", "-n", "machdep.cpu.brand_string"), platform=platform.platform(),
        fire=text("./fire", "--version"), rust=text("rustc", "-vV"), zig=text("zig", "version"),
        compiler_sha256=hashlib.sha256(FIREC.read_bytes()).hexdigest(),
        source_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in HERE.iterdir() if p.suffix in (".rs", ".zig", ".fire", ".py", ".swift", ".c")},
        extra_compilers=({'clang': text('xcrun', 'clang', '--version').splitlines()[0],
                          'swift': text('xcrun', 'swiftc', '--version').splitlines()[0]} if args.mixed else {}),
        flags={"Rust": FLAGS, "Zig": "-O ReleaseFast or ReleaseSafe -mcpu=native -fllvm",
               "Fire": "./fire check, ordinary native firec, symbol-only benchmark export"},
        scope=('Mixed magnitudes. ' if args.mixed else 'Adapted Rust core inputs. ') +
              "Different algorithms, common indirect-call harness, "
              "rotated order, includes call, black_box and checksum costs. No general language ranking.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--warmups", type=int, default=4)
    parser.add_argument("--repeats", type=int)
    parser.add_argument('--mixed', action='store_true', help='mixed magnitudes, Fire variants and additional native controls')
    parser.add_argument("--smoke", action="store_true")
    options = parser.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("Fire symbol export needs native arm64 macOS")
    if options.repeats is None:
        options.repeats = 48 if options.mixed else 4000
    if options.smoke:
        options.warmups, options.rounds, options.repeats = 1, 1, 3
    if options.rounds < 1 or options.warmups < 0 or not 1 <= options.repeats <= (65535 if options.mixed else 1000000):
        parser.error('Require rounds > 0, warmups >= 0 and 1..1,000,000 repeats (1..65,535 mixed)')
    report = run(options)
    options.out.write_text(json.dumps(report, indent=2) + "\n")
    print(options.out)
