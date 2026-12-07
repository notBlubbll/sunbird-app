# Desktop (Windows)

Windows build of Sunbird that points Phoenix at a Spacebar instance. The
current target is the nightly Phoenix build **2.0.100825** (package
2.0.100825, `DiscordDevelopment.exe`).

Status: the client loads, signs in, and hydrates guilds and friends. The
gateway relay reads Spacebar's uncompressed stream and fixes READY before
Phoenix parses it. Two issues remain: Spacebar still closes the gateway with
4002 shortly after READY in some sessions, so the client reconnects, and the
nightly build's READY decoder reads `private_channels` as a fixed nine-element
array, so the relay has to keep only nine DMs.

## How it runs

Three pieces make it work:

1. **Entry-point stub** (`scripts/entrypatch.py`). Phoenix ignores DLLs beside
   its exe (`DependentLoadFlags = LOAD_LIBRARY_SEARCH_SYSTEM32`, Control Flow
   Guard on), so the exe's `AddressOfEntryPoint` is redirected to a stub in a
   new `.sun` section. The stub clears CFG, loads `phoenix.dll`, holds the main
   thread for five seconds so the loader's hooks install before Phoenix's first
   HTTP and gateway calls, then jumps to the original entry point.
2. **Gateway relay** (`crates/runtime-desktop/src/relay.rs` in the patch). The
   exe's compiled gateway constant is rewritten to `ws://127.0.0.1:8099/g`.
   The relay connects to `wss://gateway.rory.server.spacebar.chat`, asks for an
   uncompressed stream, and fixes every dispatch before Phoenix sees it.
3. **Spacebar sanitizer** (`relay/sanitise.rs`). It trims IDENTIFY and presence
   to Spacebar's schema (`qos_token` and `client_state` out), and repairs READY:
   guild `version` strings to numbers, negative AFK timeouts, null voice and
   relationship flags, avatar-decoration SKU ids, numeric
   `mute_config.end_time`, and the nine-element `private_channels` cap. Presence
   activities are cleared: Spacebar's validator turns the client's epoch-ms
   activity timestamps into BigInt, and its Postgres driver then cannot
   serialize them.

The relay also drops `user_settings_proto` from READY. Spacebar's copy does not
carry the coachmark dismissals the client stores locally, so applying it brings
Phoenix's "new feature" cards (Bookmarks, profile privacy) back on every
connection. The onboarding welcome modal is skipped entirely under the
`spacebar` feature. Outbound voice and QoS ops 4, 5, 40 and 41 are dropped
before they reach Spacebar, which implements none of them.

The HTTP side is still `crates/runtime-desktop/src/discord.rs`: API requests go
to `https://api.rory.server.spacebar.chat/api/v9`, CDN requests to
`https://cdn.rory.server.spacebar.chat`. The IAT calls for the stub come from
Discord's own `KERNEL32` import table, so no fixed import index is stored.

## Building

Apply `patches/spacebar-relay.patch` to a checkout of
`sunbird-tools/sunbird`'s `prerelease` branch, then build `phoenix.dll`:

```powershell
git clone https://github.com/sunbird-tools/sunbird
cd sunbird
git checkout prerelease
git apply ..\desktop\patches\spacebar-relay.patch
$env:RUSTC_WRAPPER = ""
cargo +1.99.0-x86_64-pc-windows-gnu build --release --target x86_64-pc-windows-gnu --features phoenix-loader/spacebar -p phoenix-loader
```

The patch adds the relay, the sanitizer, the `spacebar` feature on the loader,
runtime and runtime-desktop crates, the HTTP redirect, and the onboarding
patch-error suppression.

## Running

Put the nightly package's `files/` directory wherever you like (for example
`%LOCALAPPDATA%\DiscordPhoenix\app` with `DiscordDevelopment.exe`), then copy
`phoenix.dll` into that directory and run:

```bat
scripts\start-desktop.bat "C:\path\to\app"
```

`launch.py` keeps a pristine `DiscordDevelopment.exe.orig`, runs
`entrypatch.py` from it on every start, copies `phoenix.dll` from this folder if
present, and starts the client with `SUNBIRD_DEVTOOLS=1`. The relay binds
`127.0.0.1:8099` before the client connects; the debug shell stays on 4242.

Requires Python 3 on `PATH`. Do not commit `fresh-token.json`, logs, or any
capture from the client: they contain the account token and private data.

## Known limits

- Spacebar's gateway can close with `4002` after READY; the relay drops voice
  init op 41 and trims op 4, which were the trigger on 2.0.100825.
- Only nine private channels survive the nightly decoder. The relay keeps the
  nine with the newest `last_message_id`.
- The Bookmarks and profile-privacy cards are Phoenix coachmarks. Dismiss each
  once; the relay no longer lets Spacebar's READY proto reset the local
  dismissals.
- Voice and Go Live are not bridged by this pared-down relay.

## License

EUPL-1.2, matching Sunbird.

