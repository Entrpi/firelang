import { metric } from '@vercel/functions';
import { authConfig, identity } from '../../../lib/identity';
import { catalog, publish, storageEnabled, valid } from '../../../lib/registry';
import { grant } from '../../../lib/publish-token';

export const dynamic = 'force-dynamic';

function failure(status: number, error: string) {
  return Response.json({ ok: false, error }, { status, headers: { 'Cache-Control': 'no-store' } });
}

export async function GET(request: Request) {
  const query = new URL(request.url).searchParams;
  try {
    const packages = await catalog();
    if (!query.has('name') && !query.has('version')) return Response.json(packages);
    const release = packages.find(p => p.name === query.get('name') && p.version === query.get('version'));
    return release ? Response.json(release) : failure(404, 'Unknown release.');
  } catch { return failure(503, 'Catalog unavailable.'); }
}

export async function POST(request: Request) {
  const config = authConfig();
  if (!config || !storageEnabled()) return failure(503, 'Publishing is disabled.');
  const authorization = request.headers.get('authorization');
  const origin = request.headers.get('origin');
  if (origin !== config.origin && (origin !== null || authorization === null)) return failure(403, 'Invalid origin.');
  // Never fall back to a more privileged session when a bearer is supplied.
  let token;
  try { token = authorization === null ? null : await grant(config, authorization); }
  catch { return failure(503, 'Cannot verify publishing token.'); }
  const owner = authorization === null ? await identity() : token?.owner;
  if (!owner) return failure(401, 'Sign in or renew your Fire publishing token.');
  if (!request.body || request.headers.get('content-type')?.split(';')[0] !== 'application/json') {
    return failure(415, 'Upload a JSON package.');
  }
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  let input: unknown;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 96 * 1024) { await reader.cancel(); return failure(413, 'Package too large.'); }
      chunks.push(value);
    }
    input = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks)));
  } catch { return failure(400, 'Invalid JSON.'); }
  if (!valid(input)) return failure(422, 'Invalid package, namespace or checksum. Run fire pack first.');
  if (token && input.name !== token.name) return failure(403, 'Token does not cover this package.');
  try {
    const outcome = await publish(owner, input);
    metric('packages.publish', 1, { outcome });
    if (outcome === 'conflict') return failure(409, 'Name or release unavailable. Refresh the catalog.');
    if (outcome === 'full') return failure(429, 'Registry or publisher limit reached.');
    return Response.json({ ok: true }, { status: 201 });
  } catch { return failure(503, 'Publication could not be confirmed. Check the catalog.'); }
}
