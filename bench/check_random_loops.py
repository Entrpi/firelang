#!/usr/bin/env python3
"""Random loops: each must return what the same program returns from the simplest code.

random_loop(seed) makes one program: a loop over up to three slices whose loads and stores repeat and overlap,
with lets, conditions, calls and inner loops between them. What a loop remembers about its registers (a word that was
loaded, `pointer + index`, a hoisted field, a length test) has to end at the right place in all of them.

random_calls(seed) makes three functions that call each other and themselves. What is live behind a call has to be saved,
and the arguments have to reach their registers in any order.

random_states(seed) makes a function whose value depends on bools and on nested conditions: a loop with one to four
states, or a function without a loop. An arm may only go to another state, or only return a parameter, so a jump of its
condition ends at another jump. Some loops change a ByteBuf that a value-if chooses.

Each program is compiled twice: with register loops, and by a compiler whose loops are switched off, so that the
ordinary path compiles it. On an x64 host --lib-reference gives the expected words: it has no register loops. On an
ARM64 host it has the same ones as --lib, so there the expected words come from a form of the program that calls
itself without a jump back.

x64 emits a function twice when it did not need every register it saved. The second emission must not see anything that
the first one left behind: a compiler that always emits twice must return the same objects as one that emits once.

Each program gets 48 inputs. Slices end before a guard page or start after one, and the bytes around them are compared too.
Targets: native, linux-x64-v3, linux-arm64 under qemu and windows-x64 with ms_abi when the host can run them.

  --programs N --seed S   the programs S .. S+N-1 of each kind, for a long run
  --faults                puts each fault of FAULTS back into the compiler; the same programs must then fail
The first three programs that fail on a target are printed whole, all others with their seed.

One more fault cannot be put back by one text: until 3e196f4 x64 loops with eight parameters kept a word of a slice
in r11 over calls. The compiler before that commit fails on linux-x64 with seeds 51 and 102.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import itertools
import os
import random
import subprocess
import sys
import tempfile

import check_byte_masks as masks
import check_loop_registers as shapes

ROOT = Path(__file__).resolve().parents[1]
STEP = 60  # programs in one executable
SAME = '''
partial def same(x: u64, k: u64) : u64 := if k = 0 then x else same(x, k - 1)'''
SWAP = '''
def swap(m: MutBytes, i: u64, x: u64) : u64 :=
  if byteLen(m) < 32 then i else
  let o := Bit.and(i, 24);
  let old := byteGet64(m, o);
  let w := byteSet64(m, o, Bit.add(Bit.mul(x, 5), 1));
  old'''
SUM = '''
partial def sum(b: Bytes, i: u64, x: u64) : u64 := if i >= byteLen(b) / 8 then x else sum(b, i + 1, Bit.add(Bit.mul(x, 31), byteGet64(b, i * 8)))'''
HOLDS = '''
def holds(t: bool, x: u64, y: u64) : bool := if t then x < y else !(x = y) || y < 9'''
INNER = '''
partial def fill(m: MutBytes, k: u64, x: u64) : u64 :=
  if k = 0 || byteLen(m) < 64 then x else
  let u := byteGet64(m, 16);
  let w := byteSet64(m, Bit.and(Bit.mul(k, 8), 24), Bit.xor(u, x));
  fill(m, k - 1, Bit.add(x, u))'''

# The compiler without register loops: (file, text, text that never compiles one)
NO_LOOPS = [
    ('loop.fire', 'let e:=cell(d+6);if(cell(e)!=7&&cell(e)!=8)||cell(d+3)=3||', 'let e:=cell(d+6);if cell(e)<999||cell(d+3)=3||'),
    ('xloop.fire', 'if cell(4)>1||cell(d)>2||', 'if cell(4)<99||cell(d)>2||'),
]

# Register loops of x64 that save every register: emitted once, and always twice
FRAMED = 'xlEmit(d,g,0)&&(let u:=xlCs(0);u=cell(231)||(let r:=xlRw(a,o)+put(231,u);xlEmit(d,g,0)&&xlCs(0)=u))'
PROOFS = 'let j:=if a4()then 0 else proveAll(a);', 'let j:=0;'  # these two never run a program
ONCE, TWICE = 'xlEmit(d,g,0)', 'xlEmit(d,g,0)&&(let r:=xlRw(a,o);xlEmit(d,g,0))'

# (what went wrong, target, with loops, file, text, text with the fault)
FAULTS = [
    ('a store keeps the remembered word of its offset', 'arm64', True, 'loop.fire', 'let l:=if cell(185)=g+1 then put(185,0)else 0;let m', 'let l:=if(!c||w!=8)&&cell(185)=g+1 then put(185,0)else 0;let m'),
    ('a length test of i * 8 tests i', 'arm64', True, 'loop.fire', 'else if q!=0&&cell(o+13)=qG(q)then', 'else if false then'),
    ('the second pointer register is a temporary too', 'arm64', True, 'loop.fire', 'if r>=19&&r=cell(184)+1 then put(216,0)+put(268,1)else 0', '0'),
    ('a loaded word moves on with the index', 'arm64', True, 'loop.fire', 'if cell(188)!=0&&cell(189)=b+1', 'if cell(189)=b+1'),
    ('an index in a temporary passes for a product', 'arm64', True, 'loop.fire', 'let pk:=(h=16||h=17)&&cell(277)=1;', 'let pk:=h=16||h=17;'),
    ('every round saves the callee-saved registers again', 'arm64', True, 'loop.fire', 'loopStateBody(e,d,8,pc(),0)', 'loopStateBody(e,d,8,b,0)'),
    ('a jump list ends at a jump that is removed', 'linux-x64', True, 'xloop.fire', '||cell(269)=c+4 then 0', ' then 0'),
    ('a ByteBuf store loses the handle', 'linux-x64', True, 'xloop.fire', 'let Q:=xlHold(o);let B', 'let Q:=cell(259);let B'),
    ('a call does not save r8', 'linux-x64', True, 'xloop.fire', '(if(r>2&&r<6)||!xlNd(r)then 0', '(if(r>2&&r<6)||r=8||!xlNd(r)then 0'),
    ('a call moves an argument over the source of another', 'linux-x64', True, 'xloop.fire', 'if x<2&&xlAs(h,d)then', 'if false then'),
    ('an argument overwrites a parameter that a later one reads scaled', 'arm64', False, 'frame.fire', '(b6(e)=h||cgReads(loopScaleOf(e,8),h))', 'b6(e)=h'),
]


def random_loop(seed, loops=True):
    """Loads and stores of 8, 4 and 1 byte over one to three slices, at literal offsets that repeat and overlap and at
    variable ones, in lets, conditions and both arms of an `if`, with calls and inner loops between them. Some loops walk
    over packed records, some test a scaled index before they use it, some compute with Floats.
    Without loops every call of the program waits for the next one, so there is no loop to compile."""
    odds = random.Random(seed).random  # the only method whose numbers are the same in every Python

    def some(seq):
        return seq[int(odds() * len(seq))]

    def mix(seq):
        return sorted(seq, key=lambda _: odds())

    def jump(call):
        return call if loops else f'same({call}, 1)'

    floats, records, full, tight = odds() < .3, odds() < .3, odds() < .2, odds() < .3  # full: eight parameters; tight: one offset
    calls, index = not floats and odds() < (.8 if full else .4), not records and odds() < .5  # poke, Bit.mul(w, 8)
    written = ['m', 'a'][:1 if full else some([1, 1, 2])]
    slices = written + ['b'] * (not full and odds() < .4)
    pool = mix(range(0, 32 if records else 48, 8))[:1 if tight else some([2, 2, 3])]
    size, room = some([24, 32, 40]), 160 if records else 64
    fixed = slices + ['n'] + ['i', 'j'] * records + ['acc'] + ['tag'] * (odds() < .5)
    count = 8 if full else some([1, 2, 3] if index else [0, 1, 2])
    params = [f'w{k}' for k in range(min(count, 8 - len(fixed)))]
    still = params[:1] if odds() < .4 else []  # does not change in the loop
    order = mix(slices) + mix(fixed[len(slices):] + params) if odds() < .7 else mix(fixed + params)
    crowded = odds() < .35  # more words in use than there are registers for them at first
    plain = not records and odds() < .5  # without a product
    rows = records and odds() < .6
    words, fresh, fits, serial = ['n', 'acc', *params], [], {}, itertools.count()

    def times(x, k):
        return f'Bit.shl({x}, 1)' if plain else f'Bit.mul({x}, {k})'

    def word():
        return some(words)

    def offset(width, s):
        x = odds()
        if x < .4 and fits.get(s):
            return some(fits[s])
        if x < (.45 if crowded and plain else .95 if tight else .75):
            return str(some(pool) + (some([0, 1, 4]) if not floats and odds() < (.1 if width == 8 else .5) else 0))
        if records:
            row = f'Bit.mul({some("ij")}, {size})'
            return some([row, f'Bit.add({row}, {some(pool)})'])
        x = word() if odds() < .6 else f'Bit.shl({word()}, {some([3, 4, 5])})'
        return f'Bit.and({x}, {some([8, 24, 56])})' if odds() < .4 else f'Bit.add(Bit.and({x}, 48), 8)'

    def access(op, width):
        s = some(written if op == 'Set' else slices)
        return f'byte{op}{width * 8 if width > 1 else ""}({s}, {offset(width, s)}'

    def load():
        return access('Get', 8 if floats else some([8, 8, 8, 8, 4, 1])) + ')'

    def store(new):
        width = 8 if floats else some([8, 8, 8, 8, 8, 4, 1])
        return access('Set', width) + f', {number(1) if floats else new if width == 8 else f"Bit.and({new}, {256 ** width - 1})"})'

    def number(depth):  # never a NaN: which one of two comes out depends on the order of the operands
        x = odds()
        if depth == 0 or x < .3:
            return load()
        a = number(depth - 1)
        return f'Float.{some(["add", "sub"])}({a}, {number(depth - 1)})' if x < .8 else f'Float.mul({a}, {shapes.HALF})'

    def value(depth):
        x = odds()
        if depth == 0 or x < .3:
            return load() if odds() < .6 else word()
        if x < .5:
            return number(1) if floats else f'Bit.{some(["add", "xor", "and", "or" if plain else "mul"])}({value(depth - 1)}, {value(depth - 1)})'
        if x < .7:
            return f'(if {test(depth - 1)} then {arm(depth - 1)} else {arm(depth - 1)})'
        return store(value(depth - 1)) if x < .8 else word()

    def arm(depth):
        if calls and odds() < .4:
            return f'poke({some(written)}, {some(pool)}, {word()})'
        return store(word()) if odds() < .4 else value(depth)

    def test(depth):
        x = odds()
        if crowded and plain and x < .7:  # an index that nothing keeps
            return f'byteGet64({some(slices)}, Bit.add(Bit.and(Bit.shl({word()}, {some([3, 4])}), 48), 8)) < {word()}'
        if x < (.4 if full else .1):
            return f'byteGet64({some(slices)}, {some(pool)}) {some(["<", "=", ">"])} {some(params or ["acc"])}'
        if x < .2:
            return f'({test(0)}) {some(["&&", "||"])} ({test(0)})'
        return f'Bit.and({word()}, {some([1, 3])}) = {some([0, 1])}' if x < .6 else f'{value(depth)} {some(["<", "=", "!=", ">"])} {word()}'

    def lets(count):
        text = ''
        for k in range(count):
            x, name = odds(), f't{next(serial)}'
            if rows and not fresh:  # a row, then a word at a fixed place
                new = f'byteGet64({some(slices)}, Bit.add(Bit.mul(j, {size}), {some(pool)}))'
            elif rows and len(fresh) == 1:
                new = f'byteGet64({some(slices)}, {some(pool)})'
            elif rows and len(fresh) == 2:
                new = f'byteGet64({some(slices)}, Bit.add(Bit.mul(i, {size}), {some(pool)}))'
            elif count > 5 and k < 6 and not records:
                new = f'byteGet64({some(slices)}, Bit.and(Bit.add({word()}, {k * 8}), 56))'
            else:
                new = (load() if x < .4 else store(value(1)) if x < .65 else f'if {test(1)} then {arm(1)} else {arm(1)}' if x < .82 else
                   value(2) if floats or x < .93 else f'fill({some(written)}, {some(["2", "Bit.and(n, 3)"])}, {word()})')
            text += f'let {name} := {new};\n  '
            words.append(name)
            fresh.append(name)
        return text

    def again(**fixed):
        acc, known = 'acc', [f'byteGet64({s}, {x})' for s in fits for x in fits[s]]
        for t in fresh[-9 if crowded else -5:] + ([some(known)] if known and odds() < .5 else []):
            acc = f'Bit.xor({times(acc, 31)}, {t})'
        new = {'n': 'n - 1', 'j': 'j + 1', 'acc': acc, 'tag': some('012')}
        for w in params:
            new[w] = w if w in still or odds() < .3 else some([f'Bit.add({w}, 1)', f'Bit.shr({w}, 1)', word(), value(1), some(fresh or words), some(known or fresh or words)])
        if rows and params and len(fresh) > 1:
            new[params[-1]] = fresh[1]
        return jump(f'go({", ".join((new | fixed).get(p, p) for p in order)})')

    def body(depth):
        known, seen, text = len(words), len(fresh), lets(some([0, 1, 2, 3, 4]) + (6 if crowded and not fresh else 0))
        if depth == 0 or odds() < .15:
            text += again()
        elif index and odds() < .6:
            w, s, off, before = some(params), some(slices), f't{next(serial)}', dict(fits)
            here = f'Bit.shl({w}, 3)' if plain or odds() < .5 else f'Bit.mul({w}, 8)'
            if top and odds() < .3:
                w, off = params[0], top
            elif odds() < .7:
                text += f'let {off} := {here};\n  '
                words.extend([off] * (odds() < .3))
            else:
                off = here
            bound = f'{off} > byteLen({s}) - 8' if odds() < .5 else f'{w} > (byteLen({s}) - 8) / 8'
            bound += f' || {test(0)}' if odds() < .3 else ''
            text += f'if {bound} then ({body(depth - 1)})\n  else '
            fits[s] = fits.get(s, []) + [off]
            text += body(depth - 1)
            fits.clear()
            fits.update(before)
        else:
            text += f'if {f"tag = {some([0, 1, 2])}" if "tag" in order and odds() < .6 else test(1)} then ({body(depth - 1)})\n  else {body(depth - 1)}'
        del words[known:], fresh[seen:]
        return text

    fill = INNER.replace('fill(m, k - 1, Bit.add(x, u))', jump('fill(m, k - 1, Bit.add(x, u))'))
    top = 'top' if index and odds() < .4 else ''
    out = 'Bit.add(acc, n)'
    for w in params:
        out = f'Bit.xor({times(out, 3)}, {w})'
    head = f'let top := {"Bit.shl(w0, 3)" if plain or odds() < .5 else "Bit.mul(w0, 8)"};\n  ' if top else ''
    head += f'if {" || ".join(["n = 0"] + [f"byteLen({s}) < {room}" for s in slices])} then {out} else\n  '
    if records:
        head += f'if i >= 4 then {out} else\n  if j >= 4 then {again(i="i + 1", j=some(["0", "i", "i + 1"]), **{w: w for w in params})} else\n  '
    kinds = {'b': 'Bytes', 'm': 'MutBytes', 'a': 'MutBytes'}
    first = {'n': 'Bit.and(n, 15)', 'i': '0', 'j': '1', 'acc': '1', 'tag': '0'} | {w: some(['p', 'q', 'Bit.and(p, 63)', 'Bit.and(q, 7)', 'Bit.shl(q, 60)']) for w in params}
    return (SAME * (not loops) + shapes.POKE * calls + fill * (not floats) + f'\npartial def go({", ".join(f"{p}: {kinds.get(p, "u64")}" for p in order)}) : u64 :=\n  {head}{body(2 if crowded else some([1, 1, 2]))}\n'
            + shapes.MAIN.replace('a: Bytes', 'a: MutBytes') + f'go({", ".join(first.get(p, p) for p in order)})')


def random_calls(seed, loops=True):
    """Three functions that call each other with one to eight arguments: in lets, conditions, arms, arguments, indexes,
    operands and stored words, on both sides of an operator, and as the value of a function without a loop. Some call
    themselves before their last step, some also in it. swap returns the word it overwrites, so the order of calls shows."""
    odds = random.Random(f'calls {seed}').random

    def some(seq):
        return seq[int(odds() * len(seq))]

    floats, made, total = odds() < .2, [('swap', ['m', 'w', 'w'])], set()
    text = SAME * (not loops) + SWAP

    def expression(words, own, depth):
        def word():
            return some(words) if odds() < .85 else str(some([0, 1, 3, 8, 255, 4294967296]))

        def call(depth):
            name, params = some(made if odds() < .7 else [own])
            fuel = 'k - 1' if name == own[0] else f'Bit.and({word()}, 1)'
            return f'{name}({", ".join({"m": "m", "k": fuel}.get(p) or term(depth - 1) for p in params)})'

        def term(depth):
            x = odds()
            if depth <= 0 or x < .25:
                return word()
            if x < .5:
                return call(depth)
            if x < .6:
                return f'byteGet64(m, Bit.and({term(depth - 1)}, 24))'
            if x < .68:
                return f'byteSet64(m, Bit.and({term(depth - 1)}, 24), {term(depth - 1)})'
            if x < .78:
                return f'(if {test(depth - 1)} then {term(depth - 1)} else {term(depth - 1)})'
            if floats and x < .88:
                a, b = (f'Float.fromU64(Bit.and({term(depth - 1)}, 1023))' for _ in '12')
                return f'Float.{some(["add", "sub", "mul"])}({a}, {b})'
            return f'Bit.{some(["add", "sub", "mul", "xor", "and"])}({term(depth - 1)}, {term(depth - 1)})'

        def test(depth):
            x = odds()
            if x < .2 and depth > 0:
                return f'({test(depth - 1)} {some(["&&", "||"])} {test(depth - 1)})'
            return f'Bit.and({term(depth)}, {some([1, 3, 6])}) {some(["=", "!="])} 0' if x < .6 else f'{term(depth)} {some(["<", ">=", "=", ">"])} {term(depth - 1)}'

        return term, test

    for name in ['one', 'two', 'three']:
        count, serial = some([0, 1, 1, 2, 3, 4, 5]), itertools.count()
        params = ['k', 'm', *['w'] * count]
        params = sorted(params, key=lambda _: odds())
        named = [p if p != 'w' else f'w{next(serial)}' for p in params]
        words = [p for p in named if p != 'm']
        term, test = expression(words, (name, params), 2)
        tail, body, shape = odds() < .4, '', odds()
        last = f'{name}({", ".join({"m": "m", "k": "k - 1"}.get(p) or term(1) for p in params)})'
        stop = f'if k = 0 || k > 3 || byteLen(m) < 32{" || " + test(1) if odds() < .3 else ""} then {some(words)} else\n  '
        for k in range(some([0, 1, 1, 2, 3])):
            body += f'let t{k} := {term(2)};\n  '
            words.append(f't{k}')
        value = (last if loops else f'same({last}, 1)') if tail else term(2)
        arms = [value, f'({term(2)})']
        body += value if shape < .3 else f'if {test(1)} then {arms[shape < .6]}\n  else {arms[shape >= .6]}'
        if all(f'{f}(' not in stop + body for f in ['one', 'two', 'three'] if f not in total):
            total.add(name)
        text += f'\n{"def" if name in total else "partial def"} {name}({", ".join(f"{p}: {'MutBytes' if p == 'm' else 'u64'}" for p in named)}) : u64 :=\n  {stop}{body}'
        made.append((name, params))
    name, params = made[-1]
    first = iter(['p', 'q', 'n', '7', 'Bit.xor(p, q)', 'Bit.and(q, 15)'])
    return text + '\n' + shapes.MAIN + f'{name}({", ".join({"m": "m", "k": "Bit.add(Bit.and(n, 1), 1)"}.get(p) or next(first) for p in params)})'


def random_states(seed, loops=True):
    """A function over words and bools: a loop with one to four states, or no loop at all. Conditions nest && || ! and
    value-ifs, and are also values, arguments and results. A step keeps the counter only when it goes to a later state."""
    odds = random.Random(f'states {seed}').random

    def some(seq):
        return seq[int(odds() * len(seq))]

    plain = odds() < .6  # bools only as conditions
    shape = some(['word', 'word', 'buffer'] if plain else ['word', 'word', 'word', 'bool', 'buffer'])
    states, kind = some([0, 1, 2, 3, 3, 4, 4]), {'word': 'u64', 'bool': 'bool', 'buffer': 'ByteBuf'}[shape]
    words, bools = [f'w{k}' for k in range(some([1, 2, 3]))], [f't{k}' for k in range(0 if plain else some([0, 1, 2]))]
    params = ['st'] * (states > 1) + ['n'] * (states > 0) + words + bools + ['b'] * (shape == 'buffer')
    if odds() < .5:
        params.sort(key=lambda _: odds())
    serial, helper = itertools.count(), not plain and odds() < .4  # holds: a bool result and a bool argument
    stop = 'n = 0' * (states > 0) + ' || ' * (states > 0 and shape == 'buffer') + 'byteBufLen(b) < 64' * (shape == 'buffer')
    early = bool(stop) and odds() < .3  # the end is tested before the state
    readable = [shape == 'buffer' and 'b']  # not behind an argument that moves it

    def value(depth):
        x = odds()
        if depth == 0 or x < .5:
            return some(words) if odds() < .85 else str(some([0, 1, 3, 255, 4294967296]))
        if 'b' in readable and x < .6:
            return f'byteBufGet64(b, Bit.and({some(words)}, 7))'
        return f'(if {test(depth - 1)} then {value(depth - 1)} else {value(depth - 1)})' if x < .75 else f'Bit.{some(["add", "sub", "mul", "xor", "and"])}({value(depth - 1)}, {value(depth - 1)})'

    def test(depth):
        x = odds()
        if depth and x < .35:
            return f'({test(depth - 1)} {some(["&&", "||", "||"])} {test(depth - 1)})'
        if depth and x < .45:
            return f'!({test(depth - 1)})'
        if depth and x < .5 and not plain:
            return f'(if {test(0)} then {test(depth - 1)} else {test(0)})'
        if helper and depth and x < .58:
            return f'holds({test(0)}, {value(1)}, {some(words)})'
        if bools and x < .8:
            return some(['', '', '!']) + some(bools)
        return f'{some(words)} {some(["=", "!=", "<", "<=", ">", ">="])} {value(min(depth, 1))}' if odds() < .7 else f'Bit.and({some(words)}, {some([1, 2, 3])}) {some(["=", "!="])} 0'

    def buffer(depth):
        if depth == 0 or odds() < .3:
            return 'b'
        if odds() < .5:
            return f'(if {test(1)} then {buffer(depth - 1)} else {buffer(depth - 1)})'
        return some([f'byteBufSet64({buffer(depth - 1)}, Bit.and({some(words)}, 7), {some(words)})',
                     f'byteBufSet({buffer(depth - 1)}, Bit.and({some(words)}, 63), Bit.and({some(words)}, 255))'])

    def result():
        return buffer(2) if shape == 'buffer' else test(2) if shape == 'bool' else value(2) if odds() < .6 else some(words)

    def step(state, jump=False):  # jump: only to a later state
        to = state + 1 + int(odds() * (states - state - 1)) if jump else int(odds() * states)
        still = jump or to > state and odds() < .6
        new = {'st': str(to), 'n': 'n' if still else 'n - 1', 'b': 'b' if jump else buffer(2)}
        kept = [readable.pop()]
        for w in words:
            new[w] = w if jump or odds() < .4 else value(2)
        for t in bools:
            new[t] = t if jump or odds() < .4 else test(1)
        readable.extend(kept)
        call = f'go({", ".join(new[p] for p in params)})'
        return call if loops else f'same({call}, 1)'

    def body(state, depth):
        text, seen = '', (len(words), len(bools))
        for _ in range(some([0, 0, 0, 0, 1, 2])):
            name = f'x{next(serial)}'
            isbool = not plain and odds() < .25
            text += f'let {name} := {test(1) if isbool else value(2)};\n    '
            (bools if isbool else words).append(name)
        if depth and odds() < .8:
            arms = [f'({step(state, True)})' if state < states - 1 and odds() < .5 else f'({body(state, depth - 1)})', f'({body(state, depth - 1)})']
            text += f'if {test(2)} then {{}}\n    else {{}}'.format(*arms[::some([1, 1, -1])])
        else:
            text += step(state) if states and odds() < .85 else result()
        del words[seen[0]:], bools[seen[1]:]
        return text

    end = f'if {stop} then {"b" if shape == "buffer" else result()} else\n    '
    text = '' if early or not stop else end
    all_states = [f'({text}{body(k, some([1, 2, 2]))})' for k in range(max(states, 1))]
    if states > 1 and odds() < .5:
        all_states.append(result() if shape != 'buffer' else 'b')
    for k in reversed(range(len(all_states) - 1)):
        all_states[k:] = [f'if st = {k} then {all_states[k]}\n  else {all_states[k + 1]}']
    first = iter(['p', 'q', 'Bit.and(q, 15)'])
    given = {'st': str(int(odds() * max(states, 1))), 'n': 'Bit.and(n, 31)', 'b': 'byteBuf(64)', 't0': 'Bit.and(f, 1) = 0', 't1': 'p < g'}
    call = f'go({", ".join(given.get(p) or next(first) for p in params)})'
    if shape == 'buffer':
        call = f"""
  let c := {call};
  let r := sum(byteBufBytes(c), 0, n);
  let z := byteBufDrop(c);
  r"""
    types = {'b': 'ByteBuf', 't0': 'bool', 't1': 'bool'}
    return (SAME.replace('x: u64', f'x: {kind}').replace(') : u64', f') : {kind}') * (not loops) + SUM * (shape == 'buffer') + HOLDS * helper
            + f'\n{"partial def" if states else "def"} go({", ".join(f"{p}: {types.get(p, 'u64')}" for p in params)}) : {kind} :=\n  {end * early}{all_states[0]}\n'
            + shapes.MAIN + (f'if {call} then 1 else 0' if shape == 'bool' else call))


def differences(cmd, want):
    """The first call that differs, for each program: {number: text}."""
    res = subprocess.run(cmd, capture_output=True, text=True)
    got, bad = res.stdout.splitlines(), {}
    for a, b in zip(got, want):
        if a != b:
            k, t, *words = b.split()
            bad.setdefault(int(k), f'input {t}: got {" ".join(a.split()[2:]) or f"signal {-res.returncode}"} want {" ".join(words)}')
    assert bad or (len(got) == len(want) and res.returncode == 0), f'exit {res.returncode} after {len(got)} of {len(want)} lines'
    return bad


def emitted_twice(once, twice, work, pool):
    """The programs and tools whose x64 objects are not the same when every function is emitted a second time."""
    sources = [(f'{make.__name__}({k})', ['--lib', 'k'], make(k)) for make in (random_loop, random_calls, random_states) for k in range(1, 61)]
    sources += [(name, ['--lib', 'k'], program[0]) for name, program in shapes.PROGRAMS.items()]
    sources += [(path.stem, [], path.read_text()) for path in sorted((ROOT / 'examples/tools/pure').glob('*.fire'))]
    todo = [(target, *source) for target in ('linux-x64', 'linux-x64-v3', 'macos-x64', 'windows-x64') for source in sources]

    def differs(case):
        target, _, form, text = case
        a, b = (subprocess.run([str(c), f'--{target}', *form], input=text.encode(), capture_output=True, timeout=600) for c in (once, twice))
        assert a.returncode == 0, f'{case[1]}: {a.stderr.decode()}'
        return a.stdout != b.stdout
    return len(todo), [f'{case[1]} on {case[0]}' for case, bad in zip(todo, pool.map(differs, todo)) if bad]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--firec', type=Path, default=masks.DEFAULT_FIREC)
    parser.add_argument('--programs', type=int, default=120)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--targets', help='comma separated, instead of all that can run here')
    parser.add_argument('--faults', action='store_true')
    parser.add_argument('--jobs', type=int, default=len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else os.cpu_count())
    args = parser.parse_args()
    firec = args.firec.resolve()
    todo = list(masks.variants())
    reference = next(v for v in todo if v[0].startswith('reference'))
    todo = [v for v in todo if v[2] == '--lib' and (not args.targets or v[1] in args.targets.split(','))]
    assert todo, 'none of these targets can run here'
    loops = reference[1].endswith('x64')
    seeds = [(make, k) for make in (random_loop, random_calls, random_states) for k in range(args.seed, args.seed + args.programs)]
    files = {p.name: p.read_text() for p in sorted((ROOT / 'bootstrap').glob('*.fire'))}
    plain = dict(files)
    for file, old, new in NO_LOOPS:
        assert plain[file].count(old) == 1, f'{file}: {plain[file].count(old)} copies of {old!r}'
        plain[file] = plain[file].replace(old, new)
    (ROOT / '.fire-build').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / '.fire-build', prefix='fire-random-loops-') as td, ThreadPoolExecutor(args.jobs) as pool:
        work = Path(td)

        def compiler(name, sources, file='loop.fire', old='partial def loopFunction(', new='partial def loopFunction('):
            (work / name).mkdir()
            return masks.mutant(firec, work / name, sources, file, old, new)

        def twice(sources):
            assert sources['core.fire'].count(PROOFS[0]) == 1
            quick = sources | {'core.fire': sources['core.fire'].replace(*PROOFS)}
            return emitted_twice(compiler('once', quick, 'xloop.fire', FRAMED, ONCE), compiler('twice', quick, 'xloop.fire', FRAMED, TWICE), work, pool)

        if args.faults:
            count, found = twice(files | {'xloop.fire': files['xloop.fire'].replace('+lCl(M);let z1', ';let z1')})
            assert found, 'NOT CAUGHT: the second emission sees the registers of the first one'
            print(f'CAUGHT the second emission sees the registers of the first one: {len(found)} of {count} objects differ', flush=True)
            runs = [(what, compiler(f'fault{k}', files if with_loops else plain, *change), v)
                    for k, (what, target, with_loops, *change) in enumerate(FAULTS) for v in todo if v[1].endswith(target)]
            assert runs, 'no fault is for these targets'
        else:
            ordinary = compiler('plain', plain)
            runs = [(v[0], firec, v) for v in todo] + [(f'{v[0]}, no register loops', ordinary, v) for v in todo]
            count, found = twice(files)
            assert not found, f'a second emission differs: {", ".join(found)}'
            print(f'PASS a second emission returns the same {count} objects', flush=True)
        bad = {name: {} for name, _, _ in runs}
        for start in range(0, len(seeds), STEP):
            part = seeds[start:start + STEP]
            cmd = shapes.build(firec, work, reference, [make(k, loops) for make, k in part], pool.map)
            want = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.splitlines()
            assert len(want) == 48 * len(part)
            sources = [make(k) for make, k in part]
            for name, binary, v in runs:
                for k, text in differences(shapes.build(binary, work, v, sources, pool.map), want).items():
                    bad[name][part[k]] = text
                    if not args.faults:
                        print(f'FAIL {name} {part[k][0].__name__}({part[k][1]}) {text}' + (f'\n{sources[k]}\n' if len(bad[name]) <= 3 else ''), flush=True)
        for name, found in bad.items():
            if args.faults:
                print(f'{"CAUGHT" if found else "NOT CAUGHT"} {name}: {len(found)} of {len(seeds)} programs fail' + (', the first is {0.__name__}({1})'.format(*min(found, key=seeds.index)) if found else ''))
            else:
                print(f'{"FAIL" if found else "PASS"} {name}: {len(seeds) - len(found)} of {len(seeds)} programs, {48 * len(seeds)} calls')
    if args.faults:
        assert all(bad.values()), 'a fault went unnoticed'
    elif any(bad.values()):
        return 1
    print('OK random loops')
    return 0


if __name__ == '__main__':
    sys.exit(main())
