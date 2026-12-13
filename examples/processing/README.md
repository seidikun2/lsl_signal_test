# Delivery and processing at 64 channels

[One-page PDF](summary.pdf) · [Offline summary](summary.html) · [Interactive reports and CSV files](reports.zip)

**22 trials · 12 passed · 10 failed.** Every synthetic payload was reconstructed exactly, including the trials that missed timing limits. The failures include deliberate overload and injected clock error. These are short local measurements on one shared Linux x86-64 host with pylsl 1.18.6 and liblsl 1.18. They establish neither a Wi-Fi capacity nor a device specification.

## What was measured

Two trials per setting, 6 s each except for the 8 s drift check. Each source sent 64 signal values plus an index and submission timestamp per sample. Local senders waited for the inlet. Each data row was compared against its reference before grading the recording. The receiver preserved raw timestamps and never dropped rows to catch up.

The table reports the larger p95 across repeats in ms, using all received rows for transit and read age. **Newest** uses only the last row in each nonempty read. **Result** covers completed work. The acceptance budgets were 5 ms transit, 15 ms read age, 25 ms FIFO result age, 500 ms online result age, ±100 ppm rate error and 2 ms accumulated drift. They are illustrative bench settings. Online trials additionally fail on any skipped whole step. Each test compares a different part of the application.

| Profile | Hz | Transit | Read age | Newest | Result | Passed | Main finding |
|---|---:|---:|---:|---:|---:|---:|---|
| [Auto](auto.json) | 500 | 0.623 | 2.671 | 0.706 | — | 2/2 | 2 samples per push |
| [Auto](auto.json) | 20,000 | 0.863 | 4.402 | 0.991 | — | 2/2 | 80 per push, same 250 pushes/s |
| [Single row](individual.json) | 500 | 0.619 | 0.705 | 0.697 | — | 2/2 | 500 pushes/s |
| [Single row](individual.json) | 20,000 | 2.164 | 4.066 | 0.670 | — | 2/2 | Peak transit reached 12.814 ms |
| [Recorder](recorder.json) | 500 | **95.149** | **96.418** | 3.948 | — | 0/2 | 100 ms timeout, 50 rows per read at the median |
| [Online](online.json) | 500 | **19.177** | **20.331** | 4.000 | 14.209 | 0/2 | 20 ms timeout, 83 updates per trial |
| [Online polling](polling.json) | 500 | 0.646 | 2.658 | 0.737 | 10.993 | 2/2 | Zero timeout, 97 updates per trial |
| [Overrun](overrun.json) | 500 | **19.347** | **20.442** | 4.006 | 141.774 | 0/2 | 41 skipped steps in each trial |
| [Slow FIFO](slow.json) | 500 | 0.634 | 2.665 | 0.733 | **2,383.432** | 0/2 | 749 and 740 samples unfinished |
| [Batched FIFO](batched.json) | 500 | 0.731 | 2.748 | 0.830 | 13.605 | 2/2 | Every sample processed |
| [Clock check](drift.json) | 500 | 0.658 | 2.669 | 0.748 | — | 0/2 | Injected +500 ppm produced **3.999 ms** drift |

An earlier exploratory run of the single-row profile failed one of its two 20 kHz trials. Transit p95 reached 7.930 ms and its peak reached 43.193 ms. See [the earlier CSV](exploratory-individual.csv), excluded from the fixed nine-profile campaign above. Even the passing 20 kHz single-row repeats above had 407 and 2,302 rows over the 5 ms transit budget. Check peak deadlines and test longer before relying on an operating point.

## What to check first

1. **Read policy.** The recorder profile models `pull_chunk(timeout=0.1, max_samples=1024)`. Transit ends at the application read and includes blocking inside that call. Older rows waited much longer than the newest row on a shared clock. A comparison with nonblocking polling isolates the effect of this policy on this host. It cannot attribute a field issue to a physical network.
2. **Update cadence.** Online trials used 500-sample windows with a 25-sample minimum step, a 1,000-row cap and 10 ms or 120 ms of simulated work. At 500 Hz the target is one update every 50 ms. With 10 ms of work, median output intervals were about 60.4 ms with the 20 ms pull timeout and 52.0 ms with zero timeout. A fresh result can still arrive too infrequently. A completed step uses the latest available window.
3. **Backlog.** FIFO work took 3 ms per job against a 2 ms input period. The last tenth of measured waits exceeded the first tenth by about 2.24–2.25 s with zero source drift. Processing five rows per job cleared the backlog within budget at p95. Inspect individual peaks for hard deadlines.
4. **Source clock.** The +500 ppm check crossed 2 ms drift around 4.002 s. Repeated delays should never be summed as oscillator drift. Check hardware time against an independent reference before correcting rate or resampling.

## Repeat the test

Choose **Settings → Import JSON** in LSL Bench. Start with `auto.json`. Save each run, then use **Reports → One-page summary** to compare. For headless operation from the repository root, use a fresh output directory for each run.

```sh
sh start.sh --run --config examples/processing/recorder.json --out results/recorder
sh start.sh --run --config examples/processing/online.json --out results/online
sh start.sh --run --config examples/processing/polling.json --out results/polling
sh start.sh --summary results/recorder results/online results/polling --out results/comparison
```

An expected failure returns exit code 1. Open `report.html` inside a run to see the basic LSL script, parameters, plots, diagnostics and correction options. The archive contains only simulated measurements. The worker models elapsed processing using a channel mean and a timed wait. It does not run a particular classifier, save device files, render stimuli or reproduce CPU contention.

For a real deployment, test an idle and loaded receiver, then repeat with [two computers](../../docs/network.md) under the actual network conditions. Match the application’s pull policy and record its observed processing costs. On external sensors without send stamps, compare read age, pauses, timestamps and processing. Verify physical alignment with a repeated shared event. See [measurement definitions](../../docs/measurements.md).
