import { advance, follow, glow, phase } from './kernel.mjs';

// GPU and Canvas2D share the same simulation, including the pause boundary.
export function motion(scene: number) {
  const count = [156, 88, 48][scene];
  const particles = new Float32Array(count * 4);
  const camera = new Float32Array([0, 0, 0, scene]);
  let time = 0n;
  let x = 1024n, y = 1024n;
  const seeds = Array.from({ length: count }, (_, i) => ({
    id: BigInt(i),
    x: ((i * 8731) % 997) / 997,
    y: ((i * 3221) % 991) / 991,
  }));

  function update(dt: number, targetX: number, targetY: number, zeroGlow = false) {
    const elapsed = BigInt(Math.min(50, Math.max(0, Math.round(dt))));
    time = advance(time, elapsed);
    x = follow(x, BigInt(targetX), elapsed);
    y = follow(y, BigInt(targetY), elapsed);
    camera[0] = Number(time) / 1000;
    camera[1] = (Number(x) - 1024) / 160000;
    camera[2] = (Number(y) - 1024) / 180000;
    for (let i = 0; i < count; ++i) {
      const seed = seeds[i];
      const age = phase(time, seed.id);
      const life = Number(age) / 4096;
      const drift = Math.sin(life * 8 + i) * 0.009 + life * 0.042;
      const size = 0.46 + seed.y * 1.15;
      const j = i * 4;
      particles[j] = 0.07 + seed.x * 0.92 + drift - camera[1] * size * 3;
      particles[j + 1] = seed.y * 0.91 + 0.21 - life * 0.33 - camera[2] * size * 3;
      particles[j + 2] = size;
      particles[j + 3] = zeroGlow ? 0 : Number(glow(age)) / 2048;
    }
  }
  return { camera, particles, count, update };
}
export type Motion = ReturnType<typeof motion>;
