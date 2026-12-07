# Spacebar incompatibilities found while porting Phoenix

These were found against `rory.server.spacebar.chat` by running the patched
clients (Phoenix 0.1.0.2498 and 2.0.100825) and by replaying their exact
gateway handshakes from a test client.

Verified on 2026-12-07/08 against:

- Server: `spacebar-server-ts-1.0.0-preview.20261124-152849`
- HTTP API: `https://api.rory.server.spacebar.chat`
- Gateway: `wss://gateway.rory.server.spacebar.chat`
- CDN: `https://cdn.rory.server.spacebar.chat`

Every version claim below was checked against that live instance. Where a
claim comes from the Spacebar source instead of a probe, it says so.

## 1. API versions: v6 through v10 are all supported

Spacebar mounts one router under every versioned prefix
(`src/api/Server.ts`):

```ts
app.use("/api/v6", api);
app.use("/api/v7", api);
app.use("/api/v8", api);
app.use("/api/v9", api);
app.use("/api/v10", api);
app.use("/api", api); // unversioned
```

Probed on the live instance:

| path | v6 | v7 | v8 | v9 | v10 | unversioned |
| --- | --- | --- | --- | --- | --- | --- |
| `GET /gateway` | 200 | 200 | 200 | 200 | 200 | 200 |
| `GET /policies/instance/limits` | - | - | 200 | 200 | 200 | - |
| `GET /experiments` | - | - | - | 200 | 200 | - |

The bodies are identical: `/api/v8/gateway`, `/api/v9/gateway` and
`/api/v10/gateway` all return
`{"url":"wss://gateway.rory.server.spacebar.chat:443"}`, and the v9 and v10
`policies/instance/limits` bodies are byte-equal. The development team is
right: **API v10 works today**. It is an alias for the same handlers, not a
newer API; a route that 404s at v9 also 404s at v10.

Consequence: a client may use `/api/v10` for every REST call without a code
change. The patch set keeps `/api/v9`, which returns the same data.

## 2. Gateway versions: only `version=8`

`src/gateway/events/Connection.ts` reads `version`, not `v`:

```ts
socket.version = Number(searchParams.get("version")) || 8;
if (socket.version != 8) {
    return socket.rawSocket.close(CLOSECODES.Invalid_API_version);
}
```

Probed on the live gateway:

| query | result |
| --- | --- |
| `?version=8&encoding=json` | HELLO `{"op":10,"d":{"heartbeat_interval":30000}}` |
| `?version=9&encoding=json` | close **4012** (`Invalid_API_version`) |
| `?version=10&encoding=json` | close **4012** |
| `?v=9&encoding=json` | HELLO (the `v` parameter is ignored; session runs as 8) |
| `?v=10&encoding=json` | HELLO (same) |
| `?encoding=json` (no version) | HELLO (defaults to 8) |

So the gateway is **v8-only**, but a Discord-style `?v=9` query does not fail:
it is ignored and the session still runs at v8. Only an explicit
`version=9`/`version=10` is rejected, with close code 4012.

The HTTP API and the gateway are independent:

- `https://api.rory.server.spacebar.chat/api/v10` (HTTP v10) is valid.
- `wss://gateway.rory.server.spacebar.chat/?version=8` (gateway v8) is valid.

Our patched clients send `?version=8&encoding=json` (2498) or
`?v=9&encoding=json` (2.0.100825, which the gateway treats as v8).

## 3. `qos_token` is in the interface but not in the runtime schema

`src/schemas/gateway/IdentifySchema.ts` declares `qos_token?: string` on the
TypeScript interface, but the runtime `IdentifySchema` object used by
`instanceOf` has no `qos_token` key. Unknown top-level keys are rejected, and
`src/gateway/opcodes/instanceOf.ts` closes the socket with
`CLOSECODES.Decode_error` (4002) without a reason string.

Re-probed with the live instance and a valid token:

| IDENTIFY | result |
| --- | --- |
| without `qos_token` | READY, 286,335 bytes |
| with `qos_token` | close **4002**, empty reason |
| with `client_state` | READY, 286,338 bytes (`client_state` is accepted) |
| with `qos_token` and `client_state` | close **4002** |

`client_state` is therefore **not** a rory incompatibility. The relay drops it
only to match stricter Spacebar forks (Harmony), where the runtime schema is
narrower.

Nested unknown keys are fine: `properties` is validated as an opaque object, so
extra fields inside it (for example `install_source`) do not fail.

## 4. Encoding is chosen by the URL, not by the bytes

`src/gateway/events/Message.ts`:

```ts
if ((Buffer.isBuffer(buffer) && buffer[0] === 123) || typeof buffer === "string") { /* JSON */ }
else if (socket.encoding === "json" && Buffer.isBuffer(buffer)) { /* JSON */ }
else if (socket.encoding === "etf" && Buffer.isBuffer(buffer) && erlpack) { /* ETF */ }
else { socket.rawSocket.close(CLOSECODES.Decode_error); }
```

A client that sends ETF while the URL says `encoding=json` is closed. The
patched clients force `encoding=json`, which also matches the JSON they emit.
The instance advertises `encoding: ["etf","json"]` in its `.well-known`; ETF
works only when the URL says `encoding=etf` and both ends speak it. (ETF was
not re-probed; this is the source behaviour.)

## 5. Compression: supported when asked for

Probed on the live gateway:

| query | first frame |
| --- | --- |
| no `compress` | text `{"op":10,...}` |
| `compress=zlib-stream` | binary `78 9c ...` |
| `compress=zstd-stream` | binary `28 b5 2f fd ...` |

Both zlib and zstd streams are honoured. Phoenix 2.0.100825 asks for
`compress=zstd-stream`; Phoenix 0.1.0.2498 sends plain JSON. The desktop relay
strips `compress=` from the upstream query so it can read and repair every
dispatch, and forwards plain text to the client (the client accepts text either
way).

## 6. READY shapes that Phoenix cannot decode

Probed with a base IDENTIFY (no `qos_token`). The account had 16 private
channels at the time.

| path | rory sends | Phoenix expects |
| --- | --- | --- |
| `relationships[].is_spam_request` | `null` | `bool` |
| `relationships[].nickname` | `null` | `string` |
| `relationships[].note` | `null` | `string` |
| `private_channels[].icon` | `null` | `string` |
| `private_channels` length | 16 | 9 in Phoenix 2.0.100825 |
| `guilds[].version` | string (`"1"`) | number |
| `guilds[].properties.afk_timeout` | int, `-1` on some guilds | seconds, non-negative |
| `guilds[].properties.premium_progress_bar_enabled` | bool or `null` | `bool` |
| `guilds[].voice_states[].self_stream` | `null` on some states | `bool` |
| `user_guild_settings[].channel_overrides[].mute_config.end_time` | int, unix ms | RFC 3339 string |
| `user_guild_settings[].channel_overrides[].mute_config.selected_time_window` | int or `null` | int |
| `recipients[].avatar_decoration_data.sku_id` | short Spacebar id | snowflake string |
| `user_settings_proto` | string without the client's coachmark dismissals | string with them |

Observed client failures, in the order Phoenix hits them:

- 0.1.0.2498: `relationships[0].is_spam_request` (null), then
  `private_channels[9].icon` (null), then
  `user_guild_settings.entries[0].channel_overrides[0].mute_config.end_time`
  (integer, not a string).
- 2.0.100825: `private_channels[9]` with `Data error at column 6439, 11205
  bytes` ("trailing characters" at the tenth element). This is a **client
  decoder bug**: build 2.0.100825 reads `private_channels` as a fixed
  nine-element array. Spacebar sending 16 is valid; the client cannot decode
  more than nine. The relay keeps the nine newest and drops the rest.

The relay/sanitizer fixes all of these in one pass. On Android the client uses
its own Spacebar DTOs, so it tolerates most of these shapes already; the table
is what a Phoenix-based client has to repair.

### `user_settings_proto` and coachmarks

Spacebar's `user_settings_proto` is a valid settings proto, but it does not
contain the local coachmark dismissals Phoenix writes when the user presses
"Got It" on its new-feature cards. Applying it on every READY brings the
"NEW! Bookmarks" and profile-privacy cards back. Dropping the field lets the
client keep its local proto and the dismissals.

### Other dispatches

- `TYPING_START` was observed with a channel id `"meow"` (`invalid value:
  string "meow", expected a snowflake as string or integer`). Spacebar does not
  enforce snowflakes on every id; Phoenix rejects the whole dispatch.
- `PRESENCE_UPDATE` from Spacebar is otherwise accepted by the client.

## 7. Gateway ops and presence payloads

These are client-to-server frames that Spacebar either does not implement or
cannot handle. They were observed in the server log
(`start-gateway/1`) and in the client's gateway state, which cycled
`Identifying` → `Connected` → `Reconnecting`.

### Presence activities crash the Postgres driver

Spacebar's activity validator reads the client's epoch-ms timestamps as a
`BigInt`, then its Postgres driver cannot serialize it:

```
Validation error in ActivitySchema:
  instancePath: '/activities/0/timestamps/end',
  keyword: 'type',
  params: { type: 'integer' },
  message: 'must be integer'
Provided values: /activities/0/timestamps/end: 1796766476804n

TypeError: Do not know how to serialize a BigInt
    at JSON.stringify
    at PostgresDriver.preparePersistentValue
    at UpdateQueryBuilder.createUpdateExpression
```

The relay now clears `activities` from presence updates (status/afk/since are
kept). Spacebar then accepts the presence without touching the BigInt path.

### Unimplemented ops close the socket

The server log shows:

```
[Gateway] Discarding presence update as the session reactivated
[Gateway/Listener] WebSocket closed 4000 unknown opcode error while handling opcode 5
```

Spacebar does not implement the new voice/QoS ops Phoenix sends:

- op 4 `VOICE_STATE_UPDATE`, with `preferred_regions` and the new voice fields
- op 5 (voice speaking/streaming on the main gateway)
- op 40 (QoS heartbeat/seq)
- op 41 (voice init/DAVE)

The relay drops 4, 5, 40 and 41 before they leave the client. This is what
stops the 4000/4002 reconnect loop.

### Voice and Go Live

Spacebar has no voice gateway equivalent, so voice channels and Go Live are not
supported. Dropping the voice ops keeps chat connected; it does not add voice.

## 8. Login and remote auth

- `POST /api/v9/auth/login` takes `{login, password}` and returns
  `{user_id, token, settings, user_settings}`. The token is a JWT with the user
  id in its payload; the gateway and REST API accept it.
- A direct API login from `curl` did **not** require a captcha in our probes.
  The official client's password form still runs hCaptcha; the instance's
  challenge can be solved or closed.
- Token login is rejected: Spacebar's `auth/login` schema does not accept a
  `token` field (`must NOT have additional properties`), so a client cannot
  skip the password step with a stored bot-style token.
- Remote auth (QR) is not implemented. Phoenix's QR screen targets
  `remote-auth-gateway.discord.gg`, which is not Spacebar; with a custom
  endpoint the QR flow cannot complete. Use the password form.
- The client stores its session token in Windows Credential Manager as
  `multi:<user id>:token.com.discord.libdiscord.storage` (UTF-16LE JWT).
  Writing a fresh token there restores a session without the captcha.

## 9. Routes the instance does not implement

These return `404 {"message":"Endpoint not found"}` on the public instance and
are requested by Phoenix during post-READY hydration:

- `POST /api/v9/messages-log/private-channels/get`
- `GET /api/v9/users/@me/saved-messages`
- `GET /api/v9/oauth2/account-linking-campaigns`
- `GET /api/v9/quests/@me`
- `GET /api/v9/users/@me/virtual-currency/balance`

The same paths 404 at v10. The `shims` feature in the 2498 patch set answers
them with empty 200s so the client can finish hydrating; it is off by default
because a complete Spacebar build should implement the routes.

## 10. API traffic the client repeats

On every connection Phoenix requests, among others:

- `/api/v9/science` (telemetry)
- `/api/v9/experiments` and `/api/v9/apex/experiments`
- `/api/v9/quests/@me`, `/api/v9/quests/get-decisions`
- `/api/v9/users/@me/library`, `/saved-messages`
- `/api/v9/users/@me/applications/<id>/entitlements`
- `/api/v9/collectibles-collection-sequenced-offers`,
  `/api/v9/users/@me/collectibles-marketing`
- `/api/v9/partner-sdk/storefront-config`
- `/api/v9/users/@me/affinities/guilds`

The volume is normal client behaviour, but the reconnect loop multiplies it.
Fixing the gateway (section 7) is the main reduction; blocking the optional
paths is possible but makes the client retry, so the patch set does not do it
by default.

## 11. What the desktop patch does

Mapping from the issues above to the 2.0.100825 relay/sanitizer:

| server behaviour | patch |
| --- | --- |
| gateway v8 only | patched exe gateway constant `ws://127.0.0.1:8099/g`; relay connects with the client's query after stripping `compress` |
| `qos_token` 4002 | relay trims IDENTIFY (and `client_state`) |
| zstd/zlib streams | relay strips `compress` from the upstream query and forwards plain text to the client |
| READY nulls and numbers | relay `sanitise::dispatch`: relationship flags, icons/nicknames, guild versions, AFK, voice flags, avatar SKUs, `mute_config.end_time`, 9-channel cap, `user_settings_proto` drop |
| presence BigInt | relay clears `activities` |
| voice/QoS ops | relay drops 4, 5, 40, 41 |
| coachmarks | local proto kept (no `user_settings_proto` reset); onboarding welcome skipped |
| QR remote auth | password form only |

The Android build uses the same instance and the same API/gateway; it targets
its own DTOs, so it does not need the desktop relay, but its requests hit the
same version gate and schemas above.

## Notes

- `readyTimeoutMs` and HELLO/IDENTIFY ordering were not implicated in any
  observed failure; the closes above are explained by sections 3, 6 and 7.
- The public instance advertises `encoding: ["etf","json"]` and
  `compression: ["zstd-stream","zlib-stream",null]` in its `.well-known`.
- API v10 is supported (verified); the gateway is not. Do not describe the
  whole instance as "v9-only".
