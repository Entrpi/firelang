# Independent ARM64 measurements, 17 December 2026

Drake Stapleton with OpenAI Codex. This report records one experiment comparing pinned builds with specialized seeded Omega kernels. The CLI implementations assume the measured schemas and flags. Results include startup and stdout handling. Wins use lower medians without a significance threshold. Small differences can be noise.

[Full report and data](https://github.com/drakestapleton/firelang/tree/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data) · [Artifact checksums](https://github.com/drakestapleton/firelang/blob/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/SHA256SUMS) · [All earlier comparisons](https://github.com/drakestapleton/firelang/tree/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/earlier)

## Fire CLI on Apple M2

[Fire revision](https://github.com/justrach/firelang/tree/4cfa3d226ccb5cf6ba1b34fddf81450036ef68da) on macOS 26.6.2. Fire was faster on eight operations and Omega on 13. **The Mac was heavily loaded** with 0.73% idle CPU at the start. These timings show observed variation and should not be used as a stable ranking. The two 1 GB pipes were particularly noisy.

The tools_blood oracle substituted Omega for the second competitor with Fire's arguments, retained the independent references and checked normalized stdout. Three warmups preceded all six measured execution orders. The scale_tools tests had two warmups and six rotating measurements. Sorting and separator normalization follow the harness. No Metal binary was run on macOS.

[Raw core samples](https://github.com/drakestapleton/firelang/blob/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/mac/core.json) · [Scale samples](https://github.com/drakestapleton/firelang/blob/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/mac/scale.log) · [Host snapshot](https://github.com/drakestapleton/firelang/blob/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/mac/mac-before)

| Operation | Fire ms | Omega ms | Omega outcome |
|---|---:|---:|---|
| Count matching lines in 262,144 lines | 26.6308125 | 37.5219165 | loss |
| List 1,200 matching files | 26.1322500 | 24.1088335 | win |
| Sum logical sizes of 1,200 files | 35.6763535 | 34.7819585 | win |
| Extract 12,000 JSON strings | 26.1366460 | 44.4699375 | loss |
| Sum a column of 200,000 rows | 44.1380210 | 38.4987915 | win |
| Print literal matches in 2,530 files | 856.5590000 | 380.5531870 | win |
| List matching paths in 2,530 files | 465.1423955 | 219.3071455 | win |
| Count matches per file in 2,530 files | 845.6449375 | 350.9171250 | win |
| Count matching lines in 4,194,304 lines | 66.1322920 | 82.6735830 | loss |
| Find 2,000 JPGs in 12,000 files | 58.8481665 | 58.8294165 | win |
| Sum logical sizes of 12,000 files | 48.6124165 | 41.4006255 | win |
| Extract 20,000 nested names from one array | 68.4566455 | 50.0579585 | win |
| Print first field of 1,000,000 rows | 211.2526460 | 230.3630205 | loss |
| Sum third field of 1,000,000 rows | 73.3358955 | 41.6268965 | win |
| Search 100 MB | 54.5907500 | 37.2309165 | win |
| Sum 100 MB | 466.8590415 | 76.0218335 | win |
| Search 1 GB pipe | 7380.6015205 | 11755.1772910 | loss |
| Sum 1 GB pipe | 28451.6462085 | 34637.6900625 | loss |
| List 100000 files | 390.3219165 | 557.0743545 | loss |
| Sum sizes 100000 files | 358.3098955 | 380.8305000 | loss |
| Extract 49931 JSON names | 66.8622915 | 64.6174165 | win |

## Shared Linux results

The five overlapping field workloads ran separately on one DGX Spark CPU with stdin for all contestants. Fire fawk used an errno symbol adaptation. The native executables ran in rotating order with two warmups and six timed rounds, followed by byte comparison against the reference. Omega was faster in all five. It verified repeated input byte for byte before reusing projected output. This helps on periodic fixtures and may not generalize.

[Fire medians](https://github.com/drakestapleton/firelang/blob/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/fields/fire.tsv) · [Metal medians](https://github.com/drakestapleton/firelang/blob/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/fields/metal.tsv) · [Raw field trials](https://github.com/drakestapleton/firelang/blob/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/fields/trials.tsv)

The [matched programs](https://github.com/drakestapleton/firelang/blob/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/index/index2/index.tsv) ran on CPU 19 with 160 inputs per process and fresh output checks. Each task used two sessions with a warmup and four timed blocks per session. Randomized order was followed by its reverse. Each score averages the two session medians. Fire was faster than Omega on **pairs and partition**. Omega was faster than Fire on the other 94 and faster than Metal on 96. The median peak RSS comparison favored Omega over Fire and tied Metal on every program.

In a [separate tuning experiment](https://github.com/drakestapleton/firelang/blob/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/index/index4/index.tsv) and its [repeat](https://github.com/drakestapleton/firelang/blob/288eeccf84b35abd50a1f3a77f187ce039aa762f/bench/omega-arm64-data/index/confirm/index.tsv), Omega was faster than both peers on all 96 programs. Two unrolled loops change control flow, so **these results are outside the strict matched design**. All runs used a shared host. The archive includes every measured block, prior versions and the output digests. It supports rescoring, with no claim of a fully reproducible compiler release or an official leaderboard result.
