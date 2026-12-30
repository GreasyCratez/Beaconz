"""Every loop alone through choice_level (keys Run Only, keeper off, loudest 400 ms).   python tests/sources.py"""
import os
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
import spec  # noqa: E402

I = spec.ID
r = subprocess.run([str(root.parents[1] / "briefs/requests-2026-12-25-tools/choice_level.exe"), str(root / "build/native/beaconz.dll"),
                    str(I["d1_source"]), "25", "%d=1" % I["d1_solo"], "%d=1" % I["keys"], "%d=0" % I["keeper"]],
                   capture_output=True, text=True, env=dict(os.environ, MPC_PLUGIN_FOLDER=str(root))).stdout.splitlines()
v = [(float(re.findall(r"(-?[\d.]+) dB", line)[0]), line[:20].strip()) for line in r[1:-1]]
print(" ".join("%s %.1f;" % (n, d) for d, n in v))
print("24 loops: %.1f .. %.1f dB, span %.1f (My File, no file: silent)" % (min(v)[0], max(v)[0], max(v)[0] - min(v)[0]))
