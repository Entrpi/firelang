// Written for this suite: the upstream repository has no Node program with a clock inside.

// Calls f until its times add up to `limit` milliseconds.
function measure(f, limit) {
  const times = [];
  let last;
  for (let spent = 0; spent < limit; spent += times.at(-1)) {
    const start = process.hrtime.bigint();
    last = f();
    times.push(Number(process.hrtime.bigint() - start) / 1e6);
  }
  return { times, last };
}

export function bench(f, value = (r) => r) {
  const [run, warmup] = process.argv.slice(2, 4).map(Number);
  if (!(run > 0) || !(warmup >= 0)) {
    console.error('usage: PROGRAM RUN_MS WARMUP_MS INPUT');
    process.exit(2);
  }
  measure(f, warmup);
  const { times, last } = measure(f, run);
  const mean = times.reduce((a, b) => a + b, 0) / times.length;
  const deviation = Math.sqrt(times.reduce((a, t) => a + (t - mean) ** 2, 0) / times.length);
  const low = times.reduce((a, b) => Math.min(a, b));
  const high = times.reduce((a, b) => Math.max(a, b));
  const row = [mean, deviation, low, high].map((x) => x.toFixed(6));
  console.log([...row, times.length, value(last)].join(','));
}
