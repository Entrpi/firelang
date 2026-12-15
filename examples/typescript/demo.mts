// Generate queue.mjs and queue.d.mts from queue.fire with `fire wasm --ts`.
import { canPush, next } from './queue.mjs';

function push(cursor: bigint, used: bigint, capacity: bigint, closed: boolean): bigint {
  return canPush(used, capacity, closed) ? next(cursor, capacity) : cursor;
}

const wrap = push(7n, 2n, 8n, false);
const closed = push(7n, 2n, 8n, true);
const high = push(1n << 63n, 0n, (1n << 64n) - 1n, false);
if (wrap !== 0n || closed !== 7n || high !== (1n << 63n) + 1n) {
  throw new Error('Unexpected Fire queue result');
}
console.log({ wrap, closed, high });
