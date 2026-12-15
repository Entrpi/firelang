"""Small puppet workshop. Distances are in head radii, with the lens on +Z."""
from collections import defaultdict
import json
from math import pi
import os
from pathlib import Path
import subprocess

import cv2 as cv
import numpy as np
from scipy.interpolate import CubicSpline
from stage import BUILD

ZERO = (0, 0, 0)


def unit(v):
    return v / np.maximum(1.e-9, np.linalg.norm(v, axis=-1, keepdims=True))


def normal_map(folder):
    # Periodic, multiscale height field for wool fibre and stippled clay.
    path = folder/'fibre.png'
    rng = np.random.default_rng(13)
    from scipy.ndimage import gaussian_filter
    z = sum(gaussian_filter(rng.standard_normal((512,512)), r, mode='wrap')*r**1.2
            for r in (.8, 1.8, 3.5, 7, 15))
    v, h = [np.roll(z,1,k)-np.roll(z,-1,k) for k in (0,1)]
    n = unit(np.dstack([np.ones_like(v)*1.6, -v, h]))
    assert cv.imwrite(str(path), np.uint8(127.5*(n+1)))
    return str(path)


def ribbon(points, radii, sides=9):
    """Parallel transport along the centre line, with circular sections."""
    p = np.asarray(points)
    along = unit(np.gradient(p, axis=0))
    ref = np.eye(3)[np.argmin(abs(along[0]))]
    x = np.empty_like(along)
    for i, t in enumerate(along):
        ref = ref - ref.dot(t)*t
        ref /= max(np.linalg.norm(ref), 1.e-9)
        x[i] = ref
    y = np.cross(along, x)
    a = np.arange(sides)*(2*pi/sides)
    return p[:,None] + np.asarray(radii)[:,None,None]*(
        np.cos(a)[None,:,None]*x[:,None] + np.sin(a)[None,:,None]*y[:,None])


class Stage:
    def __init__(self, name, frames, exposure=.55):
        self.name, self.frames = name, frames
        self.dir = (BUILD/name).resolve()
        self.dir.mkdir(exist_ok=True, parents=True)
        self.detail = normal_map(self.dir)
        self.lines, self.keys, self.mesh, self.count = [], [], defaultdict(list), 0
        self.cmd('settings_update', width=1920, height=1080, fps=12, duration=frames/12,
                 samples=12, tonemap='aces', exposure=exposure, shutter=0, ao=1.5, ao_distance=.24,
                 contact_shadows=1, grain=0, bloom=0, vignette=0, sharpen=.11)
        self.cmd('world_update', background='transparent', color_top='#928678',
                 color_bottom='#483e42', env_intensity=.51, ground=False)

    def cmd(self, command, **args):
        s = json.dumps(args, separators=(',', ':'), allow_nan=False, default=float)
        self.lines.append(dict(name=command, args=json.loads(s)))

    def material(self, name, color, rough=.76, metal=0, texture=0, tile=.52, **extra):
        if texture:
            extra.update(detail_normal_image=self.detail, detail_scale=texture, detail_tile=tile)
        self.cmd('material_add', name=name, base_color=color, metallic=metal, roughness=rough, **extra)

    def group(self, name, parent=None, position=ZERO, rotation=ZERO, **kw):
        if parent: kw['parent'] = parent
        self.cmd('object_add', name=name, position=position, rotation=rotation, **kw)
        return name

    def ball(self, parent, mat, pos, size, rot=ZERO, name=None, seg=42):
        self.count += 1
        return self.group(name or f'Piece{self.count}', parent, pos, rot, material=mat,
                          scale=size, shape=dict(type='sphere',radius=1,segments=seg))

    def curve(self, parent, mat, points, radii, sides=9, steps=25, threads=0, spread=.9):
        knots = np.linspace(0,1,len(points))
        u = np.linspace(0,1,steps)
        path = CubicSpline(knots, points, bc_type='natural')(u)
        rad = np.interp(u, knots, radii) if np.ndim(radii) else np.repeat(radii,steps)
        shell = ribbon(path, rad, sides)
        self.mesh[parent,mat].append(shell)
        if threads:
            a = np.arange(threads)[None,:]*(2*pi/threads)+u[:,None]*1.7
            x = shell[:,0]-path
            y = shell[:,sides//4]-path
            for k in range(threads):
                strand = path + spread*(np.cos(a[:,k,None])*x+np.sin(a[:,k,None])*y)
                self.mesh[parent,mat].append(ribbon(strand, rad*.13, 5))

    def oval(self, parent, mat, profile, sides=84, rows=48, sculpt=None):
        """A watertight turned form, from bottom to top, with optional sculpting."""
        knots = np.linspace(0,1,len(profile))
        v = CubicSpline(knots, profile, bc_type='natural')(np.linspace(0,1,rows))
        y,w,d,z = v.T[:,:,None]
        a = 2*pi*np.arange(sides)/sides
        x = np.sin(a)*w
        y = y+0*x
        z = np.cos(a)*d+z
        if sculpt: x,y,z = sculpt(x,y,z,a)
        self.mesh[parent,mat].append(np.stack([x,y,z],axis=2))

    def track(self, target, prop, values):
        assert len(values)==self.frames
        for i, val in enumerate(values):
            self.keys.append(dict(target=target,property=prop,time=round(i/12,7),
                                  value=np.round(val,6).tolist(),ease='linear'))

    def write(self):
        for i, ((parent,mat), surfaces) in enumerate(self.mesh.items()):
            path = self.dir/f'{parent}-{mat}.obj'
            with path.open('w') as f:
                start = 1
                for surf in surfaces:
                    rows, cols = surf.shape[:2]
                    np.savetxt(f,surf.reshape(-1,3),fmt='v %.6f %.6f %.6f')
                    a = np.arange((rows-1)*cols).reshape(-1,cols)+start
                    b = np.roll(a,-1,axis=1)
                    faces = np.stack((a,b,b+cols,a+cols),axis=2)
                    np.savetxt(f,faces.reshape(-1,4),fmt='f %d %d %d %d')
                    start += rows*cols
            self.group('Sculpt'+str(i),parent,material=mat,shape=dict(type='file',path=str(path)))
        for i in range(0,len(self.keys),128):
            self.cmd('keys_set',keys=self.keys[i:i+128])
        path = self.dir.with_suffix('.json')
        self.cmd('scene_save',path=str(path))
        batch = self.dir.with_suffix('.commands.json')
        batch.write_text(json.dumps(self.lines))
        result=subprocess.run([os.environ.get('NANORENDER','nanorender'),'run',str(batch)],
                              capture_output=True,text=True)
        if result.returncode or not path.exists():
            raise RuntimeError(result.stdout[-700:]+result.stderr[-450:])
        return path

    def shoot(self, proof=None, samples=20):
        path = self.write()
        cli = [os.environ.get('NANORENDER','nanorender'),'render',str(path),'--ray-tracing','quick']
        if proof is not None:
            args = ['--out',str(self.dir/f'pose-{proof}.png'),'--time',str(proof/12),
                    '--samples','8','--size','1280x720']
        else:
            args = ['--anim',str(self.dir),'--fps','12','--frame-format','png',
                    '--samples',str(samples),'--size','1920x1080']
        subprocess.run(cli+args,check=True)
