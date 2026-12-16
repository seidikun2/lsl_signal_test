"""Known timelines for intermittent delay, missing work and real-time feedback."""
import csv
import json
import threading

import numpy as np
import pytest

from lslbench import bench
from lslbench.analysis import analyze
from lslbench.settings import read_config, validate
from lslbench.summary import load_run, sheet
from lslbench.reconstruction import processing_limit
from lslbench.timing import episodes


def stream(late=(), skipped=()):
    # 100 Hz, 20 results/s. Each result refers to the latest measurement in a window.
    stamps = 1000 + np.arange(600) / 100
    at = stamps + .002
    start, end = (np.full(600, np.nan) for _ in range(2))
    steps = np.arange(99, 600, 5)
    done = np.delete(steps, skipped)
    start[done] = at[done]
    end[done] = start[done] + .006
    end[steps[list(late)]] += .022
    return dict(name="Sensor", channels=1, rate=100, start=1000, duration=6, trigger=None,
                timestamps=stamps, correction=np.zeros_like(at), received=at,
                values=np.ones((600, 1)), window_samples=100, step_samples=5,
                skipped=len(skipped), update_pending=False, processing_start=start, processing_end=end)


def trial(s, **limits):
    cfg = dict(read_config()["limits"], result_ms=20)
    cfg.update(limits)
    result = analyze([s], False, cfg)
    json.dumps(result, allow_nan=False)
    return result["streams"][0]


@pytest.mark.parametrize("value", [-1, 60001, True, float("inf")])
def test_invalid_grace_period(value):
    cfg = read_config()
    cfg["limits"]["persistence_ms"] = value
    with pytest.raises(ValueError):
        validate(cfg)


def test_separated_delays_reset_and_strict_mode_retains_every_peak():
    s = stream(late=[4, 20])
    r = trial(s)
    assert r["status"] == "pass" and r["result_checked_ms"] == pytest.approx(30)
    assert r["timing"]["result"] == dict(total=101, late=2, episodes=2, longest_ms=28, state="brief")
    assert trial(s, persistence_ms=0)["status"] == "fail"
    assert trial(s, persistence_ms=28)["status"] == "fail"
    assert r["loop_due"] == r["loop_met"] == 101


def test_a_short_spike_can_exceed_one_cycle_even_with_a_generous_application_deadline():
    s = stream()
    s["processing_end"][99] += .045
    r = trial(s, result_ms=500)
    assert r["status"] == "pass" and r["result_over"] == 0
    assert r["loop_ms"] == 50 and r["loop_met"] == 100 and r["loop_due"] == 101


def test_recurrence_and_unresolved_end_are_distinct():
    assert trial(stream(late=[2, 4, 6, 8, 10]))["status"] == "pass"
    frequent = trial(stream(late=[2, 4, 6, 8, 10, 12]))
    assert frequent["status"] == "fail" and frequent["timing"]["result"]["state"] == "frequent"
    unresolved = trial(stream(late=[100]))
    assert unresolved["status"] == "unknown" and unresolved["timing"]["result"]["state"] == "unresolved"


def test_skips_count_as_missed_loops_and_cannot_mask_rejected_work():
    s = stream(skipped=[4])
    r = trial(s)
    assert r["status"] == "pass" and r["timing"]["skipped"]["longest_ms"] == 50
    assert r["loop_due"] == 101 and r["loop_met"] == 100
    assert trial(stream(skipped=range(3, 10)))["status"] == "fail"
    assert trial(dict(s, rejected=1))["status"] == "fail"
    assert trial(dict(s, update_pending=True))["status"] == "fail"


def test_one_silence_can_exceed_the_continuous_limit_and_invalid_clocks_still_block():
    s = stream()
    del s["processing_end"]
    s["received"][50:370] = s["received"][370]
    r = trial(s)
    assert r["timing"]["pause"]["late"] == 1
    assert r["timing"]["pause"]["longest_ms"] == 3160
    assert r["timing"]["pause"]["state"] == "persistent" and r["status"] == "fail"
    assert trial(s, persistence_ms=4000)["status"] == "pass"
    s["timestamps"][1] = s["timestamps"][0]
    r = trial(s, persistence_ms=4000)
    assert r["status"] == "fail" and "loop_met" not in r


def test_episode_duration_uses_elapsed_time_and_never_joins_disjoint_intervals():
    start = np.array([0., .1, 2.5, 2.6, 2.8])
    end = np.r_[start[1:], 3.]
    e = episodes([1, 0, 1, 0, 0], start, end, 150)
    assert e["state"] == "brief" and e["longest_ms"] == 100
    assert episodes([1, 1, 0, 0, 0], start, end, 2500)["state"] == "persistent"


def test_persistent_baseline_and_one_late_retry_are_compared_at_identical_limits(tmp_path, monkeypatch):
    cfg = read_config()
    cfg.update(mode="real", duration=6, real=[dict(name="Sensor", channels=1, rate=100)])
    cfg["limits"].update(result_ms=20)
    cfg["processing"]["delay_ms"] = 6
    cfg = validate(cfg)

    def capture(config, specs, cancel, progress):
        assert config["limits"] == cfg["limits"]
        retry = specs[0]["retry"]
        s = stream(late=[4] if retry else range(80))
        result = analyze([s], False, config["limits"])
        result.update(cleanup="clean", cpu_percent=1, drain_ms=0)
        return result

    monkeypatch.setattr(bench, "run_case", capture)
    d = bench.execute(cfg, tmp_path, threading.Event(), lambda *_: None)
    point, = d["operating_points"]
    assert d["status"] == "fail" and d["decision"] == "recovered"
    assert point["before"]["alert"]["state"] == "persistent"
    assert point["after"]["alert"]["state"] == "brief"
    assert point["after"]["result"] == pytest.approx(30)
    html = (tmp_path / "summary.html").read_text()
    assert "Brief · within tolerance" in html and "Continuous delay" in html
    assert "Feedback within one update" in html and "Slowest feedback 30 ms" in html
    assert "Aim for processing below 18 ms" in html and "Tested at 6 ms" in html
    assert all(term in html for term in ("Tolerances", "Original settings", "After changes", "Allowed limit"))
    assert not any(term in html for term in ("Latest in read", "Baseline", "Retry", "Skipped updates", "Target"))
    assert sheet([d, d]).count("Recording to feedback 20 ms") == 2
    with (tmp_path / "metrics.csv").open(encoding="utf-8-sig") as file:
        first, retry = csv.DictReader(file)
    assert json.loads(first["timing_json"])["result"]["episodes"] == 1
    assert json.loads(retry["timing_json"])["result"]["late"] == 1
    folder = tmp_path / "saved"
    folder.mkdir()
    for name in ("config.json", "metrics.csv"):
        (folder / name).write_bytes((tmp_path / name).read_bytes())
    restored, = load_run(folder)["operating_points"]
    assert restored["level"] == "recovered" and restored["after"]["loop"] == point["after"]["loop"]
    assert restored["processing_limit"] == point["processing_limit"]

def test_estimated_processing_time_accounts_for_waiting_deadlines_and_shared_work():
    cfg = read_config()
    cfg["limits"]["result_ms"] = 20
    s = stream()
    s["processing_start"][99] += .003
    row = trial(s)
    case = dict(streams=[row], cleanup="clean")
    assert row["max_before_work_ms"] == pytest.approx(5)
    assert processing_limit([case], cfg)["ms"] == pytest.approx(15)
    cfg["limits"]["check_delays"] = False
    assert processing_limit([case], cfg)["ms"] == pytest.approx(45)
    case["streams"].append(dict(row, loop_ms=100))
    assert processing_limit([case], cfg) == dict(ms=pytest.approx(100/3), reason="worker")
    cfg["repeats"] = 2
    assert processing_limit([case], cfg) is None
    other = dict(case, streams=[dict(row, max_before_work_ms=51)])
    assert processing_limit([case, other], cfg)["ms"] == 0


@pytest.mark.parametrize("bad", [
    {"gaps": 1}, {"missing": 1}, {"unfinished": 1}, {"update_pending": True},
    {"max_before_work_ms": None}, {"max_before_work_ms": -1}, {"loop_ms": None},
])
def test_unreliable_measurements_have_no_processing_estimate(bad):
    row = dict(trial(stream()), **bad)
    assert processing_limit([dict(streams=[row], cleanup="clean")], read_config()) is None
