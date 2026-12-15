import { jwtVerify, SignJWT, type JWTPayload } from "jose";
import { cookies } from "next/headers";
import { NextResponse } from "next/server";

export const issuer = "https://codegraff.com";
const lifetime = { login: 600, session: 8 * 3600 };
type Kind = keyof typeof lifetime;
type Config = NonNullable<ReturnType<typeof authConfig>>;

export function authConfig() {
  const clientId = process.env.CODEGRAFF_CLIENT_ID?.trim();
  const clientSecret = process.env.CODEGRAFF_CLIENT_SECRET?.trim();
  const secret = process.env.FIRE_SESSION_SECRET?.trim();
  const publisherSecret = process.env.FIRE_PUBLISHER_SECRET?.trim();
  if (!clientId || !clientSecret || !secret || secret.length < 32 || !publisherSecret || publisherSecret.length < 32) return null;

  const dev = process.env.NODE_ENV === "development";
  const origin = (process.env.FIRE_ORIGIN ?? (dev ? "http://localhost:3000" : "https://firelang.si")).replace(/\/$/, "");
  const url = URL.parse(origin);
  if (!url || url.origin !== origin) return null;
  const secure = url.protocol === "https:";
  if (!secure && !(dev && url.protocol === "http:" && url.hostname === "localhost")) return null;
  return { clientId, clientSecret, key: Buffer.from(secret), publisherKey: Buffer.from(publisherSecret), origin, secure, redirectUri: `${origin}/api/auth/callback` };
}

export function loginEnabled(): boolean {
  return authConfig() !== null;
}

const headers = { "Cache-Control": "no-store", "Referrer-Policy": "no-referrer" };

export function authUnavailable() {
  return new Response("Sign-in unavailable.", { status: 503, headers });
}

export function redirect(url: string | URL) {
  return NextResponse.redirect(url, { status: 303, headers });
}

function cookieName(config: Config, kind: Kind) {
  return `${config.secure ? "__Host-" : ""}fire-${kind}`;
}

export async function setCookie(response: NextResponse, config: Config, kind: Kind, claims: JWTPayload | null) {
  const maxAge = claims ? lifetime[kind] : 0;
  const value = claims ? await new SignJWT(claims)
    .setProtectedHeader({ alg: "HS256", typ: `fire-${kind}` })
    .setIssuer(config.origin).setAudience(config.clientId)
    .setIssuedAt().setExpirationTime(`${maxAge}s`).sign(config.key) : "";
  response.cookies.set(cookieName(config, kind), value, {
    httpOnly: true, secure: config.secure, sameSite: "lax", path: "/", maxAge,
  });
}

export async function readCookie(config: Config, kind: Kind) {
  const value = (await cookies()).get(cookieName(config, kind))?.value;
  if (!value || value.length > 2048) return null;
  try {
    const { payload } = await jwtVerify(value, config.key, {
      algorithms: ["HS256"], typ: `fire-${kind}`, issuer: config.origin, audience: config.clientId,
      requiredClaims: ["exp"], maxTokenAge: lifetime[kind],
    });
    return payload;
  } catch {
    return null;
  }
}

export async function identity(): Promise<string | null> {
  const config = authConfig();
  if (!config) return null;
  const session = await readCookie(config, "session");
  return session?.sub && /^cg-[0-9a-f]{32}$/.test(session.sub) ? session.sub : null;
}
