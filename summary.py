"""Compact, shareable results without waveform data or device identifiers."""
from collections import Counter
from html import escape
import json
from pathlib import Path

from settings import BASE
from trends import comparisons, coordinates, describe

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
    if not source.exists() and (path / "metrics.csv").is_file():
        from saved import from_csv
        return from_csv(path)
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


LEVEL = {"pass": "Passed", "recovered": "Passed after changes", "fail": "Failed", "unknown": "Not verified"}
SYMBOL = {"pass": "✓", "recovered": "↻", "fail": "×", "unknown": "?"}

# Each message distinguishes a measured symptom from a suggested next step.
FINDINGS = {
    "Within limits": ("All checks passed", "Keep these settings."),
    "Consumer delay": ("Result arrived late", "Reduce work per update or process fewer channels."),
    "Missed updates": ("Updates were skipped", "Shorten the calculation or allow more time between updates."),
    "Source drift": ("Sampling clock drifted", "Check the device clock. Resample a copy if necessary."),
    "Stream skew": ("Signals did not line up", "Record a shared trigger on both devices."),
    "Stamp jitter": ("Time stamps varied", "Check the original time stamps and the first few seconds."),
    "Blocking read": ("Reader waited too long", "Read the available data immediately."),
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
    "Untested": ("Test incomplete", "Finish the remaining runs."),
}


def _indicator(p, d):
    a, limits = p["before"], d["limits"]
    cause = p["cause"]
    if cause in ("Source time stamps", "Discontinuity") and d["mode"] == "real":
        if a["skipped"]:
            return "skipped", "Skipped updates", 0, ""
        return "age", "Time to read", limits["age_ms"], " ms"
    if cause in ("Connection", "Sync unverified", "Window incomplete", "Untested", "Clock alignment"):
        return None, "No reliable measurement", None, ""
    if cause == "CPU budget":
        return "cpu_percent", "Processor use", d["recovery"]["cpu_percent"], "%"
    if cause == "Consumer delay" and a["unfinished"] and (a["result"] or 0) <= limits["result_ms"]:
        return "unfinished", "Unfinished samples", 0, ""
    if cause == "Source drift" and (a["drift"] or 0) <= limits["drift_ms"]:
        return "ppm", "Rate error", limits["drift_ppm"], " ppm"
    indicators = {
        "Source drift": ("drift", "Accumulated drift"), "Stream skew": ("sync", "Time between signals"),
        "Stamp jitter": ("timestamp", "Time stamp error"), "Missed updates": ("skipped", "Skipped updates"),
        "Discontinuity": ("missing", "Missing samples"), "Changed signal": ("mismatches", "Changed rows"),
        "Consumer delay": ("result", "Time to result")}
    if cause in indicators:
        key, name = indicators[cause]
    elif cause == "Within limits" and a["sync"] is not None:
        key, name = "sync", "Time between signals"
    elif cause == "Within limits" and a["result"] is not None:
        key, name = "result", "Time to result"
    elif a["latency"] is None or ((a["age"] or 0) > limits["age_ms"] and a["latency"] <= limits["latency_ms"]):
        key, name = "age", "Time to read"
    else:
        key, name = "latency", "Delivery time"
    if key in ("missing", "skipped", "mismatches"):
        return key, name, 0, ""
    return key, name, limits[key+"_ms"], " ms"


def _change(p, d):
    if not p["after"]:
        return ""
    retry = next(c for c in d["retests"] if c["number"] in p["rounds"])
    changes = []
    if any(s.get("smooth") for s in retry["streams"]):
        changes.append("smoothed time stamps with LSL")
    if any(s.get("reconnect") for s in retry["streams"]):
        changes.append("enabled LSL reconnection")
    old, new = d["processing"], retry["processing"]
    if new["block_samples"] != old["block_samples"]:
        changes.append(f'grouped {new["block_samples"]} samples instead of {old["block_samples"]}')
    if old["pull_timeout_ms"]:
        changes.append(f'removed the {fmt(old["pull_timeout_ms"])} ms read wait')
    if old["pull_max_samples"]:
        changes.append("let the reader choose a group size")
    changes.append("checked for data more often")
    return "We " + (", ".join(changes[:-1]) + " and " if len(changes)>1 else "") + changes[-1] + "."


def _finding(p, d):
    title, tip = FINDINGS.get(p["cause"], ("Incomplete measurement", "Check the detailed results."))
    if p["cause"] == "Consumer delay" and not any(d["processing"].get(k) for k in ("window_ms", "window_samples")):
        title, tip = "Processing fell behind", "Reduce work per chunk or use a faster worker."
    if p["level"] == "unknown" and p["cause"] == "Within limits":
        title, tip = FINDINGS["Untested"]
    if p["cause"] == "Missed updates":
        tip = "Compare the read size with the update step. Check processing time too."
    if p["cause"] == "Discontinuity" and d["mode"] == "real":
        title, tip = "Irregular sample times", "Check the device counter before assuming data loss."
    change = _change(p, d)
    if p["level"] == "recovered":
        tip = "Confirm with a longer run." if p["cause"] != "Stamp jitter" else "Check startup delays too."
    if p["level"] == "fail" and p.get("remaining") not in (None, p["cause"]):
        other, tip = FINDINGS.get(p["remaining"], ("Another check failed", tip))
        change += f" {other} on retry."
    return title, change, tip


def _badge(level):
    return f'<span class="verdict {level}">{SYMBOL[level]} {LEVEL[level]}</span>'


def _label(p, many):
    return escape(p["label"]) + (f' · {fmt(p["work_ms"])} ms of work' if many else "")


def _values(p, d):
    key, label, limit, unit = _indicator(p, d)
    target = ("≤ " if limit else "") + fmt(limit) + unit if limit is not None else "—"
    def cell(data):
        v = data.get(key) if data else None
        if v is None:
            return "—"
        return f'<b class="over">{fmt(v)}{unit}</b>' if v > limit else fmt(v) + unit
    return label, target, cell(p["before"]), cell(p["after"])


def _table(d, points, many, *, combined=False):
    lines = []
    previous = None
    for p in points:
        title, change, tip = _finding(p, d)
        what, goal, first, retry = _values(p, d)
        advice = (change + " " + tip).strip()
        label = _label(p, many)
        if combined:
            label = escape(d.get("label") or ("Stress test" if d["test"] == "stress" else "Synchronization")) + " · " + label
        lines.append(f'<tr><td><strong>{label}</strong><small>{what}</small></td>'
                     f'<td data-k="Target">{goal}</td><td data-k="First run">{first}</td>'
                     f'<td data-k="Retry">{retry}</td><td>{_badge(p["level"])}</td></tr>')
        if p["level"] != "pass" and (combined or previous != (title, advice)):
            lines.append(f'<tr class="action"><td colspan="5"><b>{title}.</b> {advice}</td></tr>')
        previous = (title, advice) if p["level"] != "pass" else None
    if combined:
        return "".join(lines)
    return _wrap("".join(lines))


def _wrap(body):
    return ('<table class="outcomes"><thead><tr><th>Setting &amp; check</th><th>Target</th>'
            '<th>First run</th><th>Retry</th><th>Result</th></tr></thead><tbody>'
            + body + "</tbody></table>")


def _profile(d, many):
    p = d["processing"]
    if p.get("window_ms"):
        mode = f'{fmt(p["window_ms"]/1000)} s window updated every {fmt(p["step_ms"])} ms'
    elif p["window_samples"]:
        mode = f'{p["window_samples"]} samples updated every {p["block_samples"]} samples'
    elif p["delay_ms"]:
        mode = f'{p["block_samples"]} samples per calculation'
    else:
        return "Receive only"
    return mode if many else mode + f' · {fmt(p["delay_ms"])} ms of work per update'


def _matrix(points, many):
    """One color map per work time. Use individual labels for every measured point."""
    maps = []
    for cost in sorted({p["work_ms"] for p in points}):
        rows = [p for p in points if p["work_ms"] == cost]
        channels = sorted({p["channels"][0] for p in rows})
        rates = sorted({p["rates"][0] for p in rows})
        lookup = {coordinates(p)[:2]:p for p in rows}
        if many:
            maps.append(f'<div class="matrixlabel">{fmt(cost)} ms of work per update</div>')
        for start in range(0, len(rates), 8):
            group = rates[start:start+8]
            cells = ['<span></span>'] + [f'<span>{fmt(v)} Hz</span>' for v in group]
            for ch in channels:
                cells.append(f'<span>{ch} ch</span>')
                for rate in group:
                    p = lookup.get((ch, rate))
                    state = p["level"] if p else "unknown"
                    cells.append(f'<b class="{state}" title="{LEVEL[state]}">{SYMBOL[state]}</b>')
            maps.append(f'<div class="matrix" style="--cols:{len(group)}">{"".join(cells)}</div>')
    return "".join(maps)


def _bars(points, d, line):
    """Plot baseline and retry on the same axis. Never impute a missing retry."""
    axis = ("channels", "rate", "processing").index(line["axis"])
    points = sorted(points, key=lambda p: coordinates(p)[axis])
    key = next((k for k in ("result", "latency", "age") if all(
        p["before"].get(k) is not None for p in points)), None)
    if key is None:
        return ""
    metric = {"result": "Time to result", "latency": "Send to read", "age": "Record to read"}[key]
    target = d["limits"][key+"_ms"]
    scale = max([.01, target]+[abs(p[phase][key]) for p in points for phase in ("before", "after")
                               if p[phase] and p[phase].get(key) is not None])*1.2
    caption = ["Channels", "Sampling rate (Hz)", "Work per update (ms)"][axis]
    bars = []
    paired = any(p["after"] for p in points)
    for p in points:
        x = fmt(coordinates(p)[axis])
        group = []
        for phase in ("before", "after") if paired else ("before",):
            y = (p[phase] or {}).get(key)
            if y is None:
                group.append('<span class="bar absent"></span>')
                continue
            value = fmt(y if abs(y-target)<.01 else round(y, 2))
            color = "late" if y > target else "ok" if y >= 0 else "uncertain"
            group.append(f'<span class="bar {phase} {color}" style="height:{100*max(0,y)/scale:.3f}%">'
                         f'<i>{value}</i></span>')
        bars.append(f'<div class="column">{"".join(group)}<strong>{x}</strong></div>')
    legend = "Left = baseline · striped = retry · " if paired else "Baseline · "
    info = ""
    if key == "result":
        window = d["processing"].get("window_ms") or d["processing"].get("window_samples")
        start = "the newest sample in each window" if window else "each processed sample"
        info = f'<div class="scope">From {start} to the end of the calculation, including delivery and waiting.</div>'
    return (f'<div class="plotlabel">{metric} (ms) · {legend}dashed line = {fmt(target)} ms target</div>'
            + info + f'<div class="chartscroll"><div class="columns{" paired" if paired else ""}" style="--n:{len(bars)}">'
            f'{"".join(bars)}<div class="target" style="bottom:{100*target/scale:.3f}%"></div></div>'
            f'<div class="axis">{caption}</div></div>')


def _comparison(d, points, many):
    """Per setting. Counts span all repeats, delays use the same rule as the verdict."""
    if not any(p["after"] for p in points):
        return ""
    limits = d["limits"]
    fresh = limits.get("freshness")
    columns = [("latency", "Send → read", limits["latency_ms"]),
               ("age", "Newest → read" if fresh else "Record → read", limits["age_ms"])]
    if not fresh:
        columns.append(("newest", "Newest → read", None))
    columns.extend([("result", "Record → result", limits["result_ms"]), ("skipped", "Skipped updates", 0)])
    phases = []
    for p in points:
        if not p["after"]:
            continue
        row = []
        for cases, evidence in [(d["cases"], p["before"]), (d["retests"], p["after"])]:
            streams = [s for c in cases if c["number"] in p["rounds"] for s in c["streams"]]
            newest = "newest_max_ms" if d["strict_timing"] else "newest_age_ms"
            values = dict(evidence, newest=worst(streams, newest))
            if not any(s.get("skipped") is not None for s in streams):
                values["skipped"] = None
            # A mixed group with one timed probe cannot speak for the other senders.
            if not streams or any(s.get("latency_ms") is None for s in streams):
                values["latency"] = None
            row.append(values)
        phases.append((p, *row))
    columns = [(k, label, limit) for k,label,limit in columns
               if any(a.get(k) is not None or b.get(k) is not None for _,a,b in phases)]
    if not columns:
        return ""
    heads = ["Setting"]
    for key, name, limit in columns:
        unit = "" if key == "skipped" else " ms"
        target = "Reference" if limit is None else "≤ " + fmt(limit) + unit
        heads.append(name + "<small>" + target + "</small>")
    lines = ["<tr>" + "".join(f"<th>{name}</th>" for name in heads) + "</tr>"]
    for p, a, b in phases:
        cells = [f'<td>{_label(p, many)}</td>']
        for k, name, limit in columns:
            x, y = a.get(k), b.get(k)
            def value(v):
                if v is not None and limit is not None and v > limit:
                    return f'<b class="over">{fmt(v)}</b>'
                return fmt(v)
            change = "—"
            if x is not None and y is not None and a["completed"] == b["completed"] == d["repeats"]:
                diff = y - x
                change = "No change" if not diff else ("+" if diff > 0 else "−") + fmt(abs(diff))
            target = "" if limit is None else " ≤ " + fmt(limit) + ("" if k == "skipped" else " ms")
            cells.append(f'<td data-label="{name}{target}">{value(x)} → {value(y)}<small>{change}</small></td>')
        lines.append("<tr>" + "".join(cells) + "</tr>")
    return ('<div class="matrixlabel">Baseline → retry · change below each pair</div>'
            '<table class="delta">' + "".join(lines) + '</table>'
            '<div class="scope">Times in ms. A minus sign means less time or fewer skips. Skips are totals.</div>')


def _warnings(d):
    rows = [s for c in d["cases"] + d.get("retests", []) for s in c["streams"]]
    if not rows or d["mode"] != "real":
        return ""
    notes = []
    if any(s.get("latency_ms") is None for s in rows):
        notes.append("Send to read unavailable for untimed sources. Record to read includes waiting at the device.")
    if any(any("Source timestamps" in msg or "Clock correction" in msg or "is negative" in msg
               for msg in s["issues"]) for s in rows):
        notes.append("Check source time stamps. Treat affected delays as estimates. Clock correction cannot fix sample order.")
    if len(d["operating_points"][0]["channels"]) == 1:
        notes.append("One stream. Synchronization between devices was not tested.")
    if any(s.get("skipped") for s in rows):
        grouped = [s for s in rows if s.get("step_samples") and s.get("read_size") is not None]
        if grouped and len({s["step_samples"] for s in grouped}) == 1:
            step = grouped[0]["step_samples"]
            larger = sum(s["read_size"] > step for s in grouped)
            if larger:
                notes.append(f"Median read size exceeded the {fmt(step)}-sample step in {larger}/{len(grouped)} runs. "
                             "Try smaller sender chunks to reduce skipped updates.")
    return '<div class="scope">' + " ".join(notes) + '</div>' if notes else ""



def _timing_counts(d):
    """Count runs, not observations. One failed source is enough to miss a deadline."""
    lines = []
    for cases, label in ((d["cases"], "Baseline"), (d["retests"], "Retry")):
        if len(cases) < 2:
            continue
        tests = []
        for field, issue, title in [("age_ms", "Sample age", "read"), ("result_ms", "Result age", "result")]:
            measured = [c for c in cases if any(s.get(field) is not None for s in c["streams"])]
            if measured:
                failed = sum(any(issue in msg and "exceeds" in msg for s in c["streams"]
                                 for msg in s["issues"]) for c in measured)
                tests.append(f"{title} {failed}/{len(measured)}")
        if tests:
            lines.append(f'{label} · ' + ", ".join(tests))
    if not lines:
        return ""
    return '<div class="scope">Runs over the time limit &nbsp; ' + ' &nbsp; | &nbsp; '.join(lines) + '</div>'


def _overview(d, combined):
    points = [dict(p, work_ms=p.get("work_ms", d["processing"]["delay_ms"])) for p in d["operating_points"]]
    many = len({p["work_ms"] for p in points}) > 1
    lines = list(comparisons(points))
    # Prefer changes in outcome. Show all the controlled comparisons on demand.
    lines.sort(key=lambda t: (not t["initial"]["reversal"], t["initial"]["first"] is None,
                              t["initial"]["last"] is None))
    title = "Stress test" if d["test"] == "stress" else "Synchronization"
    if d["mode"] == "real" and len(points[0]["channels"]) == 1:
        title = "Single signal test"
    head = escape(d.get("label") or title)
    if d["test"] == "sync":
        for line in lines:
            if len(points[0]["channels"]) > 1:
                line["context"] = escape(points[0]["label"])
    mode = "Local simulation" if d["mode"] == "simulated" else "Live LSL"
    rule = "Worst peak" if d["strict_timing"] else "Worst p95 across streams and repeats"
    if d["limits"].get("freshness"):
        rule = "Worst absolute peaks for newest sample at read and completed results"
    out = [f'<div class="trialtitle">{head}</div><div class="scope">{mode} · {_profile(d, many)}'
           f' · {fmt(d["duration"])} s × {d["repeats"]} · {rule}</div>']
    if d.get("archived"):
        out.append('<div class="scope">Saved CSV · Original verdicts. Raw time stamps and waveforms were not available.</div>')
    if not combined:
        out.append(_warnings(d))
    if lines:
        # Distinguish an all-pass range from settings at which no test passed.
        limit = 1 if combined or lines[0]["initial"]["last"] is not None else 2
        for line in lines[:limit]:
            out.append(f'<div class="trend"><strong>{line["context"]}</strong> · {describe(line)}</div>')
    single = len(lines) == 1 and len(points) <= 12
    if single and (not combined or many):
        out.append(_bars(points, d, lines[0]))
    dense = len(points) > (3 if combined else 6)
    if (dense or many) and not single and d["test"] == "stress":
        out.append(_matrix(points, many))
    if dense:
        # Keep a sample at each change in outcome and for each distinct failure.
        selected = {}
        for p in points:
            key = p["level"], p["cause"], p["remaining"], _change(p, d)
            if key not in selected or p["level"] == "pass":
                selected[key] = p
        focus = list(selected.values())
    else:
        focus = points
    if len(focus) < len(points):
        out.append('<div class="matrixlabel">Selected results · expand measurements for every setting</div>')
    if combined and len(points) <= 3:
        out = [_table(d, focus, many, combined=True)]
    else:
        out.append(_table(d, focus, many))
    comparison = _comparison(d, points, many)
    prominent = not combined and len(points) <= 4
    if prominent:
        out.append(comparison)
        if d["mode"] == "real":
            out.append(_timing_counts(d))
    if not combined and len(points) == 1:
        out.append(_checks(d, points[0]))
    expanded = "".join(f'<p><b>{v["context"]}</b> · {describe(v)}</p>' for v in lines)
    expanded += _table(d, points, many)
    if not prominent:
        expanded += _warnings(d) + comparison
    if not prominent or d["mode"] != "real":
        expanded += _timing_counts(d)
    if not combined and d["mode"] == "simulated":
        out.append('<div class="scope">These tests ran on one computer. Confirm the results on the actual network.</div>')
    return "".join(out), f'<div class="trialtitle">{head}</div>' + expanded


def _checks(d, p):
    """Show the other checks for a single setup without hiding group-level failures."""
    shown = _indicator(p, d)[0]
    rows = []
    for key, name, limit in [
            ("sync", "Time between signals", "sync_ms"), ("drift", "Accumulated drift", "drift_ms"),
            ("latency", "Send to read", "latency_ms"), ("age", "Record to read", "age_ms"),
            ("result", "Record to result", "result_ms")]:
        if p["after"] and key in ("age", "result", "latency"):
            continue
        if key == "age" and d["limits"].get("freshness"):
            name = "Newest to read"
        if key == shown or p["before"].get(key) is None:
            continue
        target = d["limits"][limit]
        a, b = p["before"][key], (p["after"] or {}).get(key)
        last = b if b is not None else a
        width = 100 * last / max(target*1.25, last, .001)
        state = "late" if last > target else "ok"
        values = fmt(a) + (" → " + fmt(b) if b is not None else "")
        rows.append(f'<div class="checkrow"><strong>{name}</strong><span class="meter">'
                    f'<i class="{state}" style="width:{width:.2f}%"></i></span>'
                    f'<span>{values} ms</span><span>≤ {fmt(target)} ms</span></div>')
    if not rows:
        return ""
    note = ('<p class="scope">Result time starts with the newest sample in each window and ends after processing.</p>'
            if d["processing"].get("window_ms") or d["processing"].get("window_samples") else "")
    return ('<div class="matrixlabel">Other timing checks · measured vs target</div>'
            + "".join(rows) + note)


def _combine(runs, sections):
    small, large = [], []
    for d, section in zip(runs, sections):
        if len(d["operating_points"]) > 3:
            large.append(section)
            continue
        small.append(section)
    heads = [_wrap("".join(small))] if small else []
    return heads + large


def _operating_sheet(runs):
    counts = Counter(p["level"] for d in runs for p in d["operating_points"])
    legend = "".join(f'<span class="verdict {k}">{SYMBOL[k]} {counts[k]} {v}</span>'
                     for k, v in LEVEL.items() if counts[k])
    sections, numbers = zip(*(_overview(d, len(runs)>1) for d in runs))
    if len(runs) > 1:
        sections = _combine(runs, sections)
        if all(d["mode"] == "simulated" for d in runs):
            sections.insert(0, '<div class="scope">Local simulations · Confirm on the target network.</div>')
    return (f'<div id="sheet"><div class="sheethead"><b><span>∿</span> LSL Bench</b>'
            f'<div>TEST RESULTS</div></div><div class="visual"><div class="legendrow">{legend}</div>'
            + "".join(sections) +
            '<p class="foot">Each setting must pass every repeat. Times show the worst repeat. '
            'Test between points before relying on a limit. '
            'A retry is a new recording. A dash means no measurement.</p></div>'
            '<details class="numeric"><summary>All measurements and trends by setting</summary>'
            + "".join(numbers) + '</details></div>')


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
    rows = "".join(_overview(run, False)[0] if run.get("operating_points") else _section(run, i)
                   for i, run in enumerate(runs, 1))
    return f'''<div id="sheet">
    <div class="sheethead"><b><span>∿</span> LSL Bench</b><div>PERFORMANCE REPORT &nbsp; / &nbsp; {len(runs)} {"TEST" if len(runs) == 1 else "TESTS"}</div></div>
    <div class="sheettitle">Test summary</div>
    <div class="stats">{stats}</div>
    <div class="legend"><b>! Over target</b> &nbsp; · &nbsp; — Unavailable &nbsp; · &nbsp; All delays in ms &nbsp; · &nbsp; Worst observed value per column</div>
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
