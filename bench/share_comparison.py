"""Draw the launch thread's comparison from the four measured reports."""
import argparse
from functools import lru_cache
import json
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'film'))
from evo_identity import lockup

W, H, X = 1600, 1200, 90
END = W-X
TEXT, DIM, WARM = '#211e1b', '#58524c', '#ac3905'
RUST, ZIG, SAFE, FIRE = '#49454a', '#12616b', '#477a7f', '#ce4908'
TRACK, LINE = '#e9e5df', '#cdc5bb'
FONTS = ROOT.parent/'nanofont/fonts/ttf'


@lru_cache(None)
def face(name, size):
    fn = {'mono':'NanosansMono-Medium', 'medium':'Nanosans-Medium',
          'bold':'Nanosans-SemiBold', 'headline':'Nanosans-Bold'}[name]
    return ImageFont.truetype(str(FONTS/f'{fn}.ttf'), size)


def wash():
    y, x = np.ogrid[:H, :W]
    a = np.exp(-(((x-1460)/640)**2 + ((y+140)/530)**2))
    b = np.exp(-(((x-60)/660)**2 + ((y-1340)/500)**2))
    base = np.array([253.,252.,249.])+a[...,None]*[2.,-10.,-21.]+b[...,None]*[1.,-5.,-11.]
    grain = np.random.default_rng(17).normal(0,.62,(H,W,1))
    return Image.fromarray(np.clip(base+grain,0,255).astype('uint8'))


BG = wash()


class Card:
    def __init__(self, page, section, title, sub, stamp):
        self.base = BG.copy()
        self.d = ImageDraw.Draw(self.base)
        self.bars = []
        art = lockup(58, ink=TEXT)
        self.base.paste(art, (X, 63), art)
        self.d.line((286, 74, 286, 111), fill=LINE, width=2)
        self.label(322,92,section,30,'mono',DIM)
        for i in range(4):
            l = 1214 + i*46
            self.d.rectangle((l,85,l+33,96),fill=FIRE if i == page-1 else LINE)
        self.label(END,92,f'0{page}/04',29,'mono',TEXT,True)
        self.rule(171)
        self.label(X,260,title,76,'headline',TEXT,limit=W-2*X)
        self.label(X,361,sub,39,'medium',DIM,limit=W-2*X)
        self.rule(1091)
        self.label(X,1144,stamp,28,'mono',DIM,limit=1130)
        self.label(END,1144,'firelang.si',31,'bold',TEXT,True)

    def label(self,x,y,s,size,font,color,right=False,limit=None):
        size0=size
        while limit and face(font,size).getlength(s)>limit:
            size-=1
        if size<size0*.78:
            raise ValueError('Too wide: '+s)
        f=face(font,size)
        box=self.d.textbbox((x,y),s,font=f,anchor='rm' if right else 'lm')
        if box[0]<0 or box[2]>=W:
            raise ValueError(s)
        self.d.text((x,y),s,font=f,fill=color,anchor='rm' if right else 'lm')

    def rule(self,y):
        self.d.line((X,y,END,y),fill=LINE,width=2)

    def row(self,y,name,v,maximum,ink,unit='ms'):
        self.label(X,y,name,43,'bold',WARM if ink==FIRE else TEXT,limit=340)
        self.bar(460,y,770,v/maximum,ink)
        self.label(END,y,f'{v:.2f} {unit}',42,'mono',WARM if ink==FIRE else TEXT,True)

    def bar(self,x,y,w,share,ink):
        self.d.rectangle((x,y-15,x+w,y+15),fill=TRACK)
        self.bars.append((x,y,int(w*share+.5),ink))

    def note(self,a,b):
        self.rule(896)
        self.label(X,959,a,43,'bold',TEXT,limit=W-2*X)
        self.label(X,1027,b,37,'medium',DIM,limit=W-2*X)

    def image(self,t=2):
        im=self.base.copy()
        d=ImageDraw.Draw(im)
        for i,(x,y,w,ink) in enumerate(self.bars):
            p=min(1,max(0,(t-i*.065)/.83))
            n=round(w*(1-(1-p)**3))
            if n:
                d.rectangle((x,y-15,x+n-1,y+15),fill=ink)
        return im


def cards(directory):
    def load(name):
        return json.loads((directory/(name+'.json')).read_text())

    a,i,e,s=map(load,['adler','int','edit','profile-check'])
    versions=a['versions']
    if not (a['firec_sha256']==i['compiler_sha256']==e['local_sha256']['.fire-build/firec']
            ==s['sha256']['.fire-build/firec']):
        raise ValueError('The four reports use different Fire compilers')
    if (i['smoke'] or a['mib']!=128 or not a['correctness']['zlib_all_samples_matched']
            or set(s['profiles'])!={'dev','release','fast','small'}
            or any(len(x['safety'])!=10 or not x['control'] for x in s['profiles'].values())):
        raise ValueError('Expected complete measurements and controls')
    cpu=a['machine']['cpu']
    stamp=f"{cpu}   ·   Fire {versions['fire'].split()[1]}   ·   Rust {versions['rust'].split()[1]}   ·   Zig {versions['zig']}"
    av={k:v['median_ms'] for k,v in a['results'].items()}
    gain=100*(1-av['fire']/av['zig_fast'])
    names=[('Fire  --system','fire',FIRE),('Zig  fast','zig_fast',ZIG),
           ('Zig  safe','zig_safe',SAFE),('Rust  local','rust',RUST)]
    c=Card(1,'ZIG   /   ADLER-32',f'Fire took {gain:.0f}% less time than Zig fast.',
           f"Checksum of 128 MiB   ·   Median of {a['rounds']} runs   ·   Lower is better",stamp)
    for n,(name,key,ink) in enumerate(names):
        c.row(492+n*103,name,av[key],max(av.values()),ink)
    c.note('Fire used four running sums and trusted pointer reads.',
           'Zig used its standard library. Rust used a local reference implementation.')
    yield '01-Zig-checksum',c

    iv=i['benchmarks']
    keys=['u64_log10_predictable','u64_sqrt_predictable']
    names=[('Fire','Fire',FIRE),('Rust','Rust',RUST),('Zig  fast','Zig ReleaseFast',ZIG),
           ('Zig  safe','Zig ReleaseSafe',SAFE)]
    vals=[{k:v['median_ns_per_call'] for k,v in iv[t].items()} for t in keys]
    wins=[min(z,key=z.get) for z in vals]
    if wins[0]==wins[1] and wins[0] in ('Fire','Rust'):
        lead=wins[0]
        other='Rust' if lead=='Fire' else 'Fire'
        gains=[100*(1-z[lead]/z[other]) for z in vals]
        headline=f'{lead} beat {other} on both integer tests.'
        takeaway=f'{gains[0]:.0f}% less time for log10 and {gains[1]:.0f}% less for square root.'
    else:
        headline='Two integer tests from Rust'
        takeaway=f'{wins[0]} led on log10. {wins[1]} led on square root.'
    c=Card(2,'RUST   /   INTEGERS',headline,
           f"800 predictable inputs   ·   Median of {i['rounds']} runs   ·   Lower is better",stamp)
    for col,(data,head) in enumerate(zip(vals,['Integer log10','Integer square root'])):
        x=388+col*591
        c.label(x,470,head,39,'bold',TEXT)
        for n,(name,key,ink) in enumerate(names):
            y=563+n*85
            if col==0:
                c.label(X,y,name,41,'bold',WARM if ink==FIRE else TEXT)
            c.bar(x,y,319,data[key]/max(data.values()),ink)
            c.label(x+531,y,f"{data[key]:.2f} ns",37,'mono',WARM if ink==FIRE else TEXT,True)
    c.note(takeaway,
           'Each column has its own scale. All four builds used the same timing loop.')
    yield '02-Rust-integers',c

    case=e['cases']['current']
    ev=case['median_ms']
    gain=100*(1-ev['Fire NEON']/ev['Zig SIMD'])
    change=100*(1-ev['Fire NEON']/ev['Fire NEON before'])
    if min(change,gain)<=0:
        raise ValueError('SIMD comparison changed. Update takeaway.')
    c=Card(3,'COMMUNITY   /   EDIT DISTANCE',f'Fire SIMD took {gain:.0f}% less time than Zig SIMD.',
           f"Levenshtein   ·   {case['pairs']:,} pairs   ·   Median of {e['rounds']} runs   ·   Lower is better",stamp)
    names=[('Rust',RUST),('Zig fast',ZIG),('Zig safe',SAFE),
           ('Fire scalar',FIRE),('Fire NEON before','#9f664b'),('Zig SIMD',ZIG),('Fire NEON',FIRE)]
    for n,(key,ink) in enumerate(names):
        label={'Fire NEON before':'Fire SIMD before', 'Fire NEON':'Fire SIMD now'}.get(key,key)
        c.row(444+n*63,label,ev[key],max(ev.values()),ink)
    c.note(f"The same Fire program took {change:.0f}% less time after compiler tuning.",
           f"All bars show CPU time. Fire ran in {ev['Fire+Metal']:.2f} ms on the GPU.")
    yield '03-Edit-distance',c

    c=Card(4,'SAFETY   /   COMPILE TIME','What does Fire catch?',
           'We tried the same ten invalid programs in four build modes.',stamp)
    for k,title,ex in [(0,'Arithmetic','Overflow, underflow and division by zero'),
                       (1,'Memory access','Invalid indexes, slices and reuse after a move'),
                       (2,'Function calls','Unmet requirements and forbidden foreign calls')]:
        y=464+k*78
        c.label(X,y,title,42,'bold',TEXT)
        c.label(536,y,ex,37,'medium',DIM,limit=968)
    c.rule(689)
    for k,(label,key) in enumerate([('Default','dev'),('--release','release'),('--fast','fast'),('--small','small')]):
        x=X+366*k
        c.label(x,747,label,34,'mono',DIM)
        n=len(s['profiles'][key]['safety'])
        c.label(x,815,f'{n}/10 rejected',43,'bold',WARM)
    c.note('All four modes ran the valid program successfully.',
           'Trusted --system code skips these proofs. Fire does not sandbox programs.')
    yield '04-Fire-checks',c


def animate(pages,target):
    fps=24
    command=['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24',
             '-s',f'{W}x{H}','-r',str(fps),'-i','-','-vf','scale=out_color_matrix=bt709,format=yuv420p',
             '-color_trc','bt709','-colorspace','bt709','-color_primaries','bt709',
             '-c:v','libx264','-threads','4','-crf','16','-preset','fast','-movflags','+faststart',target]
    with subprocess.Popen(command,stdin=subprocess.PIPE) as video:
        for j,(_,page) in enumerate(pages):
            still=page.image()
            buf=still.tobytes()
            seconds=[6,8,8,8][j]
            for f in range(fps*seconds):
                if f<fps*1.5:
                    frame=page.image(f/fps)
                    if j and f<8:
                        frame=Image.blend(prev,frame,(f+1)/8)
                    video.stdin.write(frame.tobytes())
                else:
                    video.stdin.write(buf)
            prev=still
    if video.returncode:
        raise SystemExit('video encode failed')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path,help='contains Measurements/{adler,int,edit,profile-check}.json')
    parser.add_argument('--video',action='store_true')
    args=parser.parse_args()
    pages=list(cards(args.directory/'Measurements'))
    for name,page in pages:
        page.image().save(args.directory/(name+'.png'))
    if args.video:
        animate(pages,args.directory/'Fire-Benchmarks.mp4')
