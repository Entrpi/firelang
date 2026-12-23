# Fire in one page

A program reads its input, computes and writes text:

```fire
-- Sum the numbers on standard input and count the lines.
partial def lines(s: Bytes, i: u64, n: u64) : u64 :=
  if i >= len(s) then n else lines(s, lineEnd(s, i) + 1, n +% 1)

partial def total(xs: Bytes, i: u64, t: u64) : u64 :=
  if i >= count(xs) then t else total(xs, i + 1, t +% item(xs, i))

def main() : u64 uses [Io] :=
  let s := readStdin();
  let b := append(byteBuf(0), "sum ");
  let b := pushNumber(b, total(numbers(s), 0, 0));
  let b := pushNumber(append(b, ", lines "), lines(s, 0, 0));
  print(push(b, '\n'))
```

- A function is **one expression**: `let x := e; rest`, `print(s); rest`, or `if c then a else b`. There is no
  `return`, no `for`, no `while`, no assignment, no `;` at the end. A `let` may use a name again. Comments start with
  `--`. The order of definitions is free.
- A **loop** is a `partial def` that calls itself as its last step; what changes is a parameter. It uses no stack.
  All other functions are a plain `def`. Functions cannot call each other in a circle: take one loop with a parameter
  for the state. Theorems can use every `def` that calls no loop.
- **Types**: `u64` for all numbers and bytes, `bool`, `Bytes` (text to read), `ByteBuf` (a buffer that grows; also for
  lists of numbers and for maps), `Buffer` (array of numbers), `nat`. No structs, tuples, floats or generics: use up
  to 8 parameters. `'a'` is a number, `"abc"` is `Bytes`. Escapes: `\n \t \r \0 \\ \" \'`.
- **Proofs**: before it builds, Fire proves that no sum, difference or product overflows, no index is outside and no
  divisor is 0. Give it the reason: `if i < len(s) then s[i] else 0`, or `requires i < len(s)` at the function.
  Or avoid the question: `+% -% *%` wrap at 2^64, `at(s, i)` and `item(xs, i)` are 0 outside. So count and add up
  with `n +% 1`, and keep `i + 1` for places behind `i < len(s)`.
- **Operators**: `+ - * / %`, `+% -% *%`, `& | ^ << >>`, `= != < <= > >=`, `&& || !`. A negative number is `0 -% x`; the
  library calls that signed.
- **Buffers move**: `push(b, x)` takes `b` and returns the longer one: `let b := push(b, x);`. A function that only reads
  takes `Bytes`; you can pass it a `ByteBuf`, and keep it.
- **Parts**: `s[i..j]` is a part of a text, without a copy. For any `i` and `j`, cut it to what is there:
  `let j := min(j, len(s)); let t := s[min(i, j)..j];`. It cannot be returned: return `i` and `j`, or
  `append(byteBuf(0), t)`. To stay inside one line, make it a text: `let e := lineEnd(s, i); let line := s[i..e];`
  after `if i >= len(s) then ... else`, then `find(line, 0, ',')`, and go on at `e + 1`.
- **Input and output** need `uses [Io]` at the function and all its callers. The result of `main` is the exit status.
- **Errors**: `def f(x: u64) : u64 throws [Empty, Bad(u64)] := if x = 0 then throw Empty else ... throw Bad(x) ...`.
  The caller handles them, `let n := try f(x) catch Bad(k) then k catch _ then 0;`, leaves the function,
  `catch Empty then return 1;`, or declares the same `throws` and hands them on: `let n := try f(x);`.
- **Files, arguments, threads**: `let f := try openFile("a.txt") catch _ then return eprint("no a.txt\n");` and
  `readAll(f, byteBuf(0))`. With `uses [Cli, Io]`: `if 1 < Cli.argc() then let name := Cli.arg(1); ... else ...`.
  `parRows` and `parSum` run a function on all processors, see `fire std thread`.
- **Contracts**: after the signature `requires i <= len(s)` and `ensures result <= len(s)`. A caller of a loop knows only
  its `ensures`. `theorem small(x: u64) : f(x) < 9 := by decide` is proved for every x.

The library, without an import (`fire std` lists it, `fire std WORD` searches it):

| For | Functions |
|---|---|
| Input, output | `readStdin()`, `print(s)`, `eprint(s)`: `print` returns 0 if all went well |
| Numbers to text | `pushNumber(b, x)`, `pushSigned(b, x)`, `pushPadded(b, x, width)`, `pushHex(b, x, digits)` |
| Text to numbers | `number(s, i)`, `numberEnd(s, i)`, `signed(s, i)`, `numbers(s)` and `signedNumbers(s)` (lists), `parseNumber(s)` |
| Walk through text | `lineEnd(s, i)`, `skipSpace(s, i)`, `wordEnd(s, i)`, `find(s, i, c)`, `findText(s, i, t)`: a place, `len(s)` if none |
| Compare | `equal(s, t)`, `startsWith(s, t)`, `compare(s, t)`: 0 less, 1 equal, 2 greater |
| Build text | `byteBuf(0)`, `push(b, c)`, `append(b, s)`, `pushMany(b, c, n)`, `setAt(b, i, c)` |
| Lists of numbers | `byteBuf(0)`, `push64(xs, x)`, `count(xs)`, `item(xs, i)`, `setItem(xs, i, x)`, `last(xs)`, `pop(xs)` |
| Sort | `sort(xs)`, `sortRows(xs, w)` for rows of w numbers, `sortTexts(s, xs, w)` for texts `s[a..b]` |
| Search a sorted list | `lowerBound(xs, x)`: how many are less than x, `upperBound(xs, x)`: how many are at most x |
| Above 64 bits | `mulHigh(a, b)`, `divWide(h, l, d)`, `modWide(h, l, d)`, `mulMod(a, b, m)`, `powMod(a, e, m)`, `pushWide(b, h, l)` |
| Maps, text to number | `byteBuf(0)`, `mapAdd(m, key, x)`, `mapSet(m, key, x)`, `mapGet(m, key)`, `mapFind(m, key)`, `mapCount(m)` |
| Go through a map | `mapNext(m, 0)`, `mapByKey(m)`, `mapByValue(m)`, `pushKey(b, m, e)`, `mapValue(m, e)` for an entry e |
| Others | `isDigit(c)`, `isLetter(c)`, `isSpace(c)`, `toLower(c)`, `toUpper(c)`, `min(a, b)`, `max(a, b)` |

Go through the words of a text, and through the entries of a map:

```fire
partial def words(s: Bytes, i: u64, m: ByteBuf) : ByteBuf :=
  let i := skipSpace(s, i);
  if i >= len(s) then m
  else
    let e := wordEnd(s, i);
    words(s, e, mapAdd(m, s[i..e], 1))

partial def show(m: Bytes, es: Bytes, i: u64, b: ByteBuf) : ByteBuf :=
  if i >= count(es) then b
  else
    let e := item(es, i);
    let b := push(pushKey(b, m, e), ' ');
    show(m, es, i + 1, push(pushNumber(b, mapValue(m, e)), '\n'))

def main() : u64 uses [Io] :=
  let m := words(readStdin(), 0, byteBuf(0));
  print(show(m, mapByKey(m), 0, byteBuf(0)))
```

`fire run FILE.fire` checks, builds and runs. An error names the place and says what to do.
