"""Patch the nightly Phoenix executable and start it with phoenix.dll.

Usage: python launch.py [app-dir]

`app-dir` defaults to %LOCALAPPDATA%\\DiscordPhoenix\\app. The executable is
`DiscordDevelopment.exe` when present (the 2.0.100825 package), else
`Discord.exe`. The pristine copy is kept as `<exe>.orig`, and the exe is patched
from it on every start so the `.sun` stub section is never applied twice.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(os.environ["LOCALAPPDATA"]) / "DiscordPhoenix" / "app"

exe = None
for name in ("DiscordDevelopment.exe", "Discord.exe"):
    candidate = APP / name
    if candidate.exists():
        exe = candidate
        break
if exe is None:
    raise SystemExit(f"no DiscordDevelopment.exe or Discord.exe in {APP}")

orig = exe.with_name(exe.name + ".orig")
if not orig.exists():
    shutil.copy2(exe, orig)
    print(f"backed up {exe.name} to {orig.name}")

subprocess.run(
    [sys.executable, str(HERE / "entrypatch.py"), str(orig), str(exe), "phoenix.dll"],
    check=True,
)

dll = HERE.parent / "phoenix.dll"
if dll.exists():
    shutil.copy2(dll, APP / "phoenix.dll")
    print(f"installed {dll}")

env = dict(os.environ, SUNBIRD_DEVTOOLS="1", DISCORD_DESKTOP_MALLOC_REEXEC="1")
subprocess.Popen([str(exe)], cwd=str(APP), env=env)
print(f"started {exe}")
