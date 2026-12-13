"""Small independent experiments available from the UI and command line."""
from settings import read_config, validate


LESSONS = {
    "window": ("Process a sliding window",
               "Use the latest second of EEG. Run again when the next chunk arrives."),
    "capacity": ("Can the consumer keep up?",
                 "Try small chunks, then group more rows if the processing queue grows."),
    "load": ("How much data can I send?",
             "Sweep channels and sampling rates with processing off. Compare values per second with pushes per second."),
    "read": ("Does the read hold samples?",
             "A blocking pull can collect 100 ms of data. Compare all samples with the newest row. Repeat using nonblocking LSL reads."),
    "link": ("Is delivery too late?",
             "A simulated link holds each read for 12 ms after LSL. Compare actual local transit with the modeled path. Faster reads cannot erase a fixed delay."),
    "jitter": ("Can I smooth noisy timestamps?",
               "Keep acquisition regular and alternate timestamp errors by 0.35 periods. Test LSL smoothing against the known schedule, including startup."),
    "drift": ("Does the source clock drift?",
              "A +1,000 ppm oscillator gains about 1 ms every second. Changing the receiver cannot retune it."),
    "skew": ("Do two streams agree?",
             "Delay the second signal by 12 ms. Its oscillator still runs on time. Compare signal lag with the planned staggered start."),
    "gap": ("Can missing data come back?",
            "Remove 80 ms of rows midway through delivery. The receiver can continue after the hole. Check the original indices before trusting the waveform."),
    "online": ("Does feedback miss updates?",
               "A 120 ms job cannot sustain 50 ms steps. The latest-window consumer keeps receiving. Count the skipped updates separately."),
}


def lesson(key):
    cfg = read_config()
    cfg.update(label=LESSONS[key][0], test="stress", mode="simulated", duration=3, repeats=2,
               senders=[dict(name="EEG", kind="EEG", channels=64, rate=500)],
               sweep=dict(channels=[64], rates=[500]), simulation={}, processing={},
               recovery=dict(enabled=True), push_samples=0, strict_timing=False)
    if key == "window":
        cfg.update(processing=dict(delay_ms=10, window_ms=1000, step_ms=50))
    elif key == "capacity":
        cfg["sweep"]["rates"] = [100, 500, 2000]
        cfg["processing"] = dict(delay_ms=15, block_samples=5)
        cfg["recovery"]["batch_samples"] = 20
        cfg["limits"]["result_ms"] = 65
    elif key == "load":
        cfg["sweep"] = dict(channels=[32, 64, 128], rates=[500, 2000, 20000])
    elif key == "read":
        cfg["processing"] = dict(pull_timeout_ms=100, pull_max_samples=1024)
    elif key == "link":
        cfg["simulation"] = dict(link_ms=12)
    elif key == "jitter":
        cfg["simulation"] = dict(jitter_periods=.35)
    elif key == "drift":
        cfg["sweep"]["ppm"] = 1000
        cfg["duration"] = 4
    elif key == "skew":
        cfg.update(test="sync", simulation=dict(skew_ms=12))
        cfg["senders"].append(dict(name="IMU", kind="IMU", channels=6, rate=128, offset_s=.25))
    elif key == "gap":
        cfg["simulation"] = dict(gap_ms=80)
    elif key == "online":
        cfg.update(processing=dict(delay_ms=120, window_ms=1000, step_ms=50))
        cfg["limits"]["result_ms"] = 500
    return validate(cfg)
