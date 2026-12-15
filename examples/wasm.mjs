// ./firec wasm examples/ring.fire -o ring.wasm && node examples/wasm.mjs ring.wasm
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';

const module = await WebAssembly.compile(await readFile(process.argv[2]));
assert.deepEqual(WebAssembly.Module.imports(module), []);
const { exports: { next } } = await WebAssembly.instantiate(module);
assert.equal(next(6n, 8n), 7n);
assert.equal(next(7n, 8n), 0n);
const max = (1n << 64n) - 1n;
assert.equal(BigInt.asUintN(64, next(max - 2n, max)), max - 1n);
assert.throws(() => next(8n, 8n), WebAssembly.RuntimeError);
assert.throws(() => next(0n, 0n), WebAssembly.RuntimeError);
console.log('next(6, 8) = 7; next(7, 8) = 0; invalid inputs trapped.');
