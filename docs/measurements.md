# Reading a result

`Record → fill a chunk → send → read → wait → calculate → result`

A **chunk** is a group of samples. **Latest window** processes recent data, **Every chunk** processes each group in order, and **Receive only** skips calculation. Work time simulates a delay. Actual CPU use depends on your algorithm.

| Check | What it means |
|---|---|
| Send to read | Time from submission to the receiver reading the data, including LSL buffering. Requires a send timestamp. |
| Record to read | Sample age when read. Includes any wait before sending. |
| Record to result | Sample age when processing finishes. A window uses its newest sample. |
| Skipped update | A calculation was missed. The samples may still have arrived. |
| Drift | Timing error that builds up when the rate differs from the expected rate. A 1,000 ppm error gains or loses about 1 ms per second. |
| Jitter | Variation in the time between samples. |
| Synchronization | Time difference for the same event across devices. Live tests need repeated common pulses. |

## Pass limits

- **15 / 25 ms** checks read and result times at p95. Sort the times and take the 95% mark. Some delays can be longer. The chart shows the worst score across signals and repeats.
- **250 / 500 ms** checks the largest absolute time difference for the newest sample in each read and for each completed result. Both limits are editable. Missing data and skipped updates still matter.

## Retry

A retry records again with faster, nonblocking reads. Depending on the problem, it can also try larger processing chunks, LSL timestamp smoothing in simulation or reconnection to a live sender with a stable ID.

Compare **Baseline** with **Retry**. A negative time change means less delay. Missing samples cannot be recovered. Check sensor timestamps before attributing drift to hardware. Repeat close calls for longer on the intended network.
