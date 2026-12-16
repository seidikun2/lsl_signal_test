# Commands and builds

Run from the repository root with 64-bit Python 3.12. The launcher creates a local environment on first use. If pyenv cannot find Python, run `pyenv local 3.12.16` with your installed version.

## Shortcuts

On Windows replace `sh start.sh` with `.\start.cmd`.

```sh
sh start.sh --list-streams
sh start.sh --lesson window
sh start.sh --run --config examples/work-time.json
sh start.sh --summary results/RUN_A results/RUN_B
```

Replace the example folders with your own. A saved run needs `metrics.json` or both `config.json` and `metrics.csv`. Check device names and signal data before sharing reports.

## Test and package

In a fresh Python 3.12 environment on each target system, run

```sh
python -m pip install -r requirements-build.txt pytest
python -m pytest -q
python tools/build.py --smoke
```

The build checks two recordings and writes a ZIP to `dist/`. Alternatively, download the matching [GitHub Actions artifact](https://github.com/seidikun2/lsl_signal_test/actions/workflows/build.yml) and extract both ZIPs. On Linux and macOS, use `chmod +x LSL-Bench` if needed.

[Earlier sample reports and raw trials](https://github.com/seidikun2/lsl_signal_test/tree/f94a53905109ccfac05ab65ef559150603ed07b6/examples) · [Review prompt](review-prompt.md)
