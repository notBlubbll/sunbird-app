"""Loads phoenix.dll at Discord.exe's entry point, before its own code runs.

The loader is fully initialized by the time the entry point runs, so
LoadLibraryA works there (it does not inside a TLS callback - the loader is
still mid-init and refuses new DLLs). The patch redirects AddressOfEntryPoint
to a stub in .text's tail padding that loads phoenix.dll and jumps to the
original entry point. CFG is dropped so the stub's IAT call is accepted.

Usage: python entrypatch.py <in-exe> <out-exe> [dll-path]
"""
import os, struct, sys

APP = os.path.join(os.environ.get("LOCALAPPDATA", ""), "DiscordPhoenix", "app")

SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(APP, "Discord.exe.orig")
DST = sys.argv[2] if len(sys.argv) > 2 else os.path.join(APP, "Discord.exe")
# Discord keeps LOAD_LIBRARY_SEARCH_SYSTEM32 (DependentLoadFlags 0x800), so a bare
# name is not resolved from the app directory. The verified patch passes the full
# path, which is also what this default does.
DLL_NAME = (sys.argv[3] if len(sys.argv) > 3 else os.path.join(APP, "phoenix.dll")).encode() + b"\x00"

data = bytearray(open(SRC, "rb").read())
e = struct.unpack_from("<I", data, 0x3C)[0]
opt = e + 24
n = struct.unpack_from("<H", data, e + 6)[0]
sect_off = opt + struct.unpack_from("<H", data, e + 20)[0]

secs = []
for i in range(n):
    o = sect_off + i * 40
    name = bytes(data[o : o + 8]).rstrip(b"\x00").decode()
    vsize, vaddr, rawsize, prd = struct.unpack_from("<IIII", data, o + 8)
    secs.append((name, o, vaddr, vsize, prd, rawsize))

def rva_to_off(rva):
    for name, _o, va, vs, prd, rs in secs:
        if va <= rva < va + max(vs, rs):
            return prd + (rva - va)
    raise ValueError(f"rva {rva:#x} not mapped")

# CFG off: the stub makes an IAT call the loader would otherwise gate
dc_off = opt + 70
dc = struct.unpack_from("<H", data, dc_off)[0]
if dc & 0x4000:
    struct.pack_into("<H", data, dc_off, dc & ~0x4000)
    print(f"DllCharacteristics {dc:#x} -> cleared GUARD_CF")
lc_rva, lc_size = struct.unpack_from("<II", data, opt + 112 + 10 * 8)
if lc_rva and lc_size >= 148:
    lc_off = rva_to_off(lc_rva)
    gflags = struct.unpack_from("<I", data, lc_off + 144)[0]
    if gflags:
        struct.pack_into("<I", data, lc_off + 144, 0)
        print(f"load config GuardFlags {gflags:#x} -> cleared")

# LoadLibraryA's slot in descriptor 0's (KERNEL32) IAT
imp_rva, _ = struct.unpack_from("<II", data, opt + 120)
d_off = rva_to_off(imp_rva)
oft0 = struct.unpack_from("<I", data, d_off)[0]
ilt_off = rva_to_off(oft0)
ft0 = struct.unpack_from("<I", data, d_off + 16)[0]
index = 0
while True:
    v = struct.unpack_from("<Q", data, ilt_off + index * 8)[0]
    if v == 0:
        raise SystemExit("LoadLibraryA not found in KERNEL32 imports")
    if not (v & 0x8000000000000000):
        no = rva_to_off(v & 0xFFFFFFFF)
        if data[no + 2 : no + 40].split(b"\x00")[0].decode() == "LoadLibraryA":
            break
    index += 1
iat_slot = ft0 + index * 8
print(f"KERNEL32!LoadLibraryA IAT slot at rva {iat_slot:#x} (import #{index})")

# stub in .text's tail padding
text = next(s for s in secs if s[0] == ".text")
t_name, _o, t_va, t_vs, t_prd, t_rs = text
stub_off = t_prd + t_vs
stub_rva = t_va + t_vs
tail = bytes(data[stub_off : t_prd + t_rs])
need = 0x20 + len(DLL_NAME)
assert len(tail) >= need and all(b in (0xCC, 0x90) for b in tail[:need]), \
    ".text tail is not free padding"

orig_ep = struct.unpack_from("<I", data, opt + 16)[0]
print(f"original entry point rva {orig_ep:#x} -> stub {stub_rva:#x}")

STR = 0x20
call_at = stub_rva + 0x11         # rip after call (call sits at stub+0x0B, 6 bytes)
stub = bytearray()
stub += b"\x48\x83\xEC\x28"                      # sub rsp, 0x28
stub += b"\x48\x8D\x0D" + struct.pack("<i", STR - 0x0B)   # lea rcx, [rip+...] -> string
stub += b"\xFF\x15" + struct.pack("<i", iat_slot - call_at)  # call [LoadLibraryA]
stub += b"\x48\x83\xC4\x28"                      # add rsp, 0x28
stub += b"\xE9" + struct.pack("<i", orig_ep - (stub_rva + 0x1A))  # jmp original entry
assert len(stub) <= STR, f"stub {len(stub)} exceeds string slot"
stub += b"\xCC" * (STR - len(stub))
stub += DLL_NAME
data[stub_off : stub_off + len(stub)] = stub

# entry point -> stub
struct.pack_into("<I", data, opt + 16, stub_rva)
print(f"entry point redirected to the stub; phoenix.dll loads before Discord's first instruction")

open(DST, "wb").write(data)
print(f"wrote {DST}: {os.path.getsize(DST)} bytes")
