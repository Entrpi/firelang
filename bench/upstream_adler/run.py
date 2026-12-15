"""Run Zig std.hash's iterative Adler-32 workload with a shared driver on Apple silicon."""
import argparse
import datetime
import hashlib
import itertools
import json
import platform
import random
import re
import statistics
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = Path("bench/upstream_adler")
BUILD = Path(".fire-build/adler")
FIREC = Path(".fire-build/firec")
IDS = {"f": "fire", "z": "zig_fast", "s": "zig_safe", "r": "rust"}
ZIG_FLAGS = ["-fllvm", "-mcpu=native"]
FIXTURE = 0x99C7E300  # Official 128 MiB, seed 0, iterative-only, Zig 0.17.0.
UPSTREAM = {
    "hash/benchmark.zig": "5366a10d74d2675434cba892bc579b43cdc1835128e09aa518adf1af2212d538",
    "hash/Adler32.zig": "4d91d75490da56d2c3313b335d7a904c1a05bf3eafe79c5be0e074c59e545a94",
}


def read(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def sha(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def build():
    (ROOT / BUILD).mkdir(parents=True, exist_ok=True)
    if not (ROOT / FIREC).is_file():
        subprocess.run(["/bin/sh", "bootstrap/build.sh", "--seed"], cwd=ROOT, check=True)
    commands = {}

    def compile_one(label, *args, **kwargs):
        commands[label] = list(map(str, args))
        subprocess.run(args, cwd=ROOT, check=True, **kwargs)

    with (ROOT / SRC / "adler.fire").open("rb") as source, (ROOT / BUILD / "fire.o").open("wb") as obj:
        compile_one("fire", FIREC, "--system", "fire_adler", stdin=source, stdout=obj)
    for mode in ("fast", "safe"):
        compile_one(f"zig_{mode}", "zig", "build-obj", "-O", mode, *ZIG_FLAGS, SRC / "stock.zig",
                    f"-femit-bin={BUILD}/{mode}.o")
    compile_one("rust", "rustc", "--crate-type", "lib", "--emit=obj", "-C", "opt-level=3",
                "-C", "target-cpu=native", "-C", "panic=abort", "-o", BUILD / "rust.o", SRC / "adler.rs")
    compile_one("driver", "zig", "build-exe", "-O", "fast", *ZIG_FLAGS, "-lc", "-lz", SRC / "driver.zig",
                *(BUILD / f"{name}.o" for name in ("fast", "safe", "fire", "rust")),
                f"-femit-bin={BUILD}/driver")
    return commands


def schedule(rounds, warmups):
    # With 24 measured rounds, each implementation runs in each position six times.
    orders = ["".join(p) for p in itertools.permutations(IDS)]
    random.Random(0).shuffle(orders)
    return ["fzsr"] * warmups + list(itertools.islice(itertools.cycle(orders), rounds))


def measure(args):
    orders = schedule(args.rounds, args.warmups)
    sequence = "".join(orders)
    rows = read(BUILD / "driver", str(args.mib), sequence).splitlines()
    results = {name: {"samples_ms": [], "warmups_ms": []} for name in IDS.values()}
    if len(rows) != len(sequence):
        raise RuntimeError("incomplete driver output")
    checksums = set()
    for i, line in enumerate(rows):
        key, checksum, elapsed = line.split()
        if key != sequence[i] or int(elapsed) <= 0:
            raise RuntimeError("invalid sample")
        checksums.add(int(checksum))
        group = "warmups_ms" if i < args.warmups * len(IDS) else "samples_ms"
        results[IDS[key]][group].append(int(elapsed) / 1e6)
    if len(checksums) != 1 or (args.mib == 128 and checksums != {FIXTURE}):
        raise RuntimeError(f"fixture mismatch: {checksums}")
    for info in results.values():
        info["median_ms"] = statistics.median(info["samples_ms"])
        info["median_mib_s"] = args.mib * 1000 / info["median_ms"]
    return {
        "order_key": IDS, "order_with_warmups": orders,
        "correctness": {
            "checksum": f"0x{checksums.pop():08x}", "zlib_all_samples_matched": True,
            "upstream_128_mib_checksum": f"0x{FIXTURE:08x}", "upstream_fixture_checked": args.mib == 128,
            "edge_cases_per_implementation": 80,
        },
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=24)
    parser.add_argument("--warmups", type=int, default=3)
    parser.add_argument("--mib", type=int, default=128, help="Use smaller inputs only for smoke runs")
    args = parser.parse_args()
    if not (1 <= args.mib <= 128 and args.rounds > 0 and args.warmups >= 0):
        parser.error("expected 1–128 MiB, positive rounds, nonnegative warmups")
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("Fire's native --system object requires Apple silicon")
    zig_env = read("zig", "env")
    std = Path(re.search(r'\.std_dir = "([^"]+)"', zig_env).group(1))
    if read("zig", "version") != "0.17.0" or any(sha(std / name) != digest for name, digest in UPSTREAM.items()):
        parser.error("expected the Zig 0.17.0 std.hash benchmark and Adler32 implementation")
    commands = build()
    report = {
        "workload": "Zig std.hash Adler32 iterative via shared driver",
        "seed": 0, "mib": args.mib, "update_bytes": 65536, "updates": args.mib * 16,
        "rounds": args.rounds, "warmups": args.warmups,
        "machine": {"cpu": read("sysctl", "-n", "machdep.cpu.brand_string"), "macos": platform.mac_ver()[0]},
        "versions": {"zig": read("zig", "version"), "rust": read("rustc", "--version"), "fire": read("./fire", "--version")},
        "commands": commands, "firec_sha256": sha(FIREC),
        "source_sha256": {str(SRC / path): sha(SRC / path)
                          for path in ("driver.zig", "stock.zig", "adler.fire", "adler.rs", "run.py")},
        "zig_std_sha256": {**UPSTREAM, **{p: sha(std / p) for p in ("Random.zig", "Random/Xoshiro256.zig")}},
        "notes": [
            "Elapsed streaming time only. Allocation, random generation, validation and output excluded.",
            "Fire uses a four-lane implementation and trusted --system pointer reads.",
            "Zig uses the stock std.hash.Adler32 update in both modes.",
            "Rust is a local scalar recurrence for this workload, not an upstream Rust benchmark.",
        ],
        "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    report.update(measure(args))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(report["correctness"]["checksum"], " ".join(
        f"{name}={res['median_ms']:.3f}ms" for name, res in report["results"].items()))


if __name__ == "__main__":
    main()
