# LSL Bench

Test whether LSL signals arrive together and your application can keep up.

## Start

| From the project folder | Linux / macOS | Windows |
|---|---|---|
| Clone with Python 3.12 | `sh start.sh` | `.\start.cmd` |
| [Downloaded build](https://github.com/seidikun2/lsl_signal_test/actions/workflows/build.yml), extracted | `./LSL-Bench` | `.\LSL-Bench.exe` |

The browser opens locally. Choose a test and press **Start test**.

| Test | What to set |
|---|---|
| Synchronization | Start with EEG, IMU, 10 EMGs and a sensor. Edit or add simulated senders. |
| Stress test | Enter channels, rates in Hz and processing times in ms. Use spaces to compare values. |
| Live LSL | Start your devices and **Scan network**. For alignment, record a shared pulse on each device. |

Local simulations stay on this computer. [Use two computers to test Wi-Fi or Ethernet](docs/network.md).

## Timing

**Processing** simulates 1 ms of work per signal, using the last second of data every 50 ms.

**Tolerances** sets the allowed gap between deliveries (50 ms), time to reach the app (250 ms), time to finish feedback (500 ms) and signal alignment (5 ms). [How to choose limits](docs/measurements.md)

## Results

**View report** compares original settings with a new recording after corrections. Tolerances stay the same. [Example PDF](examples/feedback.pdf) · [Test settings](examples/feedback.json)

[![Processing time at 500 Hz. Results by setting before and after receiver changes.](examples/results.png)](examples/results.pdf)

**Settings → Import JSON** loads [this range](examples/work-time.json). **Reports → One-page summary** combines tests for printing.

**Quit** closes the app. External senders keep running. [Commands and builds](docs/distribution.md)
