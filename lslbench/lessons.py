"""Small independent experiments available from the UI and command line."""
from lslbench.settings import read_config, validate


LESSONS = {
    "window": ("Process a sliding window",
               "Analyze the last second of EEG every 50 ms."),
    "capacity": ("Can the consumer keep up?",
                 "Try larger groups of samples if work starts to pile up."),
    "load": ("How much data can I send?",
             "Vary channels and rates with processing off."),
    "read": ("Does the read hold samples?",
             "Wait up to 100 ms for more samples, then try reading immediately."),
    "link": ("Is delivery too late?",
             "Add 12 ms to delivery and compare with the measured local delay."),
    "jitter": ("Can I smooth noisy timestamps?",
               "Add timing noise and test whether LSL smoothing restores the original times."),
    "drift": ("Does the source clock drift?",
              "Make the source clock gain about 1 ms every second."),
    "skew": ("Do two streams agree?",
             "Delay only the second signal by 12 ms without changing its rate."),
    "gap": ("Can missing data come back?",
            "Remove 80 ms of data and check which samples are missing."),
    "online": ("Does feedback miss updates?",
               "Spend 120 ms on a result due every 50 ms. Count the missed updates."),
}


def lesson(key):
    cfg = read_config()
    cfg.update(label=LESSONS[key][0], test="stress", mode="simulated", duration=3, repeats=2,
               senders=[dict(name="EEG", kind="EEG", channels=64, rate=500)],
               sweep=dict(channels=[64], rates=[500]), simulation={}, processing={},
               recovery=dict(enabled=True), push_samples=0, strict_timing=False)
    # These demonstrations intentionally grade delay separately from interruptions.
    cfg["limits"].pop("max_gap_ms", None)
    cfg["limits"].update(check_delays=True, freshness=False, age_ms=15, latency_ms=5, result_ms=25)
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
