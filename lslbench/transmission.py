"""Instrumented numeric LSL outlets with independent acquisition schedules."""

import math

import numpy as np
from pylsl import StreamInfo, StreamOutlet, local_clock


TIMED_PROTOCOL = "lsl-bench-timed-v1"


def frequency(spec):
    """Positive ppm means a faster oscillator."""
    return spec["rate"] * (1 + spec.get("ppm", 0) * 1e-6)


def push_size(spec):
    """Zero means automatic grouping into approximately 4 ms of signal."""
    return spec.get("push_samples") or max(1, round(0.004 * frequency(spec)))


def sample_count(spec, duration):
    # The acquisition window is half-open: [start, start + duration).
    samples = frequency(spec) * duration
    # Decimal input such as 1.1 s at 100 Hz can round to 110.00000000000001.
    return math.ceil(samples - 2 * math.ulp(samples))


def signal(spec, indices):
    """Deterministic physical-time waveforms, reproducible at arbitrary sample indices."""
    rate = frequency(spec)
    t = np.asarray(indices, dtype=np.float64)[:, None] / rate - spec.get("skew_ms", 0) / 1000
    c = np.arange(spec["channels"])[None, :]
    phase = c * 0.21
    kind = spec.get("kind", "").upper()

    def wave(hz):
        return np.sin(2 * np.pi * np.minimum(hz, 0.42 * rate) * t + phase)

    if kind == "EEG":
        values = 18 * wave(8 + c % 5) + 6 * wave(22) + 4 * wave(2.3)
    elif kind == "EMG":
        envelope = 0.15 + 0.85 * wave(0.7) ** 2
        values = envelope * (65 * wave(78 + c % 8) + 25 * wave(123))
    elif kind == "IMU":
        values = wave(0.7 + 0.13 * (c % 3)) + 0.12 * wave(3.2)
    else:
        values = wave(1.3) + 0.26 * wave(4.5)
    return values.astype(np.float32)


def create_outlet(spec, identity):
    # Both diagnostics are doubles: index and clock immediately before push.
    info = StreamInfo(
        f"{identity}-{spec['name']}", spec.get("kind", "Signal"),
        spec["channels"] + 2, spec["rate"], "double64", identity,
    )
    return StreamOutlet(info, max_buffered=max(1, math.ceil(2 / spec["rate"])))


def send(outlet, spec, start, duration, cancel):
    """One thread per outlet. Timestamp each sample even inside a chunk."""
    rate = frequency(spec)
    count = sample_count(spec, duration)
    chunk = push_size(spec)
    sent = 0
    while sent < count and not cancel.is_set():
        indices = np.arange(sent, min(count, sent + chunk))
        timestamps = start + indices / rate
        packet = np.empty((len(indices), spec["channels"] + 2), dtype=np.float64)
        packet[:, :-2] = signal(spec, indices)
        packet[:, -2] = indices
        # Do not publish a sample before its nominal acquisition instant.
        if cancel.wait(max(0.0, timestamps[-1] - local_clock())):
            break
        # Timestamp noise is independent of the oscillator and release schedule.
        if spec.get("jitter_periods"):
            timestamps = timestamps + (1 - 2 * (indices % 2)) * spec["jitter_periods"] / rate
        times = timestamps.tolist()
        packet[:, -1] = local_clock()
        outlet.push_chunk(packet, timestamp=times)
        sent += len(indices)
    return sent
