# Guided simulations

Choose a question under **More settings → Simulate a problem**, click **Load example**, then **Start test**. Leave **Try a fix automatically if a test fails** checked to measure a second pass. With live sources, keep them transmitting through both passes.

## Start with a window

Choose **Update the latest window**. A 500 Hz stream delivers 500 samples per channel in one second. Every 25 new samples, the worker takes the latest 500 and runs one job. The schedule stays anchored to the first full window. If two updates become due while the worker is busy, the worker takes the newest window and counts the skipped update.

| Control | What to enter |
| --- | --- |
| Window (seconds) | How far the algorithm looks back. Try 1. |
| Update every (ms) | How much fresh data is needed for an update. Try 50. |
| Time per update (ms) | How long one algorithm call usually takes. Try 10, then 120. |

The window can span many LSL pushes and reads. The worker computes a mean on real received rows and waits for the specified elapsed time. All sources share one worker. This measures timing pressure. A CPU-intensive algorithm, disk writes and driver contention need their own validation.

Choose **Process every chunk in order** when every block must finish. Choose **Receive only** to measure delivery independently. Leave transport settings under **More settings** unchanged for the first run.

## Compare delivery before and after a retry

**Edit targets** changes the pass criteria. With the standard 15 / 25 ms settings, the read check covers every sample and the result check starts at the end of the window. **Use 250 / 500 ms** checks absolute peaks at the last sample of each read and at each completed result. A larger limit allows older data. The work, update step and integrity checks stay the same.

The comparison uses the worst delay statistic across repeats. Expand the measurements for the change in each run. **Send to read** requires a send timestamp. **Record to read** also includes device buffering. **Read to result** uses only the receiver clock. If device timestamps go backward, verify them with a counter before interpreting end-to-end timing. Smaller sender chunks can reduce skipped updates when one read already spans several steps.

## Read the map

- **Passed** means every baseline repeat passed.
- **Passed after changes** means the baseline failed and every repeat passed with the reported changes.
- **Failed** means the last tested configuration missed a requirement. With retries off, only the baseline was measured.
- **Not verified** means that the evidence is incomplete. Check the connection, trial duration and reference signals.

Each map compares the tested rates and channel counts at one processing time. A bar chart shows a sweep of one variable against its target. The **First run** and **Retry** columns use the worst repeat for each measurement. The timing diagram explains the words used in the report. Expand **What we tested and how we tried to fix it** to compare recordings and plot signals. The code examples are in a separate section.

Try `20:25:1` in **Time per update** to test six costs at 1 ms intervals. For JSON, use `sweep.processing_ms` for a list of costs or `processing.delay_ms` for one value. A list takes precedence. The same cost applies to each sender on that run. Repeats and retries preserve the selected cost. A range is a set of separate tests. It does not randomly vary the cost within a run.

The first failure only narrows the region to investigate. Repeat borderline tests longer. If a higher value passes after a lower failure, repeat the whole region before choosing an operating point. A retry that barely passes can reflect normal scheduling variation.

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
