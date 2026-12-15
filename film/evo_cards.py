"""Cover and reply card derived from the measured family tree."""
import cv2 as cv
from evo_cut import black,gen,live,moth,branch,logo,typeset,OUT,IVORY,GOLD,FAINT
from stage import text,pt


def save(im,name):
    assert cv.imwrite(str(OUT/('Fire-'+name+'.png')),im)


def cover():
    im=black(38.8)
    logo(im,360,51,.389)
    branch(im,360,78,136,183,.976,.58)
    branch(im,360,78,584,183,.976,.58)
    moth(im,56,132,208,155,.87,1)
    moth(im,81,588,208,163,.92,2)
    moth(im,31,360,186,310)
    text(im,'A compiler with a family tree',360,320,39,'serif',IVORY)
    text(im,'firelang.si',360,375,15,'mono',GOLD)
    save(im,'Cover')


def card():
    im=black(26.7)
    logo(im,627,45,.296)
    text(im,'What the winner passed on',43,44,27,'serif',IVORY,align=0)
    text(im,'ARM64 instructions per function',44,87,15,'regular',FAINT,align=0)
    for i,label in enumerate(['Original','First child','Next child']):
        x=322+140*i
        moth(im,7+12*i,x,131,116,1,(1,0,2)[i])
        text(im,label,x,182,16,'sans',IVORY)
        for j,key in enumerate(['route','stamps']):
            val=gen(i)['winner'][key]
            text(im,str(val),x,226+45*j,22,'mono',GOLD if val<17 else IVORY)
    for j,label in enumerate(['Pick a route','Count stamps']):
        text(im,label,44,226+45*j,19,'sans',IVORY,align=0)
    cv.line(im,pt(43,302),pt(674,302),(53,72,95),2,cv.LINE_AA)
    s=live()['summary']
    text(im,'The lantern program never entered the contest.',44,333,20,'serif',IVORY,align=0)
    text(im,f'It inherited the shortcut anyway. {s["before"]} → {s["after"]} instructions. Same two lights.',
         44,370,15,'sans',GOLD,align=0)
    save(im,'Inheritance')


if __name__=='__main__':
    typeset()
    cover()
    card()
