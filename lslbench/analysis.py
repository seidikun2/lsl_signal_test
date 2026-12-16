"""Timing and integrity of regular LSL streams. Never edit or resample the capture."""

from __future__ import annotations

import math

import numpy as np

from lslbench.timing import episodes, missed_updates
from lslbench.transmission import frequency, sample_count, signal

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
    block = math.ceil(n / ((PLOT_POINTS - 2 - 4 * len(traces)) // (2 * len(traces))))
    starts = np.arange(0, n, block)
    selected = [[0, n - 1]]
    for trace in traces:
        if trace is None:
            continue
        # The last (short) block participates even if it has just one point.
        # A timed-out consumer leaves a tail of missing values. Retain the
        # transition and don't let NaNs mask extrema in the last processed block.
        valid = np.isfinite(trace)
        if not valid.all():
            selected.append(np.flatnonzero(np.diff(valid))[:2])
        for arg, fill in ((np.argmin, np.inf), (np.argmax, -np.inf)):
            values = trace if valid.all() else np.where(valid, trace, fill)
            parts = values[:starts[-1]].reshape(-1, block)
            selected.append(starts[:-1] + arg(parts, axis=1))
            selected.append([starts[-1] + arg(values[starts[-1]:])])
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


def _acquisition(s):
    # Only the jitter experiment changes the transmitted timestamps. Its
    # oscillator is independently known by design, even after LSL smoothing.
    if s.get("jitter_periods"):
        return s["start"] + np.asarray(s["index"]) / frequency(s)
    return s["timestamps"]


def _stream(s, simulated, limits, strict_timing=False):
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

    tolerance = limits.get("persistence_ms")
    if tolerance is not None:
        tolerance = 0 if strict_timing else tolerance
        r["timing"] = {}

    def record(key, stats, reason, when=None):
        if stats is None:
            issue("Update schedule could not be verified.", status="unknown")
            return
        r["timing"][key] = stats
        if stats["state"] in ("persistent", "frequent", "strict"):
            issue(reason, when)
        elif stats["state"] == "unresolved":
            issue("Recording ended before timing returned to normal.", status="unknown")

    # Offset estimates are for the receiver clock only. Changes in clock correction
    # should never introduce apparent drift or jitter into the source time base.
    clock = _acquisition(s) if simulated else stamps
    local = clock if simulated else stamps + s["correction"]
    resolution = _clock_resolution(s)
    steps = np.diff(stamps)
    r.update(repeats=int((steps == 0).sum()), regressions=int((steps < 0).sum()))
    freshness = limits.get("freshness", False)
    ordered = np.isfinite(stamps).all() and not (steps <= 0).any()
    if not n:
        issue("No samples received.")
    elif not ordered:
        issue("Source timestamps are invalid, repeated or out of order.")
    if not np.isfinite(s["values"]).all():
        issue("The signal contains invalid values.")
    check_delays = limits.get("check_delays", True)
    allowance = limits.get("max_gap_ms", max(250, 4000 / rate)) / 1000
    r.update(silence_limit_ms=1000 * allowance, typical_gap_ms=None, longest_gap_ms=None, pauses_over=None)
    pauses = {}
    if not np.isfinite(received).all() or (np.diff(received) < 0).any():
        issue("Invalid receiver timestamps.")
    else:
        # A group is what one nonempty pull returns. Network packet boundaries are unknown.
        ends = np.flatnonzero(np.r_[np.diff(received) != 0, True]) if n else np.array([], dtype=int)
        arrivals = received[ends] - s["start"]
        if len(arrivals) >= 2:
            intervals = np.diff(arrivals) * 1000
            r["typical_gap_ms"] = float(np.median(intervals))
            r["longest_gap_ms"] = float(intervals.max())
            keep = _overview_indices(len(intervals), intervals)
            pauses = dict(gap_time=_numbers(arrivals[1:][keep]), gap_ms=_numbers(intervals[keep]))
        # Also catch a source that is silent during startup or stops before the end.
        # A simulated read can complete during the drain after recording stops.
        boundaries = np.r_[0, arrivals, max(arrivals[-1], s["duration"]) if n else s["duration"]]
        gaps = np.diff(boundaries)
        r["max_silence_ms"] = float(gaps.max() * 1000)
        prolonged = gaps > allowance + resolution
        r["pauses_over"] = int(prolonged.sum())
        if n:
            start = boundaries[:-1] + allowance
            when = start[prolonged.argmax()]
            if tolerance is not None:
                record("pause", episodes(prolonged, start, boundaries[1:], tolerance),
                       "Prolonged gap between deliveries.", when)
            elif prolonged.any():
                issue("Prolonged gap between deliveries.", when)
    if not simulated:
        if not np.isfinite(s["correction"]).all():
            issue("Clock correction is unavailable.", status="unknown")
        elif ordered and (np.diff(local) <= 0).any():
            issue("Clock correction produced out-of-order timestamps.", status="unknown")

    t = clock - (s["start"] if simulated or not n else stamps[0])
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

    def grade_delay(values, key, title, endpoints=None):
        measured = values[np.isfinite(values)]
        if not len(measured):
            return
        r[key + "_ms"] = float(np.percentile(measured, 95))
        r[key + "_max_ms"] = float(measured.max())
        if measured.min() < (-0.001 if simulated else -0.5):
            issue(title + " is negative. Check clock alignment.",
                  t[np.nanargmin(values)], "fail" if simulated else "unknown")
        # Keep the original signed distributions even when a different rule is graded.
        fresh = freshness and key in ("age", "result")
        checked = np.abs(values) if fresh else values
        if fresh and endpoints is not None:
            checked = checked[endpoints]
            title = "Sample age at the end of a read"
        timed = tolerance is not None and key != "timestamp"
        peak = strict_timing or fresh or timed
        score = float(np.nanmax(checked)) if peak else r[key + "_ms"]
        if key in ("age", "latency", "result") and not check_delays:
            return
        r[key + "_checked_ms"] = score
        limit = limits.get(key + "_ms", 25) + resolution * 1000
        over = checked > limit
        r[key + "_over"] = int(over.sum())
        if timed:
            # Count only completed calculations. Unfinished work has its own hard check.
            valid = np.isfinite(checked)
            observations = finished if key == "result" else received
            if fresh and endpoints is not None:
                observations = observations[endpoints]
            at = observations[valid] - s["start"]
            until = np.r_[at[1:], max(at[-1], s["duration"])]
            stats = episodes(over[valid], at, until, tolerance)
            record(key, stats, f"{title} exceeds the limit.", at[over[valid].argmax()])
        elif score > limit:
            first = over.argmax()
            if fresh and endpoints is not None:
                first = endpoints[first]
            rule = "absolute peak" if fresh else "peak" if peak else "p95"
            issue(f"{title} {rule} exceeds the limit.", t[first])

    r.update(push_samples=s.get("push_samples"), push_count=None,
             timed=bool(s.get("timed")), sender_wait_ms=None,
             age_over=None, latency_over=None, result_over=None,
             processed=None, unfinished=None, rejected=None, pending_at_end=None,
             queue_ms=None, queue_peak_ms=None, queue_growth_ms=None,
             processing_ms=None, result_ms=None, result_max_ms=None)
    r.update(injected_loss=s.get("injected_loss", 0), timestamp_ms=None, timestamp_max_ms=None, timestamp_over=None,
             native_ms=None, link_ms=s.get("link_ms", 0), skew_ms=s.get("skew_ms", 0),
             buffer_peak=s.get("buffer_peak"), reconnect=bool(s.get("reconnect")),
             smooth=bool(s.get("smooth")))
    timestamp_error = native = None
    if simulated and s.get("jitter_periods") and indices is not None:
        timestamp_error = (stamps - clock) * 1000
        grade_delay(np.abs(timestamp_error), "timestamp", "Timestamp error")
    latest = bool(s.get("window_samples"))
    r.update(pull_max_samples=s.get("pull_max_samples"), read_count=0, newest_age_ms=None,
             newest_max_ms=None, read_size=None, window_samples=s.get("window_samples", 0),
             step_samples=s.get("step_samples"), updates=None, update_period_ms=None, skipped=None, update_pending=None)
    r.update(oldest_at_read_ms=None, latest_at_read_ms=None)
    age = latency = waiting = result_age = service = None
    if n and r["pauses_over"] is not None:
        r.update(read_count=len(ends), read_size=float(np.median(np.diff(np.r_[-1, ends]))))
        if np.isfinite(local).all():
            age = (received - local) * 1000
            grade_delay(age, "age", "Sample age", ends)
            # One pair per nonempty receiver read. Do not infer the sender's batch boundaries.
            if ordered and np.all(np.diff(local) > 0) and np.all(age >= 0):
                starts = np.r_[0, ends[:-1] + 1]
                r["oldest_at_read_ms"] = float(np.median(age[starts]))
                r["latest_at_read_ms"] = float(np.median(age[ends]))
            r.update(newest_age_ms=float(np.percentile(age[ends], 95)), newest_max_ms=float(age[ends].max()))
        if latest and r["step_samples"]:
            # The latest-window consumer can emit at most one update per delivery.
            due = np.maximum(0, 1 + (ends + 1 - r["window_samples"]) // r["step_samples"])
            r["steps_in_same_read"] = int(np.maximum(0, np.diff(due, prepend=0) - 1).sum())
    if simulated or s.get("timed"):
        pushed = np.asarray(s["pushed"], dtype=float)
        if not np.isfinite(pushed).all():
            issue("Missing send timestamp.")
        elif n:
            r["push_count"] = 1 + int(np.count_nonzero(np.diff(pushed)))
            if np.isfinite(clock).all():
                r["sender_wait_ms"] = float(np.percentile((pushed - clock) * 1000, 95))
            if simulated and "pulled_at" in s:
                native = 1000 * (s["pulled_at"] - pushed)
                r["native_ms"] = float(np.percentile(native, 95))
            # The correction maps both the acquisition and send timestamps to the receiver.
            mapped = pushed if simulated else pushed + s["correction"]
            if np.isfinite(mapped).all() and np.isfinite(received).all():
                latency = (received - mapped) * 1000
                grade_delay(latency, "latency", "Transport latency")

    if "processing_end" in s:
        started, finished = s["processing_start"], s["processing_end"]
        done = np.isfinite(started) & np.isfinite(finished)
        r["rejected"] = int(s.get("rejected", 0))
        r["processed"] = int(done.sum())
        r["unfinished"] = n - r["processed"]
        deadline = s["start"] + s["duration"]
        r["pending_at_end"] = int(np.sum((received <= deadline) & (~done | (finished > deadline))))
        if latest:
            r.update(updates=int(done.sum()), skipped=s["skipped"], update_pending=s["update_pending"],
                     processed=None, unfinished=None, pending_at_end=None)
            if done.sum() > 1:
                r["update_period_ms"] = float(np.median(np.diff(finished[done])) * 1000)
            if tolerance is not None and r["step_samples"] and done.any():
                stats = missed_updates(np.flatnonzero(done), r["window_samples"], r["step_samples"],
                                       s["skipped"], rate, tolerance)
                record("skipped", stats, "Online processing skipped scheduled updates.")
            elif s["skipped"]:
                issue("Online processing skipped one or more complete update intervals.")
            if s["update_pending"]:
                issue("An online window was still pending after the drain window.")
            if not done.any():
                issue("No complete online window was measured. Increase the trial length.", status="unknown")
        elif r["unfinished"]:
            issue("Processing did not finish for all received samples within the drain window.",
                  t[(~done).argmax()])
        if r["rejected"]:
            issue("The application queue reached its capacity. Some blocks were rejected.")
        if done.any():
            waiting = np.where(done, (started - received) * 1000, np.nan)
            service = np.where(done, (finished - started) * 1000, np.nan)
            if np.any(waiting[done] < 0) or np.any(service[done] < 0):
                issue("Invalid processing timestamps.")
            waits = waiting[done]
            r["queue_ms"] = float(np.percentile(waits, 95))
            r["queue_peak_ms"] = float(waits.max())
            r["processing_ms"] = float(np.percentile(service[done], 95))
            if len(waits) >= 10:
                width = len(waits) // 10
                r["queue_growth_ms"] = float(np.median(waits[-width:]) - np.median(waits[:width]))
            r["read_to_result_ms"] = float(np.percentile((finished[done] - received[done]) * 1000, 95))
            if age is not None:
                deadline_ms = limits.get("result_ms", 25) + resolution * 1000
                if check_delays:
                    r["late_at_read"] = int((age[done] > deadline_ms).sum())
                result_age = np.where(done, (finished - local) * 1000, np.nan)
                grade_delay(result_age, "result", "Result age")

    # All parts refer to the same observation. Separate percentiles cannot be added.
    if waiting is not None and np.isfinite(waiting + service).any():
        reliable = (result_age is not None and ordered and np.all(np.diff(local) > 0)
                    and np.all(age >= 0))
        if r["step_samples"]:
            interval = 1000 * r["step_samples"] / rate
            r["loop_ms"] = interval
            if reliable and np.all(waiting[done] >= 0) and np.all(service[done] >= 0):
                # Compare paired timestamps. Adding the largest delivery and queue
                # delays would mix observations that need not occur together.
                r["max_before_work_ms"] = float(np.max(started[done] - local[done]) * 1000)
            if latest and reliable:
                # A cycle starts at the most recent measurement in the window. Skips
                # count against coverage even when every published result was fast.
                r["loop_met"] = int((result_age[done] <= interval + resolution * 1000).sum())
                r["loop_due"] = r["updates"] + r["skipped"] + int(r["update_pending"])
                r["loop_arrival_ms"] = float(np.percentile(age[done], 95))
        i = int(np.nanargmax(result_age if reliable else waiting + service))
        parts = {}
        if reliable:
            if latency is not None and 0 <= latency[i] <= age[i]:
                parts.update(before_send=float(age[i] - latency[i]), delivery=float(latency[i]))
            else:
                parts["to_app"] = float(age[i])
        parts.update(queue=float(waiting[i]), work=float(service[i]))
        if all(math.isfinite(v) and v >= 0 for v in parts.values()):
            r["slowest"] = parts

    view = t if ordered else np.arange(n) / rate
    series = _signal_window(s, view, indices, r["first_violation_s"] or 0)
    series.update(pauses)
    traces = dict(age=age, latency=latency, drift=drift)
    if timestamp_error is not None:
        traces["timestamp_error"] = timestamp_error
    if native is not None:
        traces["native"] = native
    if latest and "processing_end" in s:
        # Store window endpoints on their own time grid, without interpolating
        # through all the intervening unclassified samples.
        points = np.flatnonzero(done)
        if len(points):
            values = [v[points] for v in (waiting, service, result_age) if v is not None]
            points = points[_overview_indices(len(points), *values)]
        series["work_time"] = _numbers(view[points])
        for key, trace in (("queue", waiting), ("service", service), ("result_age", result_age)):
            series[key] = _numbers(trace[points]) if trace is not None else [None] * len(points)
    elif "processing_end" in s:
        traces.update(queue=waiting, result_age=result_age, service=service)
    idx = _overview_indices(n, *traces.values())
    series["time"] = _numbers(view[idx])
    for key, trace in traces.items():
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
        begin = max(_acquisition(s)[0] for s in streams)
        end = min(_acquisition(s)[-1] for s in streams)
        if begin >= end:
            return result("unknown", "Acquisition windows do not overlap.")
        # Evaluate simultaneous phase errors, never pair equal sample numbers
        # across different rates. Linear drift reaches its extrema at the ends.
        times = np.linspace(begin, end, min(4096, max(r["count"] for r in results)))
        phases = []
        for s in streams:
            stamps = _acquisition(s)
            error = s["index"] / s["rate"] - (stamps - s["start"]) - s.get("skew_ms", 0) / 1000
            error[np.abs(error) <= _clock_resolution(s)] = 0
            phases.append(np.interp(times, stamps, error))
        spread = lower = upper = np.ptp(phases, axis=0) * 1000
        method = ("Peak phase spread including any known simulated signal lag during the overlap. "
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


def analyze(streams, simulated, limits, strict_timing=False):
    """Summarize one trial from native sample grids. A failure dominates uncertainty."""
    if not streams:
        raise ValueError("Select at least one source.")
    results = [_stream(s, simulated, limits, strict_timing) for s in streams]
    sync = _sync(streams, results, simulated, limits["sync_ms"])
    status = {r["status"] for r in results} | {sync["status"]}
    return dict(status="fail" if "fail" in status else "unknown" if "unknown" in status else "pass",
                streams=results, sync=sync)
