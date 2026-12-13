"""One executable with an offline interface and the liblsl bundled with pylsl."""

from pathlib import Path
import sys

root = Path(SPECPATH).parent
app = Analysis(
    [str(root / "main.py")],
    datas=[(str(root / "config.json"), "."), (str(root / "web"), "web")],
)
# The pylsl hook collects the library in pylsl/lib on all platforms.
if not any(Path(name).parent == Path("pylsl/lib") for name, *_ in app.binaries):
    raise RuntimeError("Could not include liblsl in the package.")

if sys.platform == "linux":
    # Bundling libstdc++ from a newer distribution can require a newer glibc
    # than liblsl requires. Use these runtimes from the target system.
    system_libs = {"libstdc++.so.6", "libgcc_s.so.1", "libz.so.1"}
    app.binaries = [entry for entry in app.binaries if entry[0] not in system_libs]

exe = EXE(
    PYZ(app.pure), app.scripts, app.binaries, app.datas, [],
    name="LSL-Bench", console=True, upx=False,
)
