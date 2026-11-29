#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cofres.py - ESP + teleport de cofres y vehiculos para Fortnite.

  F1 = teletransporte al cofre mas cercano (caes encima, se abre solo)
  F2 = siguiente cofre de la lista
  F3 = teletransporte al vehiculo mas cercano + E para subir
  F4 = dumpea los cofres cargados a cofres.txt

Requiere: pip install pymem  /  ejecutar como ADMINISTRADOR
Compilar: py -m PyInstaller --onefile --noconsole --uac-admin --name Cofres cofres.py
"""
import ctypes
import math
import sys
import threading
import time
from ctypes import wintypes

import pymem
import pymem.process
import tkinter as tk

PREFIX = "fortniteclient-win64-shipping"
u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
psapi = ctypes.WinDLL("psapi")

# ---- OFFSETS: cambian en CADA parche. Verifica con un dump (Dumper-7) ----
OFF = {
    "GWorld": 0x0, "GNames": 0x0,
    "PersistentLevel": 0x30, "Actors": 0x98, "ActorCount": 0xA0,
    "RootComponent": 0x130, "RelativeLocation": 0x11C,
    "UObject_Name": 0x18,
    "LocalPlayers": 0x38, "GameInstance": 0x1A8, "PlayerController": 0x30,
    "AcknowledgedPawn": 0x2A8, "CharacterMovement": 0x2B0, "Velocity": 0x170,
    "CameraManager": 0x2E0, "CameraCache": 0x1B00,
}


# ---------------------------------------------------------------- attach
def find_proc():
    pids = (wintypes.DWORD * 4096)()
    need = wintypes.DWORD()
    psapi.EnumProcesses(ctypes.byref(pids), ctypes.sizeof(pids), ctypes.byref(need))
    for i in range(need.value // ctypes.sizeof(wintypes.DWORD)):
        pid = pids[i]
        if not pid:
            continue
        h = k32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not h:
            continue
        buf = ctypes.create_unicode_buffer(300)
        ln = wintypes.DWORD(300)
        ok = k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(ln))
        k32.CloseHandle(h)
        if ok:
            n = buf.value.rsplit("\\", 1)[-1]
            if n.lower().startswith(PREFIX):
                return n
    return None


def attach():
    n = find_proc()
    if not n:
        sys.exit("[!] Fortnite no esta corriendo. Abri el juego, espera el lobby y volve a lanzar.")
    print(f"[+] proceso: {n}")
    try:
        p = pymem.Pymem(n)
    except Exception as e:
        sys.exit(f"[!] no pude abrir el proceso: {e}. Corre el .exe como administrador.")
    try:
        b = pymem.process.module_from_name(p.process_handle, n).lpBaseOfDll
    except Exception:
        sys.exit("[!] no pude leer el modulo base. Corre el .exe como administrador.")
    return p, b


pm, base = attach()
rd, rf = pm.read_longlong, pm.read_float
gnames = base + OFF["GNames"]
print(f"[+] base 0x{base:X}  gnames 0x{gnames:X}")


# ---------------------------------------------------------------- lectura
def name_of(obj):
    try:
        idx = pm.read_int(obj + OFF["UObject_Name"])
        blk = rd(gnames + 0x10 + (idx >> 16) * 8)
        e = blk + 2 * (idx & 0xFFFF)
        h = pm.read_ushort(e)
        ln = h >> 1
        if not 0 < ln < 90:
            return ""
        raw = pm.read_bytes(e + 2, ln * (2 if h & 1 else 1))
        return raw.decode("utf-16-le" if h & 1 else "latin-1")
    except Exception:
        return ""


def world():
    return rd(base + OFF["GWorld"])


def local_pc():
    w = world()
    if not w:
        return 0
    gi = rd(w + OFF["GameInstance"])
    if not gi:
        return 0
    lp = rd(gi + OFF["LocalPlayers"])
    if not lp:
        return 0
    return rd(rd(lp) + OFF["PlayerController"])


def pawn():
    pc = local_pc()
    return rd(pc + OFF["AcknowledgedPawn"]) if pc else 0


def camdata():
    pc = local_pc()
    if not pc:
        return None
    cm = rd(pc + OFF["CameraManager"])
    if not cm:
        return None
    pov = rd(cm + OFF["CameraCache"]) + 0x10
    return (rf(pov), rf(pov + 4), rf(pov + 8)), (rf(pov + 0xC), rf(pov + 0x10), rf(pov + 0x14)), rf(pov + 0x28)


def scan():
    w = world()
    if not w:
        return []
    lvl = rd(w + OFF["PersistentLevel"])
    if not lvl:
        return []
    arr = rd(lvl + OFF["Actors"])
    cnt = pm.read_int(lvl + OFF["ActorCount"])
    out = []
    for i in range(min(cnt, 30000)):
        a = rd(arr + i * 8)
        if not a:
            continue
        n = name_of(a)
        if not n:
            continue
        if "Chest" in n or "Tiered" in n:
            root = rd(a + OFF["RootComponent"])
            if root:
                out.append((rf(root + 0x11C), rf(root + 0x11C + 4), rf(root + 0x11C + 8), n))
        elif "Vehicle" in n or "Car" in n:
            root = rd(a + OFF["RootComponent"])
            if root:
                out.append((rf(root + 0x11C), rf(root + 0x11C + 4), rf(root + 0x11C + 8), "@" + n))
    return out


# ---------------------------------------------------------------- accion
def teleport(x, y, z):
    p = pawn()
    if not p:
        return
    root = rd(p + OFF["RootComponent"])
    if not root:
        return
    cmc = rd(p + OFF["CharacterMovement"])
    pm.write_float(root + 0x11C, float(x))
    pm.write_float(root + 0x11C + 4, float(y))
    pm.write_float(root + 0x11C + 8, float(z))
    if cmc:
        for i in range(3):
            pm.write_float(cmc + OFF["Velocity"] + i * 4, 0.0)


def press_e():
    u32.keybd_event(0x45, 0, 0, 0)
    time.sleep(0.05)
    u32.keybd_event(0x45, 0, 2, 0)


def goto(t, drop=True):
    if not t:
        return
    teleport(t[0], t[1], t[2] + (250 if drop else 0))
    time.sleep(0.75 if drop else 0.15)
    if drop:
        press_e()


cache, idx = [], 0


def nearest(veh=False):
    p = pawn()
    if not p:
        return None
    root = rd(p + OFF["RootComponent"])
    if not root:
        return None
    me = (rf(root + 0x11C), rf(root + 0x11C + 4), rf(root + 0x11C + 8))
    cand = [c for c in cache if c[3].startswith("@") == veh]
    if not cand:
        return None
    return min(cand, key=lambda c: (c[0] - me[0]) ** 2 + (c[1] - me[1]) ** 2 + (c[2] - me[2]) ** 2)


# ---------------------------------------------------------------- hotkeys
def hotkeys():
    for i, vk in {1: 0x70, 2: 0x71, 3: 0x72, 4: 0x73}.items():
        u32.RegisterHotKey(None, i, 0, vk)
    msg = wintypes.MSG()
    while u32.GetMessageW(ctypes.byref(msg), None, 0, 0):
        global idx
        if msg.message != 0x0312:
            continue
        if msg.wParam == 1:
            goto(nearest(False))
        elif msg.wParam == 2:
            cs = [c for c in cache if not c[3].startswith("@")]
            if cs:
                idx = (idx + 1) % len(cs)
                goto(cs[idx])
        elif msg.wParam == 3:
            goto(nearest(True), drop=False)
        elif msg.wParam == 4:
            with open("cofres.txt", "w", encoding="utf-8") as f:
                for c in cache:
                    f.write(f"{c[3]} {c[0]:.0f} {c[1]:.0f} {c[2]:.0f}\n")
            print(f"[+] dump: {len(cache)} actores")


threading.Thread(target=hotkeys, daemon=True).start()


# ---------------------------------------------------------------- overlay
def w2s(loc, cam, rot, fov, w, h):
    p, y = math.radians(rot[0]), math.radians(rot[1])
    dx, dy, dz = loc[0] - cam[0], loc[1] - cam[1], loc[2] - cam[2]
    cy, sy, cp, sp = math.cos(y), math.sin(y), math.cos(p), math.sin(p)
    x = dx * cy - dy * sy
    y2 = dx * sy + dy * cy
    z = dz * cp - y2 * sp
    y2 = dz * sp + y2 * cp
    if y2 < 1:
        return None
    f = (w / 2) / math.tan(math.radians(fov) / 2)
    return (w / 2 + x * f / y2, h / 2 - z * f / y2)


root = tk.Tk()
root.overrideredirect(True)
root.attributes("-topmost", True, "-transparentcolor", "black")
root.geometry(f"{root.winfo_screenwidth()}x{root.winfo_screenheight()}+0+0")
cv = tk.Canvas(root, bg="black", highlightthickness=0)
cv.pack(fill="both", expand=True)


def loop():
    global cache
    cv.delete("all")
    try:
        cache = scan()
        cd = camdata()
        if cd:
            cam, rot, fov = cd
            w, h = root.winfo_screenwidth(), root.winfo_screenheight()
            for c in cache:
                s = w2s(c[:3], cam, rot, fov, w, h)
                if not s or not (0 < s[0] < w and 0 < s[1] < h):
                    continue
                veh = c[3].startswith("@")
                d = int(math.dist(c[:3], cam))
                cv.create_rectangle(s[0] - 9, s[1] - 9, s[0] + 9, s[1] + 9,
                                    outline="cyan" if veh else "yellow")
                cv.create_text(s[0], s[1] - 16, text=f"{d}m", fill="white",
                               font=("Consolas", 8))
        cv.create_text(14, 14, anchor="nw", fill="white", font=("Consolas", 10),
                       text=f"cofres: {len([c for c in cache if not c[3].startswith('@')])}"
                            f"  F1 cerca  F2 sig  F3 vehiculo  F4 dump")
    except Exception:
        pass
    root.after(90, loop)


loop()
root.mainloop()
