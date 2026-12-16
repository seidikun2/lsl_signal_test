# Measurement guide

## What the baseline can establish

LSL transports timestamped samples on independent streams. It does not discipline a sensor oscillator or force different sampling rates onto one shared grid. A pair of timestamps can agree even if the device driver introduced different delays before stamping the data.

Keep five questions separate.

| Question | Measurement | Evidence needed |
| --- | --- | --- |
| Is the source rate correct? | Fitted sampling rate, signed ppm, end and peak accumulated drift | Continuous acquisition timestamps in the source clock and a sample sequence |
| Is delivery keeping up? | Read delay, sample age, longest delivery gap, received count | Time of each read and a reference in the same time domain |
| Can the application keep up? | Wait change, unfinished samples, skipped updates and result age | Independent read, processing start and finish times |
| Is the payload intact? | Missing indices, order, changed samples, maximum absolute error | Known values and sample indices |
| Do different sources agree on time? | Simulated phase error or repeated shared pulse skew | Overlapping acquisition windows or an independent common event |

**Baseline rule.** During measurement, do not smooth timestamps, introduce pacing pauses, flush backlogs or drop data to improve a result. In live mode the receiver discards the pre-test queue once after connection and clock setup. Capture begins after this step.

### Rate and drift

Fit source time against sample index with an intercept, using at least three ordered samples. The fitted frequency is the reciprocal of the fitted period. Jobs with fractional frequencies keep the native sample grid. With nominal rate F and elapsed acquisition time t, the reported quantities are

- **Rate error in ppm** = 1,000,000 × (fitted rate / F − 1). Positive means faster sampling.
- **Accumulated drift in ms** = 1,000 × (index / F − t). Positive means the source is ahead. Report the signed end value and the largest absolute excursion.
- **Jitter in ms** = p95 of absolute deviations of consecutive timestamp intervals from the fitted period, excluding known missing-index intervals.

The simulated index is carried with every sample. For live streams, the position in received order substitutes for a counter. A source gap above 1.5 nominal periods makes the live estimate inconclusive. Equal or reversed timestamps are failures. If the driver synthesizes nominal timestamps, the fitted rate can look ideal despite hardware drift. A calibrated reference or device counter is needed to investigate that case.

### Connection, age and integrity

LSL producers can start before consumers. An inlet opens a data connection, and simulated outlets wait for consumers before releasing the first sample. Simulation captures an exact sequence from zero. Live mode measures a finite window, with no claim about earlier samples. The receiver checks the exact name, optional source ID, advertised channel count and nominal rate. Duplicate matches are rejected. The app attempts discovery three times and disables automatic recovery during each baseline trial to avoid silently joining discontinuous recordings. If a stream disappears, a loss error, silence or missing data may be observed depending on timing. Restart the source, rescan, and run a new trial.

Local simulation uses one clock for scheduled sample acquisition, submission of each chunk and completion of each read. By default each sender publishes about 4 ms of data per chunk, with at least one sample and explicit per-sample timestamps. The payload rate shown is channels × nominal Hz. The simulation also sends an index and submission timestamp per sample in double precision. Packet overhead and diagnostics are excluded from the displayed payload.

- **Transport** covers submission through completion of the receiver read. It includes local scheduling, buffers and library work. It is not a wire-only measurement.
- **Age** starts at scheduled acquisition in simulation or at the clock-corrected source timestamp for a live stream. It includes waiting to fill a chunk. A late producer can increase age without an increase in transport delay.
- **Clock mapping** uses the LSL offset at setup and refreshes the estimate during live acquisition. The app adds that offset once. Source drift is fitted in the original timestamp domain. A negative live age below −0.5 ms makes timing uncertain.
- **Integrity** is exact in simulation only when every expected index arrives once in order and all channel values agree with the deterministic reference. The report plots a window of channel one. Checks cover every channel. Live mode has no transmitted reference, so exact loss and reconstruction remain unavailable.
- **Continuity** fails on an empty stream or a delivery gap above the larger of 250 ms and four nominal periods. Increasing a read or result target leaves this check intact. This check also includes the edges of the capture window.

The p95 is computed over samples within each stream. A p95 pass permits individual excursions. Enable **Fail if even one delay exceeds its limit** for a hard deadline. The report retains p95, maxima and exceedance counts under either rule. The first timed violation identifies an excursion of a criterion that failed the full trial. A rate fit over a whole trial has no single onset.

### Reading the timing verdict

The baseline is the complete first set of runs, before reconstruction. For each configuration, the chart takes the largest per-stream p95 across all repeats, or the largest peak under the peak rule. A single high repeat can set the height. The chart excludes skipped calculations. Each skipped step is counted and graded separately.

With **Use 250 / 500 ms** (`limits.freshness=true`), the read score is the largest absolute difference between the read time and the corrected final sample time in each nonempty group. The result score is the largest absolute difference between completion and the corresponding acquisition time. For a window this is the last sample used, for ordered chunks it is each completed row. The preset does not change processing, suppress raw timestamp warnings or enable smoothing. It does not simulate ongoing watchdog checks between reads or the downstream display. Transport and synthetic timestamp error retain their own p95 or peak rule.

In `metrics.csv`, `age_ms`, `newest_age_ms` and `result_ms` always hold signed p95 values. The `*_max_ms` columns hold signed maxima. The `*_checked_ms` columns give the actual scores for comparison with the limits. `*_over` counts individual violations under the selected rule. A dash or empty field means unavailable. `delta_*` is retry minus baseline for the same run number and stream. Summary differences subtract the two worst values for that setting, which may come from different repeats. A new recording can change for several reasons.

- `read_to_result_ms` is p95 of completion minus receiver read time for the same finished rows. It includes local waiting and work and uses only the receiver clock. Adding or subtracting separate percentiles generally gives the wrong answer.
- `late_at_read` counts completed results whose input was already older than the result limit at read time. Check sender batching, clock mapping and delivery before blaming the worker.
- `steps_in_same_read` counts additional scheduled windows that became due in one delivery. The latest-window consumer can process at most one of them. A larger skipped count suggests that other steps also elapsed before processing. Check worker load and scheduling. A read may combine multiple sender chunks.
- `repeats`, `regressions` and `gaps` in stream rows count identical stamps, backward stamps and long source intervals. A gap above 1.5 sample periods is evidence of irregular timing. A sequence counter is needed to distinguish loss from timestamp errors.

### Receiver and application workload

Set `push_samples` to 0 for automatic grouping or to a fixed number of rows. The last push can be shorter. `push_count` counts changes in the submission timestamp observed by the receiver. The estimated push rate divides that count by the trial duration. A 20 kHz source sending 80 rows per call and a 500 Hz source sending two both submit around 250 chunks/s. Signal values per second and LSL calls per second stress different resources.

The baseline receiver opens one raw inlet per stream, uses `recover=False` and a one-second inlet buffer for typical rates, then visits each inlet in sequence. `processing.pull_timeout_ms` controls `pull_chunk`. Zero polls and sleeps about 0.5 ms between sweeps when caught up. A positive timeout can hold rows until the buffer fills or the timeout expires. It can delay other inlets in a multi-stream run. `pull_max_samples` selects the row cap, or zero chooses an adaptive cap. Each nonempty read stamps every row with the same clock reading just after return.

| Quantity | Definition |
| --- | --- |
| Sender wait | Send stamp − acquisition time, including chunk assembly and scheduling |
| Transit | Read time − mapped send stamp, available on simulated sources and timed probes |
| Read age | Read time − mapped acquisition time, across all received samples |
| Newest age | Read age of just the final sample in each read, weighted by read |
| Wait | Processing start − read time, including time to assemble a block |
| Service | Processing finish − processing start |
| Result age | Processing finish − mapped acquisition time for each completed FIFO sample or latest window endpoint |
| Wait change | Median of last 10% of completed waits − median of first 10%, available for at least 10 observations |

For every mapped time use the original timestamp locally or add the current offset once for live data. The per-row components add up. Separate percentiles generally do not. Large wait change with stable transit and rate indicates an application backlog. Summing sample ages would count the same delay repeatedly.

A worker computes a per-channel mean and waits `delay_ms` per job. This models elapsed work without reproducing the CPU, driver, filesystem or classifier load. All sources share one worker. For FIFO the delay-only demand is the sum of input rates multiplied by delay in seconds and divided by `block_samples`. For windows, sum rate × delay in seconds ÷ step in rows over the sources. An estimate of 100% leaves no margin for work or scheduling overhead.

- **FIFO** with both window sizes zero and positive delay processes complete per-stream blocks in submission order, including a final partial block. A bounded queue holds 4,096 entries, each covering one or more blocks from a read. Rejected samples remain in the capture. The report counts rows pending at the scheduled stop and unfinished after an extra one-second drain. Any unfinished or rejected work fails. A zero delay with zero window disables the worker.
- **Latest window** starts once a complete window exists. With `window_ms` and `step_ms`, convert each duration to seconds, multiply by that source's nominal rate and round to the nearest whole row, with ties rounded up and a minimum of one row. The older `window_samples` and `block_samples` pair selects a fixed number of rows. Each job takes the newest available endpoint. The next due point follows the original sample schedule. Each job takes the newest rows available. If multiple updates were due, all but one count as skipped and fail the test. Smaller delays can still slow the cadence, so compare the median observed interval with the intended step. No completed window is inconclusive. An undrained job fails. Results over the limit are measured and flagged. The benchmark never controls an actuator or discards the raw signal.

**Measured retry.** The [guided comparison](reconstruction.md) documents the separate baseline and reconstruction captures, synthetic delay and gap injections, retry settings and CPU budget. In the jitter example only, both passes use the known simulated acquisition schedule for rate, age and drift. Timestamp error compares the reported LSL time to that schedule. In the link example, native transit ends at the local read. Modeled delivery includes the additional hold after the read.

**Optional corrections.** Keep an unmodified recording. Use `time_correction()` or `proc_clocksync` once. Test `proc_dejitter | proc_monotonize` with clock synchronization on a separate regular inlet and allow for settling. These options change timestamps and cannot repair the physical sampling rate. Use `samples_available()` to inspect backlog. Increasing `max_buflen` absorbs temporary stalls. `flush()` destroys queued data. For stable oscillator error, align using a counter and a time reference, then resample a separate copy. Pausing reads or deleting samples does not correct acquisition timing.

### Synchronization

In simulation, compare each source's nominal elapsed time with its own scheduled acquisition time. Subtract any configured lag of the second waveform from its phase. Interpolate these phase errors on up to 4,096 common times during the overlap. Report the largest simultaneous spread. Staggered starts remain intentional. Equal sample numbers on streams with different frequencies are unrelated.

In live mode, record the same repeated positive digital pulses on all devices and enter the one-based channel numbers. Use distinct, sufficiently wide pulses with a known sequence, visible after all devices are running. At least two rising edges must be visible in each stream. Only use this option on a dedicated clean digital channel. The detector uses the midpoint of the channel's observed range. Pairing is by order. Different counts or skew of at least half the shortest pulse interval are inconclusive. Identical counts alone cannot rule out a missing and a spurious pulse.

Each edge falls between a last low and first high sample. For each pulse, estimate skew from first high timestamps and compute lower and upper bounds from the brackets of distinct channels. Pass only if the upper bound stays inside the limit. Fail if a lower bound exceeds it. Otherwise report an inconclusive result. These bounds cover sampling resolution only. They exclude LSL clock-offset uncertainty, propagation differences, sensor filtering and trigger circuitry delay.

At 50 Hz a sample is 20 ms wide. An apparent zero skew cannot establish a 5 ms requirement using those samples alone. There is no universal 5 ms crossover between LSL and hardware. Set a timing budget for the application, include uncertainty, and validate it with a common reference.

### Stress testing and corrections

1. Set the limits before measuring. Run a low-load baseline and a known drift injection. A +550 ppm source advances by about 5.5 ms over 10 s.
2. Sweep channels and rates independently. Use multiple repeats, then test below, at and above a candidate boundary under representative background work. Include an extended run when memory allows. Compare the same profiles on an idle host and a loaded host.
3. Check all repeats. A higher passing load can coexist with a lower failed load. Report the tested combinations and their conditions. Do not infer a guaranteed capacity or generalize a same-host test to a network.
4. Repeat on two hosts over Ethernet and Wi-Fi, then use the target sensors. Compare age, gaps, reconstruction where available, and shared pulse timing. Document the network, sensor firmware, machine and workload outside any public report.
5. For growing age, isolate queue growth, batch size, consumer work and CPU contention. A small chunk reduces waiting but can increase overhead. Ethernet may reduce network variability. It does not synchronize sensor oscillators.
6. For stable rate error, check hardware clocks and driver timestamps. Map clocks once using explicit LSL correction or automatic clock synchronization. Evaluate LSL de-jittering on a separate copy of a regular stream, documenting its effect. For a common analysis grid, fit time mappings and use appropriate filtering before downsampling. Preserve the unmodified reference. If the measured uncertainty still exceeds the budget, validate a shared sample clock or wired trigger.

### Resource envelope

Use 1–32 numeric streams, 1–2,048 channels each, 0.1–100,000 Hz, 1–3,600 seconds per source, and 1–50 repeats. The sweep accepts up to 64 values per axis, 256 trials and 320 stream results per report. Configured start offsets are 0–600 s and drift injection is bounded at ±50,000 ppm. A trial is limited to 2.5 million samples summed over sources, a 300 MB capture estimate and a separate native-buffer budget. Native queues, analysis and display add memory beyond this estimate. Rejected configurations are untested. The program does not interpret resource guards as LSL throughput limits.

### Technical references

- [LSL time synchronization](https://labstreaminglayer.readthedocs.io/info/time_synchronization.html)
- [LSL stream inlet API](https://labstreaminglayer.readthedocs.io/projects/liblsl/ref/inlet.html)
- [LSL stream outlet API](https://labstreaminglayer.readthedocs.io/projects/liblsl/ref/outlet.html)
- [LSL network configuration](https://labstreaminglayer.readthedocs.io/info/network-connectivity.html)
