# Picking a wait limit

Choose the longest pause your application can tolerate. An update every 50 ms gives 20 updates per second. A 200 ms pause spans four updates. Shorter waits leave more room for calculation and display.

| Using 500 Hz, 25 samples per send, 5 ms processing | Best case |
|---|---|
| Time between full sends | 25 ÷ 500 = 50 ms |
| Waiting to fill a group | (25 − 1) ÷ 500 = 48 ms |
| First sample to feedback | At least 48 + 5 = 53 ms |
| Last sample to feedback | At least 5 ms |

Smaller groups reduce waiting and increase the number of calls. Repeat with **Receive only** to isolate processing. For a live source, the sender controls grouping.

## Checks

- **Longest wait** measures time without new data at the app, including the start and end. One read may combine sends. A delay shared by every group can leave gaps unchanged.
- **Skipped update** means a missed calculation. **Drift** means the sampling clock gains or loses time. **Synchronization** compares the same event across devices.
- **Other checks** lets you enforce separate limits on delivery and feedback. Older profiles keep their original limits. A sliding window measures feedback from its last sample. **p95** is the 95% mark after sorting delays.

A retry records again. It cannot replace lost samples. See the report for the exact changes and LSL examples.
