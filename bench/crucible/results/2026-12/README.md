# Crucible, December 2026

Three models of one family (small, medium, large) wrote the 16 programs in Fire, Rust, Zig and Go: 192 programs. **Fire came last.** Rust and Go programs were right every time, Zig programs all but once, Fire programs 43 times out of 48. Only 22 of the 48 were right at the first try, against 41 to 46 for the others, and the finished programs were slower.

Seed 1709474091, 16 tasks, 3 models.

|  | Fire | Rust | Zig | Go |
|---|---|---|---|---|
| **solved** | 43/48 = 90% [78, 95] | 48/48 = 100% [93, 100] | 47/48 = 98% [89, 100] | 48/48 = 100% [93, 100] |
| **first try** | 22/48 = 46% [33, 60] | 46/48 = 96% [86, 99] | 41/48 = 85% [73, 93] | 46/48 = 96% [86, 99] |
| **escaped** | 5/48 = 10% [5, 22] | 0/48 = 0% [0, 7] | 1/48 = 2% [0, 11] | 0/48 = 0% [0, 7] |
| **caught** | 0/48 = 0% [0, 7] | 0/48 = 0% [0, 7] | 0/48 = 0% [0, 7] | 0/48 = 0% [0, 7] |
| attempts until the examples pass, median (most) | 2 (9) | 1 (2) | 1 (2) | 1 (2) |
| all attempts, median (most) | 5 (18) | 1 (3) | 1 (3) | 1 (2) |

Solved, by model:

|  | Fire | Rust | Zig | Go |
|---|---|---|---|---|
| small | 12/16 = 75% [51, 90] | 16/16 = 100% [81, 100] | 15/16 = 94% [72, 99] | 16/16 = 100% [81, 100] |
| medium | 15/16 = 94% [72, 99] | 16/16 = 100% [81, 100] | 16/16 = 100% [81, 100] | 16/16 = 100% [81, 100] |
| large | 16/16 = 100% [81, 100] | 16/16 = 100% [81, 100] | 16/16 = 100% [81, 100] | 16/16 = 100% [81, 100] |

Not solved:

| model | language | task | what happened |
|---|---|---|---|
| small | Fire | ouroboros-log | too slow: more than 60 s on the large case |
| small | Fire | seam-calendar | too slow: more than 60 s on the large case |
| small | Fire | span-ledger | too slow: more than 60 s on the large case |
| small | Zig | span-ledger | wrong on 5 of 49 hidden cases |
| small | Fire | tail-unpacker | wrong on 24 of 58 hidden cases |
| medium | Fire | leaky-hierarchy | wrong on the large case |

Time on the large case, median of 5 runs. The last column is Fire divided by the fastest other language.

small (median ratio 13.6×):

|  | Fire | Rust | Zig | Go | ratio |
|---|---|---|---|---|---|
| chunk-redactor | 21.6 s | 408 ms | 1.1 s | 1.4 s | 52.8× |
| edge-histogram | 3.2 s | 1.1 s | 841 ms | 767 ms | 4.2× |
| exact-total | 2.6 s | 234 ms | 260 ms | 542 ms | 11.3× |
| leaky-hierarchy | 8.1 s | 204 ms | 191 ms | 413 ms | 42.7× |
| one-slip | 42.0 s | 321 ms | 226 ms | 273 ms | 185.8× |
| ouroboros-log | slow | 456 ms | 539 ms | 604 ms |  |
| photo-finish | 806 ms | 188 ms | 183 ms | 240 ms | 4.4× |
| quarantine-shelf | 6.6 s | 714 ms | 455 ms | 352 ms | 18.8× |
| quota-sift | 711 ms | 246 ms | 232 ms | 296 ms | 3.1× |
| residue-dividends | 4.1 s | 165 ms | 139 ms | 193 ms | 29.2× |
| seam-calendar | slow | 176 ms | 117 ms | 152 ms |  |
| smear-clock | 3.7 s | 483 ms | 460 ms | 441 ms | 8.4× |
| span-ledger | slow | 166 ms | wrong | 383 ms |  |
| tail-unpacker | wrong | 275 ms | 222 ms | 316 ms |  |
| torus-blit | 4.7 s | 844 ms | 309 ms | 368 ms | 15.1× |
| trap-vm | 5.4 s | 479 ms | 448 ms | 706 ms | 12.1× |

medium (median ratio 2.9×):

|  | Fire | Rust | Zig | Go | ratio |
|---|---|---|---|---|---|
| chunk-redactor | 878 ms | 320 ms | 247 ms | 389 ms | 3.6× |
| edge-histogram | 353 ms | 275 ms | 735 ms | 942 ms | 1.3× |
| exact-total | 2.2 s | 244 ms | 294 ms | 398 ms | 9.0× |
| leaky-hierarchy | wrong | 214 ms | 183 ms | 236 ms |  |
| one-slip | 401 ms | 210 ms | 174 ms | 357 ms | 2.3× |
| ouroboros-log | 1.5 s | 549 ms | 484 ms | 627 ms | 3.0× |
| photo-finish | 906 ms | 323 ms | 295 ms | 393 ms | 3.1× |
| quarantine-shelf | 386 ms | 154 ms | 135 ms | 236 ms | 2.9× |
| quota-sift | 579 ms | 264 ms | 284 ms | 247 ms | 2.3× |
| residue-dividends | 884 ms | 115 ms | 100 ms | 182 ms | 8.9× |
| seam-calendar | 407 ms | 165 ms | 183 ms | 180 ms | 2.5× |
| smear-clock | 862 ms | 289 ms | 261 ms | 347 ms | 3.3× |
| span-ledger | 332 ms | 187 ms | 115 ms | 161 ms | 2.9× |
| tail-unpacker | 544 ms | 210 ms | 186 ms | 257 ms | 2.9× |
| torus-blit | 1.1 s | 326 ms | 302 ms | 395 ms | 3.7× |
| trap-vm | 601 ms | 224 ms | 267 ms | 208 ms | 2.9× |

large (median ratio 2.7×):

|  | Fire | Rust | Zig | Go | ratio |
|---|---|---|---|---|---|
| chunk-redactor | 510 ms | 207 ms | 199 ms | 414 ms | 2.6× |
| edge-histogram | 310 ms | 135 ms | 812 ms | 145 ms | 2.3× |
| exact-total | 332 ms | 132 ms | 118 ms | 357 ms | 2.8× |
| leaky-hierarchy | 560 ms | 123 ms | 105 ms | 214 ms | 5.3× |
| one-slip | 398 ms | 142 ms | 180 ms | 274 ms | 2.8× |
| ouroboros-log | 423 ms | 376 ms | 385 ms | 550 ms | 1.1× |
| photo-finish | 493 ms | 236 ms | 119 ms | 149 ms | 4.1× |
| quarantine-shelf | 422 ms | 149 ms | 154 ms | 237 ms | 2.8× |
| quota-sift | 328 ms | 189 ms | 119 ms | 209 ms | 2.8× |
| residue-dividends | 568 ms | 106 ms | 113 ms | 164 ms | 5.4× |
| seam-calendar | 190 ms | 118 ms | 118 ms | 107 ms | 1.8× |
| smear-clock | 939 ms | 310 ms | 303 ms | 312 ms | 3.1× |
| span-ledger | 290 ms | 131 ms | 107 ms | 161 ms | 2.7× |
| tail-unpacker | 244 ms | 189 ms | 194 ms | 268 ms | 1.3× |
| torus-blit | 523 ms | 228 ms | 295 ms | 293 ms | 2.3× |
| trap-vm | 240 ms | 221 ms | 238 ms | 197 ms | 1.2× |

## What went wrong in Fire

All five programs are wrong or slow by themselves. The contest compiler, the same compiler without its loop optimizer (`--reference`) and the later, corrected compiler give the same output for each, so no compiler fault is involved.

- Three are too slow on the large case, all by the small model: `ouroboros-log`, `seam-calendar`, `span-ledger`.
- `tail-unpacker` (small) is wrong on 24 hidden cases, `leaky-hierarchy` (medium) on the large case. Both passed the examples.

What the compiler and the examples stopped before that, from the attempt logs: wrong output on an example (26 times), a function used above its definition (about 14), a value moved in only one branch (about 14), "partial function not allowed here" (11), and borrowing or moving a `ByteBuf` in the wrong order (about 10). Most of the rest were bounds that Fire could not prove. Fire has no standard library, so the programs also contain their own hash tables, sorting and number formatting.

A proof covers the contract that was written, not the specification. None of the five programs states the violated property as a contract.

## How it was run

- The compiler was frozen at commit `c8225fe` before the first model started. Each contestant had 8 tasks, so there were 24 runs.
- Contestants had the specification, the documentation that comes with each toolchain, and `attempt.py`. The hidden cases come from a seed drawn after all programs were finished and their checksums taken.
- The transcripts were searched for reads of the references, generators, mutants, the repository and the network. There were none. Smaller breaches, all still counted: one small Fire run listed the compiler's folder; three runs (small Zig, twice; medium Fire) printed the source of `attempt.py`; some used Python, Perl or awk to edit text.
- All contestants, in every language, were shown this repository's `AGENTS.md` by the tool they ran in.
- The large model also used `attempt.py` for stress tests of its own, so for that model the number of all attempts says little. The number of attempts until the examples pass is the better figure.
- Grading had two of the four CPUs. Compiler builds were running on the other two. Times are medians of five and are good for factors, not for percents.
- "First try" grades the first program sent to `attempt.py`, with the same seed.

## Files

`small.json`, `medium.json` and `large.json` are the output of `grade.py`, `first/` holds the same for the first attempts, and `attempts.json` says for each attempt whether the examples passed. `programs.tar.xz` holds all 384 programs (`final/` and `first/`). The tables above come from:

```sh
python3 bench/crucible/report.py bench/crucible/results/2026-12
```
