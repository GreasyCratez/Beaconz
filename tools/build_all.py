"""Beaconz: content -> parameters -> native -> DSP and host tests -> skin -> tile -> native + arm32 + arm64 -> host_sim ->
preset report -> previews.   python tools/build_all.py      Needs SDK 1.2, Pillow, NumPy, Zig. Writes skins/ as drawn."""
import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sdk = Path(os.environ.get("MPC_SDK", root.parents[1])).resolve()
os.chdir(root)
env = dict(os.environ, PYTHONUTF8="1", TMP="F:\\mpc-tmp", TEMP="F:\\mpc-tmp", ZIG_LOCAL_CACHE_DIR="F:\\mpc-tmp\\zig-local",
           ZIG_GLOBAL_CACHE_DIR="F:\\mpc-tmp\\zig-global", MPC_PLUGIN_FOLDER=str(root))
ext = ".exe" if os.name == "nt" else ""
dll = "build/native/beaconz." + ("dll" if ext else "so")


def run(*args):
    print(">", *args, flush=True)
    subprocess.run(args, check=True, env=env)


build = str(sdk / "tools/build.py")
if not Path("Content/loops.wav").exists() or "--content" in sys.argv:
    run(sys.executable, "tools/make_content.py")
run(sys.executable, "tools/spec.py")
run(sys.executable, build, str(root), "--target", "native")
run(sys.executable, "tests/test.py")
run(sys.executable, "tools/make_skin.py")
run(sys.executable, str(sdk / "tools/make_tile.py"), str(root), "--background", "build/tile_art.png", "--dim", "0.1", "--blur", "0",
    "--accent", "#8fd1e0", "--preview", "build/grid.png")
run(sys.executable, build, str(root))
run(str(sdk / ".sdk-tools" / ("host_sim" + ext)), dll, "test", "--wav", "build/test.wav")
run(str(sdk / ".sdk-tools" / ("preset_report_check" + ext)), dll)
run(sys.executable, str(sdk / "tools/preview_ui.py"), str(root))
