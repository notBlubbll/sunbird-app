# Desktop (Windows)

Windows build of Sunbird that points Phoenix at a Spacebar instance.

Status: in progress. This is where the redirect is being proven first, because
the desktop client has DevTools (`Ctrl+Shift+I`), Sunbird's debug shell and a
readable console.

## How Sunbird runs here

- `sunbird.exe` (`crates/inject`) starts `Discord.exe` suspended and injects
  `phoenix.dll` (`crates/loader`) before the client runs.
- `crates/runtime-desktop` hooks the client's HTTP transport
  (`libdiscord/crates/http`) and its access gate.
- Plugins, settings and the debug shell come from the same runtime as Android.

## What has to be redirected

The desktop client reaches the network through two paths:

1. **HTTP transport** (`crates/runtime-desktop/src/discord.rs`): the client's
   REST calls. The hook already sees method, URL and headers, so the rewrite is
   the same host mapping as Android.
2. **Gateway websocket**: not part of the HTTP transport. The connection target
   has to be found in the client's gateway code (the Android port intercepts
   `WebSocket.open` on the bridge; desktop needs its own locator).

## Plan

1. Build `phoenix.dll` and `phoenix-inject.exe` for Windows (host build, no
   NDK needed).
2. Fetch the Phoenix desktop distro listed in Sunbird's `web/discord.json`.
3. Add the Spacebar host rewrite to the HTTP hook and verify with the
   experiments request (`/api/v9/experiments` should hit the instance).
4. Locate and redirect the gateway websocket.
5. Verify login and READY with DevTools open.

## Building

```powershell
cargo +1.99.0-x86_64-pc-windows-gnu build --release -p phoenix-loader -p phoenix-inject
```

`scripts/build.ps1` wraps this once the patch set exists.

## License

EUPL-1.2, matching Sunbird.
