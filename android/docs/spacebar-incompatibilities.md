# Spacebar incompatibilities found while porting Phoenix

These were found by running the patched client against
`rory.server.spacebar.chat` and by replaying its exact handshake from a test
client. Each item names the Spacebar code involved.

## 1. Gateway reads `version`, not `v`

`src/gateway/events/Connection.ts`:

```ts
socket.version = Number(searchParams.get("version")) || 8;
if (socket.version != 8) {
    return socket.rawSocket.close(CLOSECODES.Invalid_API_version);
}
```

Discord clients connect with `?v=9`. Spacebar ignores `v`, falls back to 8, and
a client that believes it negotiated v9 talks to a v8 session. The patched
client sends `?version=8&encoding=json` instead.

This gate is on the **gateway only**. The HTTP API is a separate matter — see
[API versions](#6-api-versions-http-is-version-agnostic-gateway-is-not).

## 2. `qos_token` is in the interface but not in the runtime schema

`src/schemas/gateway/IdentifySchema.ts` declares `qos_token?: string` on the
TypeScript interface, but the runtime `IdentifySchema` object used by
`instanceOf` has no `qos_token` key. Unknown top-level keys are rejected, and
`src/gateway/opcodes/instanceOf.ts` closes the socket with
`CLOSECODES.Decode_error` (4002) without a reason string.

Newer Discord clients send `qos_token` in IDENTIFY, so the identify is dropped
silently: HELLO arrives, IDENTIFY goes out, the socket closes, the client
reconnects forever. Removing `qos_token` from the payload makes READY arrive
immediately. Verified by replaying the exact client payload with and without
the field against the live instance.

Nested unknown keys are fine: `properties` is validated as an opaque object, so
extra fields inside it (for example `install_source`) do not fail.

## 3. Encoding is chosen by the URL, not by the bytes

`src/gateway/events/Message.ts`:

```ts
if ((Buffer.isBuffer(buffer) && buffer[0] === 123) || typeof buffer === "string") { /* JSON */ }
else if (socket.encoding === "json" && Buffer.isBuffer(buffer)) { /* JSON */ }
else if (socket.encoding === "etf" && Buffer.isBuffer(buffer) && erlpack) { /* ETF */ }
else { socket.rawSocket.close(CLOSECODES.Decode_error); }
```

A client that sends ETF while the URL says `encoding=json` is closed. The
patched client forces `encoding=json` in the gateway URL, which also matches
the format the client actually emits.

## 4. Routes the instance does not implement

These return `404 {"message":"Endpoint not found"}` on the public instance and
are requested by Phoenix during post-READY hydration:

- `POST /api/v9/messages-log/private-channels/get`
- `GET /api/v9/users/@me/saved-messages`
- `GET /api/v9/oauth2/account-linking-campaigns`
- `GET /api/v9/quests/@me`
- `GET /api/v9/users/@me/virtual-currency/balance`

The `shims` feature in this patch set answers them with empty 200s so the
client can finish hydrating. A complete Spacebar build should implement the
routes instead; the shim is off by default for that reason, and it only
applies to requests whose host was rewritten to the Spacebar API — a request
left on another host keeps its normal route and answer.

## 5. Compression

The gateway honours `compress=zlib-stream` and `compress=zstd-stream` from the
URL. The patched client leaves compression off (plain JSON at v8), which is the
most portable combination; a client with a working zlib-stream decoder can opt
back in.

## 6. API versions: HTTP is version-agnostic, gateway is not

Discord's HTTP API changes shape between versions; Spacebar does not. Every
versioned prefix is mounted on **one** router, `src/api/Server.ts`:

```ts
app.use("/api/v6", api);
app.use("/api/v7", api);
app.use("/api/v8", api);
app.use("/api/v9", api);
app.use("/api/v10", api); // https://discord.com/developers/docs/change-log#api-v10
app.use("/api", api); // allow unversioned requests
```

So `/api/v9/...` and `/api/v10/...` are byte-identical endpoints, and even an
unversioned `/api/...` works. Checked against the live instance: `v8`, `v9` and
`v10` return the same status for `/gateway`, `/policies/instance/limits` and
`/experiments`, and identical bodies where there is one. Only the URL prefix is
different.

Consequences for this patch set:

- **No code change is needed.** The redirect is a prefix rewrite, so pointing a
  client at `/api/v10` instead of `/api/v9` works today and returns the same
  data. The path prefix is configurable where the redirects are declared.
- **v10 is not "newer Spacebar"**, just another alias for the same handlers;
  a route that 404s at v9 also 404s at v10 (verified).
- The gateway is the opposite: it accepts **only** `version=8` and closes with
  `Invalid_API_version` otherwise (item 1). API version and gateway version are
  independent, so `https://api.rory.server.spacebar.chat/api/v10` alongside
  `wss://gateway.rory.server.spacebar.chat/?version=8` is a valid combination.

## Notes
- `readyTimeoutMs` and the HELLO/IDENTIFY ordering were not implicated in any
  observed failure; the socket closes above are all explainable by 2 and 3.
- The public instance advertises `encoding: ["etf","json"]` and
  `compression: ["zstd-stream","zlib-stream",null]` in its `.well-known`.
