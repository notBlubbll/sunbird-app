# Desktop (Windows)

Windows build of Sunbird that points Phoenix at a Spacebar instance.

Status: working on Phoenix desktop build 2498 (`native_build_number=2498`,
`client_build_number=678271`). Desktop is where the redirect was proven first,
because the client has DevTools (`Ctrl+Shift+I`), Sunbird's debug shell
(`http://127.0.0.1:4242`) and a readable console.

## How Sunbird runs here

Phoenix loads nothing from its own directory: the exe sets
`DependentLoadFlags = LOAD_LIBRARY_SEARCH_SYSTEM32` and enables Control Flow
Guard, so a DLL planted beside it is never found and an added static import
descriptor is skipped by the loader. The route that works is an entry-point stub
in the exe itself:

- `scripts/entrypatch.py` clears CFG (the `GUARD_CF` bit in `DllCharacteristics`
  and `GuardFlags` in the load config), writes a small stub into the `int3`
  padding at the end of `.text`, and repoints `AddressOfEntryPoint` at it.
- The stub calls `LoadLibraryA` through Discord's own
  `KERNEL32!LoadLibraryA` IAT slot, then jumps to the original entry point. The
  loader is fully initialized by the entry point, so this is the earliest place a
  new DLL can be mapped; a TLS callback runs too early and dies there.
- `phoenix.dll` (`crates/loader`) then opens the access gate and hooks the client
  from before its first instruction. Plugins, settings and the debug shell come
  from the same runtime as Android.

## What has to be redirected

The desktop client reaches the network through two paths, and both are hooked
from `crates/runtime-desktop`:

1. **HTTP transport** (`crates/runtime-desktop/src/discord.rs`): the client's
   REST calls. Rewritten to `https://api.rory.server.spacebar.chat/api/v9`, with
   CDN requests on `https://cdn.rory.server.spacebar.chat`.
2. **Gateway websocket**: not part of the HTTP transport, so the client's gateway
   registry and its send/receive slots are hooked instead of the socket open.

Verified on this build: `phoenix.dll` loads, writes its
`%TEMP%\sunbird-hook-<pid>.txt` marker and logs `access gate: open`; the gateway
registry is hooked (93 events) and the send/receive slots are hooked with zero
hook failures; the account hydrates, with the avatar served from the CDN.

## How to run (Windows)

From `desktop/scripts`:

```bat
start-desktop.bat
```

which runs `python launch.py`. `launch.py` patches
`%LOCALAPPDATA%\DiscordPhoenix\app\Discord.exe` from the pristine backup
(`Discord.exe.orig`) whenever the entry point is not the one it recorded in
`patched-entry.txt`, then starts the client with `SUNBIRD_DEVTOOLS=1`. Run it
again after a Discord update: a fresh `Discord.exe` is detected and re-patched
from the backup. The stub RVA and the `LoadLibraryA` import index are recomputed
on every patch, so a build bump relocates the stub by itself; the locator cache
at `%LOCALAPPDATA%\DiscordPhoenix\sunbird\locators.json` regenerates the same way.

Requires Python 3 on `PATH`, and a copy of `phoenix.dll` in the app directory
(the stub passes its full path, since the app-directory search path is off).

## Building

Build `phoenix.dll` with the host toolchain (no NDK needed):

```powershell
cargo +1.99.0-x86_64-pc-windows-gnu build --release -p phoenix-loader -p phoenix-inject
```

`scripts/build.ps1` wraps this once the patch set exists.

## License

EUPL-1.2, matching Sunbird.
