# Guided simulations

Choose a question under **Guided simulation**, click **Load example**, then **Start test**. Leave **Automatically retry failed settings** checked to measure a second pass. With live sources, keep them transmitting through both passes.

## Start with a window

Choose **Process a sliding window**. A 500 Hz stream delivers 500 samples per channel in one second. Every 25 new samples, the worker takes the latest 500 and runs one job. This is a minimum step. The arrival of several samples together can shift the actual update.

| Control | What to enter |
| --- | --- |
| Window (seconds) | How far the algorithm looks back. Try 1. |
| New chunk every (ms) | How much fresh data is needed for an update. Try 50. |
| Time per update (ms) | How long one algorithm call usually takes. Try 10, then 120. |

The window can span many LSL pushes and reads. The worker computes a mean on real received rows and waits for the specified elapsed time. All sources share one worker. This measures timing pressure. A CPU-intensive algorithm, disk writes and driver contention need their own validation.

Choose **Process every chunk in order** when every block must finish. Choose **Receive only** to measure delivery independently. Leave transport settings under **Advanced settings** unchanged for the first run.

## Read the map

- **Direct** means every baseline repeat passed.
- **Recovered** means the baseline failed and every repeat passed with the reported changes.
- **Outside** means the last tested configuration missed a requirement. With retries off, only the baseline was measured.
- **Review** means that the evidence is incomplete. Check the connection, trial duration and reference signals.

The two bars show the same measurement before and after the change. The dotted marker is its limit. Each pair has its own scale. Select **Measurements and limits** in the summary to look up numbers. In a detailed report, expand **Measurements, comparison and signal plots** to inspect a trial, the methods and workload. Use peak deadlines where one late result matters.

## Choose a question

| Example | What changes | What to try |
| --- | --- | --- |
| `window` | Latest second, updated after 50 ms of new data | Verify update cadence and the age of the newest sample at completion. |
| `online` | A 120 ms job with the same step | Shorten the job or increase the step. Missed updates fail even if the latest output is fresh. |
| `capacity` | A fixed 15 ms per job, initially five rows at a time | Compare all-row delay with groups of 20 on retry. Larger chunks also take longer to fill. |
| `load` | Channel count and rate, reception only | Repeat on the intended machines and network with the actual application running. |
| `read` | A read can wait up to 100 ms | Try nonblocking reads. The newest sample can hide the wait of earlier rows. |
| `link` | An extra 12 ms after the local LSL read | Compare native and modeled transit. Measure the physical link using timed senders. |
| `jitter` | Alternating timestamp noise on a regular source | Check LSL smoothing against the known schedule. Look at startup peaks. |
| `drift` | A faster source clock | Validate its counter and clock. Resample a separate copy if needed. |
| `skew` | A fixed lag on the second waveform | Test repeated common pulses or a wired trigger when sampling resolution permits. |
| `gap` | An 80 ms hole after local reception | Mark missing rows, keep reading and restart analysis with a complete clean window. |

## What reconstruction can do

All baseline trials finish first. A failed setting gets a fresh capture for every repeat, including repeats that passed initially. The sender rates, simulation fault, run length and limits stay fixed. A live retry observes a later interval. It cannot replace missing history. Retain the original recording separately.

1. Retry with `pull_chunk(timeout=0)` and an adaptive row cap. Check `samples_available()` before sleeping. Poll every 0.2 ms when idle instead of 0.5 ms. This can use more CPU.
2. For the regular synthetic timestamp-noise test, use `proc_dejitter | proc_monotonize` on the new inlet. Check the corrected times against the independent acquisition schedule. Source drift is still graded. This smoothing is never applied to live data by the bench.
3. For live streams with stable source IDs, enable `StreamInlet(recover=True)` on retry. Refresh `time_correction()` and apply the offset once to each time. Reconnection cannot guarantee continuity. The bench flushes setup data only.
4. Only for a slow FIFO with an explicitly larger retry block, change application batching. This assumes fixed cost per job. It never changes sliding-window duration, step or simulated work per update. A successful combined retry establishes the result of that combination.

The optional CPU limit applies to both passes. CPU is acquisition-process CPU time divided by capture wall time, including local senders and concurrent processing. One full core is 100%. Setup, drain and offline analysis are excluded. Compare CPU, drain time, unfinished work, skipped updates and result age before deploying.

Results apply to the measured settings. Repeat boundary points for longer under representative load. For two hosts, follow [the network test](network.md). When repeated measurements exceed the budget, validate alternatives such as a dedicated wired link, shared acquisition clock or hardware trigger against the same criteria.
