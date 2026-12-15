import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

// Fire refuses to overwrite outputs. Only promote successful, checked builds.
const out = mkdtempSync(join(tmpdir(), 'fire-web-'));
try {
  const sources = {
    kernel: 'renderer/kernel.fire',
    ring: '../examples/ring.fire',
    midpoint: '../examples/midpoint.fire',
  };
  for (const [name, source] of Object.entries(sources)) {
    execFileSync('python3', ['../fire', 'wasm', source, '--ts', '-o', join(out, name + '.wasm')], { stdio: 'inherit' });
  }
  for (const name of Object.keys(sources)) {
    for (const ext of ['wasm', 'mjs', 'd.mts']) {
      copyFileSync(join(out, `${name}.${ext}`), `renderer/${name}.${ext}`);
    }
  }
} finally {
  rmSync(out, { recursive: true, force: true });
}
