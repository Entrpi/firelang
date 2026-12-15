"""A dolly through the valley, with glass, brass and rooftops on separate depth planes."""
from functools import lru_cache
from math import sin, pi
import cv2 as cv
import numpy as np
from stage import W, H, HERE, ease, gain

# The surveyed coordinates are on the original plate. Z=1 is the post office.
WIDTH, HEIGHT = 1672, 941
FOCUS = (924, 574)


def project(z, travel, step=1):
    # Pinhole camera travelling along the ray through the lit desk.
    s = 1 / (1 - travel/z)
    dx = (1-s)*FOCUS[0]
    dy = (1-s)*FOCUS[1]
    return np.array([[s*step, 0, dx], [0, s*step, dy]]) * [[W/WIDTH], [H/HEIGHT]]


def matte(points, feather):
    mask = np.zeros((HEIGHT, WIDTH), np.uint8)
    cv.fillPoly(mask, [np.array(points, np.int32)], 255, lineType=cv.LINE_AA)
    return cv.GaussianBlur(mask, (0, 0), feather)


def behind(image, mask):
    """Extend the dark backdrop a little under the occluding rooftops."""
    small = cv.resize(image, (836,470), interpolation=cv.INTER_AREA)
    hole = cv.resize(np.uint8(mask > 40), (836,470))
    back = cv.inpaint(small, hole, 4, cv.INPAINT_NS)
    low = cv.resize(back, (WIDTH,HEIGHT), interpolation=cv.INTER_CUBIC)
    ramp = np.clip((mask.astype('f')-30)/140,0,1)
    return cv.blendLinear(low,image,ramp,1-ramp)


@lru_cache(1)
def valley():
    town = cv.imread(str(HERE/'art'/'town.png'))
    assert town.shape == (HEIGHT, WIDTH, 3)
    # The houses to the west and their aerial wires stay on the hillside.
    near = matte([(644,941),(644,837),(754,832),
                  (805,807),(904,748),(959,748),(967,658),(1020,647),(1079,647),
                  (1081,743),(1208,751),(1331,710),(1547,713),(1556,675),(1635,673),
                  (1633,705),(1672,720),(1672,941),(0,941)], 6.)
    hill = matte([(646,691),(635,645),(566,602),(553,566),(532,546),(557,509),(615,494),
                  (640,525),(637,574),(687,561),(799,529),(890,524),(893,497),(947,497),
                  (947,522),(1009,527),(997,577),(1044,591),(1087,598),(1156,616),
                  (1200,647),(1250,662),(1672,694),(1672,941),(630,941)], 2.)
    # Give the shadow under the board a soft, recessed edge at the change of depth.
    hill[643:] = cv.GaussianBlur(hill, (0,0), 12)[643:]
    tower = matte([(827,240),(845,240),(840,300),(850,315),(845,345),(872,345),
                   (872,383),(846,383),(859,540),(812,540),(827,346),(822,320),
                   (831,305)], 1.8)
    # Keep a clear strip of the far ridge behind the open lattice.
    cv.circle(tower, (836,250), 51, 255, -1)
    halo = cv.GaussianBlur(tower, (0,0), 6)
    tower = cv.max(tower,halo)
    tower[170:299] = halo[170:299]
    sky = behind(town,tower)
    # Keep the lit miniature's soft interior details and colour temperature.
    street = behind(town, near)
    sky = behind(sky, near)
    office = cv.max(hill, tower)
    # A low, broad haze between two roof lines, sampled in a moving bank of noise.
    rng = np.random.default_rng(37)
    banks = []
    for y, depth, thickness, drift in [(496,1.17,64,24), (687,.91,42,38)]:
        a = sum(cv.resize(rng.normal(size=(k, 4*k)).astype('f'), (640,236),
                          interpolation=cv.INTER_CUBIC) * weight
                for k, weight in [(5,.62), (12,.32), (23,.22), (54,.13)])
        a = np.clip(.68 + a, 0, 2)
        falloff = np.exp(-((np.arange(236)*4-y)/thickness)**2).astype('f')
        banks.append((a, falloff, depth, drift))
    return sky, street, town, office, near, banks


def fog(frame, bank, travel, t):
    noise, envelope, z, speed = bank
    offset = speed*(5-t)/4
    lo = int(offset)
    a = cv.addWeighted(noise[:,lo:lo+418], 1-(offset-lo),
                       noise[:,lo+1:lo+419], offset-lo, 0)
    haze = a*envelope[:,None]
    matrix = project(z, travel, 4) / 4
    haze = cv.warpAffine(haze, matrix, (W//4,H//4))
    layer = cv.merge([gain(haze,26), gain(haze,18), gain(haze,10)])
    cv.add(frame, cv.resize(layer,(W,H)), dst=frame)


def glow(im, x, y, rx, ry, colour):
    sx, sy = int(rx*3), int(ry*3)
    l, r = max(0, x-sx), min(WIDTH, x+sx)
    top, bottom = max(0, y-sy), min(HEIGHT, y+sy)
    roi = im[top:bottom,l:r]
    ys,xs = np.ogrid[top:bottom,l:r]
    energy = np.exp(-.5*(((xs-x)/rx)**2+((ys-y)/ry)**2))
    roi[:] = np.clip(roi + energy[:,:,None]*colour, 0, 255)


def lights(im, t, windows):
    for i,(x,y,r) in enumerate(windows):
        # Distinct screen refreshes. The spill falls on the window jamb as well.
        flicker = .43*sin(9*t+i*3)+.26*sin(18*t+i)+.31*sin(4.7*t+2*i)
        glow(im,x,y,r,r,(73*flicker-22,56*flicker-17,28*flicker-9))
        glow(im,x,y,r*1.9,r*1.5,(9+8*flicker,7+6*flicker,1))


def village(t):
    sky, street, town, office, near, banks = valley()
    travel = .012 + .335*(.68*t/5+.32*ease(0,5,t))
    far = sky.copy()
    lights(far,t,[(149,850,29),(178,535,7),(388,582,8),(1285,596,6),(1518,648,12)])
    out = cv.warpAffine(far, project(1.18,travel), (W,H), flags=cv.INTER_CUBIC)
    fog(out, banks[0], travel, t)
    middle = street.copy()
    beacon = .5+.5*sin(2*pi*t/2.4)
    glow(middle,836,250,18,16,(0,-4,18+33*beacon))
    glow(middle,836,250,6,5,(-10,-104,70+45*beacon))
    glow(middle,836,250,2,2,(118,89,80))
    glow(middle,916,578,68,33,(1,7,18))
    close = town.copy()
    lights(close,t,[(1425,897,24)])
    for z, layer, mask in [(1.,middle,office), (.89,close,near)]:
        matrix = project(z,travel)
        front = cv.warpAffine(layer,matrix,(W,H),flags=cv.INTER_CUBIC)
        alpha = cv.warpAffine(mask,matrix,(W,H)).astype('f')/255
        cv.blendLinear(front,out,alpha,1-alpha,dst=out)
        if z==1.: fog(out,banks[1],travel,t)
    return gain(out,ease(0,.57,t)*(1-ease(4.4,4.98,t)))
