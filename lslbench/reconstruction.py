"""Two-pass qualification of discrete operating points, with the original evidence intact."""

from collections import Counter


def checks(case, streams, budget):
    """Charge acquisition and concurrent processing to the same worker CPU budget."""
    case["cpu_percent"] = streams[0]["cpu_percent"]
    case["drain_ms"] = streams[0]["drain_ms"]
    case["cpu_over"] = bool(budget and case["cpu_percent"] > budget)
    if case["cpu_over"]:
        case["status"] = "fail"
        case["error"] = "Acquisition CPU exceeded the configured budget."


def retry_plan(cfg, specs, cases):
    """Apply one fixed recipe to every repeat of a failed setting."""
    policy = dict(cfg["processing"])
    methods = ["pull_chunk(timeout=0) with adaptive read capacity",
               "samples_available() to drain ready data before sleeping",
               "0.2 ms idle poll instead of 0.5 ms"]
    policy.update(pull_timeout_ms=0, pull_max_samples=0)
    rows = [s for c in cases for s in c["streams"]]
    batch = cfg["recovery"]["batch_samples"]
    overloaded = any(s.get("unfinished") or s.get("rejected") or s.get("result_over") for s in rows)
    if (overloaded and not policy["window_samples"] and not policy.get("window_ms")
            and policy["delay_ms"]
            and batch > policy["block_samples"]):
        methods.append(f'Application FIFO batching from {policy["block_samples"]} to {batch} rows per job')
        policy["block_samples"] = batch
    if cfg["mode"] == "real":
        methods.append("time_correction() applied once per timestamp in both recordings")
    elif any(s.get("jitter_periods") for s in specs):
        methods.append("proc_dejitter | proc_monotonize on the new regular inlet")
    return policy, methods


def worst(cases, metric):
    values = (s.get(metric) for c in cases for s in c["streams"])
    return max((v for v in values if v is not None), default=None)


def processing_limit(cases, cfg):
    """Estimate equal work per signal, using the tightest complete run.

    One worker handles every signal. Its aggregate service rate bounds throughput.
    Meeting both the update interval and result deadline also requires time for
    the observed delay before computation, including any earlier jobs in the queue.
    """
    limits = cfg["limits"]
    if len(cases) != cfg["repeats"]:
        return None
    bounds = []
    for case in cases:
        rows = case["streams"]
        if (case.get("cleanup") != "clean" or not rows or len(rows) != len(case.get("requested", rows)) or any(
                not s.get("loop_ms") or s.get("max_before_work_ms") is None or s["max_before_work_ms"] < 0
                or s.get("unfinished") or s.get("rejected") or s.get("update_pending")
                or s.get("missing") or s.get("gaps") or s.get("mismatches") for s in rows)):
            return None
        capacity = 1 / sum(1 / s["loop_ms"] for s in rows)
        bounds.append(dict(ms=capacity, reason="worker"))
        for s in rows:
            budget = s["loop_ms"]
            if limits.get("check_delays", True):
                budget = min(budget, limits["result_ms"])
            spent = s["max_before_work_ms"]
            bounds.append(dict(ms=max(0., budget - spent), reason="delay", budget=budget, spent=spent))
    return min(bounds, key=lambda x: x["ms"])


def evidence(cases, strict):
    """Worst measured repeat per column. Counts cover every repeat."""
    suffix = "_max_ms" if strict else "_ms"
    rows = [s for c in cases for s in c["streams"]]
    maxima = {k: worst(cases, k + suffix) for k in ("age", "latency", "result", "timestamp")}
    # Older saved trials have only the signed p95 and peak columns.
    for key in ("age", "latency", "result"):
        score = worst(cases, key + "_checked_ms")
        if score is not None:
            maxima[key] = score
    for k in ("cpu_percent", "drain_ms"):
        maxima[k] = max((c[k] for c in cases if c.get(k) is not None), default=None)
    maxima.update(max_gap=worst(cases, "max_silence_ms"), work=worst(cases, "processing_ms"),
                  drift=worst(cases, "peak_drift_ms"),
                  ppm=max((abs(s["drift_ppm"]) for s in rows if s.get("drift_ppm") is not None), default=None),
                  sync=max((c["sync"]["max_ms"] for c in cases if c["sync"].get("max_ms") is not None), default=None),
                  native=worst(cases, "native_ms"), queue=worst(cases, "queue_ms"),
                  passed=sum(c["status"] == "pass" for c in cases), completed=len(cases),
                  mismatches=sum(s.get("mismatches") or 0 for s in rows),
                  missing=(sum(s["missing"] for s in rows) if rows and all(
                      s.get("missing") is not None for s in rows) else None),
                  unfinished=sum(s.get("unfinished") or 0 for s in rows),
                  rejected=sum(s.get("rejected") or 0 for s in rows),
                  skipped=sum(s.get("skipped") or 0 for s in rows),
                  buffer_peak=worst(cases, "buffer_peak"))
    # Keep one real episode summary per phase. Never add late counts from
    # different checks, since one batch can affect multiple measurements.
    importance = ("ok", "brief", "unresolved", "frequent", "persistent", "strict")
    alerts = [dict(event, check=k) for s in rows for k, event in s.get("timing", {}).items() if event["late"]]
    if alerts:
        maxima["alert"] = max(alerts, key=lambda a: (importance.index(a["state"]), a["longest_ms"]))
    if rows and all(c["streams"] for c in cases) and all(s.get("loop_due") for s in rows):
        maxima["loop"] = dict(
            low=min(s["loop_ms"] for s in rows), high=max(s["loop_ms"] for s in rows),
            coverage=min(100 * s["loop_met"] / s["loop_due"] for s in rows),
            updates=min(s["updates"] for s in rows),
            arrival=worst(cases, "loop_arrival_ms"), work=maxima["work"],
            feedback=worst(cases, "result_ms"), peak=worst(cases, "result_max_ms"),
        )
    return maxima


# Each message distinguishes a measured symptom from a suggested next step.
FINDINGS = {
    "Within limits": ("All checks passed", "Keep these settings."),
    "Consumer delay": ("Feedback arrived late", "Reduce processing or use fewer channels if allowed."),
    "Long pause": ("No new data for too long", "Try smaller groups at the sender. Check for pauses in the receiver."),
    "Missed updates": ("Scheduled calculations did not run", "Allow more time between updates or send smaller groups."),
    "Source drift": ("Sampling clock drifted", "Check the device clock. Resample a copy if necessary."),
    "Stream skew": ("Signals did not line up", "Record a shared trigger on both devices."),
    "Stamp jitter": ("Time stamps varied", "Compare the original and smoothed times."),
    "Blocking read": ("The app waited for more data", "Read available data immediately."),
    "Link delay": ("Added delay exceeded the limit", "Check the delay with a wired connection."),
    "Late delivery": ("Data arrived late", "Try smaller groups and compare wired and wireless delivery."),
    "Discontinuity": ("Gap in the signal", "Mark the gap. Resume analysis with a complete window."),
    "Changed signal": ("Signal values changed", "Check the channel order and data format."),
    "Connection": ("Could not verify the connection", "Check that the sender is running and scan again."),
    "CPU budget": ("Processor use too high", "Reduce processing or check for competing tasks."),
    "Window incomplete": ("Window did not fill", "Increase the test duration."),
    "Sync unverified": ("Timing reference missing or uncertain", "Check signal overlap and shared pulses."),
    "Source time stamps": ("Invalid sample times", "Check time stamps and the device counter. Faster reads cannot repair sample order."),
    "Clock alignment": ("Clocks disagree", "Check the reference clock and source time stamps."),
    "Recovery unverified": ("Recording ended during a delay", "Repeat for longer to confirm a return to normal."),
    "Insufficient evidence": ("Incomplete measurement", "Check the detailed results."),
    "Untested": ("Test incomplete", "Finish the remaining runs."),
}


def finding(cause, cfg):
    """Use the same explanation in the exported settings and the report."""
    if cause == "Consumer delay" and not any(cfg["processing"].get(k) for k in ("window_ms", "window_samples")):
        return "Processing fell behind", "Reduce work per chunk or use a faster worker."
    if cause == "Discontinuity" and cfg["mode"] == "real":
        return "Irregular sample times", "Check the device counter before assuming data loss."
    if cause == "Sync unverified" and cfg["mode"] == "simulated":
        return "Not enough overlap", "Run for longer so the signals overlap."
    return FINDINGS.get(cause, FINDINGS["Insufficient evidence"])


def diagnose(cases, cfg):
    """Identify observable failure modes without guessing a physical root cause."""
    if not cases:
        return "Untested"
    p = cfg["processing"]
    rows = [s for c in cases for s in c["streams"]]
    issues = " ".join(msg for s in rows for msg in s["issues"])
    if any(not c["streams"] or c.get("cleanup") not in (None, "clean") for c in cases):
        return "Connection"
    if "No complete online window" in issues:
        return "Window incomplete"
    if any(s.get("mismatches") for s in rows):
        return "Changed signal"
    if "Source timestamps" in issues:
        return "Source time stamps"
    if any(s.get("missing") or s.get("gaps") for s in rows):
        return "Discontinuity"
    if "is negative" in issues or "Clock correction" in issues:
        return "Clock alignment"
    if "Sampling rate error" in issues or "Accumulated drift" in issues:
        return "Source drift"
    if any(c["sync"]["status"] == "fail" for c in cases):
        return "Stream skew"
    if any(c["sync"]["status"] == "unknown" and c["status"] == "unknown" for c in cases):
        return "Sync unverified"
    if "Timestamp error" in issues:
        return "Stamp jitter"
    if "Prolonged gap" in issues and p["pull_timeout_ms"] and any(
            c.get("processing", p)["pull_timeout_ms"] for c in cases):
        return "Blocking read"
    if "Prolonged gap" in issues:
        return "Long pause"
    if any(s.get("update_pending") or (s.get("skipped") and
           s.get("timing", {}).get("skipped", {}).get("state") != "brief") for s in rows):
        return "Missed updates"
    if any(s.get("late_at_read") for s in rows) and "Result age" in issues:
        return "Late delivery"
    if any(s.get("unfinished") or s.get("rejected") for s in rows) or "Result age" in issues:
        return "Consumer delay"
    if any(c.get("cpu_over") for c in cases):
        return "CPU budget"
    if "Transport latency" in issues or "Sample age" in issues:
        if cfg["mode"] == "simulated" and cfg["simulation"]["link_ms"]:
            return "Link delay"
        if p["pull_timeout_ms"] and any(c.get("processing", p)["pull_timeout_ms"] for c in cases):
            return "Blocking read"
        return "Late delivery"
    if "Recording ended before timing" in issues:
        return "Recovery unverified"
    if all(c["status"] == "pass" for c in cases):
        return "Within limits"
    return "Insufficient evidence"


def _grade(baseline, retries, expected):
    def usable(c):
        return (c["streams"] and c.get("cleanup") == "clean"
                and all(s["count"] > 0 for s in c["streams"]))

    if len(baseline) != expected:
        return "unknown"
    if all(c["status"] == "pass" and usable(c) for c in baseline):
        return "pass"
    if len(retries) != expected or not all(usable(c) for c in baseline + retries):
        return "unknown"
    if any(c["status"] == "fail" for c in retries):
        return "fail"
    if any(c["status"] == "unknown" for c in baseline + retries):
        return "unknown"
    if all(c["status"] == "pass" for c in retries):
        return "recovered"
    return "unknown"


def qualify(data, cfg, jobs, *, recorded=None):
    """A missing repeat can never qualify a configuration."""
    points = []
    step = cfg["repeats"]
    for start in range(0, len(jobs), step):
        specs = jobs[start]
        before = data["cases"][start:start + step]
        rounds = [c["number"] for c in before]
        after = [c for c in data["retests"] if c["number"] in rounds]
        level = _grade(before, after, step)
        if not cfg["recovery"]["enabled"] and any(c["status"] == "fail" for c in before):
            level = "fail"
        if recorded is not None:
            level = recorded[start + 1]
        cause = diagnose(before, cfg)
        _, advice = finding(cause, cfg)
        label = (f'{specs[0]["channels"]} ch × {specs[0]["rate"]:g} Hz' if len(specs) == 1
                 else f'{len(specs)} streams · {sum(s["channels"] for s in specs)} ch')
        remaining = diagnose(after, cfg) if after else None
        points.append(dict(label=label, work_ms=specs[0]["work_ms"], channels=[s["channels"] for s in specs],
                           rates=[s["rate"] for s in specs], rounds=rounds, level=level, cause=cause, advice=advice,
                           remaining=remaining, methods=after[0]["methods"] if after else [],
                           processing_limit=processing_limit(after or before, cfg),
                           before=evidence(before, cfg["strict_timing"]),
                           after=evidence(after, cfg["strict_timing"]) if after else None))
    counts = Counter(p["level"] for p in points)
    decision = ("cancelled" if data["status"] == "cancelled" else "fail" if counts["fail"]
                else "unknown" if counts["unknown"] else "recovered" if counts["recovered"] else "pass")
    data.update(operating_points=points, decision=decision)
