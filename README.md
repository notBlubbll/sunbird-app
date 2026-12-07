# sunbird-app

[Sunbird](https://github.com/sunbird-tools/sunbird) builds that talk to a
[Spacebar](https://spacebar.chat) instance instead of Discord, packaged per
platform.

The patch set is shared; each platform has its own loader target and packaging.

| Platform | Directory | Status |
|---|---|---|
| Android | [`android/`](android/) | working: login, gateway, READY, hydration on `rory.server.spacebar.chat` |
| Desktop (Windows) | [`desktop/`](desktop/) | working on build 2498: entry-point stub loads `phoenix.dll`; API/CDN redirect, gateway hooked, account hydrates on `rory.server.spacebar.chat` |

## Why desktop first

Phoenix on desktop exposes DevTools, a console, and the network log through
Sunbird's debug shell. The same redirect logic is far easier to observe there
than through an APK install cycle, and the Android patch is then a port of
something already proven.

## The shared problem

Spacebar is Discord-API compatible, but Phoenix (Discord's new Rust client)
assumes Discord's exact wire behaviour. Four differences had to be handled, all
documented in [`android/docs/spacebar-incompatibilities.md`](android/docs/spacebar-incompatibilities.md):

1. the gateway reads `version`, not Discord's `v`
2. IDENTIFY's `qos_token` is missing from Spacebar's runtime schema and fails
   validation silently
3. the gateway encoding is chosen by the URL, not by the bytes
4. some routes are unimplemented (optional shims)

API versions are *not* one of the differences: Spacebar mounts `/api/v6` through
`/api/v10` (and unversioned `/api`) on the same router, so v9 and v10 paths are
the same endpoints. The gateway is the strict half of the pair and accepts only
`version=8`. Details in
[`spacebar-incompatibilities.md` sections 1-2](android/docs/spacebar-incompatibilities.md#1-api-versions-v6-through-v10-are-all-supported).

## Repository layout

```
android/   APK build: patch, scripts, docs
desktop/   Windows build: patch, scripts, docs
```

## License

EUPL-1.2, matching Sunbird. See each platform's `LICENSE` copy.

Not affiliated with Discord or Spacebar.



