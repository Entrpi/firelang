import { createHmac } from "node:crypto";
import { createRemoteJWKSet, jwtVerify } from "jose";
import { authConfig, authUnavailable, issuer, readCookie, redirect, setCookie } from "../../../../lib/identity";

const jwks = createRemoteJWKSet(new URL("/.well-known/jwks.json", issuer));

export async function GET(request: Request) {
  const config = authConfig();
  if (!config) return authUnavailable();

  const response = redirect(`${config.origin}/packages?error=login#publish`);
  await setCookie(response, config, "login", null);
  const login = await readCookie(config, "login");
  const query = new URL(request.url).searchParams;
  const code = query.get("code");
  if (!login || query.has("error") || !code || code.length > 2048 || query.getAll("code").length !== 1 ||
      query.getAll("state").length !== 1 || query.get("state") !== login.state ||
      typeof login.verifier !== "string" || typeof login.nonce !== "string") return response;

  try {
    const credentials = Buffer.from(`${config.clientId}:${config.clientSecret}`).toString("base64");
    const tokens = await fetch(`${issuer}/api/oauth/token`, {
      method: "POST", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(8000),
      headers: { Authorization: `Basic ${credentials}` },
      body: new URLSearchParams({
        grant_type: "authorization_code", code, redirect_uri: config.redirectUri, code_verifier: login.verifier,
      }),
    });
    if (!tokens.ok) return response;
    const { id_token } = await tokens.json();
    if (typeof id_token !== "string" || id_token.length > 16384) return response;
    const { payload } = await jwtVerify(id_token, jwks, {
      algorithms: ["ES256"], issuer, audience: config.clientId, requiredClaims: ["exp", "iat", "sub", "nonce"],
    });
    if (payload.nonce !== login.nonce || payload.aud !== config.clientId ||
        typeof payload.sub !== "string" || !payload.sub || payload.sub.length > 255) return response;

    // Key the pseudonym: Codegraff subjects can be short, enumerable account IDs.
    const digest = createHmac("sha256", config.publisherKey).update(`fire:publisher:${issuer}:${payload.sub}`).digest("hex");
    await setCookie(response, config, "session", { sub: `cg-${digest.slice(0, 32)}` });
    response.headers.set("Location", `${config.origin}/packages#publish`);
  } catch {
    // Never reflect provider errors, authorization codes or tokens into the redirect.
  }
  return response;
}
