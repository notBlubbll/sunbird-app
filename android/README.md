# sunbird-apk

A build of [Sunbird](https://github.com/sunbird-tools/sunbird) that talks to a
[Spacebar](https://spacebar.chat) instance instead of Discord, packaged as a
ready-to-install Android APK.

Sunbird patches Discord's Phoenix client (injected loader, QuickJS plugin
runtime). This project adds a small patch set to that loader that redirects the
client's API, CDN and gateway traffic to a Spacebar instance and fixes the
protocol differences found while getting a real login to work.

## Status

Working against the public instance `rory.server.spacebar.chat`:

- login, gateway IDENTIFY, READY and READY_SUPPLEMENTAL
- post-login hydration (REST) against the instance
- the client's own plugin catalog, debug shell and settings

Known gaps are server-side routes the instance does not implement; the `shims`
feature (off by default) answers those with empty data so the client does not
stall mid-hydration. See [docs/spacebar-incompatibilities.md](docs/spacebar-incompatibilities.md).

`gif-names.wasm` is left out of the build: its bundle imports a newer plugin
UI interface than this loader links, so it only logs a load error.

## How it works

The patch set (see `patches/`) touches Sunbird's mobile bridge, which sits
between Phoenix's Rust guest and its Java host:

- `spacebar` feature: rewrites Discord hosts (`https://discord.com`,
  `https://cdn.discordapp.com`, `wss://gateway.discord.gg`, and any other
  outbound frame carrying one) to the configured instance, rewrites CDN
  image URIs in UI batches, trims message POST bodies to the fields the
  instance's schema accepts, strips `qos_token` from the gateway IDENTIFY
  payload, and rewrites READY before the host parses it (guild versions,
  relationship flags, avatar decorations, mute configs, settings proto).
  It also drops the voice and QoS gateway ops the instance closes on, clears
  presence activities, and turns RESUME into a fresh IDENTIFY, held until the
  server's HELLO, so reconnects do not loop.
- `shims` feature: optional. Rewrites 404 answers for a fixed list of routes
  the instance lacks into 200s with empty-but-valid bodies. Only requests
  aimed at the Spacebar API host are shimmed; everything else keeps its
  normal route.
- The localhost debug shell (`127.0.0.1:4242`) is forced on in these builds so
  the client can be diagnosed from the phone itself.
- Sunbird's self-update is disabled, so the site's official build can never
  replace this one.

## Building

Requirements (Windows, as used here):

- Rust `1.99.0-x86_64-pc-windows-gnu` plus the `aarch64-linux-android` target
- `cargo-ndk`
- Android NDK r26d at `C:\Android\android-ndk-r26d`
- `libclang` **17.0.6** (matching NDK r26's clang 17), e.g.
  `pip install libclang==17.0.6`, path in `LIBCLANG_PATH`; the build script
  passes `-resource-dir` so bindgen does not pick up a newer host LLVM
- a JDK and an Android SDK with a platform and build-tools for `apksigner` if
  you verify signatures yourself
- Node.js (for nothing in this patch set, but Sunbird's tooling expects it)

```powershell
git clone https://github.com/sunbird-tools/sunbird.git
cd sunbird
git checkout 2efbaef4fefa5cba90390d4188859264ace903c7
git apply ..\patches\0001-spacebar-redirect.patch

$env:ANDROID_NDK_HOME = "C:/Android/android-ndk-r26d"
$env:LIBCLANG_PATH = "C:/Users/you/AppData/Local/Lib/site-packages/clang/native"
[Environment]::SetEnvironmentVariable(
  "BINDGEN_EXTRA_CLANG_ARGS_aarch64-linux-android",
  "--target=aarch64-linux-android28 --sysroot=$env:ANDROID_NDK_HOME/toolchains/llvm/prebuilt/windows-x86_64/sysroot",
  "Process")

# loader, with the redirect and (optionally) the 404 shims
cargo +1.99.0-x86_64-pc-windows-gnu ndk -t arm64-v8a -P 28 --link-builtins `
  build --release --features spacebar,shims -p phoenix-loader

# patcher and APK assembly
cargo +1.99.0-x86_64-pc-windows-gnu build --release -p patcher
```

`scripts/build.ps1` wraps the same steps and the patcher invocation. The base
APK splits come from the build `web/discord.json` in the Sunbird checkout
points at; the script takes a directory of `base.apk`, `config.arm64_v8a.apk`,
`config.xxhdpi.apk` and `config.en.apk`.

```powershell
.\scripts\build.ps1 -Sunbird ..\sunbird -Splits ..\splits -Out ..\sunbird-spacebar.apk
```

## Pointing at another instance

The instance lives in `crates/runtime-mobile/src/discord.rs`:

```rust
const SPACEBAR_API: &str = "https://api.rory.server.spacebar.chat";
const SPACEBAR_CDN: &str = "https://cdn.rory.server.spacebar.chat";
const SPACEBAR_GATEWAY: &str =
   "wss://gateway.rory.server.spacebar.chat:443/?version=8&encoding=json";
```

Change the three constants and rebuild. Note the gateway query: Spacebar reads
`version` (not Discord's `v`) and requires `8`, and `encoding=json` keeps the
client and server on the same wire format.

## What is in the patch

| File | Change |
|---|---|
| `crates/runtime-mobile/src/discord.rs` | host redirects, gateway payload rewrite, message-body trim, 404 shims, diagnostics |
| `crates/runtime-mobile/src/host.rs` | host event logging, shim encoder use, name-table hooks, outbound gateway op filtering, RESUME rewrite and HELLO hold |
| `crates/runtime-mobile/src/bridge/mod.rs` | routes gateway frames through the rewrites |
| `crates/runtime-mobile/src/patches/sink.rs` | rewrites CDN image URIs in UI batches to the Spacebar CDN |
| `crates/runtime-mobile/src/socket.rs` | rewrites READY before the host parses it |
| `crates/runtime-mobile/src/spacebar.rs` | READY field fixes used by `socket.rs` |
| `crates/runtime/src/gateway.rs` | shared READY fill, IDENTIFY key stripping, desktop-only nine-channel cap |
| `crates/wire/src/names.rs` | registers `WebSocket.open` in the host name table |
| `crates/wire/src/lib.rs` | `encode_host_event` for bridge-built replies |
| `crates/runtime/src/remote.rs` | debug shell forced on for these builds |
| `crates/runtime/src/update.rs`, `crates/runtime-mobile/src/discord_update.rs` | self-update disabled |
| `crates/*/Cargo.toml` | `spacebar` and `shims` features |

## License

The patch set applies to Sunbird, which is EUPL-1.2. This repository is a
derivative work under the same license; see `LICENSE`.

Not affiliated with Discord or Spacebar.

