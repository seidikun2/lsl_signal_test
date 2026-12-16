# LSL Bench

Run a repeatable Lab Streaming Layer (LSL) test on a local computer, test the LAN with a second computer, or inspect several live device streams at once. The browser interface runs locally. No account or cloud upload is required.

**[Processing time and the first failure (PDF)](examples/reconstruction/processing-time.pdf) · [Channel and rate map (PDF)](examples/reconstruction/ranges.pdf) · [One-page results (PDF)](examples/reconstruction/summary.pdf) · [Offline reports (ZIP)](examples/reconstruction/reports.zip) · [Guided simulations](docs/reconstruction.md)**

[Earlier 64-channel timing results](examples/processing/summary.pdf) · [Test profiles and interpretation](examples/processing/README.md) · [Multistream report](examples/test-summary.pdf) · [Two-computer test](docs/network.md) · [Building executables](docs/distribution.md) · [Measurement guide](docs/measurements.md) · [Review prompt](docs/review-prompt.md)

## Start here

| Distribution | How to start |
| --- | --- |
| Extracted executable | Open `LSL-Bench.exe` on Windows or run `./LSL-Bench` in a terminal on Linux or macOS. |
| Windows clone | Install Python 3.12 x64, then open `start.cmd`. |
| Linux or macOS clone | Install Python 3.12 with pip and venv, then run `sh start.sh`. |

Use a writable directory. Source launchers download pinned packages on first use. If the browser does not open, use the local address printed in the terminal. The service listens only on this computer. Keep the terminal open while testing.

### Linux, macOS and VS Code

From a terminal, clone the repository once and start the application from its folder.

```sh
git clone https://github.com/seidikun2/lsl_signal_test.git
cd lsl_signal_test
sh start.sh
```

For an existing clone, open the repository folder in VS Code. In **Terminal → New Terminal**, run `git pull --ff-only` on the main branch and then `sh start.sh`. The current directory should contain `start.sh`, `main.py` and `requirements.txt`.

If `pyenv` reports `python: command not found`, the launcher can still use an installed Python 3.12. It checks `python3.12` and falls back to the latest installed 3.12 reported by pyenv. Your global Python setting stays unchanged. To choose a specific installed version, run `PYENV_VERSION=3.12.16 sh start.sh` before the first launch, substituting your own version.

The launcher installs packages into `.venv-bench`. For the VS Code Run button, use **Python: Select Interpreter** and choose `.venv-bench/bin/python` after the first launch. On Windows choose `.venv-bench\Scripts\python.exe`.

### Run a test

1. Choose **Synchronization** to record the 13 preset signals together, or **Stress test** to check channel counts and sampling rates. Click **Start test** to use the defaults.
2. **Time per update** is the simulated work for one sender, each time its window moves forward. Try `1 10 20 25 30` for five separate measurements. The default window is one second, updated every 50 ms. At 500 Hz each update adds 25 samples per channel.
3. Open **View report**. Read the target, first measurement and retry. Green means passed. Purple means passed after changes. Red means failed. The timing diagram explains the terms. Expand the details only if you need signal plots or Python examples.
4. In **Reports**, select runs and choose **One-page summary** to print or save a PDF. Use **Summary HTML** for an offline copy. A large selection can shrink the printout, so group related tests.

A range like `20:25:1` tests 20 through 25 ms in steps of 1 ms. The sweep runs each combination separately. The report keeps two parameters fixed while comparing the third. It flags a higher point passing after a failure. Only the measured points are known.

### What does the time limit allow?

Click **Edit targets** under **Processing**. The default compares the 95th percentile (p95) with 15 ms from recording to reading each sample and 25 ms from recording to finishing the result. For a sliding window, the result clock starts at its newest sample. The 25 ms already includes delivery, waiting and work. An update every 50 ms is a separate requirement.

**Use 250 / 500 ms** checks the absolute time difference at the newest sample of each read and every completed result. Both targets are editable. This only changes acceptance criteria. Clock quality, continuity, skipped updates and send-to-read time on timed sources remain independent checks. **Use 15 / 25 ms** restores all-sample read checks. The separate peak checkbox still applies.

Read the solid bar as baseline and the striped bar as a separate recording. The plot uses the worst per-stream statistic across repeats. In **Baseline → retry**, a negative change means a shorter delay or fewer skipped updates. Open the numeric section for large sweeps. Without a send timestamp, only the time since recording is known. See [the measurement guide](docs/measurements.md).

For a specific fault, open **More settings → Simulate a problem**. Choose a question and load its example. **Restore default settings** clears the injected faults. See [the examples and retry methods](docs/reconstruction.md).

<details>
<summary>Reproduce earlier 64-channel delay tests</summary>


1. Open **Settings → Import JSON**. Choose `examples/processing/auto.json` from the repository, or `profiles/auto.json` from a packaged build. Run the test. Automatic batching sends about 250 chunks/s at both 500 Hz and 20,000 Hz.
2. Repeat with `recorder.json` to measure blocking reads at 500 Hz. Compare **Read age** for all samples with **Newest** for the last sample of each read. A low newest age can hide older samples in the batch.
3. Compare `slow.json` and `batched.json`. Both spend 3 ms per job. At 500 Hz, one sample arrives every 2 ms. Processing one sample per job creates backlog. Five per job leaves more time between jobs.
4. Compare `online.json`, `polling.json` and `overrun.json` for a sliding-window application. Use `drift.json` to verify a known +500 ppm source. Choose **Fail if even one delay exceeds its limit** under **What counts as a pass?** for hard deadlines.

Under **More settings**, choose **Receive only**, **Process every chunk in order** or **Update the latest window**. Older profiles use sample counts for window and step. New time-based windows convert durations to whole rows separately for each sender. See [measurements](docs/measurements.md) for formulas and [earlier profiles](examples/processing/README.md) for measured examples.

</details>

### Choose a test

| Test | What to set | What it checks |
| --- | --- | --- |
| Simulated · Synchronization | Edit a sender with the pencil. Expand EMG to edit the ten sources separately. | Simultaneous capture, waveform integrity, rate error, relative sampling phase, sample age and transport on one computer. |
| Simulated · Stress test | Enter channel counts and rates as lists or inclusive `start:end:step` ranges. Set duration and repeats. | One synthetic sender per combination. Every repeat must pass to qualify that combination. |
| Live LSL | Start fixed-rate numeric LSL sources. Use **Scan network** or enter the exact stream name, optional source ID, channel count and sampling rate. | Connection, continuity, apparent rate and sample age. Timed probes also estimate push-to-read delay. For physical synchronization, record the same digital pulses in each source and set the one-based pulse channel on each. |
| Two computers | Run `--timed-broadcast` on computer A to include send timestamps, or `--broadcast` for ordinary signals. Select those senders in **Live LSL** on B. | Network discovery and delivery under actual LAN conditions. See [network test](docs/network.md). |

The starting profile has 13 independent senders and 49 measurement channels. It includes a 32-channel EEG at 1,000 Hz, a six-channel IMU at 128 Hz, ten one-channel EMGs at 512 Hz and a one-channel sensor at 50 Hz. The IMU channel count and EMG grouping are editable assumptions. Offsets control the first sample. All simulated outlets are announced before streaming so the receiver can connect.

The default limits are illustrative. Specify the application budget before testing. A successful local simulation does not establish a hardware clock specification or available Wi-Fi capacity. Short sweeps are useful for screening. Repeat the boundary settings under representative load for longer periods.

### Shutdown and ports

**Stop test** cancels the active trial and keeps completed trials. Each trial uses a separate acquisition process and fresh simulation IDs. Receivers close and the process exits before the next trial opens. External outlets remain under their owner's control. Stop a separate broadcast with Ctrl+C. Scan again to check that its IDs disappeared.

Use the power button or Ctrl+C to stop the local service. Closing the browser tab leaves the service active. A TCP socket in TIME_WAIT alone does not mean an outlet is still advertising. Check the owning process and stream ID before taking action. Never shut down unrelated senders.

### Command line

Use the launcher or packaged executable in place of `python main.py` where convenient.

```sh
python main.py
python main.py --lesson window
python main.py --lesson capacity --run --out results/capacity
python main.py --list-streams
python main.py --run --config config.json --out results/baseline
python main.py --run --config examples/known-drift.json --out results/drift
python main.py --summary results/baseline results/drift --out results/combined
python main.py --no-browser --port 3030
```

To update the one-page layout for a saved run, select that run in **Reports → One-page summary**. For an export containing just the complete `metrics.csv` and original `config.json`, put the two files in the same folder and run `sh start.sh --summary path/to/folder --out results/review`. Use an unused output folder. The saved verdicts stay unchanged. Original sample times cannot be recovered from aggregated data.

The drift and capacity examples intentionally stress the configured limits. CLI exit codes from Python and the executable are 0 for direct pass or recovery, 1 for fail, 2 for invalid usage, 3 for inconclusive and 130 for interruption. Use an empty target with `--run`. The app indexes automatically named result folders. Custom CLI paths can be opened directly or combined with `--summary`.

### Results and confidentiality

The application saves a separate folder per test under `results/` by default.

| File | Contents |
| --- | --- |
| `summary.html` | Printable decision sheet with measurements by source or load. No signal samples. |
| `report.html` | Offline dashboard with a one-page view, signal excerpts, delay and drift plots, and per-trial diagnostics. |
| `metrics.csv` | Stream measurements with trial and synchronization decisions. |
| `metrics.json` | Original `cases` and `status`, separate `retests`, overall `decision`, `operating_points` and bounded plot data. |
| `config.json` | Reusable profile, including configured source IDs. |
| `index.json`, `overview.json` | Local history and aggregate report inputs. |

Use the summary PDF for external review. Check names and results before sharing. The detailed HTML includes waveform excerpts and browser display code. The executable contains inspectable application resources. Neither packaging nor a collapsed section protects trade secrets. Full raw recordings and the earlier XDF comparison workflow are outside this version. Use a separate recorder if you need those data. Old configuration and NPZ files are not input formats for this release.

### Validation

```sh
python -m pip install -r requirements.txt pytest
python -m pytest -q
```

Tests include known positive and negative drift, multirate pulses with sampling uncertainty, corrupted values, delivery pauses, ambiguous names, trial cancellation and repeated real LSL socket use. The [example results](examples/README.md) describe what was measured during development. For signed distribution or other operating systems, follow the [build guide](docs/distribution.md).
