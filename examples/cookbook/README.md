# Fire cookbook

Six small blocks of code to copy into your own program. The [standard library](../../std/std.fire) already has lists of numbers, merge sort and maps with texts as keys (`fire std`); take a block from here for number keys, for speed, or for what is missing there. Each file has a header that lists its functions, limits and costs, then the block, then an example program. They need a Fire version after 0.0.3.12.

| File | What it is | Functions | Cost |
|---|---|---|---|
| [words.fire](words.fire) | Growable array of `u64` | `wordsMake`, `wordsPush`, `wordsPop`, `wordsSet`, `wordsGet`, `wordsLast`, `wordsLen`, `wordsLowerBound` | O(1); `wordsMake` O(n), `wordsLowerBound` O(log n) |
| [sort.fire](sort.fire) | Radix sort for arrays of `u64`, and for pairs by key | `sortWords`, `sortPairs` (stable) | O(n) for every input |
| [map.fire](map.fire) | Hash map from `u64` to `u64` | `mapNew`, `mapSet`, `mapAdd`, `mapRemove`, `mapGet`, `mapHas`, `mapSize`, `mapKey`, `mapValue` | O(1) on average |
| [queue.fire](queue.fire) | Priority queue of pairs, smallest key first | `queueNew`, `queuePush`, `queuePop`, `queueKey`, `queueValue`, `queueSize` | O(log n); reading the first pair O(1) |
| [ordered.fire](ordered.fire) | Map with keys in ascending order: next, previous, nearest key | `ordNew`, `ordSet`, `ordRemove`, `ordGet`, `ordFind`, `ordAtLeast`, `ordAtMost`, `ordNext`, `ordPrev`, `ordKey`, `ordVal`, `ordSize` | O(log n) on average |
| [wide.fire](wide.fire) | 128-bit products, sums, division, powers modulo m, decimal output | `wideMulHigh`, `wideAddHigh`, `wideSubHigh`, `wideLess`, `wideDiv`, `wideDivHigh`, `wideMod`, `wideMulMod`, `widePowMod`, `widePush` | O(1); `widePowMod` up to 128 products |

The hash of `map.fire` and `ordered.fire` is fixed. Someone who chooses the keys can make each call take O(n), so do not use these two for keys from people you do not trust.

## Copy a block

1. Copy everything above the line `-- Example and test`. The blocks do not need each other, and all six fit into one program.
2. For input and output, also copy the part from `-- Input and output` to `-- The example program`. It is the same in all six files, so copy it once.
3. Write your own functions below. A function that calls a loop must be a `partial def`; the header says which functions that concerns.

This program uses two blocks. Save it as `most.fire`:

```fire
-- The ten most frequent numbers of the input, each with its count.
partial def count(v: Bytes, i: u64, m: ByteBuf) : ByteBuf :=
  if i >= byteLen(v) / 8 then m
  else count(v, i + 1, mapAdd(m, numberAt(v, i), 1))

-- The queue gives the smallest key first, so the key is 2^64 - 1 minus the count.
partial def rank(b: Bytes, i: u64, q: ByteBuf) : ByteBuf :=
  if i >= mapSize(b) then q
  else rank(b, i + 1, queuePush(q, Bit.sub(0xffffffffffffffff, mapValue(b, i)), mapKey(b, i)))

partial def show(q: ByteBuf, k: u64, out: ByteBuf) : ByteBuf :=
  let b := byteBufBytes(q);
  if k = 0 || queueSize(b) = 0 then out
  else
    let x := queueValue(b);
    let n := Bit.sub(0xffffffffffffffff, queueKey(b));
    show(queuePop(q), k - 1, print(print(out, x, 32), n, 10))

partial def main() : u64 uses [Io] :=
  let input := readAll(byteBuf(0));
  let v := numbers(byteBufBytes(input), 0, byteBuf(0));
  let m := count(byteBufBytes(v), 0, mapNew());
  let q := rank(byteBufBytes(m), 0, queueNew());
  let out := show(q, 10, byteBuf(0));
  if writeAll(byteBufBytes(out), 0) then 0 else 1
```

Put the parts together, in the root directory of the repository:

```sh
{
  sed '/^-- Example and test/,$d' examples/cookbook/map.fire
  sed '/^-- Example and test/,$d' examples/cookbook/queue.fire
  sed -n '/^-- Input and output/,/^-- The example program/p' examples/cookbook/map.fire
  cat most.fire
} > top.fire
```

```sh
./firec build top.fire -o top
printf '3 1 3 2 1 3\n' | ./top
```

It prints:

```text
3 3
1 2
2 1
```

## Speed

CPU time divided by that of C++ (`g++ -O2`) for the same work: 0.5 is twice as fast as C++, 2 is twice as slow. Measured in December 2026 on x86-64 Linux, on a machine with 4 CPUs that was busy with other work. Single results moved by up to 50 percent, so read them as rough sizes.

| Block, and C++ counterpart | As fast or faster | Slower |
|---|---|---|
| words, `std::vector` | push 1 to 5 million: 0.5; sum with `wordsGet` in a loop over `Bytes`: no slower; lower bound: 0.4 for 1000 elements, 0.3 for 100,000, 0.7 for 1 million | push 1000: 1.9; lower bound for 5 million: 1.3; get and set in a loop that changes the array: 3 to 10; pop: 3 to 4 ns, almost nothing in C++ |
| sort, `std::sort` | random keys: 1.0 for 10, 0.9 for 100, 0.5 for 1000, 0.3 for 100,000, 0.5 for 1 million, 0.7 for 5 million; sorted already: below 0.1 | descending: 5 to 9; keys with a single bit set: 1.1 to 1.5; 49 to 54 random keys: 1.5 to 1.9; groups of 64 keys that lose only one key per byte: 3 |
| sort pairs, `std::stable_sort` | random keys: 0.9 for 10, 1.0 for 100, 0.4 to 0.5 from 1000 on | descending: 1.2 to 1.4; the groups of 64: 3 |
| map, `std::unordered_map` | random keys: insert 0.3, find 0.6, miss 0.4, remove and insert 0.3; visit all: 0.1; add on 65,536 random keys: 1.0 to 1.6 | keys 0, 1, 2, ...: insert 2.2 to 3.0, add 1.7 to 2.8, find 2.5, remove and insert 4 for 1000 keys and 8 for 1 million |
| queue, `std::priority_queue` | 3 million pairs with 16 different keys: 0.8 to 1.0; pop and push at 1 million pairs: 0.85 to 1.1 | push 1 million and drain: 1.3 to 1.5; pop and push at 100,000 pairs: 1.2 to 1.4, at 1000 pairs: 1.0 to 1.4 |
| ordered, `std::map` | insert ascending keys: 0.4 | 1 million random keys, insert, read or remove: 1.2; mixed work on 8192 keys: 1.2; walk with `ordNext`: 3.5 to 6 |
| wide, `unsigned __int128` | none | sum 1.2; `widePush` 1.5; `wideMulHigh` 1.9; `wideDiv` 4.1; `wideMulMod` 1.3 for m = 10^9 + 7, 4 to 5 for large m; `widePowMod` 6.8 |

Keys chosen against the hash: 40,000 of them take 4.0 s to insert into `ordered.fire`, random ones 0.013 s.

`python3 -B bench/check_cookbook.py` compares all six blocks and the program above with Python.
