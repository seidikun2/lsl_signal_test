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

## Timing

| Setting | Default | What changes |
|---|---|---|
| Processing time | 1 ms | Simulated work per signal per update. Enter `1 5 10` to test three loads. |
| Flag pauses over | 50 ms | Flag a longer pause on any signal. Raising the limit leaves delivery unchanged. |

The default updates a one-second window every 50 ms. **Timing and quality** allows 250 ms to reach the app and 500 ms to finish feedback. Brief delays are counted. [See how repeated delays are graded](docs/measurements.md#when-does-a-delay-fail).

For a live signal, choose **Measure for 3 s** to see how much arrives together and estimate delivery time. The preview saves nothing.

## Results

**View report** compares normal operation with a fresh recording after changes. Check the percentage of results ready within one update. [Example PDF](examples/feedback.pdf) · [Test the same 100 ms read wait](examples/feedback.json).

Under **Reports**, select tests and choose **One-page summary → Print / Save PDF**.

[![Simulated test at 500 Hz. Work up to 23 ms passed, 24 ms passed on retry and 25 ms failed.](examples/results.png)](examples/results.pdf)

[Repeat this example](examples/work-time.json) via **Settings → Import JSON**. Your limits may differ.

Use **Quit** to stop the app. External senders keep running.

[Samples, timing and controls](docs/measurements.md) · [Test Wi-Fi or Ethernet](docs/network.md) · [Commands and builds](docs/distribution.md)
