import { authConfig, authUnavailable, redirect, setCookie } from "../../../../lib/identity";

export async function POST(request: Request) {
  const config = authConfig();
  if (!config) return authUnavailable();
  if (request.headers.get("origin") !== config.origin) return new Response(null, { status: 403 });

  const response = redirect(`${config.origin}/packages`);
  await setCookie(response, config, "login", null);
  await setCookie(response, config, "session", null);
  return response;
}
