import { readFileSync } from 'node:fs';
import { bench } from './common.mjs';

function distance(s, t) {
  if (s.length > t.length) [s, t] = [t, s];
  const m = s.length;
  const n = t.length;
  let prev = new Uint32Array(m + 1);
  let curr = new Uint32Array(m + 1);
  for (let j = 0; j <= m; j++) prev[j] = j;
  for (let i = 1; i <= n; i++) {
    curr[0] = i;
    for (let j = 1; j <= m; j++) {
      const cost = s.charCodeAt(j - 1) === t.charCodeAt(i - 1) ? 0 : 1;
      curr[j] = Math.min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost);
    }
    [prev, curr] = [curr, prev];
  }
  return prev[m];
}

function distances(words) {
  const list = [];
  for (let i = 0; i < words.length; i++) {
    for (let j = i + 1; j < words.length; j++) list.push(distance(words[i], words[j]));
  }
  return list;
}

const words = readFileSync(process.argv[4], 'latin1').replace(/\n$/, '').split('\n');
bench(() => distances(words), (list) => list.reduce((a, b) => a + b, 0));
