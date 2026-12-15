"""The Fire site header at film scale, using its original pixel artwork and face."""
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE=Path(__file__).resolve().parent
ICON=HERE/'art'/'fire-icon.png'
FACE=HERE.parent/'web/app/fonts/Nanosans-SemiBold.woff2'


@lru_cache(12)
def lockup(height, ink='#f8f7f6'):
    # /icon.svg has a 16 by 18 pixel view box. Keep its contour on whole pixels.
    h=round(height)
    face=ImageFont.truetype(str(FACE),round(h*26/30))
    icon=Image.open(ICON).convert('RGBA').resize((round(h*16/18),h),Image.Resampling.NEAREST)
    gap=round(h*10/30)
    x=icon.width+gap
    offset=0
    offsets=[]
    for c in 'Fire':
        offsets.append(x+round(offset))
        offset+=face.getlength(c)-.055*face.size
    l,t,r,b=face.getbbox('Fire')
    out=Image.new('RGBA',(offsets[-1]+face.getbbox('e')[2]+2,h))
    out.alpha_composite(icon)
    draw=ImageDraw.Draw(out)
    for c,left in zip('Fire',offsets):
        draw.text((left,round((h-t-b)/2)),c,fill=ink,font=face)
    return out


def inscribe(im):
    name=lockup(300)
    im.paste(name,((im.width-name.width)//2,(im.height-name.height)//2),name)


def logo(im,x,y,scale,alpha=1,fire=0):
    import cv2 as cv
    import numpy as np
    from stage import paste,S
    art=lockup(round(scale*106*S))
    pic=cv.cvtColor(np.asarray(art),cv.COLOR_RGBA2BGRA)
    paste(im,pic,x*S-art.width/2,y*S-art.height/2,alpha)
