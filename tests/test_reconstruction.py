"""The original capture stays intact. Only a measured complete second pass qualifies."""

import csv
import json
import threading
import uuid

import numpy as np
import pytest

from lslbench import bench
from lslbench.analysis import analyze
from lslbench.lessons import LESSONS, lesson
from lslbench.reception import capture
from lslbench.reconstruction import checks, retry_plan
from lslbench.settings import plan, read_config, validate
from lslbench.summary import compact, standalone


def test_lessons_are_independent_and_real_inputs_ignore_simulation():
    for key in LESSONS:
        d = lesson(key)
        assert d == validate(d) and d["recovery"]["enabled"]
    assert lesson("load")["processing"]["delay_ms"] == 0
    assert lesson("capacity")["recovery"]["batch_samples"] == 20
    cfg = lesson("skew")
    cfg.update(mode="real", real=cfg["senders"])
    cfg["simulation"].update(jitter_periods=.3, link_ms=100, gap_ms=50)
    for group in plan(validate(cfg)):
        for spec in group:
            assert not any(spec[k] for k in ("jitter_periods", "link_ms", "skew_ms", "gap_ms"))


@pytest.mark.parametrize("change", [
    {"simulation": {"jitter_periods": .51}}, {"simulation": {"link_ms": -1}},
    {"simulation": {"gap_ms": 600}}, {"simulation": {"skew_ms": 10}},
    {"recovery": {"enabled": "true"}}, {"recovery": {"batch_samples": 1.5}},
    {"recovery": {"cpu_percent": float("inf")}},
])
def test_bad_recovery_input(change):
    with pytest.raises(ValueError):
        validate({**lesson("load"), **change})


def test_legacy_config_remains_baseline_only():
    cfg = read_config()
    del cfg["recovery"]
    assert not validate(cfg)["recovery"]["enabled"]


def test_cost_is_graded_in_both_phases_and_does_not_change_the_source():
    result = dict(status="pass", streams=[dict(status="pass")])
    checks(result, [dict(cpu_percent=32, drain_ms=1)], 32)
    assert not result["cpu_over"]
    checks(result, [dict(cpu_percent=33, drain_ms=2)], 32)
    assert result["cpu_over"] and result["status"] == "fail"
    assert result["streams"][0]["status"] == "pass"


def test_reconstruction_does_not_change_window_or_step_or_unapproved_work():
    for mode in ("online", "capacity"):
        cfg = lesson(mode)
        cfg["recovery"]["batch_samples"] = 0 if mode == "capacity" else 60
        before = cfg["processing"].copy()
        p, methods = retry_plan(cfg, plan(cfg)[0], [dict(streams=[dict(unfinished=2)])])
        assert p["block_samples"] == before["block_samples"]
        assert p["window_samples"] == before["window_samples"]
        assert p["delay_ms"] == before["delay_ms"]
        assert cfg["processing"] == before
        assert any("samples_available" in m for m in methods)


def fake_case(spec, grade):
    row = dict(name=spec["name"], rate=spec["rate"], channels=spec["channels"], count=200,
               status=grade, series=dict(rx=[123456789]), issues=[], latency_ms=1,
               age_ms=2, peak_drift_ms=0, result_ms=3, drift_ppm=0)
    if grade == "fail":
        row.update(unfinished=1, result_ms=90, issues=["Result age p95 exceeds the limit."])
    return dict(status=grade, streams=[row], cleanup="clean", sync=dict(status="na", max_ms=None),
                cpu_percent=2, drain_ms=10)


def test_all_baselines_run_first_then_every_repeat_of_failed_points(tmp_path, monkeypatch):
    cfg = lesson("capacity")
    calls = []

    def measured(config, specs, cancel, progress):
        spec = specs[0]
        rate, retry = spec["rate"], spec["retry"]
        calls.append((rate, retry))
        if retry:
            assert config["processing"]["block_samples"] == 20
        grade = "fail" if rate == 2000 or len(calls) == 4 else "pass"
        return fake_case(spec, grade)

    monkeypatch.setattr(bench, "run_case", measured)
    data = bench.execute(cfg, tmp_path, threading.Event(), lambda *_: None)
    assert calls == [(r, False) for r in (100, 100, 500, 500, 2000, 2000)] + [
        (r, True) for r in (500, 500, 2000, 2000)]
    assert [p["level"] for p in data["operating_points"]] == ["pass", "recovered", "fail"]
    assert data["cases"][3]["status"] == "fail"
    assert data["decision"] == "fail"
    assert data["retests"][1]["number"] == 4
    assert cfg["processing"]["block_samples"] == 5
    assert "123456789" not in json.dumps(compact(data))
    text = standalone([compact(data)])
    assert "Passed after changes" in text and "Failed" in text and "90 ms" in text
    assert "Outside" not in text and "First failure at 500 Hz" in text
    with (tmp_path / "metrics.csv").open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 10 and rows[-1]["phase"] == "reconstruction"
    assert rows[-3]["qualification"] == "recovered"


@pytest.mark.parametrize("condition,expected", [
    ("cancel", "cancelled"), ("no_evidence", "unknown"), ("miss", "fail"),
    ("partial", "unknown"), ("ok", "recovered")
])
def test_retry_verdict_is_conservative(tmp_path, monkeypatch, condition, expected):
    def measure(cfg, specs, cancel, progress):
        spec = specs[0]
        if not spec["retry"]:
            if condition == "no_evidence":
                return dict(bench.failure("Connection failed."), cleanup="clean")
            return fake_case(spec, "fail")
        if condition == "cancel":
            return None
        return fake_case(spec, {"partial": "unknown", "miss": "fail"}.get(condition, "pass"))

    monkeypatch.setattr(bench, "run_case", measure)
    d = bench.execute(lesson("read"), tmp_path, threading.Event(), lambda *_: None)
    assert d["decision"] == expected
    assert len(d["cases"]) == 2 and d["cases"][0]["status"] == "fail"
    if condition == "cancel":
        assert not d["retests"] and d["operating_points"][0]["level"] == "unknown"


def actual(key, retry, *, ppm=0):
    cfg = lesson(key)
    specs = [dict(s, name=uuid.uuid4().hex, ppm=ppm, retry=retry) for s in plan(cfg)[0]]
    streams = capture(specs, 1, True, threading.Event(), lambda *_: None)
    return analyze(streams, True, dict(cfg["limits"], age_ms=500, latency_ms=500))


def test_real_lsl_smoothing_cannot_hide_actual_clock_error():
    raw = actual("jitter", False)["streams"][0]
    corrected = actual("jitter", True)["streams"][0]
    assert raw["timestamp_ms"] == pytest.approx(.7, abs=.001)
    assert corrected["timestamp_ms"] < .2 and corrected["smooth"]
    assert corrected["timestamp_max_ms"] > .2
    assert raw["reconstructed"] and corrected["reconstructed"]
    drift = actual("jitter", True, ppm=1000)["streams"][0]
    assert drift["drift_ppm"] == pytest.approx(1000, abs=.01)
    assert drift["status"] == "fail"


def test_delay_gate_preserves_native_latency_and_does_not_accumulate_per_row():
    row = actual("link", True)["streams"][0]
    assert row["latency_ms"] >= row["native_ms"] + 11.99
    assert row["count"] == 500 and row["drift_ms"] == 0 and row["reconstructed"]


def test_post_gap_data_arrive_but_the_missing_rows_stay_missing():
    row = actual("gap", True)["streams"][0]
    assert row["missing"] == row["injected_loss"] == 40
    assert not row["reconstructed"]
    assert row["series"]["rx"][-1] is not None
    assert row["series"]["rx"].count(None) == 40


def test_fixed_signal_skew_is_independent_of_stagger_and_drift():
    result = actual("skew", True)
    assert result["sync"]["max_ms"] == pytest.approx(12)
    assert all(r["drift_ms"] == 0 for r in result["streams"])
    assert result["sync"]["status"] == "fail"


def test_window_duration_uses_each_native_sampling_rate():
    cfg = lesson("window")
    cfg["processing"].update(window_ms=200, step_ms=50, delay_ms=1)
    specs = [dict(plan(cfg)[0][0], name=uuid.uuid4().hex, rate=fs, channels=1)
             for fs in (500, 128)]
    data = capture(specs, .75, True, threading.Event(), lambda *_: None, cfg["processing"])
    assert [(s["window_samples"], s["step_samples"]) for s in data] == [(100, 25), (26, 6)]
    for s in data:
        finished = s["processing_end"]
        assert not np.isfinite(finished[:s["window_samples"] - 1]).any()
        assert np.isfinite(finished).sum() >= 2


@pytest.mark.parametrize("invalid", [
    {"window_ms": 1000, "window_samples": 500}, {"window_ms": 500, "step_ms": 600},
    {"window_ms": 500, "step_ms": 0}, {"window_ms": -50}
])
def test_bad_window_input(invalid):
    with pytest.raises(ValueError):
        validate({**lesson("window"), "processing": invalid})


def test_time_window_settings_survive_reconstruction():
    cfg = lesson("online")
    cfg["recovery"]["batch_samples"] = 60
    policy, _ = retry_plan(cfg, plan(cfg)[0], [dict(streams=[dict(unfinished=2)])])
    assert (policy["window_ms"], policy["step_ms"], policy["delay_ms"]) == (1000, 50, 120)
    assert policy["block_samples"] == cfg["processing"]["block_samples"]


def test_visual_overview_also_works_without_retries(tmp_path, monkeypatch):
    cfg = lesson("capacity")
    cfg["recovery"]["enabled"] = False
    def measure(cfg, specs, cancel, progress):
        assert not specs[0]["retry"]
        return fake_case(specs[0], "pass" if specs[0]["rate"] == 100 else "fail")

    monkeypatch.setattr(bench, "run_case", measure)
    result = bench.execute(cfg, tmp_path, threading.Event(), lambda *_: None)
    assert result["decision"] == result["status"] == "fail"
    assert not result["retests"]
    assert [p["level"] for p in result["operating_points"]] == ["pass", "fail", "fail"]
    html = (tmp_path / "summary.html").read_text(encoding="utf-8")
    assert 'class="visual"' in html and '<details class="numeric">' in html
    assert "Reduce work per chunk" in html


def test_live_retry_preserves_thresholds_and_prints_paired_differences(tmp_path, monkeypatch):
    cfg = lesson("window")
    cfg.update(mode="real", test="sync", real=cfg["senders"][:1], repeats=1)
    cfg["limits"].update(freshness=True, age_ms=250, result_ms=500)
    cfg = validate(cfg)

    def measure(config, specs, cancel, progress):
        assert config["limits"] == cfg["limits"]
        retry = specs[0]["retry"]
        case = fake_case(specs[0], "fail")
        case["streams"][0].update(latency_ms=None, age_ms=64 if retry else 60,
            age_checked_ms=44 if retry else 40, result_checked_ms=55 if retry else 60,
            skipped=3 if retry else 5, issues=["Source timestamps are invalid, repeated or out of order."])
        return case

    monkeypatch.setattr(bench, "run_case", measure)
    data = bench.execute(cfg, tmp_path, threading.Event(), lambda *_: None)
    point, = data["operating_points"]
    assert point["cause"] == "Source time stamps"
    assert point["before"]["age"] == 40 and point["after"]["result"] == 55
    assert point["level"] == "fail"
    page = (tmp_path/"summary.html").read_text(encoding="utf-8")
    assert "Send to app unavailable" in page and "Invalid sample times" in page
    assert "40 → 44" in page and "+4" in page and "60 → 55" in page and "−5" in page
    assert "≤ 500 ms" in page and "≤ 250 ms" in page and "Latest in read → app" in page
    with (tmp_path/"metrics.csv").open(encoding="utf-8-sig") as file:
        first, retry = csv.DictReader(file)
    assert not first["delta_age_ms"] and not retry["delta_latency_ms"]
    assert float(retry["delta_result_checked_ms"]) == -5
    assert float(retry["delta_age_checked_ms"]) == 4
    assert int(retry["delta_skipped"]) == -2

    from lslbench.summary import load_run
    folder = tmp_path / "csv_only"
    folder.mkdir()
    for name in ("config.json", "metrics.csv"):
        (folder/name).write_bytes((tmp_path/name).read_bytes())
    summary = standalone([load_run(folder)])
    assert "Saved CSV" in summary and "60 → 55" in summary and "Invalid sample times" in summary
    path = folder / "metrics.csv"
    path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[:-1]))
    with pytest.raises(ValueError, match="complete metrics.csv"):
        load_run(folder)


def test_timing_rule_is_explicit_and_backward_compatible():
    cfg = read_config()
    del cfg["limits"]["freshness"]
    assert validate(cfg)["limits"]["freshness"] is False
    cfg["limits"]["freshness"] = "false"
    with pytest.raises(ValueError):
        validate(cfg)
