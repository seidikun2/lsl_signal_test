# Example campaign

For the 64-channel experiments on blocking reads, latency, FIFO delays and online windows, see [delivery and processing](processing/README.md).

[One-page PDF](test-summary.pdf) · [Offline summary](test-summary.html)

The summary contains five measurement runs on one Linux x86-64 cloud host with a two-CPU quota. It excludes software regression tests and packaging checks. The host was shared during the sweep and the first repeat. The final repeat ran without the other bench jobs. Descriptive labels were added after collection to distinguish conditions. All measured samples, limits, timestamps and decisions were retained.

| Run | Profile | Decision |
| --- | --- | --- |
| Simulated baseline | [Default configuration](../config.json) | All 13 streams reconstructed exactly. Across streams, the highest transport p95 was 1.18 ms. A 35.421 ms peak shows why a p95 rule is insufficient for hard deadlines. |
| Load sweep | [Stress profile](stress.json) | 23 of 24 trials passed. At 128 channels and 9,000 Hz one trial reached 17.93 ms age p95 against a 15 ms budget. |
| Repeat under concurrent load | [Repeat profile](repeat.json) | 5 of 6 passed. At 1,024 channels and 9,000 Hz one trial reached 151.313 ms age p95 and 18.136 ms transport p95. |
| Repeat without the other bench jobs | [Repeat profile](repeat.json) | 6 of 6 passed. The highest tested load was 9,216,000 signal values per second for four seconds per repeat. |
| Drift detector check | [Injected drift](known-drift.json) | The expected failure was detected. EEG had +550 ppm and the sensor had −150 ppm. Peak phase spread reached 6.85 ms against a 5 ms limit. |

Of the 38 trials, 35 met their limits, two exceeded delivery budgets and one intentionally tested the drift alarms. No transmitted sample was missing in these trials. The two delivery failures coincided with background work. This comparison alone cannot establish cause or a stable maximum capacity.

To repeat, import a profile under **Settings**. Change its name to describe the actual conditions. Start with the default profile if the higher load in the examples exceeds available memory. The example runs are short screening measurements. Before a deployment decision, test representative durations and background load on the target computers, actual network and sensors.
