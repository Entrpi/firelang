"""The postmaster's threshold, 35.23–45.30. Work in native plate pixels."""
from functools import lru_cache
from math import cos, exp, pi, sin
import cv2 as cv
import numpy as np
from eleven import KNOCKS
from stage import W, H, plate, ease, gain

# A frontal plane for the door and a receding plane for the floorboards.
# Both have unit depth exactly where they meet. The envelope lies on the floor.
SILL, HORIZON = 742, 370
Y, X = np.mgrid[2:H:4, 2:W:4].astype('f')
MOTES = np.random.default_rng(49).random((116, 5))


def expose(im, intensity):
    values = cv.resize(np.float32(intensity), (W, H), interpolation=cv.INTER_LINEAR)
    return cv.multiply(im, cv.merge([values]*3), dtype=cv.CV_8U)


def dolly(src, advance, zoom, aim_x, aim_y, floor_scale=1.):
    """Project the two planes, using lens shift to keep the target in frame."""
    slope = advance / (SILL-HORIZON)
    depth = 1 - advance - slope*max(0, aim_y-SILL)
    center = np.array([[1., 0., W/2-zoom*(aim_x-W/2)/depth],
                       [0., 1., H/2-zoom*(aim_y-H/2)/depth], [0., 0., 1.]])
    model = np.array([[zoom, 0., -zoom*W/2], [0., zoom, -zoom*H/2],
                      [0., 0., 1-advance]])
    split = int(np.clip(round(center[1, 2]+(SILL-H/2)*zoom/(1-advance)), 0, H))
    frame = np.empty_like(src)
    if split:
        cv.warpPerspective(src, center@model, (W, split), dst=frame[:split])
    if split < H:
        model[2] = [0., -slope, 1+slope*HORIZON]
        model[1] += [0., zoom*(floor_scale-1), -SILL*zoom*(floor_scale-1)]
        center[1, 2] -= split
        cv.warpPerspective(src, center@model, (W, H-split), dst=frame[split:])
    return frame


def flecks(frame, t, advance, split, power=1.):
    """Specks seen only where the crack lights the air between camera and door."""
    light = np.zeros_like(frame)
    for x, y, phase, d, r in MOTES:
        z = 1 / (1-advance*(1.06+.9*d))
        px = W/2+z*((x-.5)*1600+32*sin(phase*2*pi+t*.7))
        py = split+z*((y-.76)*600-24*t*(.18+r))
        a = power*exp(-((py-split)/245)**2-((px-962)/704)**2)
        a *= (.6+.4*cos(phase*7+t*2.1))**2
        if a < .03: continue
        cv.circle(light, (round(px),round(py)), round(z*(.6+2*r)),
                  (22*a,94*a,169*a), -1, cv.LINE_AA)
    cv.add(frame, cv.GaussianBlur(light, (11, 11), 1.67), dst=frame)


@lru_cache(1)
def seal_plane():
    door = plate('threshold')
    # A shallow focus pull leaves a small halo along the hot gap.
    base = cv.GaussianBlur(door, (25, 25), 5.)
    low = np.clip((SILL+5-Y)/215, 0, 1)
    mask = cv.resize(low, (W,H))
    return cv.blendLinear(base, door, mask, 1-mask)


def letter(t):
    move = ease(35.05, 38.85, t)
    z, advance = 1.067+.233*move, .28*move
    y = 526+349*move
    focus = ease(35.52, 37.73, t)
    src = cv.addWeighted(plate('threshold'), 1-focus, seal_plane(), focus, 0)
    # A specular glint traverses the raised lip of the sealing wax.
    px = 936+77*move
    glint = np.exp(-((X-px)/13)**2-((Y-889+(.011*(X-981)**2))/6)**2)
    spill = np.exp(-((Y-790)/158)**2)
    src = expose(src, 1+.43*glint+.024*spill*sin(3.5*t)-.17*focus*(1-spill))
    frame = dolly(src, advance, z, 957+17*move, y)
    seam = H/2+z*((SILL-H/2)/(1-advance)-(y-H/2)/
                  (1-advance*max(1, (y-HORIZON)/(SILL-HORIZON))))
    flecks(frame, t-35.23, advance, seam)
    return frame


def warning(t):
    # Keep the whole handwritten warning legible even at the end of the move.
    push = ease(38.29, 43.01, t)
    zoom = 1.021 + .147*push
    m = cv.getRotationMatrix2D((W/2, H/2), .18-1.08*push, zoom)
    m[:, 2] += 12*push, 4*push
    image = cv.warpAffine(plate('warning'), m, (W,H))
    tremor = .032*sin(9.4*t)+.013*sin(16.2*t)+.017*sin(4.1*t)
    shade = .5+.5*np.tanh((X+.21*Y-2050+505*ease(40.59,42.68,t))/336)
    return expose(image, 1.036+tremor*(1-X/W)-.32*shade)


def footsteps(t):
    # Boots cross the light in succession. Occlusion at the sill is sharp,
    # grading into reflected shadow on the planks and a soft falloff above it.
    floor = np.maximum(0, Y-SILL)
    wood = np.maximum(0, SILL-Y)
    paths = (ease(42.72, 43.22, t), ease(43.06, 43.48, t))
    occluded = np.zeros_like(X)
    for f, stop, width in zip(paths, (1118, 816), (104, 94)):
        center = 175+(stop-175)*f
        radius = width*(.72+.28*f)
        dx = abs(X-center-(center-W/2)*floor/(SILL-HORIZON))
        blur = 6+.27*wood+.17*floor
        occluded += .5+.5*np.tanh((radius+.11*floor-dx)/blur)
    bounce = .43*np.exp(-(wood/173)**2)
    direct = .54*np.exp(-(wood/16)**2)
    shade = 1-np.minimum(1, occluded)*(bounce+direct)
    return expose(plate('threshold'), shade)


def brass(frame, angle):
    if angle < .023:
        return
    # Rotate the plate's actual inner brass flap about its upper pin. Project
    # the bottom edge towards us, exposing a wedge of darkness underneath.
    x0, y0 = 843, 114
    w, h, lens = 246, 37, 1450
    offset = h*sin(angle)
    scale = lens/(lens-offset)
    bottom = h*scale*cos(angle)
    left = w*(1-scale)/2
    src = np.float32([[0,0], [w,0], [w,h], [0,h]])
    dst = np.float32([[0,0], [w,0], [w-left,bottom], [left,bottom]])
    tile = frame[y0:y0+h, x0:x0+w]
    moved = cv.warpPerspective(tile, cv.getPerspectiveTransform(src, dst), (w,h))
    spec = sin(angle)**2
    tile[:] = gain(moved, 1+2.6*spec)
    cv.line(tile, (1, round(bottom)-1), (w-2, round(bottom)-1),
            (13+66*spec,27+175*spec,43+207*spec), 2, cv.LINE_AA)


def waiting(t):
    frame = footsteps(t)
    impulse = angle = 0.
    # Damped vibration in the camera mount, with a second bounce against
    # the stop of the slot. The third blow lands just before the cut.
    for k, loudness in zip(KNOCKS, (1., .71, 1.4)):
        dt = t-k
        if dt >= 0:
            impulse += loudness*exp(-15*dt)*cos(57*dt)
            angle += loudness*1.24*exp(-8.8*dt)*abs(sin(30*dt))
    brass(frame, angle)
    creep = ease(43.45, 45.46, t)
    # Stay above the letter, which has already been picked up.
    z = 1.41+.99*creep
    x = 1005+175*creep+1.7*impulse
    y = 405-161*creep+4.5*impulse
    frame = dolly(frame, 0., z, x, y, floor_scale=1.95)
    if creep < .6:
        flecks(frame, t-42.68, 0., H/2+z*(SILL-y), .36*(1-creep/.6))
    return frame


def threshold(t):
    if t < 38.56: return letter(t)
    if t < 42.68: return warning(t)
    return waiting(t)
