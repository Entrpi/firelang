import { authConfig, identity } from '../../../lib/identity';
import { issue, revoke } from '../../../lib/publish-token';
import { storageEnabled } from '../../../lib/registry';

const headers = { 'Cache-Control': 'private, no-store', 'Referrer-Policy': 'no-referrer' };
const failure = (status: number, error: string) => Response.json({ error }, { status, headers });

async function change(request: Request) {
  const config = authConfig();
  if (!config || !storageEnabled()) return failure(503, 'Publishing is disabled.');
  if (request.headers.has('authorization') || request.headers.get('origin') !== config.origin) {
    return failure(403, 'Use your signed-in browser on Fire.');
  }
  const owner = await identity();
  if (!owner) return failure(401, 'Sign in again to manage publishing.');
  try {
    if (request.method === 'DELETE') {
      await revoke(owner);
      return new Response(null, { status: 204, headers });
    }
    const names = new URL(request.url).searchParams.getAll('name');
    const result = names.length === 1 && await issue(config, owner, names[0]);
    if (!result) return failure(400, 'Enter one lowercase package name.');
    return Response.json(result, { status: 201, headers });
  } catch { return failure(503, 'Could not confirm the token change. Revoke it before trying again.'); }
}

export { change as POST, change as DELETE };
