import { bench } from './common.mjs';

function fibonacci(n) {
  if (n < 2) return n;
  return fibonacci(n - 1) + fibonacci(n - 2);
}

const n = Number(process.argv[4]);
bench(() => fibonacci(n));
