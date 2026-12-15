"""Edit, grade and encode the short; --proof renders a contact sheet before encoding."""
from pathlib import Path
import sys
import subprocess
import numpy as np
import cv2 as cv
from voices import LENGTH, subtitles
from stage import OUT, BUILD, W, H, LINES, gain, grad, ease, caption
from puppets import ride, clock, talk, asleep, map_insert, lake, reject
from night import evolve, hills, archive, fold, reveal

FPS=24
MOVIE=OUT/'The-Postman.mp4'


def cut(t):
    if t<12.75: return ride(t)
    if t<17.62: return clock(t)
    if t<20: return talk(t)
    if t<22.12: return talk(t,True)
    if t<26.65: return asleep(t)
    if t<29.92: return map_insert(t)
    if t<40.36: return evolve(t)
    if t<44.22: return reject(t)
    if t<51.78: return hills(t)
    if t<59.1: return archive(t)
    if t<62.61: return fold(t)
    if t<74.4: return reveal(t)
    if t<76.25: return clock(t)
    if t<79.5: return talk(t)
    return lake(t)


y,x=np.mgrid[-1:1:H*1j,-1:1:W*1j]
falloff=np.clip(1.04-.16*(x*x+y*y)**1.45,.55,1)
vignette=cv.merge([np.uint8(falloff*255)]*3)
del x,y,falloff


def render(t):
    im=cut(t)
    if 21.82<=t<22.39: im=gain(im,.12+.88*ease(0,.28,abs(22.12-t)))
    if 29.55<=t<29.92: im=grad(im,evolve(29.92),ease(29.55,29.92,t))
    if 43.88<=t<44.22: im=grad(im,hills(44.22),ease(43.88,44.22,t))
    if 58.82<=t<59.1: im=grad(im,fold(59.1),ease(58.82,59.1,t))
    if 74.07<=t<74.4: im=gain(im,1-ease(74.07,74.4,t))
    cv.multiply(im,vignette,dst=im,scale=1/255)
    caption(im,t)
    return im


def sheet(frames,path,cols=3,w=512):
    tiles=[cv.resize(im,(w,w*9//16),interpolation=cv.INTER_AREA) for im in frames]
    pages=[np.hstack(tiles[i:i+cols]) for i in range(0,len(tiles),cols)]
    assert cv.imwrite(str(path),np.vstack(pages),[cv.IMWRITE_JPEG_QUALITY,94])


def encode(movie=MOVIE, audio=OUT/'score.wav', seconds=LENGTH, picture=render, lines=LINES):
    tmp=movie.with_suffix('.tmp.mp4')
    title=movie.stem.replace('-', ' ')
    cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','bgr24',
         '-s',f'{W}x{H}','-r',str(FPS),'-i','-', '-i',str(audio),
         '-vf','scale=out_color_matrix=bt709,format=yuv420p','-colorspace','bt709',
         '-color_trc','bt709','-color_primaries','bt709','-c:v','libx264','-crf','16',
         '-preset','fast','-threads','6','-c:a','aac','-ar','48000','-b:a','192k',
         '-metadata',f'title=Fire — {title}','-movflags','+faststart',str(tmp)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as enc:
        for n in range(FPS*seconds): enc.stdin.write(picture(n/FPS).tobytes())
    if enc.returncode: raise RuntimeError('FFmpeg failed')
    tmp.replace(movie)
    subtitles(movie.with_suffix('.srt'),lines)
    print(movie,movie.stat().st_size,'bytes')


def preview(movie=MOVIE, seconds=LENGTH, path=OUT/'preview.jpg',
            times=(4.83,11.75,16.6,18.51,21.1,24.76,29.29,30.92,39.96,43.51,51.76,54.55,58.78,68.54,83.37)):
    indices={round(t*FPS) for t in times}
    cap=cv.VideoCapture(str(movie),cv.CAP_FFMPEG)
    picks=[]
    for n in range(FPS*seconds):
        ok,im=cap.read()
        if not ok or im.shape!=(H,W,3): raise RuntimeError(f'bad frame {n}')
        if n in indices: picks.append(im)
    assert len(picks)==len(times) and not cap.read()[0]
    cap.release()
    sheet(picks,path)
    print('decoded',FPS*seconds,'frames at',W,H)


if __name__=='__main__':
    if '--proof' in sys.argv:
        times=[30.17,31.8,34.5,35.32,38.6,40.14,47.05,51.7,54.3,55.88,58.75,60.6,62.55,64.3,67.77,73.26,75.76,82.64]
        sheet((render(t) for t in times),BUILD/'night.jpg',w=480)
    else:
        encode()
        preview()
