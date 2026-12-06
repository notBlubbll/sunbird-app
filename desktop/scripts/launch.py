"""Launcher: patches Discord.exe with the phoenix.dll entry-point stub if
needed, then starts the client.

An update replaces Discord.exe with a fresh, unpatched copy. This detects that
(the entry point no longer matches the one we patched in), refreshes the
pristine backup, re-patches, and starts the client - so updates are handled by
just running this again.

Usage: python launch.py
"""
import os, shutil, struct, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(os.environ["LOCALAPPDATA"], "DiscordPhoenix", "app")
EXE = os.path.join(APP, "Discord.exe")
PRISTINE = os.path.join(APP, "Discord.exe.orig")
EP_FILE = os.path.join(HERE, "patched-entry.txt")

def entry_rva(path):
    with open(path, "rb") as f:
        data = f.read(0x400)
    e = struct.unpack_from("<I", data, 0x3C)[0]
    return struct.unpack_from("<I", data, e + 24 + 16)[0]

def patch():
    subprocess.run([sys.executable, os.path.join(HERE, "entrypatch.py"), PRISTINE, EXE], check=True)
    # The patched entry point is the stub's RVA: record it so the next launch can
    # tell an already-patched exe from a fresh one.
    with open(EP_FILE, "w") as f:
        f.write(f"{entry_rva(EXE):#x}\n")

patched_ep = None
if os.path.exists(EP_FILE):
    patched_ep = int(open(EP_FILE).read().strip(), 16)

if patched_ep is not None and entry_rva(EXE) == patched_ep:
    print("Discord.exe is already patched - starting it")
elif os.path.exists(PRISTINE):
    print("Discord.exe changed (update?) - re-patching from the pristine backup")
    patch()
else:
    print("First run - backing up the stock Discord.exe and patching it")
    shutil.copy2(EXE, PRISTINE)
    patch()

env = dict(os.environ, SUNBIRD_DEVTOOLS="1")
subprocess.Popen([EXE], cwd=APP, env=env)
print("started")
