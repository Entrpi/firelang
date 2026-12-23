import { bench } from './common.mjs';

function loops(u) {
  const r = Math.floor(Math.random() * 10000);
  const a = new Int32Array(10000);
  for (let i = 0; i < 10000; i++) {
    for (let j = 0; j < 10000; j++) {
      a[i] = a[i] + (j % u);
    }
    a[i] += r;
  }
  return a[r];
}

const u = Number(process.argv[4]);
bench(() => loops(u));
