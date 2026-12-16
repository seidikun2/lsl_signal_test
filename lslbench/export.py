"""Write each recording once. Keep full waveforms out of the printable summary."""
import csv
import json

from lslbench import summary
from lslbench.settings import BASE


def write(path, content):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def export(directory, data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    write(directory / "metrics.json", raw)
    overview = summary.compact(data)
    write(directory / "overview.json", json.dumps(overview, ensure_ascii=False, allow_nan=False))
    write(directory / "summary.html", summary.standalone([overview]))
    # The distributable report is self-contained. No paths, source IDs or executable backend.
    web = BASE / "web"
    html = (web / "report.html").read_text(encoding="utf-8")
    html = html.replace("<!--TIMING-->", (web / "timing.html").read_text(encoding="utf-8"))
    html = html.replace("/*THEME*/", (web / "report.css").read_text(encoding="utf-8"))
    html = html.replace("/*LOGIC*/", (web / "report.js").read_text(encoding="utf-8"))
    html = html.replace("/*SHEETCSS*/", (web / "summary.css").read_text(encoding="utf-8"))
    html = html.replace("/*SHEETJS*/", (web / "summary.js").read_text(encoding="utf-8"))
    # Insert generated content last, so text such as template markers stays literal.
    head, tail = html.split("<!--SHEET-->")
    html = head + summary.sheet([overview]) + tail.replace("/*DATA*/", raw.replace("<", "\\u003c"))
    write(directory / "report.html", html)
    write_csv(directory, data)
    index = {k: data[k] for k in ("created", "mode", "test", "status", "planned")}
    index["status"] = data.get("decision", data["status"])
    index["retests"] = len(data.get("retests", []))
    write(directory / "index.json", json.dumps({**index, "label": data.get("label", ""), "completed": len(data["cases"])}))


def write_csv(directory, data):
    compared = ("latency_ms", "age_ms", "newest_age_ms", "result_ms", "read_to_result_ms",
                "latency_checked_ms", "age_checked_ms", "result_checked_ms", "skipped", "max_silence_ms", "longest_gap_ms", "processing_ms")
    original = {(c["number"], s["name"]): s for c in data["cases"] for s in c["streams"]}
    columns = ["number", "status", "name", "channels", "rate", "rate_hz", "count", "sent",
               "missing", "drift_ppm", "drift_ms", "peak_drift_ms", "latency_ms", "age_ms",
               "age_max_ms", "latency_max_ms", "max_silence_ms", "jitter_ms", "max_error",
               "push_samples", "push_count", "sender_wait_ms", "age_over", "latency_over",
               "read_count", "read_size", "pull_max_samples", "newest_age_ms", "newest_max_ms",
               "window_samples", "step_samples", "window_ms", "step_ms", "updates", "update_period_ms", "skipped", "update_pending",
               "processed", "unfinished", "rejected", "pending_at_end", "queue_ms", "queue_peak_ms",
               "queue_growth_ms", "processing_ms", "result_ms", "result_max_ms", "result_over",
               "mismatches", "reconstructed", "sync_max_ms", "sync_status", "trial_status",
               "first_violation_s", "issues", "phase", "qualification", "methods", "cpu_percent",
               "cpu_over", "drain_ms", "buffer_peak", "injected_loss", "native_ms", "link_ms", "skew_ms", "timestamp_ms",
               "timestamp_max_ms", "timestamp_over", "smooth", "reconnect", "pull_timeout_ms", "block_samples", "work_ms",
               "latency_checked_ms", "age_checked_ms", "result_checked_ms", "read_to_result_ms", "late_at_read",
               "gaps", "repeats", "regressions", "steps_in_same_read", "cleanup",
               "silence_limit_ms", "typical_gap_ms", "longest_gap_ms", "pauses_over",
               "oldest_at_read_ms", "latest_at_read_ms", "loop_ms", "loop_met", "loop_due",
               "loop_arrival_ms", "max_before_work_ms", "persistence_ms", "timing_json"]
    columns.extend("delta_" + key for key in compared)
    with (directory / "metrics.csv").open("w", newline="", encoding="utf-8-sig") as file:
        csvout = csv.writer(file)
        csvout.writerow(columns)
        levels = {n: p["level"] for p in data.get("operating_points", []) for n in p["rounds"]}
        for case in data["cases"] + data.get("retests", []):
            for stream in case["streams"] or [{}]:
                row = dict(number=case["number"], status=case["status"],
                           sync_max_ms=case["sync"]["max_ms"], sync_status=case["sync"]["status"],
                           trial_status=case["status"])
                policy = case.get("processing", data.get("processing", {}))
                row.update(work_ms=policy.get("delay_ms"), phase=case.get("phase", "baseline"), qualification=levels.get(case["number"]),
                           methods=" | ".join(case.get("methods", [])), cpu_percent=case.get("cpu_percent"),
                           cpu_over=case.get("cpu_over"), drain_ms=case.get("drain_ms"),
                           pull_timeout_ms=policy.get("pull_timeout_ms"), block_samples=policy.get("block_samples"),
                           window_ms=policy.get("window_ms"), step_ms=policy.get("step_ms"))
                row.update(stream, cleanup=case.get("cleanup"))
                row["persistence_ms"] = data["limits"].get("persistence_ms")
                if "timing" in stream:
                    row["timing_json"] = json.dumps(stream["timing"], separators=(",", ":"))
                if row["phase"] == "reconstruction":
                    prior = original.get((case["number"], stream.get("name")), {})
                    for key in compared:
                        if prior.get(key) is not None and stream.get(key) is not None:
                            row["delta_" + key] = stream[key] - prior[key]
                row["issues"] = case.get("error") or " | ".join(stream.get("issues", []))
                def safe(value):
                    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                        return "'" + value
                    return value
                csvout.writerow([safe(row.get(k)) for k in columns])
