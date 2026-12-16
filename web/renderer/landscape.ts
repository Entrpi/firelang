import { openSurface } from './gpu';
import { motion, type Motion } from './motion';
import { landscape, sparks } from './shaders';

export type Backend = 'WebGPU' | 'Canvas 2D';

type Painter = { paint: () => void; close: () => void };

async function webGPU(canvas: HTMLCanvasElement, image: HTMLImageElement, state: Motion, lost: () => void): Promise<Painter> {
  const gpu = await openSurface(canvas, lost);
  try {
    const camera = gpu.buffer(state.camera);
    const particles = gpu.buffer(state.particles, true);
    const [world, embers] = await Promise.all([
      gpu.layer({ source: landscape, bindings: [gpu.texture(image), camera.binding, gpu.sampler()] }),
      gpu.layer({
        source: sparks, vertices: 6, bindings: [particles.binding],
        blend: { color: { srcFactor: 'one', dstFactor: 'one' }, alpha: {} },
      }),
    ]);
    return {
      paint() {
        camera.upload();
        particles.upload();
        gpu.frame(draw => {
          draw(world);
          draw(embers, state.count);
        });
      },
      close: gpu.close,
    };
  } catch (error) {
    gpu.close();
    throw error;
  }
}

function canvas2D(canvas: HTMLCanvasElement, image: HTMLImageElement, { particles, camera }: Motion): Painter {
  const ctx = canvas.getContext('2d', { alpha: false })!;
  const { width, height } = canvas;
  ctx.imageSmoothingEnabled = false;
  return {
    paint() {
      ctx.drawImage(image, -Math.round(width * (0.009 + camera[1])), -Math.round(height * (0.009 + camera[2])), width * 1.018, height * 1.018);
      ctx.fillStyle = '#ff7827';
      for (let i = 0; i < particles.length; i += 4) {
        const size = Math.round(particles[i + 2] * width * 0.002);
        ctx.globalAlpha = particles[i + 3];
        ctx.fillRect(Math.round(particles[i] * width), Math.round(particles[i + 1] * height), size, size);
      }
      ctx.globalAlpha = 1;
    },
    close() {},
  };
}

export function mount(host: HTMLDivElement, image: HTMLImageElement, scene: number, ready: (backend: Backend) => void) {
  const canvas = () => {
    const element = document.createElement('canvas');
    element.width = image.naturalWidth;
    element.height = image.naturalHeight;
    return element;
  };
  const state = motion(scene);
  let stopped = false, visible = false, paused = true, fallback = false;
  let zeroGlow = false;
  let previous = 0, pending = 0, targetX = 1024, targetY = 1024;
  let painter: Painter | undefined;
  function render(now: number) {
    pending = 0;
    if (!painter || stopped || !visible || paused || document.hidden) return;
    if (!previous || now - previous >= 15) {
      state.update(previous ? now - previous : 0, targetX, targetY, zeroGlow);
      painter.paint();
      previous = now;
    }
    pending = requestAnimationFrame(render);
  }
  function sync() {
    cancelAnimationFrame(pending);
    previous = 0;
    if (visible && !paused && !document.hidden) pending = requestAnimationFrame(render);
  }
  const observer = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; sync(); });
  observer.observe(host);
  document.addEventListener('visibilitychange', sync);
  const pointer = (event: PointerEvent) => {
    if (paused || !visible || event.pointerType !== 'mouse') return;
    const rect = host.getBoundingClientRect();
    const sample = (value: number) => Math.round(2048 * Math.max(0, Math.min(1, value)));
    targetX = sample((event.clientX - rect.left) / rect.width);
    targetY = sample((event.clientY - rect.top) / rect.height);
  };
  window.addEventListener('pointermove', pointer);

  function install(element: HTMLCanvasElement, next: Painter, backend: Backend) {
    if (stopped || (fallback && backend === 'WebGPU')) return next.close();
    painter?.close();
    painter = next;
    state.update(0, targetX, targetY, zeroGlow);
    painter.paint();
    host.replaceChildren(element);
    ready(backend);
    sync();
  }
  function useFallback() {
    if (stopped || fallback) return;
    fallback = true;
    const element = canvas();
    install(element, canvas2D(element, image, state), 'Canvas 2D');
  }
  const main = canvas();
  webGPU(main, image, state, useFallback).then(p => install(main, p, 'WebGPU')).catch(useFallback);
  return {
    pause(value: boolean) { paused = value; sync(); },
    setZeroGlow(value: boolean) {
      if (zeroGlow === value || stopped) return;
      zeroGlow = value;
      state.update(0, targetX, targetY, zeroGlow);
      painter?.paint();
    },
    dispose() {
      stopped = true;
      cancelAnimationFrame(pending);
      observer.disconnect();
      document.removeEventListener('visibilitychange', sync);
      window.removeEventListener('pointermove', pointer);
      painter?.close();
      host.replaceChildren();
    },
  };
}
