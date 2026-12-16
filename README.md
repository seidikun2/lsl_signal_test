# LSL Bench

Check whether Lab Streaming Layer (LSL) signals arrive together and results are ready on time.

## Run

| From the project folder | Linux / macOS | Windows |
|---|---|---|
| Clone with Python 3.12 | `sh start.sh` | `.\start.cmd` |
| [Downloaded build](https://github.com/seidikun2/lsl_signal_test/actions/workflows/build.yml), extracted | `./LSL-Bench` | `.\LSL-Bench.exe` |

The browser opens locally. For a first test, keep **Synchronization** and press **Start test**.

| Test | What to set |
|---|---|
| Synchronization | Compare 13 simulated senders with different start times. Edit or add senders as needed. |
| Stress test | Try combinations of channels (values per sample) and rates (samples per second, Hz). |
| Live LSL | Start your devices, then **Scan network**. For alignment, record the same pulse on each device. |

## Processing

| Setting | Default | Meaning |
|---|---|---|
| Window | 1 s | How much recent data each calculation uses |
| Update every | 50 ms | How often to request a result |
| Work per update | 1 ms | Simulated processing time per signal |
| Seconds per run / Repeats | 10 / 1 | Recording time and runs per setting |

Enter `1 5 10` to try three work times. Use **Pass limits** to set deadlines.

## Results

Open **View report** to zoom in, compare retries and inspect LSL examples. Under **Reports**, select tests and choose **One-page summary → Print / Save PDF**.

[![Simulated test at 500 Hz. Work up to 23 ms passed, 24 ms passed on retry and 25 ms failed.](examples/results.png)](examples/results.pdf)

[Repeat this example](examples/work-time.json) via **Settings → Import JSON**. Your limits may differ.

Use **Quit** to stop the app. External senders keep running.

[Metrics](docs/measurements.md) · [Test Wi-Fi or Ethernet](docs/network.md) · [Commands and builds](docs/distribution.md)
