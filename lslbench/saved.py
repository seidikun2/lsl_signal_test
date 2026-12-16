"""Read a complete pair of Bench exports for a local summary, without regrading trials."""
import csv
import json
import math

from lslbench.reconstruction import qualify
from lslbench.settings import plan, read_config


def _number(value):
    if not value:
        return None
    x = float(value)
    if not math.isfinite(x):
        raise ValueError("Non-finite measurement.")
    return x


def from_csv(directory):
    cfg = read_config(directory / "config.json")
    jobs = plan(cfg)
    # CSVs lack per-sample data and older versions omit cleanup. Only display
    # stored verdicts, never infer a pass from incomplete evidence.
    keys = ("mode", "test", "limits", "duration", "repeats", "processing", "recovery",
            "strict_timing", "label", "simulation")
    d = {k: cfg[k] for k in keys}
    d.update(cases=[], retests=[], status="unknown", archived=True)
    records, levels = {}, {}
    error = "Use a complete metrics.csv and its original config.json from the same test."
    try:
        with (directory / "metrics.csv").open(newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file, strict=True):
                n, phase = int(row["number"]), row["phase"]
                if not 1 <= n <= len(jobs) or phase not in ("baseline", "reconstruction"):
                    raise ValueError(error)
                specs, status = jobs[n-1], row["trial_status"]
                level = levels.setdefault(n, row["qualification"])
                if (level != row["qualification"] or level not in ("pass", "fail", "unknown", "recovered")
                        or status not in ("pass", "fail", "unknown")
                        or float(row["work_ms"]) != specs[0]["work_ms"]):
                    raise ValueError(error)
                key = phase, n
                if key not in records:
                    records[key] = dict(number=n, streams=[], status=status, phase=phase,
                        methods=row["methods"].split(" | ") if row["methods"] else [],
                        processing=dict(cfg["processing"], delay_ms=specs[0]["work_ms"],
                                        block_samples=int(row["block_samples"]), pull_timeout_ms=float(row["pull_timeout_ms"])),
                        cpu_percent=_number(row["cpu_percent"]), cpu_over=row["cpu_over"] == "True",
                        drain_ms=_number(row["drain_ms"]), cleanup=row.get("cleanup"),
                        sync=dict(status=row["sync_status"], max_ms=_number(row["sync_max_ms"])))
                c = records[key]
                spec = specs[len(c["streams"])]
                if (int(row["channels"]) != spec["channels"] or float(row["rate"]) != spec["rate"]
                        or row["name"] not in (spec["name"], "'" + spec["name"]) or status != c["status"]):
                    raise ValueError(error)
                fields = ("max_silence_ms longest_gap_ms typical_gap_ms pauses_over processing_ms count skipped missing rejected mismatches unfinished gaps buffer_peak drift_ppm read_size step_samples "
                          "peak_drift_ms queue_ms native_ms age_ms age_max_ms age_checked_ms newest_age_ms "
                          "newest_max_ms latency_ms latency_max_ms latency_checked_ms result_ms result_max_ms result_checked_ms "
                          "timestamp_ms timestamp_max_ms updates loop_ms loop_met loop_due loop_arrival_ms max_before_work_ms").split()
                s = {k: _number(row.get(k)) for k in fields}
                if row.get("timing_json"):
                    timing = json.loads(row["timing_json"])
                    if not isinstance(timing, dict) or set(timing) - {"pause", "age", "latency", "skipped", "result"}:
                        raise ValueError(error)
                    for v in timing.values():
                        if (not isinstance(v, dict) or v["state"] not in
                                ("ok", "brief", "unresolved", "frequent", "persistent", "strict") or any(
                                type(v[k]) not in (int, float) or not math.isfinite(v[k]) or v[k] < 0
                                for k in ("episodes", "late", "total", "longest_ms"))):
                            raise ValueError(error)
                    s["timing"] = timing
                c["streams"].append(dict(s, update_pending=row.get("update_pending") == "True",
                                         issues=row["issues"].split(" | "), smooth=row["smooth"] == "True",
                                         reconnect=row["reconnect"] == "True"))
        for n, specs in enumerate(jobs, 1):
            first = records["baseline", n]
            retry = records.get(("reconstruction", n))
            if (len(first["streams"]) != len(specs) or (retry and len(retry["streams"]) != len(specs))
                    or (levels[n] == "recovered" and not retry)):
                raise ValueError(error)
            d["cases"].append(first)
            if retry:
                d["retests"].append(retry)
        step = cfg["repeats"]
        for n in range(1, len(jobs)+1, step):
            group = range(n, n+step)
            expected = cfg["recovery"]["enabled"] and any(records["baseline", i]["status"] == "fail" for i in group)
            if any(levels[i] != levels[n] or (("reconstruction", i) in records) != expected for i in group):
                raise ValueError(error)
    except (csv.Error, KeyError, TypeError, IndexError, ValueError, OverflowError) as exc:
        raise ValueError(error) from exc
    qualify(d, cfg, jobs, recorded=levels)
    return d
