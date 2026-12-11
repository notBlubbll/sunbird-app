<#
.SYNOPSIS
Builds the Spacebar-flavoured Sunbird loader and assembles a signed APK.

.EXAMPLE
.\scripts\build.ps1 -Splits ..\splits -Out ..\sunbird-spacebar.apk

.EXAMPLE
# For a server that implements every route (no 404 stubs)
.\scripts\build.ps1 -Splits ..\splits -Out ..\sunbird-spacebar.apk -NoShims
#>
param(
   [string]$Sunbird = "..\sunbird",
   [string]$Splits = "..\splits",
   [string]$Out = "..\sunbird-spacebar.apk",
   [string]$Package = "sun.bird.spacebar",
   [string]$Label = "Spacebar",
   [switch]$NoShims
)

$ErrorActionPreference = "Stop"
$features = if ($NoShims) { "spacebar" } else { "spacebar,shims" }
$repo = (Resolve-Path $Sunbird).Path
$splits = (Resolve-Path $Splits).Path
$out = [System.IO.Path]::GetFullPath($Out)

if (-not $env:ANDROID_NDK_HOME) { throw "set ANDROID_NDK_HOME to an NDK r26 or newer" }
if (-not $env:LIBCLANG_PATH) { throw "set LIBCLANG_PATH to a directory holding libclang.dll" }
$clangVer = (Get-ChildItem "$env:ANDROID_NDK_HOME/toolchains/llvm/prebuilt/windows-x86_64/lib/clang" |
   Select-Object -First 1).Name
[Environment]::SetEnvironmentVariable(
   "BINDGEN_EXTRA_CLANG_ARGS_aarch64-linux-android",
   "--target=aarch64-linux-android28 --sysroot=$env:ANDROID_NDK_HOME/toolchains/llvm/prebuilt/windows-x86_64/sysroot -isystem $env:ANDROID_NDK_HOME/toolchains/llvm/prebuilt/windows-x86_64/lib/clang/$clangVer/include -resource-dir=$env:ANDROID_NDK_HOME/toolchains/llvm/prebuilt/windows-x86_64/lib/clang/$clangVer",
   "Process"
)

Push-Location $repo
try {
   Write-Host "Building phoenix-loader (arm64, features=$features)..."
   cargo +1.99.0-x86_64-pc-windows-gnu ndk -t arm64-v8a -P 28 --link-builtins `
      build --release --features $features -p phoenix-loader
   if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

   Write-Host "Building patcher..."
   cargo +1.99.0-x86_64-pc-windows-gnu build --release -p patcher
   if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

   # Official plugin bundles for the catalog, CRC-checked against version.json.
$plugins = Join-Path $repo "web\plugins"
   New-Item -ItemType Directory -Force $plugins | Out-Null
   $version = Invoke-RestMethod "https://assets.sunbird.tools/version.json"
   # gif-names imports sunbird:plugin/ui@0.1.0, which this loader build does
   # not link; loading it only logs an error, so leave it out.
   $skip = @("gif-names.wasm")
   $files = @()
   foreach ($name in $version.plugins.PSObject.Properties.Name) { $files += "$name.js" }
   foreach ($name in $version.wasm_plugins.PSObject.Properties.Name) { $files += "$name.wasm" }
   foreach ($file in $files) {
      if ($skip -contains $file) { continue }
      $dest = Join-Path $plugins $file
      if (-not (Test-Path $dest)) {
         Invoke-WebRequest "https://assets.sunbird.tools/plugins/$file" -OutFile $dest
      }
   }
   Write-Host "Plugin bundles: $($files.Count)"

   $loader = Join-Path $repo "target\aarch64-linux-android\release\libphoenix.so"
   $stub = Join-Path $repo "web\plugins\libshadowhook_nothing-arm64.so"
   if (-not (Test-Path $stub)) {
      Invoke-WebRequest "https://assets.sunbird.tools/plugins/libshadowhook_nothing-arm64.so" -OutFile $stub
   }
   $patcher = Join-Path $repo "target\release\patcher.exe"

   $pluginArgs = @()
   foreach ($file in $files) {
      if ($file -like "example.*" -or $skip -contains $file) { continue }
      $pluginArgs += "--plugin"
      $pluginArgs += (Join-Path $plugins $file)
   }
   $inputs = @(
      (Join-Path $splits "base.apk"),
      (Join-Path $splits "config.arm64_v8a.apk"),
      (Join-Path $splits "config.xxhdpi.apk"),
      (Join-Path $splits "config.en.apk")
   ) | Where-Object { Test-Path $_ }

   & $patcher --merge --out $out --package $Package --label $Label `
      --loader $loader --lib "libshadowhook_nothing.so=$stub" @pluginArgs @inputs
   if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
   Write-Host "Wrote $out"
} finally {
   Pop-Location
}
