"""Compact, shareable results without waveform data or device identifiers."""
from collections import Counter
from html import escape
import json
from pathlib import Path

from settings import BASE

STATE = {"pass": "Pass", "fail": "Fail", "unknown": "Review", "cancelled": "Canceled", "na": "N/A"}


def compact(data):
    """Keep summary fields only. Drop each signal window before combining reports."""
    return dict(data, cases=[
        dict(c, streams=[{k: v for k, v in s.items() if k != "series"} for s in c["streams"]])
        for c in data["cases"]
    ])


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
    if any(data.get("processing", {}).get(k) for k in ("delay_ms", "window_samples")):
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
    window = processing.get("window_samples", 0)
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


def sheet(runs):
    tally = Counter(c["status"] for d in runs for c in d["cases"])
    planned = sum(d["planned"] for d in runs)
    missing = planned - sum(tally.values())
    stats = "".join(
        f'<div class="stat {state}"><b>{n}</b>{label}</div>'
        for state, n, label in [
            ("planned", planned, "Planned trials"), ("pass", tally["pass"], "Passed"),
            ("fail", tally["fail"], "Failed"), ("unknown", tally["unknown"] + missing, "Review / unfinished")
        ])
    rows = "".join(_section(run, i) for i, run in enumerate(runs, 1))
    return f'''<div id="sheet">
    <div class="sheethead"><b><span>∿</span> LSL Bench</b><div>PERFORMANCE REPORT &nbsp; / &nbsp; {len(runs)} {"TEST" if len(runs) == 1 else "TESTS"}</div></div>
    <div class="sheettitle">Test summary</div>
    <div class="stats">{stats}</div>
    <div class="legend"><b>! Outside limit</b> &nbsp; · &nbsp; — Unavailable &nbsp; · &nbsp; All delays in ms &nbsp; · &nbsp; Worst observed value per column</div>
    {rows}
    <div class="sheetfoot">The totals count trials. Source rows count stream checks. A load passes only if every repeat passes.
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
