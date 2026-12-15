import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { get, put } from '@vercel/blob';
import { jwtVerify, SignJWT } from 'jose';
import type { authConfig } from './identity';

type Config = NonNullable<ReturnType<typeof authConfig>>;
const prefix = 'fire_pub_';
const lifetime = 30 * 24 * 3600;
const packageName = /^[a-z][a-z0-9_]{0,31}$/;
const path = (owner: string) => `fire-registry/tokens/${owner}.sha256`;
const digest = (token: string) => createHash('sha256').update(token).digest();

// One active grant per publisher. Neither the bearer nor a Codegraff credential
// is stored here. Replacing the digest also invalidates the previous grant.
async function save(owner: string, value: string) {
  await put(path(owner), value, { access: 'private', addRandomSuffix: false, allowOverwrite: true });
}

export async function revoke(owner: string) {
  await save(owner, 'revoked');
}

export async function issue(config: Config, owner: string, name: string) {
  if (!packageName.test(name)) return null;
  const expiresAt = Math.floor(Date.now() / 1000) + lifetime;
  const token = prefix + await new SignJWT({ name, scope: 'publish' })
    .setProtectedHeader({ typ: 'fire-publish', alg: 'HS256' })
    .setSubject(owner).setIssuer(config.origin).setAudience(`${config.origin}/api/packages`)
    .setJti(randomBytes(24).toString('hex')).setIssuedAt().setExpirationTime(expiresAt).sign(config.key);
  await save(owner, digest(token).toString('hex'));
  return { token, expiresAt };
}

export async function grant(config: Config, header: string) {
  if (header.length > 1024 || !header.startsWith(`Bearer ${prefix}`)) return null;
  const token = header.slice(7);
  const verified = await jwtVerify(token.slice(prefix.length), config.key, {
    algorithms: ['HS256'], typ: 'fire-publish', issuer: config.origin, audience: `${config.origin}/api/packages`,
    maxTokenAge: lifetime, requiredClaims: ['exp', 'iat', 'jti', 'sub'],
  }).catch(() => null);
  const claims = verified?.payload;
  if (!claims || claims.scope !== 'publish' || typeof claims.sub !== 'string' || !/^cg-[a-f0-9]{32}$/.test(claims.sub) ||
      typeof claims.name !== 'string' || !packageName.test(claims.name)) return null;
  const record = await get(path(claims.sub), { access: 'private', useCache: false });
  if (!record || record.statusCode !== 200 || record.blob.size !== 64) return null;
  const stored = await new Response(record.stream).text();
  if (!/^[a-f0-9]{64}$/.test(stored) || !timingSafeEqual(Buffer.from(stored, 'hex'), digest(token))) return null;
  return { owner: claims.sub, name: claims.name };
}
