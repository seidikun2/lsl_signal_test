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
                ("newest_max_ms" if strict else "newest_age_ms", "Last sample to app " + unit, None, ""),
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
        return "max_gap", "Gap between deliveries", limits["max_gap_ms"], " ms"
    if cause == "Long pause" or (cause == "Within limits" and not limits.get("check_delays", True)):
        bound = limits.get("max_gap_ms")
        if bound is None and len(set(p["rates"])) == 1:
            bound = max(250, 4000 / p["rates"][0])
        return "max_gap", "Gap between deliveries", bound, " ms"
    if cause in ("Source time stamps", "Discontinuity") and d["mode"] == "real":
        if a["skipped"]:
            return "skipped", "Missed calculations", None if limits.get("persistence_ms") else 0, ""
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
        "Stamp jitter": ("timestamp", "Time stamp error"), "Missed updates": ("skipped", "Missed calculations"),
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
        key, name = "latency", "Send to app"
    if key == "skipped" and limits.get("persistence_ms"):
        return key, name, None, ""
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
        change += f" {other} after changes."
    return title, change, tip


def _badge(level):
    return f'<span class="verdict {level}">{SYMBOL[level]} {LEVEL[level]}</span>'


def _label(p, many):
    return escape(p["label"]) + (f' · {fmt(p["work_ms"])} ms processing' if many else "")


def _values(p, d):
    key, label, limit, unit = _indicator(p, d)
    target = ("≤ " if limit else "") + fmt(limit) + unit if limit is not None else "—"
    if key == "skipped" and limit is None:
        target = "Delay rule"
    def cell(data):
        v = data.get(key) if data else None
        if v is None:
            return "—"
        style = "briefdelay" if data.get("alert", {}).get("state") == "brief" else "over"
        return f'<b class="{style}">{fmt(v)}{unit}</b>' if limit is not None and v > limit else fmt(v) + unit
    return label, target, cell(p["before"]), cell(p["after"])


def _episode(event):
    check = {"pause": "delivery gaps", "latency": "send to app", "age": "recording to app",
             "result": "feedback", "skipped": "missed calculations"}[event["check"]]
    state = {"brief": "Brief · within tolerance", "persistent": "Continuous delay",
             "frequent": "Too frequent", "strict": "Strict limit", "unresolved": "Recovery unconfirmed"}[event["state"]]
    style = "briefdelay" if event["state"] in ("brief", "unresolved") else "over"
    share = 100 * event["late"] / max(1, event["total"])
    return (f'<b class="{style}">{state}</b> · {check} · {fmt(event["late"])}/{fmt(event["total"])} '
            f'({fmt(round(share, 1))}%) · longest sequence {fmt(round(event["longest_ms"], 2))} ms')


def _advice(p):
    """Distinguish a measured setting from an estimated processing budget."""
    limit = p.get("processing_limit")
    if not limit or p["level"] == "unknown":
        return ""
    ms = math.floor(limit["ms"] * 100 + 1e-7) / 100
    when = "after changes" if p["after"] else "with original settings"
    if not ms:
        title = "No processing margin remained on the slowest update."
        tip = "Reduce waiting at the sender and receiver."
    else:
        title = f"Aim for processing below {fmt(ms)} ms per signal per calculation."
        tip = "If needed, process fewer channels or calculate less often."
    if limit["reason"] == "worker":
        reason = f'One processing loop serves {len(p["channels"])} signals.'
    else:
        reason = (f'Time available {fmt(limit["budget"])} ms · '
                  f'Longest wait to start {fmt(round(limit["spent"], 2))} ms.')
    if (p["after"] or p["before"])["skipped"]:
        tip = "Try sending data more often or requesting results less often."
    return (f'<div class="advice"><strong>{title}</strong> {tip}'
            f'<small>Estimate {when} for timely results · {reason} Tested at {fmt(p["work_ms"])} ms. '
            'Verify any new setting.</small></div>')


def _loop(p, d):
    a, b = p["before"].get("loop"), (p["after"] or {}).get("loop")
    if not (a or b):
        return _advice(p)
    sample = a or b
    period = fmt(sample["low"]) if sample["low"] == sample["high"] else fmt(sample["low"])+"–"+fmt(sample["high"])
    lines = [f'<div class="cycle"><strong>Feedback within one update interval · {period} ms</strong>']
    for label, x in (("Original settings", a), ("After changes", b)):
        if not x:
            continue
        pct = x["coverage"]
        color = "ok" if pct == 100 else "caution"
        score = "&gt;99.9" if 99.9 < pct < 100 else fmt(round(pct, 1))
        lines.append(f'<div class="cycleRow"><b>{label}</b><span><i class="{color}" style="width:{pct:.3f}%"></i></span>'
                     f'<b>{score}%</b><div>Slowest feedback {fmt(round(x["peak"], 2))} ms</div></div>')
    missed = (p["after"] or p["before"])["skipped"]
    text = "Missed calculations count as late."
    if missed and not p["after"]:
        text = f'Missed calculations across all runs · {fmt(missed)}. These count as late.'
    if len(p["channels"]) > 1 or d["repeats"] > 1:
        text += " Worst result per metric across signals and runs."
    if sample["low"] != sample["high"]:
        text += " Each signal rounds the update interval to whole samples."
    lines.append(f'<small>{text}</small></div>')
    return "".join(lines) + _advice(p)


def _table(d, points, many, *, combined=False, compact=False):
    lines = []
    previous = None
    for p in points:
        title, change, tip = _finding(p, d)
        what, goal, first, retry = _values(p, d)
        advice = (change + " " + tip).strip()
        if not p["after"]:
            retry = "Not needed" if p["level"] == "pass" else "Not run"
        label = _label(p, many)
        if combined:
            label = _title(d) + " · " + label
        lines.append(f'<tr><td><strong>{label}</strong><small>{what}</small></td>'
                     f'<td data-k="Allowed limit">{goal}</td><td data-k="Original settings">{first}</td>'
                     f'<td data-k="After changes">{retry}</td><td>{_badge(p["level"])}</td></tr>')
        if p["level"] != "pass" and (combined or previous != (title, advice)):
            lines.append(f'<tr class="action"><td colspan="5"><b>{title}.</b> {advice}</td></tr>')
        notices = []
        for phase, values in (("Original settings", p["before"]), ("After changes", p["after"])):
            alert = (values or {}).get("alert")
            if alert:
                notices.append(phase + " · " + _episode(alert))
        if notices and not compact:
            lines.append(f'<tr class="action"><td colspan="5">{"<br>".join(notices)}</td></tr>')
        previous = (title, advice) if p["level"] != "pass" else None
    if combined:
        return "".join(lines)
    return _wrap("".join(lines))


def _wrap(body):
    return ('<table class="outcomes"><thead><tr><th>Setting &amp; check</th><th>Allowed limit</th>'
            '<th>Original settings</th><th>After changes</th><th>Result</th></tr></thead><tbody>'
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
    return mode if many else mode + f' · {fmt(p["delay_ms"])} ms of processing per signal'


def _matrix(points, many):
    """One color map per work time. Use individual labels for every measured point."""
    maps = []
    for cost in sorted({p["work_ms"] for p in points}):
        rows = [p for p in points if p["work_ms"] == cost]
        channels = sorted({p["channels"][0] for p in rows})
        rates = sorted({p["rates"][0] for p in rows})
        lookup = {coordinates(p)[:2]:p for p in rows}
        if many:
            maps.append(f'<div class="matrixlabel">{fmt(cost)} ms of processing per signal</div>')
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
              "max_gap": "Gap between deliveries"}[key]
    target = d["limits"].get(key+"_ms")
    if target is None:
        return ""
    scale = max([.01, target]+[abs(p[phase][key]) for p in points for phase in ("before", "after")
                               if p[phase] and p[phase].get(key) is not None])*1.2
    if "persistence_ms" in d["limits"]:
        metric += " peak"
    caption = ["Channels", "Sampling rate (Hz)", "Processing time (ms)"][axis]
    bars = []
    has_brief = False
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
            has_brief |= brief and y > target
            color = ("caution" if brief else "late") if y > target else "ok" if y >= 0 else "uncertain"
            group.append(f'<span class="bar {phase} {color}" style="height:{100*max(0,y)/scale:.3f}%">'
                         f'<i>{value}</i></span>')
        verdict = SYMBOL[p["level"]]
        bars.append(f'<div class="column">{"".join(group)}<strong>{x} {verdict}</strong></div>')
    legend = "Solid = original settings · stripes = after changes · " if paired else "Original settings · "
    info = ""
    if key == "max_gap":
        info = '<div class="scope">Bars show pauses only. Symbols below include all checks, including missed updates.</div>'
    if key == "result":
        window = d["processing"].get("window_ms") or d["processing"].get("window_samples")
        start = "the most recent measurement in each window" if window else "each processed sample"
        info = f'<div class="scope">From {start} to the end of the calculation, including delivery and waiting.</div>'
    if has_brief:
        info = '<div class="scope">Amber shows a brief delay within tolerance. The symbol below each setting includes all checks.</div>'
    return (f'<div class="plotlabel">{metric} (ms) · {legend}dashed line = {fmt(target)} ms limit</div>'
            + info + f'<div class="chartscroll"><div class="columns{" paired" if paired else ""}" style="--n:{len(bars)}">'
            f'{"".join(bars)}<div class="target" style="bottom:{100*target/scale:.3f}%"></div></div>'
            f'<div class="axis">{caption}</div></div>')


def _comparison(d, points, many):
    """Per setting. Counts span all repeats, delays use the same rule as the verdict."""
    if not any(p["after"] for p in points):
        return ""
    limits = d["limits"]
    columns = [("max_gap", "Delivery gap", limits.get("max_gap_ms"))]
    if limits.get("check_delays", True):
        columns.extend([("latency", "Send to app", limits["latency_ms"]),
                        ("age", "Recording to app", limits["age_ms"]),
                        ("result", "Recording to feedback", limits["result_ms"])])
    else:
        columns.extend([("work", "Processing", None), ("latency", "Send to app", None)])
    columns.append(("skipped", "Missed calculations", None if limits.get("persistence_ms") else 0))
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
        target = ("Total" if key == "skipped" else "For reference") if limit is None else "≤ " + fmt(limit) + unit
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
    note = ('A missed calculation means a scheduled result was never computed. The signal samples may still have arrived.'
            if any(k == "skipped" for k, _, _ in columns) else "Times in milliseconds.")
    return (f'<div class="matrixlabel">{timing} · Original settings → After changes · change below each pair</div>'
            '<table class="delta">' + "".join(lines) + '</table>'
            f'<div class="scope">{note}</div>')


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
    for cases, label in ((d["cases"], "Original settings"), (d["retests"], "After changes")):
        if len(cases) < 2:
            continue
        tests = []
        for field, issue, title in [("age_ms", "Sample age", "recording to app"), ("result_ms", "Result age", "feedback")]:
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
            ("max_gap", "Gap between deliveries", "max_gap_ms"),
            ("sync", "Signal alignment", "sync_ms"), ("drift", "Accumulated drift", "drift_ms"),
            ("latency", "Send to app", "latency_ms"), ("age", "Recording to app", "age_ms"),
            ("result", "Recording to feedback", "result_ms")]:
        if limit not in d["limits"]:
            continue
        if key in ("age", "result", "latency") and (p["after"] or not d["limits"].get("check_delays", True)):
            continue
        if key == "max_gap" and p["after"]:
            continue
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
    if not d["limits"].get("check_delays", True) and p["before"].get("work") is not None and not p["after"]:
        note = (f'<p class="scope">Processing per signal · requested {fmt(p["work_ms"])} ms · '
                f'measured {fmt(p["before"]["work"])} ms (p95). '
                f'Missed calculations · {p["before"]["skipped"]}</p>')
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


def _tolerances(d, points, short=False):
    limits, work = d["limits"], d["processing"]
    rates = {r for p in points for r in p["rates"]}
    gaps = {limits.get("max_gap_ms", max(250, 4000 / r)) for r in rates}
    gap = fmt(min(gaps)) if len(gaps) == 1 else fmt(min(gaps)) + "–" + fmt(max(gaps))
    items = [("Gap between deliveries", gap, "Time without new data")]
    more = [f'Drift {fmt(limits["drift_ms"])} ms', f'Rate error {fmt(limits["drift_ppm"])} ppm']
    if limits.get("check_delays", True):
        sample = "Last sample in each delivery" if limits.get("freshness") else "Every sample"
        items.append(("Recording to app", fmt(limits["age_ms"]), sample))
        window = work.get("window_ms") or work.get("window_samples")
        if window or any(p["work_ms"] for p in points):
            start = "End of window" if window else "Each sample"
            items.append(("Recording to feedback", fmt(limits["result_ms"]), start + " to result"))
        if d["mode"] == "simulated" or any(s.get("latency_ms") is not None for c in d["cases"] for s in c["streams"]):
            more.append(f'Send to app {fmt(limits["latency_ms"])} ms')
    if len(points[0]["channels"]) > 1:
        items.append(("Signal alignment", fmt(limits["sync_ms"]), "Same event across devices"))
    if d.get("simulation", {}).get("jitter_periods"):
        more.append(f'Timestamp error {fmt(limits["timestamp_ms"])} ms')
    if d.get("recovery", {}).get("cpu_percent"):
        more.append(f'CPU {fmt(d["recovery"]["cpu_percent"])}% of one core')
    duration = limits.get("persistence_ms")
    if duration is not None:
        rule = (f'Delays fail at {fmt(duration)} ms in a row or over 5% late (at least 3) per signal and check.'
                if duration else "A single late observation fails the check.")
    elif not limits.get("check_delays", True):
        rule = "Recording delays are not graded."
    elif d["strict_timing"]:
        rule = "Largest delay per signal."
    elif limits.get("freshness"):
        rule = "Peak recording delays and p95 send delay."
    else:
        rule = "Delays use p95 per signal. Gaps use the longest wait."
    if duration is not None and not limits.get("check_delays", True):
        rule += " Recording delays are not graded."
    if short:
        values = " · ".join(f"{key} {value} ms" for key, value, _ in items)
        return f'<tr class="action"><td colspan="5"><b>Tolerances</b> · {values}. {rule}</td></tr>'
    fields = "".join(f'<div>{key}<b>{value} ms</b><small>{hint}</small></div>' for key, value, hint in items)
    return ('<div class="tolerances"><strong>Tolerances</strong><div class="toleranceList">' + fields +
            '</div><small>' + " · ".join(more) + '</small><small>' + rule + '</small></div>')


def _overview(d, combined):
    points = [dict(p, work_ms=p.get("work_ms", d["processing"]["delay_ms"])) for p in d["operating_points"]]
    many = len({p["work_ms"] for p in points}) > 1
    lines = sorted(comparisons(points), key=lambda t: (not t["initial"]["reversal"], t["initial"]["first"] is None))
    if len(points[0]["channels"]) > 1:
        for line in lines:
            line["context"] = escape(points[0]["label"])
    mode = "Local simulation" if d["mode"] == "simulated" else "Live LSL"
    head = f'<div class="trialtitle">{_title(d)}</div>'
    setup = f'{mode} · {_profile(d, many)} · {fmt(d["duration"])} s × {d["repeats"]}'
    if d.get("archived"):
        setup += " · Saved CSV with original verdicts"
    out = [head, f'<div class="scope">{setup}</div>', _tolerances(d, points)]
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
    out.append(_table(d, focus, many, compact=len(focus) < len(points)))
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
                out.append(f'<div class="matrixlabel">Highest tested processing time with all results within one update{phase} · '
                           f'{fmt(best["work_ms"])} ms per signal</div>' + _loop(best, d))
    if combined and len(points) <= 3:
        details.extend(out[1:])
        out = [_tolerances(d, points, short=True), _table(d, points, many, combined=True)]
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
        sections.insert(0, '<div class="scope">! Over limit · Times in ms</div>')
    else:
        legend = "".join(f'<span class="verdict {k}">{SYMBOL[k]} {counts[k]} {v}</span>'
                         for k, v in LEVEL.items() if counts[k])
    if any(d.get("status") == "cancelled" for d in runs):
        legend += '<span class="verdict unknown">Stopped early</span>'
    extra = ('<details class="numeric"><summary>All measurements and trends by setting</summary>'
             + "".join(details) + '</details>') if details else ""
    note = "Each repeat must pass."
    if any(d.get("retests") for d in runs):
        note += " We tested changes in a new recording with the same tolerances."
    if any("max_gap_ms" in d["limits"] for d in runs):
        note += " Gaps include waiting at the start and end."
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
