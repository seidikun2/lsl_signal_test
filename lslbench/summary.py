"""Compact, shareable results without waveform data or device identifiers."""
from collections import Counter
from html import escape
import json
import math
from pathlib import Path

from lslbench.reconstruction import finding
from lslbench.settings import BASE
from lslbench.trends import AXES, comparisons, coordinates, describe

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
        from lslbench.saved import from_csv
        return from_csv(path)
    return compact(json.loads(source.read_text(encoding="utf-8")))


def fmt(n):
    if n is None:
        return "—"
    if 0 < abs(n) < .001:
        return "&lt;0.001" if n > 0 else "&gt;−0.001"
    return f"{n:,.3f}".rstrip("0").rstrip(".")


def worst(rows, key):
    return max((s[key] for s in rows if s.get(key) is not None), key=abs, default=None)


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


def _archive(d):
    """Small compatibility table for reports saved before the two-pass test."""
    rows = [s for c in d["cases"] for s in c["streams"]]
    strict = d.get("strict_timing")
    unit, suffix = ("max", "_max_ms") if strict else ("p95", "_ms")
    measures = [("drift_ppm", "Rate ppm", "drift_ppm", "Sampling rate"),
                ("peak_drift_ms", "Drift", "drift_ms", "Accumulated drift"),
                ("age" + suffix, "Read " + unit, "age_ms", "Sample age"),
                ("newest_max_ms" if strict else "newest_age_ms", "Latest in read " + unit, None, ""),
                ("latency" + suffix, "Transit " + unit, "latency_ms", "Transport latency"),
                ("result" + suffix, "Result " + unit, "result_ms", "Result age")]
    measures = [m for m in measures if any(s.get(m[0]) is not None for s in rows)]
    title = escape(d.get("label") or ("Live LSL" if d["mode"] == "real" else "Simulation"))
    body = [f'<div class="trialtitle">{title}</div><table><thead><tr><th>Signal</th><th>Ch</th><th>Hz</th>']
    body.extend(f'<th>{name}</th>' for _,name,_,_ in measures)
    body.append('<th>Passed</th><th>Status</th></tr></thead><tbody>')
    for name, channels, rate, group, state, passed in groups(d):
        body.append(f'<tr><td>{escape(name)}</td><td>{channels}</td><td>{fmt(rate)}</td>')
        for key, _, limit, reason in measures:
            value = worst(group, key)
            failed = limit and value is not None and abs(value) > d["limits"][limit] and any(
                reason in issue for s in group for issue in s["issues"])
            body.append(f'<td class="excess">{fmt(value)} !</td>' if failed else f'<td>{fmt(value)}</td>')
        body.append(f'<td>{passed}</td><td>{STATE[state]}</td></tr>')
    notes = {escape(c["error"]) for c in d["cases"] if c.get("error")}
    notes.update(escape(msg) for s in rows for msg in s["issues"] if "exceeds" not in msg)
    for c in d["cases"]:
        if c["sync"]["status"] != "na":
            skew = c["sync"]["max_ms"]
            notes.add("Skew unavailable" if skew is None else f"Skew {fmt(skew)} ms")
            if c["sync"]["status"] == "unknown":
                notes.add(escape(c["sync"]["method"]))
    unfinished = sum(s.get("unfinished") or 0 for s in rows)
    if unfinished:
        notes.add(f"{unfinished:,} received samples unfinished.")
    if not strict:
        for k, label in (("latency", "transit"), ("age", "read"), ("result", "result")):
            spikes = [s for s in rows if s.get(k+"_over") and s[k+"_ms"] <= d["limits"][k+"_ms"]]
            if spikes:
                n = sum(s[k+"_over"] for s in spikes)
                notes.add(f"P95 passed with {n} late {label} observations (peak {fmt(worst(spikes, k+'_max_ms'))} ms).")
    return "".join(body) + '</tbody></table><div class="scope">' + ' '.join(sorted(notes)) + '</div>'



LEVEL = {"pass": "Passed", "recovered": "Passed after changes", "fail": "Failed", "unknown": "Not verified"}
SYMBOL = {"pass": "✓", "recovered": "↻", "fail": "×", "unknown": "?"}

def _indicator(p, d):
    a, limits = p["before"], d["limits"]
    cause = p["cause"]
    if cause == "Blocking read" and limits.get("max_gap_ms") and (a["max_gap"] or 0) > limits["max_gap_ms"]:
        return "max_gap", "Longest wait for data", limits["max_gap_ms"], " ms"
    if cause == "Long pause" or (cause == "Within limits" and not limits.get("check_delays", True)):
        bound = limits.get("max_gap_ms")
        if bound is None and len(set(p["rates"])) == 1:
            bound = max(250, 4000 / p["rates"][0])
        return "max_gap", "Longest wait for data", bound, " ms"
    if cause in ("Source time stamps", "Discontinuity") and d["mode"] == "real":
        if a["skipped"]:
            return "skipped", "Skipped updates", 0, ""
        return None, "Check sample times", None, ""
    if cause in ("Recovery unverified", "Connection", "Sync unverified", "Window incomplete", "Untested", "Clock alignment"):
        return None, "No reliable measurement", None, ""
    if cause == "CPU budget":
        return "cpu_percent", "Processor use", d["recovery"]["cpu_percent"], "%"
    if cause == "Consumer delay" and a["unfinished"] and (a["result"] or 0) <= limits["result_ms"]:
        return "unfinished", "Unfinished samples", 0, ""
    if cause == "Source drift" and (a["drift"] or 0) <= limits["drift_ms"]:
        return "ppm", "Rate error", limits["drift_ppm"], " ppm"
    indicators = {
        "Source drift": ("drift", "Accumulated drift"), "Stream skew": ("sync", "Signal alignment"),
        "Stamp jitter": ("timestamp", "Time stamp error"), "Missed updates": ("skipped", "Skipped updates"),
        "Discontinuity": ("missing", "Missing samples"), "Changed signal": ("mismatches", "Changed rows"),
        "Consumer delay": ("result", "Recording to feedback")}
    if cause in indicators:
        key, name = indicators[cause]
    elif cause == "Within limits" and a["sync"] is not None:
        key, name = "sync", "Signal alignment"
    elif cause == "Within limits" and a["result"] is not None:
        key, name = "result", "Recording to feedback"
    elif a["latency"] is None or ((a["age"] or 0) > limits["age_ms"] and a["latency"] <= limits["latency_ms"]):
        key, name = "age", "Recording to app"
    else:
        key, name = "latency", "Delivery time"
    if key in ("missing", "skipped", "mismatches"):
        return key, name, 0, ""
    if key == "age" and limits.get("freshness"):
        name = "Latest in read → app"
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
        changes.append("restored the automatic limit per read")
    changes.append("checked for data more often")
    return "We " + (", ".join(changes[:-1]) + " and " if len(changes)>1 else "") + changes[-1] + "."


def _finding(p, d):
    incomplete = p["level"] == "unknown" and p["cause"] == "Within limits"
    title, tip = finding("Untested" if incomplete else p["cause"], d)
    change = _change(p, d)
    if p["level"] == "recovered":
        tip = "Confirm with a longer run." if p["cause"] != "Stamp jitter" else "Check startup delays too."
        if p["after"].get("alert", {}).get("state") == "brief":
            tip = "Some delays remain. Repeat for longer before adopting the change."
    if p["level"] == "fail" and p.get("remaining") not in (None, p["cause"]):
        other, tip = finding(p["remaining"], d)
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
        style = "briefdelay" if data.get("alert", {}).get("state") == "brief" else "over"
        return f'<b class="{style}">{fmt(v)}{unit}</b>' if limit is not None and v > limit else fmt(v) + unit
    return label, target, cell(p["before"]), cell(p["after"])


def _episode(event):
    check = {"pause": "delivery gaps", "latency": "send to app", "age": "recording to app",
             "result": "feedback", "skipped": "skipped updates"}[event["check"]]
    state = {"brief": "Brief · within tolerance", "persistent": "Continuous delay",
             "frequent": "Too frequent", "strict": "Strict limit", "unresolved": "Recovery unconfirmed"}[event["state"]]
    style = "briefdelay" if event["state"] in ("brief", "unresolved") else "over"
    share = 100 * event["late"] / max(1, event["total"])
    return (f'<b class="{style}">{state}</b> · {check} · {fmt(event["late"])}/{fmt(event["total"])} '
            f'({fmt(round(share, 1))}%) · longest sequence {fmt(round(event["longest_ms"], 2))} ms')


def _loop(p, d):
    """Report the slowest observed tails. Never infer a new pass from a suggested limit."""
    a, b = p["before"].get("loop"), (p["after"] or {}).get("loop")
    current = b if p["after"] else a
    if not (a or b):
        return ""
    sample = a or b
    period = fmt(sample["low"]) if sample["low"] == sample["high"] else fmt(sample["low"])+"–"+fmt(sample["high"])
    lines = [f'<div class="cycle"><strong>Feedback within one update · {period} ms</strong>']
    for label, x in (("Baseline", a), ("Retry", b)):
        if not x:
            continue
        pct = x["coverage"]
        color = "ok" if pct == 100 else "caution"
        score = "&gt;99.9" if 99.9 < pct < 100 else fmt(round(pct, 1))
        lines.append(f'<div class="cycleRow"><b>{label}</b><span><i class="{color}" style="width:{pct:.3f}%"></i></span>'
                     f'<b>{score}%</b><div>Window at app {fmt(round(x["arrival"], 2))} · Work {fmt(round(x["work"], 2))} · '
                     f'Feedback {fmt(round(x["feedback"], 2))} ms</div></div>')
    if not current or p["level"] == "unknown":
        tip = "Verify the signal and repeat before choosing a feedback limit."
    elif (p["after"] or p["before"])["skipped"]:
        tip = "A longer deadline cannot restore skipped updates."
        if current["work"] >= current["low"] and len(p["channels"]) == 1:
            tip += f' Reduce work or test a {math.ceil(current["peak"])} ms loop based on the observed peak.'
        else:
            tip += " Check sender grouping and reduce work per update."
    elif p["level"] == "fail":
        tip = "Resolve the failed checks before choosing a feedback limit."
    elif current["updates"] < 20:
        tip = "Repeat with at least 20 outputs per signal before choosing a feedback limit."
    else:
        bound = math.ceil(current["peak"])
        tip = f'Try <b>{bound} ms</b> for feedback if the application allows it. Observed peak {fmt(current["peak"])} ms.'
        if current["coverage"] < 100:
            tip += " For a result within every update, reduce delays or test a slower loop."
    detail = "Worst signal and repeat per metric. " if len(p["channels"]) > 1 or d["repeats"] > 1 else ""
    lines.append(f'<div>{tip}</div><small>{detail}Times are separate p95 values. Skips count as misses.</small></div>')
    return "".join(lines)


def _table(d, points, many, *, combined=False):
    lines = []
    previous = None
    for p in points:
        title, change, tip = _finding(p, d)
        what, goal, first, retry = _values(p, d)
        advice = (change + " " + tip).strip()
        label = _label(p, many)
        if combined:
            label = _title(d) + " · " + label
        lines.append(f'<tr><td><strong>{label}</strong><small>{what}</small></td>'
                     f'<td data-k="Target">{goal}</td><td data-k="Baseline">{first}</td>'
                     f'<td data-k="Retry">{retry}</td><td>{_badge(p["level"])}</td></tr>')
        if p["level"] != "pass" and (combined or previous != (title, advice)):
            lines.append(f'<tr class="action"><td colspan="5"><b>{title}.</b> {advice}</td></tr>')
        notices = []
        for phase, values in (("Baseline", p["before"]), ("Retry", p["after"])):
            alert = (values or {}).get("alert")
            if alert:
                notices.append(phase + " · " + _episode(alert))
        if notices:
            lines.append(f'<tr class="action"><td colspan="5">{"<br>".join(notices)}</td></tr>')
        previous = (title, advice) if p["level"] != "pass" else None
    if combined:
        return "".join(lines)
    return _wrap("".join(lines))


def _wrap(body):
    return ('<table class="outcomes"><thead><tr><th>Setting &amp; check</th><th>Target</th>'
            '<th>Baseline</th><th>Retry</th><th>Result</th></tr></thead><tbody>'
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
    return mode if many else mode + f' · {fmt(p["delay_ms"])} ms of processing per update'


def _matrix(points, many):
    """One color map per work time. Use individual labels for every measured point."""
    maps = []
    for cost in sorted({p["work_ms"] for p in points}):
        rows = [p for p in points if p["work_ms"] == cost]
        channels = sorted({p["channels"][0] for p in rows})
        rates = sorted({p["rates"][0] for p in rows})
        lookup = {coordinates(p)[:2]:p for p in rows}
        if many:
            maps.append(f'<div class="matrixlabel">{fmt(cost)} ms of processing per update</div>')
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
    axis = AXES.index(line["axis"])
    points = sorted(points, key=lambda p: coordinates(p)[axis])
    keys = ("result", "latency", "age") if d["limits"].get("check_delays", True) else ("max_gap",)
    key = next((k for k in keys if all(
        p["before"].get(k) is not None for p in points)), None)
    if key is None:
        return ""
    metric = {"result": "Recording to feedback", "latency": "Send to app", "age": "Recording to app",
              "max_gap": "Longest wait for data"}[key]
    target = d["limits"].get(key+"_ms")
    if target is None:
        return ""
    scale = max([.01, target]+[abs(p[phase][key]) for p in points for phase in ("before", "after")
                               if p[phase] and p[phase].get(key) is not None])*1.2
    caption = ["Channels", "Sampling rate (Hz)", "Processing time (ms)"][axis]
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
            brief = p[phase].get("alert", {}).get("state") == "brief"
            color = ("caution" if brief else "late") if y > target else "ok" if y >= 0 else "uncertain"
            group.append(f'<span class="bar {phase} {color}" style="height:{100*max(0,y)/scale:.3f}%">'
                         f'<i>{value}</i></span>')
        verdict = SYMBOL[p["level"]]
        bars.append(f'<div class="column">{"".join(group)}<strong>{x} {verdict}</strong></div>')
    legend = "Left = baseline · striped = retry · " if paired else "Baseline · "
    info = ""
    if key == "max_gap":
        info = '<div class="scope">Bars show pauses only. Symbols below include all checks, including missed updates.</div>'
    if key == "result":
        window = d["processing"].get("window_ms") or d["processing"].get("window_samples")
        start = "the most recent measurement in each window" if window else "each processed sample"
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
    columns = [("max_gap", "Longest wait", limits.get("max_gap_ms"))]
    if limits.get("check_delays", True):
        columns.extend([("latency", "Send → app", limits["latency_ms"]),
                        ("age", "Latest in read → app" if fresh else "Recording → app", limits["age_ms"]),
                        ("result", "Recording → feedback", limits["result_ms"])])
    else:
        columns.extend([("work", "Processing", None), ("latency", "Send → app", None)])
    columns.append(("skipped", "Skipped updates", None if limits.get("persistence_ms") else 0))
    phases = []
    for p in points:
        if not p["after"]:
            continue
        row = []
        for cases, evidence in [(d["cases"], p["before"]), (d["retests"], p["after"])]:
            streams = [s for c in cases if c["number"] in p["rounds"] for s in c["streams"]]
            values = dict(evidence)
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
            def value(v, phase):
                if v is not None and limit is not None and v > limit:
                    style = "briefdelay" if phase.get("alert", {}).get("state") == "brief" else "over"
                    return f'<b class="{style}">{fmt(v)}</b>'
                return fmt(v)
            change = "—"
            if x is not None and y is not None and a["completed"] == b["completed"] == d["repeats"]:
                diff = y - x
                change = "No change" if not diff else ("+" if diff > 0 else "−") + fmt(abs(diff))
            target = "" if limit is None else " ≤ " + fmt(limit) + ("" if k == "skipped" else " ms")
            cells.append(f'<td data-label="{name}{target}">{value(x, a)} → {value(y, b)}<small>{change}</small></td>')
        lines.append("<tr>" + "".join(cells) + "</tr>")
    timing = "Timing peaks" if "persistence_ms" in limits and limits.get("check_delays", True) else "Timing"
    return (f'<div class="matrixlabel">{timing} · Baseline → retry · change below each pair</div>'
            '<table class="delta">' + "".join(lines) + '</table>'
            '<div class="scope">Times in ms. A minus sign means less time or fewer skips. Skips are totals.</div>')


def _warnings(d):
    cases = d["cases"] + d.get("retests", [])
    rows = [s for c in cases for s in c["streams"]]
    if not rows:
        return ""
    if d["mode"] == "simulated":
        if all(c["streams"] for c in cases) and all(s.get("reconstructed") for s in rows):
            return '<div class="scope">✓ All sent samples and channel values matched on this computer.</div>'
        return ""
    notes = []
    if any(s.get("latency_ms") is None for s in rows):
        notes.append("Send to app unavailable for untimed sources. Recording to app includes waiting at the device.")
    if any(any("Source timestamps" in msg or "Clock correction" in msg or "is negative" in msg
               for msg in s["issues"]) for s in rows):
        notes.append("Check source time stamps. Treat affected delays as estimates. Clock correction cannot fix sample order.")
    if len(d["operating_points"][0]["channels"]) == 1:
        notes.append("One stream. Synchronization between devices was not tested.")
    if len(d["operating_points"][0]["channels"]) == 1 and any(s.get("skipped") for s in rows):
        grouped = [s for s in rows if s.get("step_samples") and s.get("read_size") is not None]
        if grouped and len({s["step_samples"] for s in grouped}) == 1:
            step = grouped[0]["step_samples"]
            larger = sum(s["read_size"] > step for s in grouped)
            if larger:
                notes.append(f"Median read size exceeded the {fmt(step)}-sample step in {larger}/{len(grouped)} runs. "
                             "Try smaller sender groups.")
                rate = d["operating_points"][0]["rates"][0]
                next_ms = 10 * math.ceil(100 * max(s["read_size"] for s in grouped) / rate)
                if d["processing"].get("window_ms", 0) >= next_ms:
                    notes.append(f"Or test a {fmt(next_ms)} ms update interval, rounded up from the largest "
                                 "median read at the nominal rate. This interval has not been verified.")
    return '<div class="scope">' + " ".join(notes) + '</div>' if notes else ""


def _timing_counts(d):
    """Count runs, not observations. One failed source is enough to miss a deadline."""
    if not d["limits"].get("check_delays", True):
        return ""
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


def _checks(d, p):
    """Show the other checks for a single setup without hiding group-level failures."""
    shown = _indicator(p, d)[0]
    rows = []
    for key, name, limit in [
            ("max_gap", "Longest wait for data", "max_gap_ms"),
            ("sync", "Signal alignment", "sync_ms"), ("drift", "Accumulated drift", "drift_ms"),
            ("latency", "Send to app", "latency_ms"), ("age", "Recording to app", "age_ms"),
            ("result", "Recording to feedback", "result_ms")]:
        if limit not in d["limits"]:
            continue
        if key in ("age", "result", "latency") and (p["after"] or not d["limits"].get("check_delays", True)):
            continue
        if key == "max_gap" and p["after"]:
            continue
        if key == "age" and d["limits"].get("freshness"):
            name = "Latest in read → app"
        if key == shown or p["before"].get(key) is None:
            continue
        target = d["limits"][limit]
        a, b = p["before"][key], (p["after"] or {}).get(key)
        last = b if b is not None else a
        width = 100 * max(0, last) / max(target*1.25, last, .001)
        short = (p["after"] or p["before"]).get("alert", {}).get("state") == "brief"
        state = ("caution" if short else "late") if last > target else "ok"
        values = fmt(a) + (" → " + fmt(b) if b is not None else "")
        rows.append(f'<div class="checkrow"><strong>{name}</strong><span class="meter">'
                    f'<i class="{state}" style="width:{width:.2f}%"></i></span>'
                    f'<span>{values} ms</span><span>≤ {fmt(target)} ms</span></div>')
    if not rows:
        return ""
    note = ""
    if d["limits"].get("check_delays", True):
        if d["processing"].get("window_ms") or d["processing"].get("window_samples"):
            note = '<p class="scope">Feedback delay starts at the most recent measurement in a window and ends after processing.</p>'
    elif p["before"].get("work") is not None and not p["after"]:
        note = (f'<p class="scope">Processing per signal · requested {fmt(p["work_ms"])} ms · '
                f'measured {fmt(p["before"]["work"])} ms (p95). '
                f'Skipped updates · {p["before"]["skipped"]}</p>')
    timing = "Timing peaks" if "persistence_ms" in d["limits"] else "Timing"
    if p["after"]:
        timing = "Signal checks"
    return (f'<div class="matrixlabel">{timing} · measured vs limit</div>'
            + "".join(rows) + note)


def _title(d):
    if d.get("label"):
        return escape(d["label"])
    if d["test"] == "stress":
        return "Stress test"
    return "Single signal test" if len(d["operating_points"][0]["channels"]) == 1 else "Synchronization"


def _overview(d, combined):
    points = [dict(p, work_ms=p.get("work_ms", d["processing"]["delay_ms"])) for p in d["operating_points"]]
    many = len({p["work_ms"] for p in points}) > 1
    lines = sorted(comparisons(points), key=lambda t: (not t["initial"]["reversal"], t["initial"]["first"] is None))
    if len(points[0]["channels"]) > 1:
        for line in lines:
            line["context"] = escape(points[0]["label"])
    mode = "Local simulation" if d["mode"] == "simulated" else "Live LSL"
    rule = "Largest delay" if d["strict_timing"] else "Worst p95 across signals and repeats"
    if not d["limits"].get("check_delays", True):
        rule = "No feedback deadline"
    elif d["limits"].get("freshness"):
        rule = "Largest delay for the most recent measurement in each read and each feedback calculation"
    if "persistence_ms" in d["limits"]:
        duration = d["limits"]["persistence_ms"]
        rule = (f'Fail at {fmt(duration)} ms continuous or over 5% late (allow two)' if duration else "Fail on any delay")
        if d["limits"].get("check_delays", True):
            rule += f' · To app {fmt(d["limits"]["age_ms"])} ms'
            if d["processing"].get("delay_ms") or d["processing"].get("window_ms") or d["processing"].get("window_samples"):
                rule += f' · Feedback {fmt(d["limits"]["result_ms"])} ms'
    if "max_gap_ms" in d["limits"]:
        rule = f'Gap limit {fmt(d["limits"]["max_gap_ms"])} ms · {rule}'
    head = f'<div class="trialtitle">{_title(d)}</div>'
    setup = f'{mode} · {_profile(d, many)} · {fmt(d["duration"])} s × {d["repeats"]} · {rule}'
    if d.get("archived"):
        setup += " · Saved CSV with original verdicts"
    out = [head, f'<div class="scope">{setup}</div>']
    details = []
    trends = [f'<div class="trend"><strong>{v["context"]}</strong> · {describe(v)}</div>' for v in lines]
    out.extend(trends[:1])
    details.extend(trends[1:])
    if len(lines) == 1:
        line = lines[0]
        if len(points) <= 12:
            out.append(_bars(points, d, line))
        else:
            # One cell per measured value keeps a large sweep legible on a single page.
            cells = "".join(f'<b class="{state}">{fmt(x)} {SYMBOL[state]}</b>' for x, state in line["rows"])
            heading = {"channels": "Channels", "rate": "Sampling rate (Hz)", "processing": "Processing time (ms)"}
            out.append(f'<div class="matrixlabel">{heading[line["axis"]]}</div>'
                       f'<div class="matrix sweep">{cells}</div>')
    elif d["test"] == "stress" and len(points) > 1:
        out.append(_matrix(points, many))
    if len(points) > 4:
        # Keep one representative per outcome. The full table remains expandable.
        chosen = {}
        for p in points:
            key = p["level"], p["cause"], p["remaining"], _change(p, d)
            if key not in chosen or p["level"] == "pass":
                chosen[key] = p
        focus = list(chosen.values())
        if len(focus) < len(points):
            out.append('<div class="matrixlabel">Selected settings</div>')
            details.append(_table(d, points, many))
    else:
        focus = points
    out.append(_table(d, focus, many))
    if len(points) == 1:
        out.append(_loop(points[0], d))
        out.append(_checks(d, points[0]))
    else:
        for point in points:
            loop = _loop(point, d)
            if loop:
                details.append('<div class="matrixlabel">' + _label(point, many) + '</div>' + loop)
        if many and len({(tuple(p["channels"]), tuple(p["rates"])) for p in points}) == 1:
            clean = [p for p in points if p["level"] in ("pass", "recovered")
                     and (p["after"] or p["before"]).get("loop", {}).get("coverage") == 100]
            if clean:
                best = max(clean, key=lambda p: p["work_ms"])
                phase = " after changes" if best["after"] else ""
                out.append(f'<div class="matrixlabel">Highest tested work with every result within one update{phase} · '
                           f'{fmt(best["work_ms"])} ms per signal</div>' + _loop(best, d))
    if combined and len(points) <= 3:
        details.extend(out[1:])
        out = [_table(d, points, many, combined=True)]
    extra = details if combined or len(points) > 4 else out
    extra.append(_comparison(d, points, many))
    extra.append(_warnings(d))
    details.append(_timing_counts(d))
    return "".join(out), head + "".join(details) if any(details) else ""


def sheet(runs):
    """Use the same decision page in reports, saved summaries and the PDF."""
    combined = len(runs) > 1
    short, sections, details = [], [], []
    counts = Counter()
    for d in runs:
        points = d.get("operating_points")
        if not points:
            sections.append(_archive(d))
            continue
        counts.update(p["level"] for p in points)
        section, more = _overview(d, combined)
        (short if combined and len(points) <= 3 else sections).append(section)
        if more:
            details.append(more)
    if short:
        sections.insert(0, _wrap("".join(short)))
    if not counts:
        tally = Counter(c["status"] for d in runs for c in d["cases"])
        total = sum(d["planned"] for d in runs)
        stats = [("planned", total, "Planned trials"), ("pass", tally["pass"], "Passed"),
                 ("fail", tally["fail"], "Failed"),
                 ("unknown", total - tally["pass"] - tally["fail"], "Review / unfinished")]
        legend = "".join(f'<span class="verdict {k}"><b>{n}</b>{label}</span>' for k, n, label in stats)
        sections.insert(0, '<div class="scope">! Over target · Times in ms</div>')
    else:
        legend = "".join(f'<span class="verdict {k}">{SYMBOL[k]} {counts[k]} {v}</span>'
                         for k, v in LEVEL.items() if counts[k])
    if any(d.get("status") == "cancelled" for d in runs):
        legend += '<span class="verdict unknown">Stopped early</span>'
    extra = ('<details class="numeric"><summary>All measurements and trends by setting</summary>'
             + "".join(details) + '</details>') if details else ""
    note = "Each repeat must pass. Retries record again."
    if any("max_gap_ms" in d["limits"] for d in runs):
        note += " Wait includes the start and end of recording."
    if any("persistence_ms" in d["limits"] for d in runs):
        note += " Each check is graded per signal and repeat. The worst episode is shown per phase."
    if "p95" in "".join(sections):
        note += " The p95 is the time at the 95% mark when delays are sorted."
    return ('<div id="sheet"><div class="sheethead"><b><span>∿</span> LSL Bench</b><div>TEST RESULTS</div></div>'
            f'<div class="visual"><div class="legendrow">{legend}</div>' + "".join(sections)
            + f'<div class="foot">{note}</div>'
            + '</div>' + extra + '</div>')



def standalone(runs):
    web = BASE / "web"
    css = (web / "summary.css").read_text(encoding="utf-8")
    js = (web / "summary.js").read_text(encoding="utf-8")
    return f'''<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>LSL Bench · Test summary</title><style>{css}</style>
    <body class="brief"><div class="sheetbuttons"><button onclick="print()">Print / Save PDF</button></div>
    {sheet(runs)}<script>{js}</script></body></html>'''
