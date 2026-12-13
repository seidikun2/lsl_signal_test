# Running and distributing LSL Bench

## Run the packaged app

Extract the ZIP to a writable local folder. On Windows, open `LSL-Bench.exe`. On Linux or macOS, open a terminal in the folder and run `./LSL-Bench`. If needed, run `chmod +x LSL-Bench` first.

Keep the terminal open. If the browser does not open automatically, copy the local address from the terminal. See [Network test](network.md) for a two-computer setup.

To quit, use the power button in the app, or stop the test and press **Ctrl+C** in the terminal. Closing the browser tab leaves the local service running.

The package includes Python, liblsl and the offline interface. Choose the build for the target operating system and architecture.

- On Linux x86-64, use a distribution with glibc 2.35 or later, libstdc++ with GLIBCXX_3.4.30, libgcc and zlib, such as an updated Ubuntu 22.04. The temporary directory must allow execution.
- On Windows, install the [Microsoft Visual C++ Redistributable x64](https://aka.ms/vs/17/release/vc_redist.x64.exe) if a runtime DLL is missing.

## Run from a clone

Install **64-bit Python 3.12** with `venv` and `pip`. Clone or extract the project into a writable folder. Run `start.cmd` on Windows or `sh start.sh` on Linux and macOS. The first run downloads dependencies into `.venv-bench`. Later runs reuse this environment.

Pass `--list-streams` to the launcher to check local discovery. Use network settings approved for the test site.

## Build a package

Run the following commands at the repository root on the target operating system. Keep the build environment separate from the runtime environment.

**Windows (cmd)**

```bat
py -3.12 -m venv .venv-build
.venv-build\Scripts\python.exe -m pip install -r requirements-build.txt
.venv-build\Scripts\python.exe tools\build.py --smoke
```

**Linux and macOS**

```sh
python3.12 -m venv .venv-build
.venv-build/bin/python -m pip install -r requirements-build.txt
.venv-build/bin/python tools/build.py --smoke
```

The build script runs `--help` and `--list-streams` on the executable and creates `dist/LSL-Bench-<system>-<architecture>.zip` with instructions and license notices. Discovery may return an empty list.

The optional `--smoke` check runs two one-second simulations at different sample rates. It verifies sample counts, shutdown and report generation. It relaxes delay limits for the build machine. Run the package on the target machine with your own acceptance limits before deployment.

The **Build LSL Bench** GitHub Actions workflow runs manually or on a `v*` tag. It builds and tests packages for Windows, Linux and macOS. The workflow saves artifacts without publishing a release. Extract the Actions archive to obtain the distribution ZIP.

## Sharing

The packages have no distribution signature. Follow your organization's signing and verification process and keep the license folder with the application. Review `config.json` and `web/` before building. The package embeds both, and recipients can inspect bundled resources and bytecode. Keep secrets out of the project.

Check stream names and signal excerpts before sharing reports. The saved configuration may also contain device identifiers.
