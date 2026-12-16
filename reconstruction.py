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


def evidence(cases, strict):
    """Worst measured repeat per column. Counts cover every repeat."""
    suffix = "_max_ms" if strict else "_ms"
    rows = [s for c in cases for s in c["streams"]]
    maxima = {k: worst(cases, k + suffix) for k in ("age", "latency", "result", "timestamp")}
    # Older saved trials have only the signed p95 and peak columns.
    for key in ("age", "result"):
        score = worst(cases, key + "_checked_ms")
        if score is not None:
            maxima[key] = score
    for k in ("cpu_percent", "drain_ms"):
        maxima[k] = max((c[k] for c in cases if c.get(k) is not None), default=None)
    maxima.update(drift=worst(cases, "peak_drift_ms"),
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
    return maxima


def diagnose(cases, cfg):
    """Identify observable failure modes without guessing a physical root cause."""
    p = cfg["processing"]
    rows = [s for c in cases for s in c["streams"]]
    issues = " ".join(msg for s in rows for msg in s["issues"])
    if any(not c["streams"] or c.get("cleanup") not in (None, "clean") for c in cases):
        return "Connection", "Check the outlet ID and network. A reconnect cannot replay missed data."
    if "No complete online window" in issues:
        return "Window incomplete", "Use a longer trial so the first window can fill."
    if any(s.get("mismatches") for s in rows):
        return "Changed signal", "Check the sender format and verify channel order."
    if "Source timestamps" in issues:
        return "Source time stamps", "Check sample order and the device counter before interpreting delays."
    if any(s.get("missing") or s.get("gaps") for s in rows):
        return "Discontinuity", "Inspect counters and preserve gaps. Restart any affected analysis window."
    if "is negative" in issues or "Clock correction" in issues:
        return "Clock alignment", "Verify source timestamps and align both computers before measuring time."
    if "Sampling rate error" in issues or "Accumulated drift" in issues:
        return "Source drift", "Verify the device clock. Use a shared clock or resample a separate copy."
    if any(c["sync"]["status"] == "fail" for c in cases):
        return "Stream skew", "Check signal path delays with shared pulses. Consider a wired trigger."
    if any(c["sync"]["status"] == "unknown" and c["status"] == "unknown" for c in cases):
        if cfg["mode"] == "real":
            return "Sync unverified", "Record shared pulses on every device. Check the sampling resolution."
        return "Sync unverified", "Increase trial length so the streams overlap."
    if "Timestamp error" in issues:
        return "Stamp jitter", "Compare LSL smoothing with the raw reference, including startup peaks."
    if any(s.get("skipped") or s.get("update_pending") for s in rows):
        return "Missed updates", "Compare samples per read with samples per step, then inspect worker time."
    if any(s.get("late_at_read") for s in rows) and "Result age" in issues:
        return "Late delivery", "Some window endpoints were already late when read. Check sender batching."
    if any(s.get("unfinished") or s.get("rejected") for s in rows) or "Result age" in issues:
        return "Consumer delay", "Batch fixed costs only if permitted. Otherwise reduce work per input."
    if any(c.get("cpu_over") for c in cases):
        return "CPU budget", "Reduce work or reserve more CPU. Faster polling can cost extra CPU."
    if "Transport latency" in issues or "Sample age" in issues or "Prolonged gap" in issues:
        if cfg["mode"] == "simulated" and cfg["simulation"]["link_ms"]:
            return "Link delay", "Compare native transit with the added delay. Test a wired link on site."
        if p["pull_timeout_ms"] and any(c.get("processing", p)["pull_timeout_ms"] for c in cases):
            return "Blocking read", "Try nonblocking reads. Compare the oldest and newest samples in each batch."
        return "Late delivery", "Check batching, scheduling and link load with a timed probe."
    if all(c["status"] == "pass" for c in cases):
        return "Within limits", "Keep this setup and verify longer runs under representative load."
    return "Insufficient evidence", "Inspect trial diagnostics and repeat with a continuous reference."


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
        cause, advice = diagnose(before, cfg) if before else ("Untested", "Complete the baseline first.")
        label = (f'{specs[0]["channels"]} ch × {specs[0]["rate"]:g} Hz' if len(specs) == 1
                 else f'{len(specs)} streams · {sum(s["channels"] for s in specs)} ch')
        remaining = diagnose(after, cfg)[0] if after else None
        points.append(dict(label=label, work_ms=specs[0]["work_ms"], channels=[s["channels"] for s in specs],
                           rates=[s["rate"] for s in specs], rounds=rounds, level=level, cause=cause, advice=advice,
                           remaining=remaining, methods=after[0]["methods"] if after else [],
                           before=evidence(before, cfg["strict_timing"]),
                           after=evidence(after, cfg["strict_timing"]) if after else None))
    counts = Counter(p["level"] for p in points)
    decision = ("cancelled" if data["status"] == "cancelled" else "fail" if counts["fail"]
                else "unknown" if counts["unknown"] else "recovered" if counts["recovered"] else "pass")
    data.update(operating_points=points, decision=decision)
