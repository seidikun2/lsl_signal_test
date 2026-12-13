"""Compact, shareable results without waveform data or device identifiers."""
from collections import Counter
from html import escape
import json
from pathlib import Path

from settings import BASE

STATE = {"pass": "Pass", "fail": "Fail", "unknown": "Review", "cancelled": "Canceled", "na": "N/A"}


def compact(data):
    """Keep summary fields only. Drop each signal window before combining reports."""
    result = dict(data)
    for key in ("cases", "retests"):
        result[key] = [
            dict(c, streams=[{k: v for k, v in s.items() if k != "series"} for s in c["streams"]])
            for c in data.get(key, [])
        ]
    return result


def load_run(directory):
    path = Path(directory)
    source = path / "overview.json"
    if not source.exists():
        source = path / "metrics.json"
    return compact(json.loads(source.read_text(encoding="utf-8")))


def fmt(n):
    if n is None:
        return "—"
    if 0 < abs(n) < .001:
        return "&lt;0.001" if n > 0 else "&gt;−0.001"
    return f"{n:,.3f}".rstrip("0").rstrip(".")


def badge(status):
    return f'<span class="result {status}">{STATE[status]}</span>'


def worst(rows, key):
    return max((s[key] for s in rows if s.get(key) is not None), key=abs, default=None)


def metric(rows, key, limit, issue):
    value = worst(rows, key)
    failed = any(any(issue in message for message in s.get("issues", [])) for s in rows)
    # Use the graded outcome, including clock precision, at threshold boundaries.
    critical = failed and value is not None and abs(value) > limit
    if critical:
        return f'<td class="excess" title="Limit {fmt(limit)}">{fmt(value)} !</td>'
    return f"<td>{fmt(value)}</td>"


def limits_text(data):
    limits = data["limits"]
    parts = [f'±{fmt(limits["drift_ppm"])} ppm', f'{fmt(limits["drift_ms"])} ms drift',
             f'{fmt(limits["age_ms"])} ms age']
    if data["mode"] == "simulated" or any(s.get("timed") for c in data["cases"] for s in c["streams"]):
        parts.append(f'{fmt(limits["latency_ms"])} ms transit')
    if any(data.get("processing", {}).get(k) for k in ("delay_ms", "window_samples", "window_ms")):
        parts.append(f'{fmt(limits["result_ms"])} ms result')
    if data["test"] == "sync":
        parts.append(f'{fmt(limits["sync_ms"])} ms skew')
    return " · ".join(parts)


def groups(data):
    """A load cell spans all repeats. Only the default equivalent EMGs share a row."""
    if data["test"] == "stress":
        for cell in sorted(data["grid"], key=lambda c: (c["channels"], c["rate"])):
            trials = [data["cases"][n - 1] for n in cell["rounds"]]
            rows = [s for c in trials for s in c["streams"]]
            passed = sum(c["status"] == "pass" for c in trials)
            yield ("Load", cell["channels"], cell["rate"], rows, cell["status"],
                   f'{passed}/{data["repeats"]}')
        return
    failed = {s["name"] for c in data["cases"] for s in c["streams"] if s["status"] != "pass"}
    by_source = {}
    for trial in data["cases"]:
        for s in trial["streams"]:
            name = s["name"]
            if (data["mode"] == "simulated" and s["kind"] == "EMG"
                    and name.startswith("EMG ") and name[4:].isdigit() and name not in failed):
                name = "EMG"
            key = (name, s["channels"], s["rate"], s["ppm"])
            by_source.setdefault(key, []).append(s)
    if not by_source and data["cases"]:
        for source in data["cases"][0].get("requested", []):
            yield source["name"], source["channels"], source["rate"], [], "fail", "0/" + str(len(data["cases"]))
    for (name, channels, rate, _), rows in by_source.items():
        labels = {s["name"] for s in rows}
        if len(labels) > 1:
            name += f" × {len(labels)}"
        else:
            name = rows[0]["name"]
        status = "fail" if any(s["status"] == "fail" for s in rows) else (
            "unknown" if any(s["status"] == "unknown" for s in rows) else "pass")
        passed = sum(s["status"] == "pass" for s in rows)
        yield name, channels, rate, rows, status, f"{passed}/{len(rows)}"


def _section(d, number):
    cases = d["cases"]
    sim = d["mode"] == "simulated"
    stress = d["test"] == "stress"
    shifted = any(s["ppm"] for c in cases for s in c["streams"])
    title = ("Load sweep" if stress else "Live LSL" if not sim else
             "Injected drift" if shifted else "Simulated baseline")
    limits = d["limits"]
    detail = []
    processing = d.get("processing", {})
    window = processing.get("window_samples", 0) or processing.get("window_ms", 0)
    active = bool(processing.get("delay_ms") or window)
    strict = d.get("strict_timing", False)
    unit = "max" if strict else "p95"
    suffix = "_max_ms" if strict else "_ms"
    setup = ["Local simulation" if sim else "Live LSL"]
    if sim:
        size = d.get("push_samples", 0)
        setup.append(f"{size} row{'s' if size != 1 else ''}/push" if size else "Auto push (~4 ms)")
    setup.append(f'{fmt(processing.get("pull_timeout_ms", 0))} ms pull timeout')
    if active:
        block = processing["block_samples"]
        task = f"window of {window} · step {block}" if window else f"{block} row{'s' if block != 1 else ''}"
        if processing.get("window_ms"):
            task = f'{fmt(window)} ms window · step {fmt(processing["step_ms"])} ms'
        setup.append(f'{fmt(processing["delay_ms"])} ms per {task}')
    else:
        setup.append("Read only")
    setup.append("Peak deadlines" if strict else "P95 deadlines")
    sync = [c["sync"] for c in cases if c["sync"]["status"] != "na"]
    if sync:
        grade = "fail" if any(s["status"] == "fail" for s in sync) else (
            "unknown" if any(s["status"] == "unknown" for s in sync) else "pass")
        skew = worst(sync, "max_ms")
        text = f"Skew {fmt(skew)} ms" if skew is not None else "Skew unavailable"
        detail.append(f'<strong class="{grade}">{text} · {STATE[grade]}</strong>')
    if stress and len(d["grid"]) > 1 and d["max_pass"] is not None:
        detail.append(f'Highest pass {fmt(d["max_pass"])} values/s')
    reason = set()
    for c in cases:
        if c.get("error"):
            reason.add(escape(c["error"]))
        for s in c["streams"]:
            for msg in s["issues"]:
                if msg.startswith(("Processing did not finish", "Online processing skipped")):
                    continue
                if "exceeds the limit" not in msg:
                    reason.add(escape(s["name"] + " · " + msg))
        if c["sync"]["status"] == "unknown":
            reason.add(escape(c["sync"]["method"]))
    date = escape(d["created"][:19].replace("T", " "))
    title = escape(d.get("label") or title)
    title_line = (f'<div class="run"><b>{number:02} &nbsp; {title}</b>'
                  f'<span>{date} UTC · {fmt(d["duration"])} s × {d.get("repeats", 1)}</span>'
                  f'<span class="right">{" ".join(detail)}</span>{badge(d["status"])}</div>')
    newest = any(s.get("newest_age_ms") is not None for c in cases for s in c["streams"])
    table = []
    for name, channels, rate, rows, status, passed in groups(d):
        verified = sim and rows and all(s["reconstructed"] for s in rows)
        match = "Exact" if verified else "Mismatch" if sim and rows else "—"
        table.append(
            f'<tr><td>{escape(name)}</td><td>{channels}</td><td>{fmt(rate)}</td>'
            + metric(rows, "drift_ppm", limits["drift_ppm"], "Sampling rate error")
            + metric(rows, "peak_drift_ms", limits["drift_ms"], "Accumulated drift")
            + metric(rows, "age" + suffix, limits["age_ms"], "Sample age")
            + (f'<td>{fmt(worst(rows, "newest_max_ms" if strict else "newest_age_ms"))}</td>' if newest else "")
            + metric(rows, "latency" + suffix, limits["latency_ms"], "Transport latency")
            + ((f'<td>{fmt(worst(rows, "queue_ms"))}</td>'
                + metric(rows, "result" + suffix, limits["result_ms"], "Result age"))
               if active else "")
            + f'<td class="{"fail" if match == "Mismatch" else ""}">{match}</td>'
            + f'<td>{passed}</td><td>{badge(status)}</td></tr>')
    if table:
        table = ['<table><thead><tr><th>Source</th><th>Ch</th><th>Hz</th><th>Rate ppm</th>'
                 f'<th>Drift ms</th><th>Age {unit}</th>'
                 + (f'<th>Newest {unit}</th>' if newest else "")
                 + f'<th>Transit {unit}</th>'
                 + (f'<th>Wait p95</th><th>Result {unit}</th>' if active else "")
                 + '<th>Signal</th><th>Passed</th><th>Grade</th></tr></thead><tbody>',
                 *table, '</tbody></table>']
    if active:
        unfinished = sum(s.get("unfinished") or 0 for c in cases for s in c["streams"])
        if window:
            updates = sum(s.get("updates") or 0 for c in cases for s in c["streams"])
            skipped = sum(s.get("skipped") or 0 for c in cases for s in c["streams"])
            reason.add(f"{updates:,} window results · {skipped:,} full steps skipped. Result age starts at the newest sample.")
        if unfinished:
            reason.add(f"{unfinished:,} received samples unfinished. Result times cover completed work only.")
    if not strict:
        for key, label in (("latency", "transit"), ("age", "read age"), ("result", "result age")):
            spikes = [s for c in cases for s in c["streams"] if s.get(key + "_over")
                      and s[key + "_ms"] <= limits[key + "_ms"]]
            if spikes:
                count = sum(s[key + "_over"] for s in spikes)
                reason.add(f"P95 passed with {count:,} late {label} observations (peak {fmt(worst(spikes, key + '_max_ms'))} ms).")
    if shifted:
        reason.add("Frequency offsets were injected on purpose to check drift detection.")
    if len(cases) != d["planned"]:
        reason.add(f'Only {len(cases)} of {d["planned"]} trials finished.')
    notes = f'<div class="why">{" ".join(sorted(reason))}</div>' if reason else ""
    return (title_line + '<div class="limits">' + ' · '.join(setup) + '</div>'
            + f'<div class="limits">Limits · {limits_text(d)}</div>' + "".join(table) + notes)


LEVEL = {"pass": "Direct", "recovered": "Recovered", "fail": "Outside", "unknown": "Review"}


def _indicator(point, d):
    by_cause = {
        "CPU budget": ("cpu_percent", "CPU %", d["recovery"]["cpu_percent"]),
        "Missed updates": ("skipped", "Skipped", 0),
        "Source drift": ("drift", "Drift", d["limits"]["drift_ms"]),
        "Stamp jitter": ("timestamp", "Stamp error", d["limits"]["timestamp_ms"]),
        "Stream skew": ("sync", "Skew", d["limits"]["sync_ms"]),
        "Discontinuity": ("missing", "Missing", 0),
        "Consumer delay": ("result", "Result age", d["limits"]["result_ms"]),
    }
    start = point["before"]
    if point["cause"] == "Consumer delay" and start["unfinished"] and (
            start["result"] is None or start["result"] <= d["limits"]["result_ms"]):
        return "unfinished", "Unfinished", 0
    if point["cause"] == "Source drift" and (start["drift"] or 0) <= d["limits"]["drift_ms"]:
        return "ppm", "Rate ppm", d["limits"]["drift_ppm"]
    if point["cause"] in by_cause:
        return by_cause[point["cause"]]
    if start["result"] is not None and point["level"] == "pass":
        return "result", "Result age", d["limits"]["result_ms"]
    if start["age"] is not None and (start["latency"] is None or
            (start["age"] > d["limits"]["age_ms"] and start["latency"] <= d["limits"]["latency_ms"])):
        return "age", "Read age", d["limits"]["age_ms"]
    return "latency", "Transit", d["limits"]["latency_ms"]


def _operating_section(d):
    settings = d["processing"]
    mode = "Local" if d["mode"] == "simulated" else "Live"
    title = escape(d.get("label") or ("Load sweep" if d["test"] == "stress" else "Stream group"))
    timing = "peak" if d["strict_timing"] else "p95"
    rows = []
    for p in d["operating_points"]:
        a, b = p["before"], p["after"]
        key, metric_name, limit = _indicator(p, d)
        def value(stage):
            v = stage.get(key) if stage else None
            late = v is not None and v > limit
            return f'<td class="{"excess" if late else ""}">{fmt(v)}{" !" if late else ""}</td>'
        def cost(stage):
            return fmt(round(stage["cpu_percent"], 1)) if stage and stage["cpu_percent"] is not None else "—"
        passed = f'{a["passed"]}/{d["repeats"]}'
        if b:
            passed += f' → {b["passed"]}/{d["repeats"]}'
        label = p["level"]
        rows.append(f'<tr><td>{escape(p["label"])}</td><td>{escape(p["cause"])}</td>'
                    f'<td>{metric_name} ≤ {fmt(limit)}</td>{value(a)}{value(b)}'
                    f'<td>{cost(a)}{(" → " + cost(b)) if b else ""}</td><td>{passed}</td>'
                    f'<td><span class="result {label}">{LEVEL[label]}</span></td></tr>')
    notes = []
    if d["retests"]:
        notes.append(f'Pull timeout {fmt(settings["pull_timeout_ms"])} → 0 ms'
                     if settings["pull_timeout_ms"] else "Nonblocking LSL drain")
        if any(s.get("smooth") for c in d["retests"] for s in c["streams"]):
            notes.append("LSL de-jitter and monotonic timestamps")
        blocks = {c["processing"]["block_samples"] for c in d["retests"]}
        if max(blocks) > settings["block_samples"]:
            notes.append(f'FIFO {settings["block_samples"]} → {max(blocks)} rows on overload')
    if settings["delay_ms"]:
        notes.append(f'{fmt(settings["delay_ms"])} ms/job')
    if settings.get("window_ms"):
        notes.append(f'{fmt(settings["window_ms"])} ms history · {fmt(settings["step_ms"])} ms updates')
    if d["mode"] == "simulated":
        sim = d["simulation"]
        if sim["link_ms"]:
            notes.append(f'Modeled link +{fmt(sim["link_ms"])} ms')
        if sim["gap_ms"]:
            notes.append(f'Modeled gap {fmt(sim["gap_ms"])} ms')
        if sim["jitter_periods"]:
            notes.append(f'±{fmt(sim["jitter_periods"])} periods')
        if sim["skew_ms"]:
            notes.append(f'Signal 2 lag {fmt(sim["skew_ms"])} ms')
    cpu = d["recovery"]["cpu_percent"]
    if cpu:
        notes.append(f'CPU limit {fmt(cpu)}%')
    if not d["strict_timing"]:
        for prefix, label in (("latency", "transit"), ("timestamp", "stamp error"),
                              ("age", "age"), ("result", "result age")):
            spikes = [s for c in d["cases"] + d["retests"] for s in c["streams"]
                      if s.get(prefix + "_over") and s[prefix + "_ms"] <= d["limits"][prefix + "_ms"]]
            if spikes:
                notes.append(f'P95 pass with {label} peak {fmt(worst(spikes, prefix + "_max_ms"))} ms')
                break
    if d["mode"] == "simulated" and not d["retests"] and not notes:
        notes.append("Read only" if not settings["window_samples"] else "Latest window")
    changes = " · ".join(notes)
    return (f'<div class="run"><b>{title}</b><span class="right">{mode} · {fmt(d["duration"])} s × '
            f'{d["repeats"]} · {timing} · {escape(d["created"][:10])}</span></div>'
            f'<div class="limits">{changes}</div>'
            '<table class="comparison"><thead><tr><th>Setting</th><th>Baseline</th><th>Indicator</th>'
            '<th>Before</th><th>Retry</th><th>CPU %</th><th>Passed</th><th>Use</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def _cue(p, d):
    cause = p["cause"]
    retry = next((r for r in d["retests"] if r["number"] in p["rounds"]), None)
    if cause == "Within limits":
        if d["processing"].get("window_ms") or d["processing"]["window_samples"]:
            return "Window on time", "Keep the current window and update interval."
        if d["processing"]["delay_ms"]:
            return "Queue stable", "Keep the current chunk size."
        return "Delivery on time", "Keep these settings. Confirm them on the target network."
    if cause == "Consumer delay":
        if d["processing"].get("window_ms") or d["processing"]["window_samples"]:
            return "Late window", "Reduce processing time per update. Check the latest sample age."
        if p["level"] == "recovered" and retry:
            size = retry["processing"]["block_samples"]
            if size > d["processing"]["block_samples"]:
                return "Queue cleared", f"Process {size} samples together and use nonblocking reads."
            return "Queue cleared", "Use nonblocking reads and drain pending chunks."
        return "Queue growing", "Reduce work per chunk or use a faster worker."
    if cause == "Stamp jitter" and p["level"] == "recovered":
        return "Timing smoothed", "Enable LSL de-jittering. Check the first updates separately."
    if cause == "Blocking read" and p["level"] == "recovered":
        return "Read delay fixed", "Use nonblocking reads. Process chunks as they arrive."
    if cause == "Connection":
        return "Connection lost", "Check the sender and network. Reconnect and mark any gap."
    if cause == "Discontinuity":
        return "Missing samples", "Keep receiving. Mark the gap and rebuild the next full window."
    if cause == "Stream skew":
        return "Signals misaligned", "Check both devices against a shared trigger."
    if cause == "Source drift":
        return "Clock drift", "Verify the source clock. Recalibrate or resample a copy."
    if cause == "Link delay":
        return "Delivery too slow", "Test a wired link. A faster reader cannot remove a fixed delay."
    if cause == "Missed updates":
        return "Skipped windows", "Shorten processing or allow more time between updates."
    return cause, p["advice"]


def _magnitudes(p, d):
    """Use one local scale per pair. The dotted mark is the allowed limit."""
    key, label, limit = _indicator(p, d)
    a, b = p["before"].get(key), (p["after"] or {}).get(key)
    if a is None or p["level"] == "unknown":
        return '<span class="no-data">Incomplete evidence</span>'
    scale = max((limit or 0) * 1.25, a, b or 0, .001)
    def line(v, y):
        if v is None:
            return ""
        color = "#d25357" if v > limit else "#0a9981"
        return (f'<rect x="3" y="{y}" width="132" height="6" rx="3" fill="#e7ebf3"/>'
                f'<rect x="3" y="{y}" width="{max(2,132*v/scale):.2f}" height="6" rx="3" fill="{color}"/>')
    mark = 3 + 132 * limit / scale
    units = " ms" if key in {"age", "result", "latency", "sync", "drift", "timestamp"} else ""
    info = f'{label} · {fmt(a)}' + (f' → {fmt(b)}' if b is not None else '') + f' · limit {fmt(limit)}{units}'
    return (f'<svg class="magnitude" viewBox="0 0 138 40" role="img" aria-label="{info}"><title>{info}</title>'
            + f'<text x="3" y="38" fill="#54617e" font-size="9">{label}</text>'
            + line(a, 5 if b is not None else 11) + line(b, 17)
            + f'<path d="M{mark:.2f} 1v26" stroke="#424c6a" stroke-dasharray="2 2" stroke-width="1.5"/></svg>')


def _symbol(state):
    shape = {"pass": "M5 12l5 5 9-10", "recovered": "M5 7v6h6 M5 13a7 7 0 1 1 3 5",
             "fail": "M7 7l10 10M17 7L7 17", "unknown": "M12 5v9M12 18v1"}[state]
    return (f'<svg viewBox="0 0 24 24" class="mark {state}" aria-hidden="true">'
            f'<path d="{shape}" stroke="currentColor" fill="none" stroke-width="2.4" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def visual(runs):
    lines = []
    counts = Counter(p["level"] for d in runs for p in d["operating_points"])
    legend = "".join(f'<span class="swatch {k}">{_symbol(k)}{counts[k]} {v}</span>'
                     for k, v in LEVEL.items() if counts[k])
    previous = None
    for d in runs:
        pts = d["operating_points"]
        work = d["processing"]
        if work.get("window_ms"):
            context = (f'Sliding window · {fmt(work["window_ms"]/1000)} s history · '
                       f'{fmt(work["delay_ms"])} ms of work every {fmt(work["step_ms"])} ms')
        elif work.get("window_samples"):
            context = f'Sliding window · {work["window_samples"]} samples'
        elif work["delay_ms"]:
            context = (f'Process every chunk · {work["block_samples"]} samples · '
                       f'{fmt(work["delay_ms"])} ms per chunk')
        else:
            context = "Receive only"
        if len(runs) > 1 and previous != context:
            lines.append(f'<div class="context">{context}</div>')
        previous = context
        if len(pts) > 4 and d["test"] == "stress":
            channels = sorted({p["channels"][0] for p in pts})
            rates = sorted({p["rates"][0] for p in pts})
            cells = {(p["channels"][0], p["rates"][0]):p for p in pts}
            grid = ''.join(f'<span>{fmt(r)} Hz</span>' for r in rates)
            for ch in channels:
                grid += f'<span>{ch} ch</span>'
                for r in rates:
                    p = cells[ch, r]
                    reason, remedy = _cue(p, d)
                    grid += (f'<div class="tile {p["level"]}" title="{escape(reason + ". " + remedy)}">'
                             f'{_symbol(p["level"])}{LEVEL[p["level"]]}</div>')
            lines.append(f'<div class="mapTitle">{escape(d["label"] or "Channel and rate sweep")}</div>'
                         f'<div class="mapScroll"><div class="rateMap" style="--cols:{len(rates)}">'
                         f'<span></span>{grid}</div></div>')
            if all(p["level"] == "pass" for p in pts):
                lines.append('<p class="mapNote">All tested loads passed. Confirm the same settings on the target network.</p>')
                continue
            # The map already identifies each combination. Explain each remedy once.
            actions = dict.fromkeys(_cue(p, d) for p in pts if p["level"] != "pass")
            for title, action in actions:
                lines.append(f'<p class="mapNote"><b>{escape(title)}</b> · {escape(action)}</p>')
            continue
        for p in pts:
            title, action = _cue(p, d)
            level = p["level"]
            label = p["label"]
            if d["test"] == "sync" and len(p["rates"]) > 1:
                label = f'{len(p["rates"])} simultaneous streams'
            if level == "unknown" and p["cause"] == "Within limits":
                title, action = "Incomplete test", "Finish all repeats before using this setting."
            if level == "fail" and p.get("remaining") not in (p["cause"], None):
                action = f'Retry still failed ({p["remaining"]}). Check the trial details.'
            lines.append(f'<div class="finding">{_symbol(level)}'
                         f'<div><strong>{escape(title)}</strong><small>{escape(label)}</small></div>'
                         f'{_magnitudes(p,d)}<span class="remedy">{escape(action)}</span>'
                         f'<span class="swatch {level}">{LEVEL[level]}</span></div>')
    return ('<div class="visual"><div class="swatches">'+legend+'</div>'
            '<div class="graphKey">Top bar · first run &nbsp; / &nbsp; Bottom bar · retry if needed &nbsp; / &nbsp; '
            'Dotted line · limit for that row</div>' + ''.join(lines) + '</div>')


def _operating_sheet(runs):
    numeric = _numbers_sheet(runs)
    return ('<div id="sheet"><div class="sheethead"><b><span>∿</span> LSL Bench</b>'
            '<div>REAL-TIME TEST</div></div><div class="sheettitle">What needs attention?</div>'
            + visual(runs) +
            '<div class="sheetfoot">Direct passed initially. Recovered passed with the change shown. '
            'Outside missed a limit. Each row has its own scale. Local tests exclude the physical network.</div>'
            '<details class="numeric"><summary>Measurements and limits</summary>'
            + numeric.replace('id="sheet"', 'class="numberSheet"') + '</details></div>')



def _numbers_sheet(runs):
    counts = Counter(p["level"] for d in runs for p in d["operating_points"])
    stages = sum(len(d["cases"]) for d in runs)
    retries = sum(len(d["retests"]) for d in runs)
    stats = "".join(f'<div class="stat {k}"><b>{counts[k]}</b>{v}</div>' for k, v in LEVEL.items())
    body = "".join(_operating_section(d) for d in runs)
    if len(runs) == 1:
        d = runs[0]
        if d["test"] == "sync":
            # Keep per-source measurements visible even if the group fails only on skew.
            for title, trials in (("Baseline sources", d["cases"]), ("Retry sources", d["retests"])):
                if not trials or not any(c["streams"] for c in trials):
                    continue
                rows = [s for c in trials for s in c["streams"]]
                lines = []
                for name in dict.fromkeys(s["name"] for s in rows):
                    sources = [s for s in rows if s["name"] == name]
                    first = sources[0]
                    vals = "".join(f"<td>{fmt(worst(sources, k))}</td>" for k in (
                        "drift_ppm", "peak_drift_ms", "age_ms", "latency_ms", "result_ms"))
                    state = ("fail" if any(s["status"] == "fail" for s in sources) else
                             "pass" if len(sources) == d["repeats"] and all(s["status"] == "pass" for s in sources)
                             else "unknown")
                    lines.append(f'<tr><td>{escape(name)}</td><td>{first["channels"]}</td>'
                                 f'<td>{fmt(first["rate"])}</td>{vals}<td>{badge(state)}</td></tr>')
                body += (f'<div class="run"><b>{title}</b></div><table><thead><tr><th>Source</th>'
                         '<th>Ch</th><th>Hz</th><th>Rate ppm</th><th>Drift</th><th>Age p95</th>'
                         '<th>Transit p95</th><th>Result p95</th><th>Checks</th></tr></thead><tbody>'
                         + "".join(lines) + "</tbody></table>")
    return f'''<div id="sheet">
    <div class="sheethead"><b><span>∿</span> LSL Bench</b>
    <div>{stages} BASELINE TRIALS &nbsp; / &nbsp; {retries} RETESTS</div></div>
    <div class="sheettitle">Real-time operating range</div>
    <div class="stats">{stats}</div>
    <div class="legend"><b>! Outside limit</b> · One row per setting · Delays in ms · Worst repeat · — No measurement</div>
    {body}
    <div class="sheetfoot"><strong>Direct</strong> passed all baseline repeats. <strong>Recovered</strong> passed every repeat with the change in place.
    <strong>Outside</strong> missed a requirement under the last tested policy. <strong>Review</strong> needs more evidence.
    One indicator is shown per row. All limits apply. CPU is acquisition process time as a percentage of one core.
    Arrows compare separate captures. Missing rows and skipped steps are totals.
    Local trials exclude the physical network. Results apply only to the tested settings.</div></div>'''


def sheet(runs):
    if runs and all(d.get("operating_points") for d in runs):
        return _operating_sheet(runs)
    tally = Counter(c["status"] for d in runs for c in d["cases"])
    planned = sum(d["planned"] for d in runs)
    missing = planned - sum(tally.values())
    stats = "".join(
        f'<div class="stat {state}"><b>{n}</b>{label}</div>'
        for state, n, label in [
            ("planned", planned, "Planned trials"), ("pass", tally["pass"], "Passed"),
            ("fail", tally["fail"], "Failed"), ("unknown", tally["unknown"] + missing, "Review / unfinished")
        ])
    rows = "".join(_operating_section(run) if run.get("operating_points") else _section(run, i)
                   for i, run in enumerate(runs, 1))
    return f'''<div id="sheet">
    <div class="sheethead"><b><span>∿</span> LSL Bench</b><div>PERFORMANCE REPORT &nbsp; / &nbsp; {len(runs)} {"TEST" if len(runs) == 1 else "TESTS"}</div></div>
    <div class="sheettitle">Test summary</div>
    <div class="stats">{stats}</div>
    <div class="legend"><b>! Outside limit</b> &nbsp; · &nbsp; — Unavailable &nbsp; · &nbsp; All delays in ms &nbsp; · &nbsp; Worst observed value per column</div>
    {rows}
    <div class="sheetfoot">The totals count baseline trials. Arrows compare baseline and retry. Source rows count stream checks. A load passes only if every repeat passes.
    Transit runs from push to read. Age starts at acquisition. Newest uses the last row of each read. Wait includes block assembly. Result age ends after processing.
    A local simulation uses a shared clock. Open the detailed report for peak delays and corrections.</div></div>'''


def standalone(runs):
    web = BASE / "web"
    css = (web / "summary.css").read_text(encoding="utf-8")
    js = (web / "summary.js").read_text(encoding="utf-8")
    return f'''<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>LSL Bench · Test summary</title><style>{css}</style>
    <body class="brief"><div class="sheetbuttons"><button onclick="print()">Print / Save PDF</button></div>
    {sheet(runs)}<script>{js}</script></body></html>'''
