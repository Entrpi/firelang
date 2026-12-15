// Trusted host. Only canonical Fire-generated modules enter this process.
// The guest receives three booleans, never log contents or host functions.
'use strict';
const fs = require('node:fs');
for (const scope of ['fs.read', 'fs.write', 'child', 'worker', 'addons']) {
  if (process.permission.has(scope)) throw Error('unexpected host permission');
}
// Local runs use stdin for the batch. In Daytona, stdin supplies this script
// instead, and argv carries only a bounded base64 batch of public Wasm bytes.
const remote = process.argv[1] === '-';
const modules = JSON.parse(remote ? Buffer.from(process.argv[2], 'base64').toString('utf8')
                                  : fs.readFileSync(0, 'utf8'));
if (!Array.isArray(modules) || modules.length > 16) throw Error('invalid batch');
const results = modules.map(encoded => {
  const bytes = Buffer.from(encoded, 'base64');
  if (bytes.length > 512) throw Error('module too large');
  const mod = new WebAssembly.Module(bytes);
  const exports = WebAssembly.Module.exports(mod);
  if (WebAssembly.Module.imports(mod).length || exports.length !== 1 ||
      exports[0].name !== 'head' || exports[0].kind !== 'function') {
    throw Error('invalid policy interface');
  }
  const {head} = new WebAssembly.Instance(mod, Object.create(null)).exports;
  for (const args of [[2, 0, 0], [0, 2, 0], [0, 0, 2]]) {
    try {
      head(...args);
      throw Error('invalid boolean accepted');
    } catch (error) {
      if (!(error instanceof WebAssembly.RuntimeError)) throw error;
    }
  }
  return Array.from({length: 8}, (_, bits) => {
    const result = head(bits >> 2, bits >> 1 & 1, bits & 1);
    if (result < 1n || result > 7n) throw Error('invalid preview split');
    return Number(result);
  });
});
process.stdout.write(JSON.stringify(remote ? {os: process.platform, results} : results));
