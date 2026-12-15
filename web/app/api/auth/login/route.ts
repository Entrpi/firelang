import { createHash, randomBytes } from "node:crypto";
import { authConfig, authUnavailable, issuer, redirect, setCookie } from "../../../../lib/identity";

export async function GET() {
  const config = authConfig();
  if (!config) return authUnavailable();

  const state = randomBytes(32).toString("base64url");
  const nonce = randomBytes(32).toString("base64url");
  const verifier = randomBytes(32).toString("base64url");
  const url = new URL("/oauth/authorize", issuer);
  url.search = new URLSearchParams({
    response_type: "code", client_id: config.clientId, redirect_uri: config.redirectUri,
    scope: "openid", state, nonce, code_challenge_method: "S256",
    code_challenge: createHash("sha256").update(verifier).digest("base64url"),
  }).toString();
  const response = redirect(url);
  await setCookie(response, config, "login", { state, nonce, verifier });
  return response;
}
