import { createHash } from 'node:crypto';
import { BlobPreconditionFailedError, get, put } from '@vercel/blob';

type Release = {
  name: string;
  version: string;
  description: string;
  example: string;
  source: string;
  sha256: string;
};
export type Package = Release & { origin: 'bundled' | 'community' };
type RecordEntry = { owner: string; release: Release };
const digest = (source: string) => createHash('sha256').update(source).digest('hex');
const bundled: Package[] = [
  {
    name: 'bytekit',
    description: 'Invert a byte. Inverting twice returns the original value for every input from 0 to 255.',
    example: '#eval bytekit.invert(213)',
    source: `type bytekit.Byte := u64 where self <= 255

def bytekit.invert(x: bytekit.Byte) : bytekit.Byte := 255 - x

theorem bytekit.roundTrip(x: bytekit.Byte) :
  bytekit.invert(bytekit.invert(x)) = x := by decide
`,
  },
  {
    name: 'debounce',
    description: 'Check a quiet interval in ticks. A clock that moves backwards never triggers an event.',
    example: '#eval debounce.ready(100, 135, 30)',
    source: `def debounce.ready(last: u64, now: u64, delay: u64) : bool :=
  if now < last then false else now - last >= delay

theorem debounce.noEarly(last: u64, now: u64, delay: u64) :
  debounce.ready(last, now, delay) -> now >= last := by decide
`,
  },
  {
    name: 'ringkit',
    description: 'Advance a circular buffer cursor. The next slot stays in bounds, including at wraparound.',
    example: '#eval ringkit.next(7, 8)',
    source: `def ringkit.next(i: u64, n: u64) : u64
  requires i < n
  ensures result < n
:= (i + 1) % n

theorem ringkit.wraps(n: u64) :
  n > 0 -> ringkit.next(n - 1, n) = 0 := by decide
`,
  },
].map(p => ({ ...p, version: '0.1.0', sha256: digest(p.source), origin: 'bundled' }));

export const storageEnabled = () => Boolean(process.env.BLOB_READ_WRITE_TOKEN);
const key = 'fire-registry/v1.json';
const maxBytes = 1024 * 1024;

// One bounded private index for the pilot. Ownership and release creation
// are a single conditional write, never a read followed by a blind overwrite.
async function snapshot(): Promise<{ entries: RecordEntry[]; etag?: string }> {
  if (!storageEnabled()) return { entries: [] };
  const result = await get(key, { access: 'private', useCache: false });
  if (!result) return { entries: [] };
  if (result.statusCode !== 200 || result.blob.size > maxBytes || !result.blob.etag) throw Error('Invalid index');
  const entries: RecordEntry[] = await new Response(result.stream).json();
  if (!Array.isArray(entries) || entries.some(e => !valid(e.release) || !/^cg-[0-9a-f]{32}$/.test(e.owner))) throw Error('Invalid entries');
  return { entries, etag: result.blob.etag };
}

export async function catalog(): Promise<Package[]> {
  const { entries } = await snapshot();
  return [...bundled, ...entries.map(({ release }) => ({ ...release, origin: 'community' as const }))];
}

// Structural admission only. This server never invokes a compiler on uploads.
export function valid(input: unknown): input is Release {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return false;
  const p = input as Release;
  if (Object.keys(p).sort().join(',') !== 'description,example,name,sha256,source,version' ||
      !Object.values(p).every(x => typeof x === 'string') || !/^[a-z][a-z0-9_]{0,31}$/.test(p.name) ||
      !/^(0|[1-9]\d{0,5})(\.(0|[1-9]\d{0,5})){2}$/.test(p.version) ||
      !/^[ -~]{1,160}$/.test(p.description) || !/^[\t\n -~]{1,1024}$/.test(p.example) ||
      !/^[\t\n -~]{1,32768}$/.test(p.source) || p.sha256 !== digest(p.source)) return false;
  const code = p.source.replace(/--[^\n]*/g, '');
  if (/#|\bpartial\b|\buses\s*\[\s*[^\]\s]/.test(code)) return false;
  const decls = [...code.matchAll(/\b(def|theorem|type)\s+([a-zA-Z_]\w*)\.?/g)];
  return decls.some(d => d[1] === 'def') && decls.some(d => d[1] === 'theorem') &&
    decls.every(d => d[2] === p.name && d[0].endsWith('.'));
}

export async function publish(owner: string, release: Release) {
  if (!storageEnabled() || !valid(release)) throw Error('Not configured or invalid');
  const { entries, etag } = await snapshot();
  const owned = entries.filter(e => e.owner === owner);
  if (bundled.some(p => p.name === release.name) || entries.some(e => e.release.name === release.name &&
      (e.owner !== owner || e.release.version === release.version))) return 'conflict';
  const updated = JSON.stringify([{ owner, release }, ...entries]);
  if (owned.length >= 20 || entries.length >= 128 || Buffer.byteLength(updated) > maxBytes) return 'full';
  try {
    await put(key, updated, { access: 'private', addRandomSuffix: false, contentType: 'application/json',
      ...(etag ? { ifMatch: etag } : { allowOverwrite: false }) });
  } catch (error) {
    if (error instanceof BlobPreconditionFailedError) return 'conflict';
    throw error;
  }
  return 'published';
}
