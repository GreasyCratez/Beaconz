"""Evens the programs' loudness: measures with choice_level and sets each program's Volume (tools/gains.json).
    python tools/level.py        (builds the native library first and between rounds)"""
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sdk = root.parents[1]
TARGET = -14.0
exe = sdk / "briefs/requests-2026-12-25-tools/choice_level.exe"
gains = root / "tools/gains.json"
env = dict(os.environ, MPC_PLUGIN_FOLDER=str(root), TMP="F:\\mpc-tmp", TEMP="F:\\mpc-tmp",
           ZIG_LOCAL_CACHE_DIR="F:\\mpc-tmp\\zig-local", ZIG_GLOBAL_CACHE_DIR="F:\\mpc-tmp\\zig-global")
build = [sys.executable, str(sdk / "tools/build.py"), str(root), "--target", "native"]


def make():
    subprocess.run([sys.executable, str(root / "tools/spec.py")], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(build, check=True, stdout=subprocess.DEVNULL, env=env)


make()
for rnd in range(5):
    out = subprocess.run([str(exe), str(root / "build/native/beaconz.dll"), "programs"], capture_output=True, text=True, env=env).stdout
    rows = re.findall(r"^(.{24}) +(-?[\d.]+) dB +peak ([\d.]+)", out, re.M)
    db = [float(r[1]) for r in rows]
    print("round %d: %d programs, %.1f .. %.1f dB, max peak %.2f" % (rnd, len(db), min(db), max(db), max(float(r[2]) for r in rows)))
    if (max(db) - min(db) < 2.0 and rnd) or rnd == 4:
        print(out)
        break
    old = json.loads(gains.read_text()) if gains.exists() else {}
    for name, d, _ in rows:
        v = old.get(name.strip(), 75)
        old[name.strip()] = max(30, min(100, round(v * 10 ** ((TARGET - float(d)) / 40))))
    gains.write_text(json.dumps(old, indent=1) + "\n")
    make()
