# Sending, reading and processing

**One sample** contains all channels at one instant. At 500 Hz, samples are 2 ms apart.

| With 25 samples sent together | Recorded | Wait for the group | Earliest feedback with 5 ms of work |
|---|---:|---:|---:|
| Oldest sample (#1) | 0 ms | 48 ms | 53 ms after recording |
| Latest sample (#25) | 48 ms | 0 ms | 5 ms after recording |

There are 24 intervals between these samples. Groups leave every 50 ms. Delivery and the next calculation can add time.

## Window, sender and receiver settings

| Control | Effect |
|---|---|
| Sender group size | Auto aims for a send every 4 ms in simulation, giving 2 samples at 500 Hz and 4 at 1,000 Hz. Enter 1 to send individually. Live devices control their own sends. |
| Limit per read | Leave blank for Auto. If 25 samples are ready and the limit is 10, LSL returns 10 and keeps 15 for later. |
| Wait for more data | Keep 0 ms for immediate reads. A positive value lets LSL wait until the limit is reached or time runs out. |
| Window | How much history one calculation uses. At 500 Hz a second holds 500 samples, regardless of group size. |

**Live LSL → Measure for 3 s** shows typical reads before processing. One read may split or combine sends. Recording-to-app estimates use device timestamps adjusted to the receiver clock. Isolating send-to-app time requires a separate send timestamp.

**Flag pauses over** only sets an alert. At 20 updates/s, 50 ms spans one update and 200 ms spans four. Choose the longest interruption your app can tolerate.

[How pylsl reads data](https://github.com/labstreaminglayer/pylsl/blob/main/src/pylsl/inlet.py#L339-L369)
