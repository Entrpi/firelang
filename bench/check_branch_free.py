#!/usr/bin/env python3
"""Loops with conditions: branch-free code, and the same results as a model.

The compiler turns two bounds on a variable into one comparison, inlines small
helpers into loops and selects between ready values (bootstrap/fold.fire,
loop.fire, xloop.fire). This check
  1. compiles typical loops for ARM64 and x86-64 and looks at the instructions,
  2. runs random loops and compares every result with a model in Python,
  3. plants faults in the compiler and expects the random loops to find them.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import platform
import random
import re
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
M = 2 ** 64 - 1
ARM = platform.machine() in ('arm64', 'aarch64')

# Each loop once called its helper or jumped twice for every byte.
SHAPES = {
    'count digits': """def isDigit(c: u64) : bool := c >= 48 && c <= 57
partial def main(b: Bytes, i: u64, s: u64) : u64 :=
  if i >= byteLen(b) then s else main(b, i + 1, if isDigit(byteGet(b, i)) then Bit.add(s, 1) else s)
""",
    'letters': """def isLetter(c: u64) : bool := (c >= 97 && c <= 122) || (c >= 65 && c <= 90) || c = 95
partial def main(b: Bytes, i: u64, s: u64) : u64 :=
  if i >= byteLen(b) then s else main(b, i + 1, if isLetter(byteGet(b, i)) then Bit.add(s, 1) else s)
""",
    'count others': """partial def main(b: Bytes, i: u64, s: u64) : u64 :=
  if i >= byteLen(b) then s else let c := byteGet(b, i); main(b, i + 1, if c < 48 || 57 < c then s else Bit.sub(s, 3))
""",
    'lower case': """def lower(c: u64) : u64 := if 64 < c && c < 91 then c + 32 else c
partial def main(b: MutBytes, i: u64) : u64 :=
  if i >= byteLen(b) then 0 else let w := byteSet(b, i, lower(byteGet(b, i))); main(b, i + 1)
""",
}

# What an operand does may not overtake the operands before it: the first
# lengthens the buffer that was measured, the second overwrites a byte that was read.
FIXED = '''partial def pair(a: u64, b: u64) : u64 := Bit.add(Bit.mul(a, 1000), b)
partial def grow(b: ByteBuf, i: u64, s: u64) : u64 :=
  if i >= 5 || byteBufLen(b) >= 100 then let d := byteBufDrop(b); s else
  let r := pair(byteBufLen(b), (let c := byteBufPush(b, 1); let n := byteBufLen(c); let d := byteBufDrop(c); n));
  grow(byteBuf(3), i + 1, Bit.add(s, r))
def twice(c: u64) : u64 := if c > 9 && c < 20 then Bit.mul(c, c) else Bit.add(c, c)
partial def note(b: MutBytes, i: u64, x: u64) : u64 :=
  if i >= byteLen(b) then 0 else let old := byteGet(b, i); let w := byteSet(b, i, x); old
partial def l(b: MutBytes, i: u64, s: u64) : u64 :=
  if i >= byteLen(b) then s else l(b, i + 1, Bit.add(Bit.mul(s, 7), Bit.sub(twice(byteGet(b, i)), twice(note(b, i, 12)))))
partial def bytes(n: u64) : u64 :=
  let b := byteBuf(4); let x := note(byteBufMutBytes(b), 1, n); let r := l(byteBufMutBytes(b), 0, 1); let d := byteBufDrop(b); r
-- (1 + e) * (1 + e) - (1 + 2e): 0 when the product is rounded before the sum.
-- ARM64 rounds once in a loop without a frame, so a helper that is inlined
-- into this loop would change the result from 0 to e * e.
def same(x: u64) : u64 := if x = 5 then 0 else x
partial def decimal(i: u64, n: u64, a: u64, c: u64, s: u64) : u64 :=
  if i >= n then s else decimal(i + 1, n, a, c, Float.add(Float.mul(same(a), a), c))
def digit(c: u64) : bool := c >= 48 && c <= 57
partial def decimal2(i: u64, n: u64, a: u64, b: u64, c: u64, s: u64) : u64 :=
  if i >= n then s else
  let v := if digit(Bit.and(i, 127)) then b else a; decimal2(i + 1, n, a, b, c, Float.add(Float.mul(v, a), c))
#eval grow(byteBuf(3), 0, 0)
#eval bytes(15)
#eval bytes(200)
#eval decimal(0, 3, 4607182418800017409, 13830554455654793218, 0)
#eval decimal2(0, 3, 4607182418800017409, 5, 13830554455654793218, 0)
'''
FIXED_RESULTS = ['15020', '2401', '2401', '0', '0']

# name, text in bootstrap, replacement, where the fault matters
FAULTS = [
    ('strict lower bound', 'if q=19 then k+1 else', 'if q=19 then k else', None),
    ('outside read as inside', 'if o=22 then 19 else 18', 'if o=22 then 18 else 18', None),
    ('empty range', 'if l=0||l>u then 0', 'if l=0 then 0', None),
    ('bounds on two variables', '||cell(a/16384+7)!=cell(v+7)', ' ', None),
    ('helper loses its else', '+put(e+4,foldCopy(cell(j+4),0,false,k))', '', None),
    ('moved binding', '+rD(b,l,e);put(e,7)', ';put(e,7)', None),
    ('binding overtakes a length', 'if rP(a)then rQ(e,', 'if rP(a)||y3(a)then rQ(e,', None),
    ('decimal loops change', '(cell(296)=0||rN(a))', 'true', True),
    ('decimal helpers change', 'if cell(296)=0 then 0 else rF(e)+rH(e)', 'rF(e)+rH(e)', True),
    ('any small step is one', 'lStp(e)&&loopAddImm(cell(e))&&a5(b9(e))=1', 'lStp(e)&&loopAddImm(cell(e))&&a5(b9(e))<9', True),
    ('x64 step down', '4294967296-k', 'k', False),
    ('x64 other arm', 'else if xlStp(no)then xlLSp(cd,no,m,l,i,false)', 'else if xlStp(no)then xlLSp(cd,no,m,l,i,true)', False),
]


class G:
    def __init__(s,seed): s.r=random.Random(seed); s.n=0; s.helpers=[]
    def k(s):
        r=s.r; x=r.random()
        if x<.55: return r.choice([0,1,2,9,10,32,47,48,57,58,64,65,90,91,95,97,122,123,127,128,200,254,255,256])
        if x<.75: return r.randrange(0,300)
        if x<.9: return r.choice([3999,4000,4001,4094,4095,4096,4097,65535])
        return r.choice([2**63,2**63-1,2**64-1,2**32,2**32-1])
    # every expression is (text, function of env)
    direct=False
    def var(s,V):
        v=s.r.choice(V)
        return ('byteGet(b,i)' if v=='c' and s.direct and s.r.random()<.7 else v),(lambda e,v=v:e[v])
    def rng(s,V):   # a range check on one variable in some spelling
        r=s.r; v,f=s.var(V); a=s.k() if r.random()<.3 else r.randrange(0,130); b=s.k() if r.random()<.3 else a+r.randrange(-2,40)
        b=min(max(b,0),M); inside=r.random()<.6
        two=s.var(V) if r.random()<.15 else (v,f)   # sometimes the bounds are on two variables
        def cmp(o,k,side,v):
            fl={'<':'>','<=':'>=','>':'<','>=':'<='}
            return (f'{v}{o}{k}' if side else f'{k}{fl[o]}{v}')
        P={'<':lambda x,y:x<y,'<=':lambda x,y:x<=y,'>':lambda x,y:x>y,'>=':lambda x,y:x>=y}
        if inside: o1,o2,j=r.choice(['>=','>']),r.choice(['<=','<']),'&&'
        else: o1,o2,j=r.choice(['<','<=']),r.choice(['>','>=']),'||'
        t=[(cmp(o1,a,r.random()<.7,v),o1,a,f),(cmp(o2,b,r.random()<.7,two[0]),o2,b,two[1])]
        if r.random()<.4: t.reverse()
        if r.random()<.08: t=[t[0],t[0]]
        tx=j.join(x[0] for x in t); (_,p,x,f),(_,q,y,g)=t
        return tx,((lambda e:P[p](f(e),x) and P[q](g(e),y)) if inside else (lambda e:P[p](f(e),x) or P[q](g(e),y)))
    def B(s,d,V):
        r=s.r; x=r.random()
        if x<.4 or d<=0:
            if r.random()<.75: t,f=s.rng(V); return '('+t+')',f
            a,f=s.var(V); k=s.k(); o=r.choice(['=','!=','<','<=','>','>='])
            return f'({a}{o}{k})',(lambda e:{'=':f(e)==k,'!=':f(e)!=k,'<':f(e)<k,'<=':f(e)<=k,'>':f(e)>k,'>=':f(e)>=k}[o])
        if x<.62:
            j=r.choice(['&&','||']); L=[s.B(d-1,V) if r.random()<.5 else s.rng(V) for _ in range(r.choice([2,2,3]))]
            tx=j.join(t if t[0]=='(' or j=='&&' else '('+t+')' for t,_ in L) if False else j.join('('+t+')' if r.random()<.5 and t[0]!='(' or (j not in t) else t for t,_ in L)
            return '('+tx+')',(lambda e:all(f(e) for _,f in L)) if j=='&&' else (lambda e:any(f(e) for _,f in L))
        if x<.7: t,f=s.B(d-1,V); return f'(!{t})',lambda e:not f(e)
        if x<.8:
            a,f=s.U(d-1,V); b,g=s.U(d-1,V); o=r.choice(['=','<','<=','>','!=']); return f'({a}{o}{b})',(lambda e:{'=':f(e)==g(e),'!=':f(e)!=g(e),'<':f(e)<g(e),'<=':f(e)<=g(e),'>':f(e)>g(e)}[o])
        H=[h for h in s.helpers if h[1]=='bool']
        if H and x<.95: return s.call(r.choice(H),d,V)
        n=f'x{s.n}'; s.n+=1; a,f=s.U(d-1,V); t,g=s.B(d-1,V+[n]); return f'(let {n}:={a};{t})',lambda e:g({**e,n:f(e)})
    def call(s,h,d,V):
        A=[s.U(d-1,V) for _ in range(h[2])]
        return f'{h[0]}({",".join(a for a,_ in A)})',(lambda e:h[3]({f'p{i}':f(e) for i,(_,f) in enumerate(A)}))
    def U(s,d,V):
        r=s.r; x=r.random()
        if d<=0 or x<.25: return s.var(V) if r.random()<.75 else (lambda k:(str(k),lambda e:k))(s.k())
        if x<.42:   # a small step of a variable
            v,f=s.var(V); k=r.choice([1,1,1,2,7,32,4094,4095,4096]); o=r.choice(['add','sub']); return f'Bit.{o}({v},{k})',(lambda e:(f(e)+k if o=='add' else f(e)-k)&M)
        if x<.55:
            o=r.choice(['add','sub','mul','xor','and','or']); a,f=s.U(d-1,V); b,g=s.U(d-1,V)
            return f'Bit.{o}({a},{b})',(lambda e:{'add':f(e)+g(e),'sub':f(e)-g(e),'mul':f(e)*g(e),'xor':f(e)^g(e),'and':f(e)&g(e),'or':f(e)|g(e)}[o]&M)
        if x<.88: c,f=s.B(d-1,V); a,g=s.U(d-1,V); b,h=s.U(d-1,V); return f'(if {c} then {a} else {b})',lambda e:g(e) if f(e) else h(e)
        H=[h for h in s.helpers if h[1]=='u64']
        if H and x<.96: return s.call(r.choice(H),d,V)
        n=f'x{s.n}'; s.n+=1; a,f=s.U(d-1,V); t,g=s.U(d-1,V+[n]); return f'(let {n}:={a};{t})',lambda e:g({**e,n:f(e)})
def program(seed,loops):
    g=G(seed); r=g.r; out=['partial def fill(b:MutBytes,i:u64,x:u64):u64 := if i>=byteLen(b) then 0 else let y:=Bit.add(Bit.mul(x,6364136223846793005),1442695040888963407); let w:=byteSet(b,i,Bit.shr(y,56)); fill(b,i+1,y)','partial def hsh(b:Bytes,i:u64,x:u64):u64 := if i>=byteLen(b) then x else hsh(b,i+1,Bit.mul(Bit.xor(x,byteGet(b,i)),1099511628211))','partial def wr(b:MutBytes,i:u64,x:u64):u64 := if i>=byteLen(b) then 0 else let o:=byteGet(b,i); let w:=byteSet(b,i,x); Bit.add(o,1)']
    exp=[]
    for n in range(loops):
        g.helpers=g.helpers[-6:]
        for q in range(r.randrange(0,3)):
            ty=r.choice(['bool','u64']); na=r.choice([1,1,1,2]); P=[f'p{i}' for i in range(na)]; t,f=(g.B if ty=='bool' else g.U)(r.choice([1,1,2]),P); nm=f'h{n}_{q}'
            out.append(f'def {nm}({",".join(p+":u64" for p in P)}):{ty} := {t}'); g.helpers.append((nm,ty,na,f))
        mut=r.random()<.35; V=['c','s','t','i']; ty='MutBytes' if mut else 'Bytes'
        direct=r.random()<.4
        g.direct=not mut and direct
        E1,f1=g.U(3,V); E2,f2=g.U(r.choice([0,1,2]),V); W,fw=g.U(2,V); early,fe=g.B(1,V) if r.random()<.25 else (None,None)
        g.direct=False
        # a helper whose arguments read and write the same byte: they run left to right
        eff=None
        if mut and r.random()<.6:
            H=[h for h in g.helpers if h[1]=='u64' and h[2]==2]
            if not H:
                t,f=g.U(2,['p0','p1']); out.append(f'def he{n}(p0:u64,p1:u64):u64 := {t}'); H=[(f'he{n}','u64',2,f)]
            h=r.choice(H); kv=r.randrange(256); first=r.random()<.5; eff=(h,kv,first)
            E1=f'{h[0]}('+(f'wr(b,i,{kv}),byteGet(b,i)' if first else f'byteGet(b,i),wr(b,i,{kv})')+')'
        c='byteGet(b,i)'
        get=(lambda t:t) if not direct else None
        body=f'let c:={c}; '
        if early: body+=f'if {early} then Bit.xor(s,Bit.add(t,i)) else '
        if mut: body+=f'let w:=byteSet(b,i,Bit.and({W},255)); '
        # some uses of c read the buffer again, so helpers get memory reads as arguments
        def sub(t): return t
        out.append(f'partial def l{n}(b:{ty},i:u64,s:u64,t:u64):u64 := if i>=byteLen(b) then Bit.xor(s,Bit.mul(t,31)) else {body}l{n}(b,i+1,{sub(E1)},{sub(E2)})')
        bb='byteBufMutBytes(b)' if mut else 'byteBufBytes(b)'
        out.append(f'partial def r{n}(z:u64):u64 := let b:=byteBuf(48); let f:=fill(byteBufMutBytes(b),0,z); let r:=l{n}({bb},0,z%7,z%300); let h:=hsh(byteBufBytes(b),0,1); let d:=byteBufDrop(b); Bit.add(r,h)')
        for z in (r.randrange(1000),r.randrange(2**40)):
            out.append(f'#eval r{n}({z})')
            buf=[];x=z
            for _ in range(48): x=(x*6364136223846793005+1442695040888963407)&M; buf.append(x>>56)
            S,T=z%7,z%300; i=0; res=None
            while i<48:
                e={'c':buf[i],'s':S,'t':T,'i':i}
                if early and fe(e): res=S^((T+i)&M); break
                if mut: buf[i]=fw(e)&255
                if eff:
                    old=buf[i]; h,kv,first=eff; T2=f2(e); buf[i]=kv
                    S,T=h[3]({'p0':old+1,'p1':kv} if first else {'p0':old,'p1':old+1}),T2
                else: S,T=f1(e),f2(e)
                i+=1
            if res is None: res=S^(T*31&M)
            h=1
            for y in buf: h=((h^y)*1099511628211)&M
            exp.append((n,z,(res+h)&M))
    return '\n'.join(out)+'\n',exp


def text_section(obj):
    """The .text bytes of an ELF64 object."""
    table, = struct.unpack_from('<Q', obj, 40)
    size, count, names = struct.unpack_from('<HHH', obj, 58)
    rows = [struct.unpack_from('<IIQQQQ', obj, table + i * size) for i in range(count)]
    strings = rows[names][4]
    for name, _, _, _, offset, length in rows:
        if obj[strings + name:].startswith(b'.text\0'):
            return obj[offset:offset + length]
    raise SystemExit('object has no .text')


def shapes(compiler):
    for name, source in SHAPES.items():
        for target in ('--linux-arm64', '--linux-x64'):
            r = subprocess.run([str(compiler), target, '--lib', 'k'], input=source.encode(), capture_output=True, timeout=60)
            if r.returncode:
                raise SystemExit(f'{name}: {r.stderr.decode()}')
            code = text_section(r.stdout)
            if target == '--linux-arm64':
                words = struct.unpack(f'<{len(code) // 4}I', code)
                calls = sum(w >> 26 == 0b100101 for w in words)
                jumps = sum(w >> 24 == 0x54 or (w >> 25) & 0x3f == 0b011010 for w in words)
                selects = sum((w >> 21) & 0x3ff == 0b0011010100 for w in words)
            else:
                calls = len(re.findall(rb'\xe8..\x00\x00|\xe8..\xff\xff', code, re.S))
                jumps = len(re.findall(rb'\x0f[\x80-\x8f]', code))
                selects = len(re.findall(rb'[\x48-\x4f]\x0f[\x40-\x4f]', code))
            # Alternatives that are not one range still take a jump each.
            if calls != 1 or (name != 'letters' and (not selects or jumps > SHAPE_JUMPS)):
                raise SystemExit(f'{name}, {target}: {calls} calls, {jumps} conditional jumps, {selects} selects')
    print(f'{len(SHAPES)} loops compile without calls, and without jumps on ranges, on ARM64 and x86-64', flush=True)


# The rest of the object is the loop's own test and the wrapper of the export,
# which checks its arguments and calls the loop. Before, there were 7 or 8 jumps.
SHAPE_JUMPS = 7


def link(obj, path):
    """Link a program object the way `fire build` does."""
    subprocess.run(['sh', str(ROOT / 'bootstrap/link.sh'), 'program', str(obj), str(path)], check=True, capture_output=True)


def run(job):
    compiler, work, seed, loops = job
    if seed == 'fixed':
        source, expected = FIXED, [(i, '', want) for i, want in enumerate(FIXED_RESULTS)]
    else:
        source, expected = program(seed, loops)
    base = work / f'{Path(compiler).name}-{seed}'
    r = subprocess.run([str(compiler)], input=source.encode(), capture_output=True, timeout=120)
    if r.returncode:
        return f'seed {seed}: does not compile: {r.stderr.decode().strip()}\n{source}'
    base.with_suffix('.o').write_bytes(r.stdout)
    link(base.with_suffix('.o'), base)
    try:
        out = subprocess.run([str(base)], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return f'seed {seed}: does not finish\n{source}'
    got = [line.split()[-1] for line in out.stdout.splitlines() if line.strip()]
    for i, (loop, start, want) in enumerate(expected):
        if i >= len(got) or got[i] != str(want):
            return f'seed {seed}: r{loop}({start}) is {got[i] if i < len(got) else "missing"}, want {want} (exit {out.returncode})\n{source}'
    base.unlink()
    base.with_suffix('.o').unlink()
    return None


def build(job):
    """Compile the bootstrap source with one replacement and link it."""
    compiler, source, work, name, old, new = job
    if source.count(old) != 1:
        raise SystemExit(f'{name}: expected one {old!r} in bootstrap, found {source.count(old)}')
    r = subprocess.run([str(compiler), '--system'], input=source.replace(old, new).encode(), capture_output=True, timeout=120)
    if r.returncode:
        raise SystemExit(f'{name}: {r.stderr.decode()}')
    path = work / re.sub(r'\W+', '-', name)
    path.with_suffix('.o').write_bytes(r.stdout)
    subprocess.run(['sh', str(ROOT / 'bootstrap/link.sh'), 'compiler', str(path.with_suffix('.o')), str(path)], check=True)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--compiler', type=Path, default=ROOT / '.fire-build/firec')
    parser.add_argument('--count', type=int, default=120, help='random programs of 12 loops')
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--jobs', type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument('--no-faults', action='store_true', help='skip the planted faults, which need the Z3 library to link')
    opts = parser.parse_args()
    shapes(opts.compiler)
    with tempfile.TemporaryDirectory(prefix='fire-branch-') as tmp, ThreadPoolExecutor(opts.jobs) as pool:
        work = Path(tmp)
        failed = [f for f in pool.map(run, [(opts.compiler, work, seed, 12) for seed in ['fixed', *range(opts.seed * 100000, opts.seed * 100000 + opts.count)]]) if f]
        if failed:
            raise SystemExit(f'FAIL: {len(failed)} of {opts.count} programs\n{failed[0]}')
        print(f'{opts.count} random programs, {opts.count * 24} results equal to the model', flush=True)
        if not opts.no_faults:
            source = ''.join(line for f in sorted((ROOT / 'bootstrap').glob('*.fire'))
                             for line in f.read_text().splitlines(True) if not re.match(r'[ \t]*--', line))
            here = [f for f in FAULTS if f[3] in (None, ARM)]
            broken = list(pool.map(build, [(opts.compiler, source, work, *f[:3]) for f in here]))
            for fault, compiler in zip(here, broken):
                # In batches: most faults show at once, a moved binding needs luck.
                seeds = ['fixed', *range(900000, 900399)]
                if not any(any(pool.map(run, [(compiler, work, seed, 12) for seed in seeds[at:at + 20]])) for at in range(0, 400, 20)):
                    raise SystemExit(f'FAIL: the random loops do not see the fault "{fault[0]}"')
            print(f'{len(here)} planted faults found', flush=True)
    print('PASS: conditions in loops')


if __name__ == '__main__':
    main()
