"""Loads phoenix.dll at the nightly Phoenix exe's entry point and points its
gateway at the local relay.

The loader is fully initialized by the time the entry point runs, so
LoadLibraryA works there (it does not inside a TLS callback - the loader is
still mid-init and refuses new DLLs). The patch clears CFG, redirects
AddressOfEntryPoint to a stub (appending an executable `.sun` section when the
exe has no free `.text` tail), and makes the stub:

- load `phoenix.dll` through Discord's own KERNEL32 IAT slot,
- sleep 5000 ms so the loader's hooks install before Phoenix's first HTTP and
  gateway calls,
- jump to the original entry point.

It also rewrites the compiled `wss://gateway.discord.gg` constant and its
length immediate to `ws://127.0.0.1:8099/g`, where the loader's relay listens.

Usage: python entrypatch.py <in-exe> <out-exe> [dll-name]
"""
import os, struct, sys

SRC = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\User\AppData\Local\DiscordPhoenix\app\DiscordDevelopment.exe.orig"
DST = sys.argv[2] if len(sys.argv) > 2 else r"C:\Users\User\AppData\Local\DiscordPhoenix\app\DiscordDevelopment.exe"
DLL_NAME = (sys.argv[3] if len(sys.argv) > 3 else "phoenix.dll").encode() + b"\x00"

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

# LoadLibraryA's and Sleep's slots in descriptor 0's (KERNEL32) IAT
imp_rva, _ = struct.unpack_from("<II", data, opt + 120)
d_off = rva_to_off(imp_rva)
oft0 = struct.unpack_from("<I", data, d_off)[0]
ilt_off = rva_to_off(oft0)
ft0 = struct.unpack_from("<I", data, d_off + 16)[0]
slots = {}
index = 0
while True:
    v = struct.unpack_from("<Q", data, ilt_off + index * 8)[0]
    if v == 0:
        break
    if not (v & 0x8000000000000000):
        no = rva_to_off(v & 0xFFFFFFFF)
        sym = data[no + 2 : no + 40].split(b"\x00")[0].decode()
        if sym in ("LoadLibraryA", "Sleep"):
            slots[sym] = ft0 + index * 8
    index += 1
for need in ("LoadLibraryA", "Sleep"):
    assert need in slots, f"{need} not found in KERNEL32 imports"
iat_loadlib = slots["LoadLibraryA"]
iat_sleep = slots["Sleep"]
print(f"KERNEL32 IAT slots: LoadLibraryA {iat_loadlib:#x} (import #{index}), Sleep {iat_sleep:#x}")

# stub in .text's tail padding, or a new executable section when the tail is
# not free padding (build 2.0.100825's .text ends in string data).
orig_ep = struct.unpack_from("<I", data, opt + 16)[0]
STR = 0x40

text = next(s for s in secs if s[0] == ".text")
t_name, _o, t_va, t_vs, t_prd, t_rs = text
tail_free = (
    t_prd + t_vs + 64 <= t_prd + t_rs
    and all(b in (0xCC, 0x90) for b in data[t_prd + t_vs : t_prd + t_vs + 64])
)
if tail_free:
    stub_rva = t_va + t_vs
    stub_off = t_prd + t_vs
else:
    file_align = struct.unpack_from("<I", data, opt + 36)[0]
    sect_align = struct.unpack_from("<I", data, opt + 32)[0]
    last = secs[-1]
    last_end = last[2] + max(last[3], last[5])
    stub_rva = (last_end + sect_align - 1) // sect_align * sect_align
    raw = (len(data) + file_align - 1) // file_align * file_align
    data.extend(b"\x00" * (raw - len(data)))
    stub_off = raw
    raw_size = 0x200
    data.extend(b"\x00" * raw_size)
    header = sect_off + n * 40
    assert header + 40 <= struct.unpack_from("<I", data, opt + 60)[0], "no room for a section header"
    struct.pack_into(
        "<8sIIIIIIHHI",
        data,
        header,
        b".sun\x00\x00\x00\x00",
        0x1000,
        stub_rva,
        raw_size,
        stub_off,
        0,
        0,
        0,
        0,
        0x60000020,
    )
    struct.pack_into("<H", data, e + 6, n + 1)
    size_image = (stub_rva + 0x1000 + sect_align - 1) // sect_align * sect_align
    struct.pack_into("<I", data, opt + 56, size_image)
    print(f"appended .sun section rva {stub_rva:#x} raw {stub_off:#x}")

print(f"original entry point rva {orig_ep:#x} -> stub {stub_rva:#x}")

call_at = stub_rva + 0x11         # rip after call (call sits at stub+0x0B, 6 bytes)
sleep_at = stub_rva + 0x1C
stub = bytearray()
stub += b"\x48\x83\xEC\x28"                      # sub rsp, 0x28
stub += b"\x48\x8D\x0D" + struct.pack("<i", STR - 0x0B)   # lea rcx, [rip+...] -> string
stub += b"\xFF\x15" + struct.pack("<i", iat_loadlib - call_at)  # call [LoadLibraryA]
stub += b"\xB9" + struct.pack("<I", 5000)        # mov ecx, 5000
stub += b"\xFF\x15" + struct.pack("<i", iat_sleep - sleep_at)  # call [Sleep]
stub += b"\x48\x83\xC4\x28"                      # add rsp, 0x28
stub += b"\xE9" + struct.pack("<i", orig_ep - (stub_rva + 0x25))  # jmp original entry
assert len(stub) <= STR, f"stub {len(stub)} exceeds string slot"
stub += b"\xCC" * (STR - len(stub))
stub += DLL_NAME
data[stub_off : stub_off + len(stub)] = stub

# entry point -> stub
struct.pack_into("<I", data, opt + 16, stub_rva)
print(f"entry point redirected to the stub; phoenix.dll loads before Discord's first instruction")

# --- static gateway URL patch -----------------------------------------------
# The compiled gateway host is read through one `lea rdx, [rip+..]` plus an
# immediate length, so the rewrite repoints both at this build's instance. Done
# statically here: an in-memory patch lands too late, because the client builds
# its endpoint config about a second after start while the hook thread is still
# scanning.
GW_OLD = b"wss://gateway.discord.gg"
GW_NEW = b"ws://127.0.0.1:8099/g"
occurrences = []
i = 0
while True:
    j = data.find(GW_OLD, i)
    if j < 0:
        break
    occurrences.append(j)
    i = j + 4

def off_to_rva(off):
    for name, _o, va, vs, prd, rs in secs:
        if prd <= off < prd + rs:
            return va + (off - prd)
    return None

# the reference: a 4-byte displacement in .text whose target is one of the
# occurrences, solved for every window (vectorized)
import numpy as np
ar = np.frombuffer(bytes(data), dtype=np.uint8)
t = next(s for s in secs if s[0] == ".text")
t_raw, t_va, t_rs = t[4], t[2], t[5]
targets = {off_to_rva(o) for o in occurrences}
targets.discard(None)
hits = []
CHUNK = 1 << 24
swv = np.lib.stride_tricks.sliding_window_view
for start in range(t_raw, t_raw + t_rs, CHUNK):
    end = min(start + CHUNK + 4, t_raw + t_rs)
    chunk = ar[start:end]
    if chunk.size < 8:
        continue
    w = swv(chunk, 4)
    d = (w[:, 0].astype(np.int32) | (w[:, 1].astype(np.int32) << 8)
         | (w[:, 2].astype(np.int32) << 16) | (w[:, 3].astype(np.int32) << 24))
    f = np.arange(start, start + d.size, dtype=np.int64)
    trva = (t_va + (f + 4 - 0x600 if False else 0))  # placeholder, replaced below
    # rva(f+4) = t_va + (f + 4 - t_raw)
    rva_next = t_va + (f + 4 - t_raw)
    hitmask = np.zeros(d.size, dtype=bool)
    for target in sorted(targets):
        hitmask |= (rva_next + d.astype(np.int64)) == target
    for idx in np.where(hitmask)[0]:
        hits.append((start + int(idx), int(d[idx])))

assert hits, "the gateway host reference was not found"
field, _ = hits[0]
lea = field - 3
assert bytes(data[lea : lea + 3]) == b"\x48\x8D\x15", "the reference is not a `lea rdx`"
len_at = lea + 11
assert data[len_at] == 0x6A and data[len_at + 1] == len(GW_OLD), "unexpected length immediate"

# slack: a 64-byte zero run in .rdata after the string
slack = None
r_lo = off_to_rva(occurrences[0])
for s_name, _o, va, vs, prd, rs in secs:
    if s_name != ".rdata":
        continue
    z = GW_OLD
    pos = prd
    while pos < prd + rs:
        j = data.find(b"\x00" * 64, pos, prd + rs)
        if j < 0:
            break
        if off_to_rva(j) > r_lo and j + len(GW_NEW) < prd + rs:
            slack = j
            break
        pos = j + 64
assert slack, "no zero run in .rdata for the longer URL"
slack_rva = off_to_rva(slack)
data[slack : slack + len(GW_NEW)] = GW_NEW
new_disp = slack_rva - (t_va + (field + 4 - t_raw))
data[field : field + 4] = struct.pack("<i", new_disp)
data[len_at + 1] = len(GW_NEW)
print(f"gateway host: {GW_NEW.decode()} (lea disp {new_disp:+#x}, len {len(GW_NEW)}, slack rva {slack_rva:#x})")

open(DST, "wb").write(data)
print(f"wrote {DST}: {os.path.getsize(DST)} bytes")

