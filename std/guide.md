# Fire in one page

A program reads its input, computes and writes text:

```fire
-- Sum the numbers on standard input and count the lines.
def main(): u64 uses [Io] := {
  let s := readStdin();
  let lines := 0;
  let i := 0;
  while i < len(s) {
    i := lineEnd(s, i) + 1;
    lines += 1;
  }
  let xs := numbers(s);
  let sum := 0;
  for k in 0..count(xs) { sum += item(xs, k); }
  let b := byteBuf(0);
  append(b, "sum ");
  pushNumber(b, sum);
  append(b, ", lines ");
  pushNumber(b, lines);
  push(b, '\n');
  print(b)
}
```

- **Statements** end with `;`. `let x := e;` begins a name, `x := e;` changes it, and so do `x += e;`, `-=`, `*=`, `/=`,
  `%=`. `if c { ... } else if d { ... } else { ... }`, `while c { ... }`, `for i in a..b { ... }` without `b`, `break;`,
  `continue;`, `return e;`. A function ends with its value, without `;`. A `let` in a block begins a name that ends with
  the block; to change a name from outside, leave out the `let`. Comments start with `--`. The order of definitions is free.
- **Values**: `if c then a else b`, or `if c { a } else { b }`. A function can also be one expression:
  `def half(x: u64): u64 := x / 2`.
- **Types**: `u64` for all numbers and bytes, `bool`, `Bytes` (text to read), `ByteBuf` (a buffer that grows; also for
  lists of numbers and for maps), `nat`. No structs, tuples, floats or generics. To give several numbers back, return a
  list: `push64(push64(byteBuf(0), a), b)`. `'a'` is a number, `"abc"` is `Bytes`. Escapes: `\n \t \r \0 \\ \" \'`.
- **Operators**: `+ - * / %`, `+% -% *%`, `& | ^ << >>`, `= != < <= > >=`, `&& || !`. A negative number is `0 -% x`; the
  library calls that signed.
- **Proofs**: before it builds, Fire proves that no `+ - *` overflows, no index is outside and no divisor is 0. It uses the
  conditions around: `while i < len(s) { ... s[i] ... i + 1 ...}`, `if d != 0 { ... x / d ... }`, or
  `requires i < len(s)` at the function. Or avoid the question: `+= -= *=` and `+% -% *%` wrap at 2^64 and need no proof,
  `at(s, i)` and `item(xs, i)` are 0 outside.
- **Buffers**: `push(b, x);` as a statement changes `b`, and so does each function whose first parameter and result are a
  `ByteBuf`: `def line(b: ByteBuf, x: u64): ByteBuf := { pushNumber(b, x); push(b, '\n'); b }`, then `line(b, 7);`. Within an
  expression, `print(push(b, x))`, it takes `b` away. A function that only reads takes `Bytes`; you can pass it a
  `ByteBuf`, and keep it.
- **Parts**: `s[i..j]` is a part of a text, without a copy. Fire proves `i <= j` and `j <= len(s)` for a loop like
  `let j := i; while j < len(s) && s[j] != ',' { j += 1; }`; otherwise cut: `let j := min(j, len(s)); let i := min(i, j);`. It
  cannot be returned: return `i` and `j`, or `append(byteBuf(0), t)`. To stay inside one line, make it a text:
  `let e := lineEnd(s, i); let line := s[i..e];`, then `find(line, 0, ',')`, and go on at `e + 1`.
- **Input and output** need `uses [Io]` at the function and all its callers. The result of `main` is the exit status.
- **Errors**: `def f(x: u64): u64 throws [Empty, Bad(u64)] := { if x = 0 { throw Empty; } ... throw Bad(x); ... }`.
  The caller handles them, `let n := try f(x) catch Bad(k) then k catch _ then 0;`, leaves the function,
  `catch Empty then return 1;`, or declares the same `throws` and hands them on: `let n := try f(x);`, `sum += try f(x);`.
  A function that throws returns a number or a `bool`, no `ByteBuf`.
- **Files, arguments, threads**: `let f := try openFile("a.txt") catch _ then return eprint("no a.txt\n");` and
  `readAll(f, byteBuf(0))`. With `uses [Cli, Io]`: `if 1 < Cli.argc() { let name := Cli.arg(1); ... }`.
  `parRows` and `parSum` run a function on all processors, see `fire std thread`.
- **Recursion** needs `partial def`. Two functions cannot call each other in a circle.
- **Contracts**: after the signature `requires i <= len(s)` and `ensures result <= len(s)`. A caller knows only the
  `ensures` of a function with a loop. `theorem small(x: u64) : f(x) < 9 := by decide` is proved for every x.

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

Count the words of a text, and go through the entries of a map:

```fire
def words(s: Bytes): ByteBuf := {
  let m := byteBuf(0);
  let i := skipSpace(s, 0);
  while i < len(s) {
    let e := wordEnd(s, i);
    mapAdd(m, s[i..e], 1);
    i := skipSpace(s, e);
  }
  m
}

def main(): u64 uses [Io] := {
  let m := words(readStdin());
  let es := mapByKey(m);
  let b := byteBuf(0);
  for k in 0..count(es) {
    let e := item(es, k);
    pushKey(b, m, e);
    push(b, ' ');
    pushNumber(b, mapValue(m, e));
    push(b, '\n');
  }
  print(b)
}
```

`fire run FILE.fire` checks, builds and runs. An error names the place and says what to do.
