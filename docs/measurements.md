# Choosing your timing

**Update every** sets the interval between results. At 50 ms you request 20 results a second. **Processing time** simulates one calculation on one signal. All signals share one processing loop.

## Tolerances

Choose limits your application can tolerate. Raising a limit changes the verdict only.

| Limit | What to allow |
|---|---|
| Gap between deliveries | How long each signal can go without new data. A 200 ms gap spans four 50 ms updates. |
| Recording to app | Time from the last measurement in each delivery until the app receives it. This includes device buffering. |
| Recording to feedback | Time from the end of the signal window to the result. A 70 ms result meets a 500 ms limit but misses a 50 ms cycle. |
| Signal alignment | The acceptable time difference for the same event across devices. |

## When does a delay fail?

By default, 3 seconds in a row or over 5% late (at least three observations) fails a check. A good observation ends the sequence. A delay still in progress at the end needs review. **More tolerances → Continuous delay** accepts 0 for immediate failure.

A missed calculation means a scheduled result was never computed. The signal may still be intact. Drift, lost data and alignment are checked separately.

## Estimating processing time

For a 50 ms update and a 500 ms feedback limit, the tighter interval is 50 ms. If up to 8 ms passed before processing, aim below 42 ms. The estimate also accounts for sharing one processing loop across signals. Verify it by testing a range.

## Sending data

One sample contains all channels at one instant. At 1,000 Hz the simulator sends four samples together about every 4 ms. The first waits 3 ms. The one-second processing window still uses 1,000 samples.

**Advanced settings → LSL delivery** controls grouping and receiver waits. Keep automatic sizes and zero wait unless testing a specific device. [How LSL reads data](https://github.com/labstreaminglayer/pylsl/blob/main/src/pylsl/inlet.py#L339-L369)

**Live LSL → Measure for 3 s** estimates typical delivery times using device timestamps. Measuring from the instant of sending requires a separate send timestamp.
