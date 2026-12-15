# Fire website

The Next.js app is self-contained. From `web/` with Node.js 22 or 24:

```sh
npm ci
npm run dev
# Production: npm run build && npm start
```

For Vercel, use `web` as the root directory and the Next.js preset. Browsing bundled packages requires neither credentials nor storage. Uploaded Fire code never runs on the server. The site uses compressed artwork and self-hosted Nanosans and Nanosans Mono WOFF2 files from [NanoFont v0.0.4](https://github.com/justrach/nanofont/releases/tag/v0.0.4). The release's SIL Open Font License notices are in `public/fonts/`.

## Registry and publishing

`/packages` and `GET /api/packages` expose the same sources and SHA-256 pins. `GET /api/packages?name=bytekit&version=0.1.0` selects one release. With the server running, set `FIRE_REGISTRY=http://127.0.0.1:3000` for CLI testing. `fire pack` and `fire add` use the native compiler locally. The server only checks metadata, source shape, namespace and digest, not proofs. Community packages remain unreviewed.

To open uploads, attach a dedicated **private** Vercel Blob store (`BLOB_READ_WRITE_TOKEN`). Register a confidential OpenID client with Codegraff (hi@codegraff.com), homepage `https://firelang.si`, callback `https://firelang.si/api/auth/callback`. Request only `openid` with PKCE S256; no privileged scopes, CLI grant, user profile, email or Codegraff API permissions. Configure `CODEGRAFF_CLIENT_ID`, `CODEGRAFF_CLIENT_SECRET`, `FIRE_SESSION_SECRET` and `FIRE_PUBLISHER_SECRET` as server-only secrets. Generate the two Fire secrets independently with at least 32 random bytes each. Rotating the session key invalidates sessions and Fire tokens. Rotating the publisher key requires migrating publisher handles. `FIRE_ORIGIN` defaults to `https://firelang.si`, or `http://localhost:3000` in development; register the exact callback for each environment. Never share production credentials or storage with previews.

Browser POSTs require a signed session and matching Origin. `POST /api/tokens?name=mykit` issues a Fire-only publishing token for one name, valid for 30 days. `DELETE /api/tokens` revokes it. Only the newest token digest is retained per publisher; signing out alone does not revoke it. `POST /api/packages` also accepts this bearer without a cookie. The native command `fire publish --yes` takes `FIRE_PUBLISH_TOKEN` from the environment, refuses registry overrides and redirects, and rechecks the package before publishing. Never log or share tokens. First publish reserves a name; releases cannot be replaced. The private pilot index uses conditional writes and caps at 128 releases, 20 per publisher or 1 MiB. Conflicts require refreshing before trying again. The `packages.publish` counter is tagged only by outcome. The production Vercel rule `Fire registry writes` limits `POST /api/packages` and `POST /api/tokens` together to 30 requests per IP per region per 60-second fixed window (HTTP 429). Replicate this rule when deploying elsewhere. Catalog reads, sign-in and token revocation do not count.

## Fire → Wasm → TypeScript

Run `npm run fire` from `web/` after changing `renderer/kernel.fire`, `../examples/ring.fire` or `../examples/midpoint.fire`. It needs Python 3.9+, the parent Fire checkout and `z3` on `PATH`. It stages all three builds in a fresh temporary directory. Keep the generated `.wasm`, `.mjs` (embedded Wasm) and `.d.mts` bindings together in `renderer/`; a normal web build needs neither Python nor a solver. The playground runs the two precompiled functions on numeric arguments, not user-supplied source.

## Rendering

`renderer/gpu.ts` is the small, project-owned TypeScript layer over WebGPU. `openSurface()` owns a canvas and device; allocate a `buffer()` or `texture()` once, compile a `layer()` with WGSL and ordered bindings, then call `frame(draw => draw(layer, instances))`. Call `close()` to unconfigure the canvas and release its device. No third-party rendering engine is used.

`landscape.ts` draws a textured triangle and one instanced additive ember layer. Fire controls time, camera easing and spark lifetimes via `motion.ts`. The artwork in `public/` also serves as the static first paint. If adapter initialization fails or the device is lost, a fresh Canvas 2D context draws the same simulation without shader effects. Reduced motion starts paused; hidden or offscreen scenes stop scheduling frames.
