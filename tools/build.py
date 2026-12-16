"""Package the app and license notices for the current platform."""

import argparse
import json
from importlib.metadata import distribution
import os
import platform
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
NAME = "LSL-Bench"


def license_for(package, filename):
    dist = distribution(package)
    for entry in dist.files or []:
        if ".dist-info" in str(entry) and entry.name.lower() == filename.lower():
            return dist.locate_file(entry)
    raise FileNotFoundError(f"Missing {filename} for {package}")


def licenses():
    python = next((path for path in [
        Path(sys.base_prefix) / "LICENSE.txt",
        Path(sysconfig.get_path("stdlib")) / "LICENSE.txt",
        Path("/usr/share/doc/python3.12/copyright"),
    ] if path.is_file()), None)
    if not python:
        raise FileNotFoundError("Cannot find the Python 3.12 license in this installation.")
    return {
        "Python.txt": python,
        "numpy.txt": license_for("numpy", "LICENSE.txt"),
        "PyInstaller.txt": license_for("pyinstaller", "COPYING.txt"),
        "LSL.txt": ROOT / "docs" / "LSL-LICENSES.txt",
        "Inter.txt": ROOT / "web" / "Inter-LICENSE.txt",
    }


def smoke_test(app, env):
    """Run two short trials of the executable with a known test configuration."""
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    config.update(mode="simulated", test="sync", duration=1, repeats=2, senders=[
        dict(name="A", rate=256, channels=4),
        dict(name="B", rate=50, channels=1, offset_s=0.1),
    ])
    config["processing"] = dict(window_ms=250, step_ms=50, delay_ms=1)
    config["limits"].update(check_delays=True, max_gap_ms=250, result_ms=1000)
    # Verify the package without benchmarking the CI runner.
    config["limits"].update(age_ms=1000, latency_ms=1000)
    settings = app.parent / "smoke.json"
    settings.write_text(json.dumps(config), encoding="utf-8")
    out = app.parent / "results"
    run = subprocess.run([app, "--run", "--config", settings, "--out", out],
                         cwd=app.parent, timeout=120, env=env)
    if run.returncode and (out / "metrics.json").is_file():
        # Keep the evidence for failures on temporary CI machines.
        data = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
        for case in data["cases"] + data["retests"]:
            print(case["phase"], case["status"], case.get("error"), case["sync"])
            for s in case["streams"]:
                print(s["name"], s["count"], s["issues"])
    run.check_returncode()
    cases = json.loads((out / "metrics.json").read_text(encoding="utf-8"))["cases"]
    if len(cases) != 2 or not all((out / f).stat().st_size for f in ("report.html", "summary.html")):
        raise RuntimeError("The smoke test produced an incomplete report.")
    for case in cases:
        counts = [s["count"] for s in case["streams"]]
        if counts != [256, 50] or case["cleanup"] != "clean":
            raise RuntimeError("The smoke test failed to receive all samples or shut down cleanly.")


def build(dest, smoke):
    system = platform.system().lower().replace("darwin", "macos")
    arch = platform.machine().lower().replace("amd64", "x86_64")
    archive = dest / f"{NAME}-{system}-{arch}.zip"
    files = licenses()
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lslbuild-") as directory:
        path = Path(directory)
        env = os.environ.copy()
        env.pop("PYLSL_LIB", None)  # Ignore external copies on the build machine.
        subprocess.run([
            sys.executable, "-m", "PyInstaller", "--distpath", directory,
            "--workpath", str(path / "build"), str(ROOT / "tools" / "LSL-Bench.spec"),
        ], check=True, cwd=ROOT, env=env)
        app = path / (NAME + (".exe" if system == "windows" else ""))
        # Discovery output can expose local device identifiers.
        for flag in ["--help", "--list-streams"]:
            subprocess.run([app, flag], cwd=path, check=True, timeout=60,
                           env=env, stdout=subprocess.DEVNULL)
        if smoke:
            smoke_test(app, env)
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as z:
            z.write(app, app.name)
            for name in ("README.txt", "network.md", "measurements.md"):
                z.write(ROOT / "docs" / name, name)
            for profile in sorted((ROOT / "examples" / "processing").glob("*.json")):
                z.write(profile, f"profiles/{profile.name}")
            for name, file in files.items():
                z.write(file, f"licenses/{name}")
    print(archive)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument("--smoke", action="store_true", help="Verify two simulated trials")
    args = parser.parse_args()
    build(args.dist.resolve(), args.smoke)
