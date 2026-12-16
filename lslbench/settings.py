"""Schema shared by CLI, browser and worker. Nothing from a request selects a file."""
import json
import math
from itertools import product
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
LIMITS = ("drift_ppm", "drift_ms", "latency_ms", "age_ms", "sync_ms")


def read_config(path=BASE / "config.json"):
    return validate(json.loads(Path(path).read_text(encoding="utf-8-sig")))


def number(x, label, lo, hi, *, integer=False):
    if (type(x) not in (int, float) or not lo <= x <= hi
            or (integer and x != int(x))):
        suffix = " (integer)" if integer else ""
        raise ValueError(f"{label} must be between {lo} and {hi}{suffix}.")
    return int(x) if integer else float(x)


def string(x, label, size=80, *, optional=False):
    if not isinstance(x, str) or not x.isprintable() or len(x) > size or (not optional and not x.strip()):
        raise ValueError(f"{label} is invalid (maximum {size} characters).")
    return x if optional else x.strip()


def sender(s, real):
    if not isinstance(s, dict):
        raise ValueError("Check the sender parameters.")
    channels = number(s.get("channels"), "Channels", 1, 2048, integer=True)
    trigger = s.get("trigger") if real else None
    return dict(name=string(s.get("name"), "Name", 256),
                kind=string(s.get("kind") or "Sensor", "Type"),
                channels=channels, rate=number(s.get("rate"), "Rate (Hz)", .1, 100000),
                offset_s=0.0 if real else number(s.get("offset_s", 0), "Start (s)", 0, 600),
                ppm=0.0 if real else number(s.get("ppm", 0), "Drift (ppm)", -50000, 50000),
                source_id=string(s.get("source_id", "") if real else "", "ID", 512, optional=True),
                trigger=None if trigger is None else number(trigger, "Pulse channel", 1, channels, integer=True))


def _grid(values, label, hi, integer=False):
    if not isinstance(values, list) or not 1 <= len(values) <= 64:
        raise ValueError(f"{label} requires 1 to 64 values.")
    return sorted(set(number(v, label, 1 if integer else .1, hi, integer=integer) for v in values))


def validate(config):
    if not isinstance(config, dict):
        raise ValueError("The configuration must be a JSON object.")
    mode, test = config.get("mode"), config.get("test")
    if mode not in ("simulated", "real") or test not in ("sync", "stress"):
        raise ValueError("Select an acquisition mode and test type.")
    if mode == "real" and test == "stress":
        raise ValueError("Stress tests only support simulated sources.")
    cfg = dict(mode=mode, test=test,
               label=string(config.get("label", ""), "Test name", 48, optional=True).strip(),
               duration=number(config.get("duration"), "Duration (s)", 1, 3600),
               repeats=number(config.get("repeats"), "Repeats", 1, 50, integer=True))
    for key in ("senders", "real"):
        entries = config.get(key, [])
        if not isinstance(entries, list) or len(entries) > 32:
            raise ValueError("Use up to 32 senders per mode.")
        cfg[key] = [sender(s, key == "real") for s in entries]
        names = [s["name"] for s in cfg[key]]
        if len(set(names)) != len(names):
            raise ValueError("Each sender in a mode needs a unique name.")
    grid = config.get("sweep", {})
    limits = config.get("limits", {})
    if not isinstance(grid, dict) or not isinstance(limits, dict):
        raise ValueError("Check the sweep and pass criteria.")
    cfg.update(sweep=dict(channels=_grid(grid.get("channels", [32]), "Channels", 2048, True),
                          rates=_grid(grid.get("rates", [1000]), "Rates (Hz)", 100000)),
               limits={key: number(limits.get(key), f"Limit {key}", 0, 1e6) for key in LIMITS})
    if type(limits.get("freshness", False)) is not bool:
        raise ValueError("Choose how to check read and result times.")
    cfg["limits"]["freshness"] = limits.get("freshness", False)
    # Older profiles used the 250 ms / four-sample continuity guard and separate deadlines.
    if "persistence_ms" in limits:
        cfg["limits"]["persistence_ms"] = number(limits["persistence_ms"], "Continuous delay (ms)", 0, 60000)
    if "max_gap_ms" in limits:
        cfg["limits"]["max_gap_ms"] = number(limits["max_gap_ms"], "Maximum wait for data (ms)", .01, 3600000)
    if type(limits.get("check_delays", True)) is not bool:
        raise ValueError("Choose whether to enforce extra delay limits.")
    cfg["limits"]["check_delays"] = limits.get("check_delays", True)
    processing = config.get("processing", {})
    if not isinstance(processing, dict) or type(config.get("strict_timing", False)) is not bool:
        raise ValueError("Check processing and peak timing settings.")
    cfg["processing"] = dict(
        delay_ms=number(processing.get("delay_ms", 0), "Processing delay (ms)", 0, 1000),
        block_samples=number(processing.get("block_samples", 1), "Samples per processing block",
                             1, 4096, integer=True),
        window_samples=number(processing.get("window_samples", 0), "Latest window size",
                              0, 100000, integer=True),
        pull_timeout_ms=number(processing.get("pull_timeout_ms", 0), "Wait for more data (ms)", 0, 250),
        pull_max_samples=number(processing.get("pull_max_samples", 0), "Limit per read (samples)",
                                0, 4096, integer=True))
    window_ms = number(processing.get("window_ms", 0), "Window (ms)", 0, 60000)
    if window_ms:
        if cfg["processing"]["window_samples"]:
            raise ValueError("Choose window duration or window samples, not both.")
        cfg["processing"].update(window_ms=window_ms, step_ms=number(
            processing.get("step_ms", 50), "Update interval (ms)", .01, window_ms))
    cfg["strict_timing"] = config.get("strict_timing", False)
    if cfg["strict_timing"] and "persistence_ms" in cfg["limits"]:
        cfg["limits"]["persistence_ms"] = 0
    cfg["push_samples"] = number(config.get("push_samples", 0), "Measurements sent together", 0, 4096, integer=True)
    cfg["sweep"]["ppm"] = number(grid.get("ppm", 0), "Sweep drift (ppm)", -50000, 50000)
    cfg["limits"]["result_ms"] = number(limits.get("result_ms", 25), "Result age limit (ms)", 0, 1e6)
    recovery = config.get("recovery", {})
    faults = config.get("simulation", {})
    if not isinstance(recovery, dict) or type(recovery.get("enabled", False)) is not bool:
        raise ValueError("Check reconstruction settings.")
    if not isinstance(faults, dict):
        raise ValueError("Check simulation settings.")
    cfg["recovery"] = dict(enabled=recovery.get("enabled", False),
                           batch_samples=number(recovery.get("batch_samples", 0), "Samples per calculation after changes", 0, 4096, integer=True),
                           cpu_percent=number(recovery.get("cpu_percent", 0), "CPU budget", 0, 10000))
    cfg["limits"]["timestamp_ms"] = number(limits.get("timestamp_ms", .2), "Timestamp error (ms)", 0, 1e6)
    cfg["simulation"] = dict(
        gap_ms=number(faults.get("gap_ms", 0), "Dropped interval (ms)", 0, 500),
        link_ms=number(faults.get("link_ms", 0), "Simulated link delay (ms)", 0, 250),
        jitter_periods=number(faults.get("jitter_periods", 0), "Timestamp jitter (periods)", 0, .45),
        skew_ms=number(faults.get("skew_ms", 0), "Simulated signal lag (ms)", 0, 1000))
    if mode == "simulated" and cfg["simulation"]["skew_ms"] and (test != "sync" or len(cfg["senders"]) < 2):
        raise ValueError("Signal lag requires two or more simulated streams in Synchronization.")
    if "processing_ms" in grid:
        times = grid["processing_ms"]
        if not isinstance(times, list) or not 1 <= len(times) <= 64:
            raise ValueError("Enter 1 to 64 processing times in milliseconds.")
        times = sorted({number(t, "Processing time (ms)", 0, 1000) for t in times})
        cfg["processing"]["delay_ms"] = times[0]
        if len(times) > 1:
            if not (window_ms or cfg["processing"]["window_samples"] or times[0] > 0):
                raise ValueError("Use positive times for ordered chunks, or select a sliding window.")
            cfg["sweep"]["processing_ms"] = times
    cases = plan(cfg)
    if len(cases) > 256:
        raise ValueError("Reduce the sweep or repeats to 256 trials or fewer.")
    if sum(map(len, cases)) > 320:
        raise ValueError("Reduce the number of senders or repeats to 320 stream results or fewer.")
    for specs in cases:
        if not specs:
            raise ValueError("Add at least one sender.")
        n = load = bandwidth = 0
        for s in specs:
            rate = s["rate"] * (1 + s["ppm"] / 1e6)
            bandwidth += rate * (s["channels"] + 10)
            count = math.ceil(cfg["duration"] * rate)
            n += count
            load += count * (10 + s["channels"]) * 8
        if bandwidth > 10000000:
            raise ValueError("Reduce the channels or rate to fit the LSL buffer budget.")
        if n > 2500000 or load > 300000000:
            raise ValueError("Trial volume is too high. Reduce the duration, channels or rate.")
    return cfg


def plan(cfg):
    times = cfg.get("sweep", {}).get("processing_ms", [cfg.get("processing", {}).get("delay_ms", 0)])
    if cfg["test"] == "stress":
        grid = cfg["sweep"]
        if len(grid["channels"]) * len(grid["rates"]) * len(times) * cfg["repeats"] > 256:
            raise ValueError("Choose fewer settings or repeats. The limit is 256 trials.")
        cases = [[sender(dict(name="Load", kind="EEG", channels=c, rate=r, ppm=grid.get("ppm", 0)), False)]
                 for c, r in product(grid["channels"], grid["rates"])]
        cases.sort(key=lambda specs: specs[0]["channels"] * specs[0]["rate"])
    else:
        cases = [cfg["real" if cfg["mode"] == "real" else "senders"]]
    simulation = cfg.get("simulation", {}) if cfg["mode"] == "simulated" else {}
    return [[dict(spec, work_ms=delay, push_samples=cfg.get("push_samples", 0),
                  gap_ms=simulation.get("gap_ms", 0),
                  link_ms=simulation.get("link_ms", 0),
                  jitter_periods=simulation.get("jitter_periods", 0),
                  skew_ms=simulation.get("skew_ms", 0) if i == 1 else 0)
             for i, spec in enumerate(specs)]
            for delay in times for specs in cases for _ in range(cfg["repeats"])]
