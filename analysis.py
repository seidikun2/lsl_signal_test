"""Timing and integrity of regular LSL streams. Never edit or resample the capture."""

from __future__ import annotations

import math

import numpy as np

from transmission import frequency, sample_count, signal

PLOT_POINTS = 2000


def _numbers(values):
    """JSON with actual gaps, not NaN tokens that break a standalone report."""
    return [float(v) if math.isfinite(v) else None for v in values]


def _clock_resolution(s):
    """A few ULPs for the subtractions in a trial. Limits are inclusive."""
    largest = max(1.0, abs(s["start"]))
    for stamps in (s["timestamps"], s["received"]):
        if len(stamps) and np.isfinite(stamps).all():
            largest = max(largest, abs(stamps[0]), abs(stamps[-1]))
    return 4 * math.ulp(largest)


def _overview_indices(n, *traces):
    """Keep both ends and local extrema of every trace, in original sample order."""
    if n <= PLOT_POINTS:
        return np.arange(n)
    block = math.ceil(n / ((PLOT_POINTS - 2) // (2 * len(traces))))
    starts = np.arange(0, n, block)
    selected = [[0, n - 1]]
    for trace in traces:
        if trace is None:
            continue
        # The last (short) block participates even if it has just one point.
        parts = trace[:starts[-1]].reshape(-1, block)
        for arg in (np.argmin, np.argmax):
            selected.append(starts[:-1] + arg(parts, axis=1))
            selected.append([starts[-1] + arg(trace[starts[-1]:])])
    return np.unique(np.concatenate(selected))


def _reference_check(s, indices):
    """Compare every channel, without building a second full recording in RAM."""
    n = len(indices)
    step = max(1, 200_000 // s["channels"])
    error = np.empty(n)
    for begin in range(0, n, step):
        part = slice(begin, begin + step)
        delta = np.asarray(s["values"][part], float) - signal(s, indices[part])
        error[part] = np.abs(delta).max(axis=1)
    mismatch = error != 0
    return (float(error.max()) if np.isfinite(error).all() else None,
            int(mismatch.sum()), int(mismatch.argmax()) if mismatch.any() else None)


def _signal_window(s, t, indices, center):
    # If a simulated sample was lost, show the transmitted point and a gap in RX.
    if indices is not None:
        rate = frequency(s)
        start = max(0, min(int(center * rate) - PLOT_POINTS // 2, s["sent"] - PLOT_POINTS))
        grid = np.arange(start, min(start + PLOT_POINTS, s["sent"]))
        rx = np.full(len(grid), np.nan)
        inside = (indices >= start) & (indices < start + len(grid))
        rx[indices[inside] - start] = s["values"][inside, 0]
        tx = signal(s, grid)[:, 0] if len(grid) else []
        return dict(t=_numbers(grid / rate), tx=_numbers(tx), rx=_numbers(rx))
    start = max(0, min(int(np.argmin(np.abs(t - center))) - PLOT_POINTS // 2,
                       len(t) - PLOT_POINTS)) if len(t) else 0
    part = slice(start, start + PLOT_POINTS)
    return dict(t=_numbers(t[part]), tx=[None] * len(t[part]), rx=_numbers(s["values"][part, 0]))


def _fit_period(x, t):
    """OLS with intercept. t is relative to the origin, for clock precision."""
    dx = x - x.mean()
    return float((dx * (t - t.mean())).sum() / np.square(dx).sum())


def _stream(s, simulated, limits):
    rate = float(s["rate"])
    stamps = np.asarray(s["timestamps"], dtype=float)
    received = np.asarray(s["received"], dtype=float)
    n = len(stamps)
    sent = int(s["sent"]) if simulated else None
    r = dict(
        name=s["name"], channels=int(s["channels"]), rate=rate, count=n, sent=sent,
        missing=None, mismatches=None, max_error=None, reconstructed=False if simulated else None,
        rate_hz=None, drift_ppm=None,
        drift_ms=None, peak_drift_ms=None, jitter_ms=None, age_ms=None, age_max_ms=None,
        latency_ms=None, latency_max_ms=None, max_silence_ms=None, gaps=0, repeats=0, regressions=0,
        first_violation_s=None, first_violation=None, issues=[], status="pass",
    )

    def issue(reason, when=None, status="fail"):
        r["issues"].append(reason)
        if r["status"] != "fail":
            r["status"] = status
        if status == "fail" and when is not None and math.isfinite(when):
            if r["first_violation_s"] is None or when < r["first_violation_s"]:
                r.update(first_violation_s=float(when), first_violation=reason)

    # Offset estimates are for the receiver clock only. Changes in clock correction
    # should never introduce apparent drift or jitter into the source time base.
    local = stamps if simulated else stamps + s["correction"]
    resolution = _clock_resolution(s)
    steps = np.diff(stamps)
    r.update(repeats=int((steps == 0).sum()), regressions=int((steps < 0).sum()))
    ordered = np.isfinite(stamps).all() and not (steps <= 0).any()
    if not n:
        issue("No samples received.")
    elif not ordered:
        issue("Source timestamps are invalid, repeated or out of order.")
    if not np.isfinite(s["values"]).all():
        issue("The signal contains invalid values.")
    if not np.isfinite(received).all() or (np.diff(received) < 0).any():
        issue("Invalid receiver timestamps.")
    else:
        # A rare pause can be invisible in P95 even if a queue then catches up.
        gaps = np.diff(np.r_[s["start"], received, s["start"] + s["duration"]])
        r["max_silence_ms"] = float(gaps.max() * 1000)
        allowance = max(.25, 4 / rate, limits["age_ms"] / 1000)
        prolonged = gaps > allowance + resolution
        if n and prolonged.any():
            after = int(prolonged.argmax())
            when = received[after - 1] - s["start"] if after else 0
            issue("Prolonged gap between deliveries.", when + allowance)
    if not simulated and (not np.isfinite(local).all() or (np.diff(local) <= 0).any()):
        issue("Clock correction is unavailable or produces out-of-order timestamps.", status="unknown")

    t = stamps - (s["start"] if simulated or not n else stamps[0])
    can_fit = ordered and n >= 3
    indices = None
    if simulated:
        raw = np.asarray(s["index"])
        valid = np.isfinite(raw) & (raw >= 0) & (raw < sent) & (raw == np.floor(raw))
        if not valid.all():
            issue("Invalid sample index.")
            can_fit = False
        else:
            x = indices = raw.astype(np.int64, copy=False)
            increasing = not (np.diff(x) <= 0).any()
            if not increasing:
                issue("Sample indices are repeated or out of order.")
                can_fit = False
            distinct = x if increasing else np.unique(x)
            r["missing"] = sent - len(distinct)
            if r["missing"]:
                first = int((np.diff(np.r_[-1, distinct, sent]) > 1).argmax())
                issue("Some transmitted samples are missing at the receiver.", first / frequency(s))
            if n:
                r["max_error"], r["mismatches"], bad = _reference_check(s, x)
                r["reconstructed"] = n == sent and bad is None and increasing
                if bad is not None:
                    issue("The received signal differs from the reference.", t[bad])
        if sent != sample_count(s, s["duration"]):
            issue("The sender missed the target sample count.")
    elif n:
        # Without a counter one long interval may be jitter, loss or a clock step.
        # Fitting the ordinal across it would turn the discontinuity into drift.
        x = np.arange(n)
        r["gaps"] = int((steps > 1.5 / rate + resolution).sum())
        if r["gaps"]:
            can_fit = False
            issue("A gap exceeds 1.5 sample periods. Loss and drift are uncertain.", status="unknown")

    drift = None
    if n and n < 3:
        issue("Estimating the sampling rate requires at least three samples.", status="unknown")
    if can_fit:
        period = _fit_period(x, t)
        ppm = (1 / (period * rate) - 1) * 1e6
        drift = (x / rate - t) * 1000
        # Suppress only representational noise from subtracting large clock values.
        precision_ppm = max(1e-9, resolution / (t[-1] - t[0]) * 1e6)
        drift[np.abs(drift) <= resolution * 1000] = 0
        if abs(ppm) <= precision_ppm:
            ppm, period = 0.0, 1 / rate
        residual = np.abs(steps[np.diff(x) == 1] - period)
        r.update(rate_hz=1 / period, drift_ppm=ppm, drift_ms=float(drift[-1]),
                 peak_drift_ms=float(np.abs(drift).max()),
                 jitter_ms=float(np.percentile(residual, 95) * 1000) if len(residual) else None)
        if abs(ppm) > limits["drift_ppm"] + precision_ppm:
            issue("Sampling rate error exceeds the limit.")
        excess = np.abs(drift) > limits["drift_ms"] + resolution * 1000
        if excess.any():
            issue("Accumulated drift exceeds the limit.", t[excess.argmax()])

    def delay(origin, key, title):
        if not n or not np.isfinite(origin).all() or not np.isfinite(received).all():
            return None
        values = (received - origin) * 1000
        r[key + "_ms"] = float(np.percentile(values, 95))
        r[key + "_max_ms"] = float(values.max())
        if values.min() < (-0.001 if simulated else -0.5):
            issue(title + " is negative. Check clock alignment.",
                  t[values.argmin()], "fail" if simulated else "unknown")
        limit = limits[key + "_ms"] + resolution * 1000
        if r[key + "_ms"] > limit:
            issue(title + " p95 exceeds the limit.", t[(values > limit).argmax()])
        return values

    age = delay(local, "age", "Sample age")
    latency = None
    if simulated:
        if not np.isfinite(s["pushed"]).all():
            issue("Missing send timestamp.")
        latency = delay(s["pushed"], "latency", "Transport latency")
    view = t if ordered else np.arange(n) / rate
    series = _signal_window(s, view, indices, r["first_violation_s"] or 0)
    idx = _overview_indices(n, age, latency, drift)
    series["time"] = _numbers(view[idx])
    for key, trace in (("age", age), ("latency", latency), ("drift", drift)):
        series[key] = _numbers(trace[idx]) if trace is not None else [None] * len(idx)
    r["series"] = series
    return r


def _sync(streams, results, simulated, limit):
    def result(status, method, measured=None, lower=None, upper=None, count=0, first=None):
        return dict(status=status, method=method, max_ms=measured, lower_ms=lower,
                    upper_ms=upper, count=count, first_violation_s=first)

    if len(streams) < 2:
        return result("na", "A single stream has no other source for comparison.")
    if any(r["rate_hz"] is None or r["missing"] for r in results):
        return result("unknown", "Synchronization requires continuous data from all sources.")
    origin = min(s["start"] for s in streams)
    if simulated:
        begin = max(s["timestamps"][0] for s in streams)
        end = min(s["timestamps"][-1] for s in streams)
        if begin >= end:
            return result("unknown", "Acquisition windows do not overlap.")
        # Evaluate simultaneous phase errors, never pair equal sample numbers
        # across different rates. Linear drift reaches its extrema at the ends.
        times = np.linspace(begin, end, min(4096, max(r["count"] for r in results)))
        phases = []
        for s in streams:
            stamps = s["timestamps"]
            error = s["index"] / s["rate"] - (stamps - s["start"])
            error[np.abs(error) <= _clock_resolution(s)] = 0
            phases.append(np.interp(times, stamps, error))
        spread = lower = upper = np.ptp(phases, axis=0) * 1000
        method = ("Peak spread of sampling phase errors during the overlap. "
                  "Interpolation on the shared clock preserves staggered starts.")
    else:
        if not all(s.get("trigger") for s in streams):
            return result("unknown", "Each source needs a common reference pulse. "
                          "LSL clock correction alone cannot verify physical alignment.")
        bounds = []
        for s in streams:
            local = s["timestamps"] + s["correction"]
            if not np.isfinite(local).all() or (np.diff(local) <= 0).any():
                return result("unknown", "Invalid clock-corrected timestamps prevent comparison.")
            channel = s["values"][:, s["trigger"] - 1].astype(float)
            if not np.isfinite(channel).all():
                return result("unknown", "Invalid reference channel.")
            high = channel > (channel.max() + channel.min()) / 2
            edge = np.flatnonzero(high[1:] & ~high[:-1])
            if len(edge) < 2:
                return result("unknown", "Each source needs at least two common pulses.")
            bounds.append((local[edge], local[edge + 1]))
        if len({len(a) for a, _ in bounds}) != 1:
            return result("unknown", "Unequal pulse counts make pairing ambiguous.")
        lo, hi = np.asarray(bounds).transpose(1, 0, 2)
        spread = np.ptp(hi, axis=0) * 1000
        times = hi.max(axis=0)
        if spread.max() >= np.diff(hi, axis=1).min() * 500:
            return result("unknown", "Pairing is ambiguous. Skew reached at least half the shortest pulse interval.")
        # A digital rising edge is somewhere between the last low and first high.
        # Distinct sources must define the two extrema, even at very different Fs.
        lower = np.maximum(0, lo.max(axis=0) - hi.min(axis=0)) * 1000
        latest = np.partition(hi, -2, axis=0)[-2:]
        others = np.where(hi == latest[1], latest[0], latest[1])
        upper = (others - lo).max(axis=0) * 1000
        method = ("Rising edges at 50% of the range, paired in order after LSL clock correction. "
                  "Bounds reflect sampling uncertainty and exclude clock error.")
    limit += max(_clock_resolution(s) for s in streams) * 1000
    proven = lower > limit
    status = "fail" if proven.any() else "pass" if upper.max() <= limit else "unknown"
    first = float(times[proven.argmax()] - origin) if proven.any() else None
    return result(status, method, float(spread.max()), float(lower.max()), float(upper.max()),
                  len(times), first)


def analyze(streams, simulated, limits):
    """Summarize one trial from native sample grids. A failure dominates uncertainty."""
    if not streams:
        raise ValueError("Select at least one source.")
    results = [_stream(s, simulated, limits) for s in streams]
    sync = _sync(streams, results, simulated, limits["sync_ms"])
    status = {r["status"] for r in results} | {sync["status"]}
    return dict(status="fail" if "fail" in status else "unknown" if "unknown" in status else "pass",
                streams=results, sync=sync)
