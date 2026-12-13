# Guided test results

[One-page PDF](summary.pdf) · [Offline summary](summary.html) · [Download all reports](reports.zip) · [Repeat a test](../../docs/reconstruction.md)

Open the PDF for the visual decision. For the measurements, extract the ZIP, open `summary.html` and expand **All measurements and trends by setting**. Each question has its own folder with the detailed interactive report, CSV and exact settings. Import a `config.json` in the app to repeat that experiment.

## Where does the first failure occur?

[Processing time sweep](processing-time.pdf) · [Two processing times across rates and channels](ranges.pdf) · [Default stress test](stress.pdf) · [Default synchronization test](synchronization.pdf)

At 64 channels and 500 Hz, two four-second trials per setting used a 1 s history, 50 ms steps and a 25 ms target from the newest sample to the result. The first run passed through 23 ms of simulated work. At 24 ms, one of two trials exceeded the target by 0.003 ms at the 95th percentile. Both retries passed with more frequent reads. At 25 ms and higher, results remained late. The margin at 24 ms is very small. Repeat under representative load before choosing that setting. The sweep is included in the ZIP under `focus`.

The separate `grid` example compares 32 and 64 channels across 250, 500 and 1,000 Hz at two processing costs. The `stress` and `default` folders contain the two original presets.

## Ten individual diagnostic examples

These are short same-host runs with real LSL outlets and synthetic signals. There were 40 baseline trials across 20 settings and 18 new captures for the nine failing settings. All acquisition processes closed cleanly. The faults are deliberate. The decision uses the worst repeat of each 95th-percentile delay. Hard deadlines require the separate peak option.

| Workload | What happened | What to take away |
| --- | --- | --- |
| Latest window, 64 channels at 500 Hz | A one-second window with a 50 ms step and 10 ms of work passed. With 120 ms of work, updates were skipped. | Check cadence as well as result age. |
| Process every chunk, 64 channels | 100 Hz passed. At 500 Hz, increasing five rows to 20 with nonblocking reads met the 65 ms deadline. At 2,000 Hz, the queue still grew. | This applies to 15 ms of fixed work per job. Check how cost scales in your application. |
| Receive only | All nine unmodified channel and rate combinations passed. A blocking read and a separate timestamp-noise test improved on retry. | Fast local reads can coexist with slow feedback. Inspect startup peaks before enabling smoothing. |
| Added delay, clock error, fixed signal lag or removed data | The tested changes did not restore those requirements. | Check the physical link, time reference or continuity as indicated on the sheet. |

The modeled link and gap are applied after the local LSL read. The measurements do not establish Wi-Fi capacity or the timing accuracy of any device. No rates between measured points were inferred.
