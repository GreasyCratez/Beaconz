"""choice_level on the programs' source lists (deck 1 alone where it says so).   python tests/choices.py"""
import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
import spec  # noqa: E402

exe = str(root.parents[1] / "briefs/requests-2026-12-25-tools/choice_level.exe")
dll = str(root / "build/native/beaconz.dll")
env = dict(os.environ, MPC_PLUGIN_FOLDER=str(root))
I = spec.ID
solo = ["%d=1" % I["d1_solo"]]
for key, extra in [("d1_source", solo), ("d1_mode", solo), ("d1_ftype", solo + ["%d=0.6" % I["d1_cutoff"]]), ("d1_formula", solo), ("keys", []),
                   ("beam_mode", ["%d=0.8" % I["beam_amt"]]), ("burst", ["%d=0.8" % I["beam_amt"], "%d=1" % I["beam_mode"]]),
                   ("scale", []), ("m_mode", []), ("echo_time", [])]:
    n = len(spec.P[I[key]]["choices"])
    r = subprocess.run([exe, dll, str(I[key]), str(n)] + extra, capture_output=True, text=True, env=env).stdout.rstrip().splitlines()
    print("%-11s %2d  %s | quietest: %s" % (key, n, r[-1], min(r[:-1], key=lambda l: float(l[24:32]))[:34].strip()))
