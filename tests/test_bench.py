"""Configuration, decision rules, untrusted names, post-cancellation reporting."""
import csv
import json
import threading
from pathlib import Path

import pytest

from lslbench.bench import execute, failure, summarize
from lslbench.export import export
from lslbench.server import Controller
from lslbench.settings import plan, read_config, validate


def test_default_profile():
    cfg = read_config()
    sources, = plan(cfg)
    assert len(sources) == 13
    assert len({s["offset_s"] for s in sources}) == 13
    assert [(s["rate"], s["channels"]) for s in sources] == [
        (1000, 32), (128, 6), *[(512, 1)] * 10, (50, 1)]
    assert sum(s["rate"] * s["channels"] for s in sources) == 37938


@pytest.mark.parametrize("changes", [
    {"duration": 0}, {"duration": float("nan")}, {"repeats": True},
    {"repeats": 3.2}, {"senders": []}, {"mode": "real", "test": "stress"},
    {"senders": [dict(name="A", rate=0, channels=1)]},
    {"senders": [dict(name="D", rate=1, channels=1)] * 2},
    {"mode": "real", "real": [dict(name="B", rate=10, channels=1, trigger=2)]},
    {"test": "stress", "sweep": dict(channels=[2048], rates=[100000])},
    {"test": "stress", "sweep": dict(channels=[1.5], rates=[500])},
    {"push_samples": -1}, {"strict_timing": 1}, {"processing": []},
    {"processing": {"delay_ms": -1}}, {"processing": {"block_samples": 1.5}},
    {"processing": {"pull_max_samples": 4097}}, {"processing": {"pull_timeout_ms": 251}},
    {"processing": {"window_samples": -5}},
    {"duration": 3600}, {"limits": {}},
])
def test_bad_profiles_rejected_before_launch(changes):
    with pytest.raises(ValueError):
        validate({**read_config(), **changes})


def test_stress_requires_all_repeats_even_at_identical_load():
    cfg = validate(dict(read_config(), test="stress", repeats=2,
                        sweep=dict(channels=[2, 1, 2], rates=[200, 100])))
    jobs = plan(cfg)
    assert [s["channels"] * s["rate"] for s, in jobs] == [100, 100, 200, 200, 200, 200, 400, 400]
    cases = [dict(number=i, channels=s["channels"], rate=s["rate"],
                  status="fail" if i == 4 else "pass") for i, (s,) in enumerate(jobs, 1)]
    partial = summarize(cfg, cases[:-1], True)
    assert partial["status"] == "cancelled"
    assert partial["max_pass"] == partial["min_fail"] == 200
    assert [cell["status"] for cell in partial["grid"]] == ["pass", "fail", "pass", "unknown"]
    full = summarize(cfg, cases, False)
    assert full["status"] == "fail"
    assert full["max_pass"] == 400
    assert full["min_fail"] == 200


def test_failure_report_preserves_error_without_html_or_csv_injection(tmp_path):
    error = '=SUM(1,2)</script><img src=x>'
    cfg = read_config()
    case = dict(failure(error), number=1, names=["sensor"], load=100, cleanup="clean")
    export(tmp_path, {**summarize(cfg, [case], False), "cases": [case],
                      "mode": "real", "duration": 5, "test": "sync",
                      "limits": cfg["limits"], "created": "2026-01-02T03:04:05Z"})
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "<img src=x>" not in html and "/*DATA*/" not in html
    with (tmp_path / "metrics.csv").open(encoding="utf-8-sig") as file:
        row, = csv.DictReader(file)
    assert row["issues"] == "'" + error
    assert row["status"] == "fail"


def test_cancel_before_open_produces_a_readable_empty_report(tmp_path):
    cancel = threading.Event()
    cancel.set()
    cfg = read_config()
    result = execute(cfg, tmp_path, cancel, lambda *args: None)
    assert result["status"] == "cancelled" and not result["cases"]
    assert json.loads((tmp_path / "metrics.json").read_text()) == result
    with pytest.raises(ValueError, match="empty"):
        execute(cfg, tmp_path, cancel, lambda *args: None)


def test_service_serializes_trials_and_releases_worker(tmp_path):
    cfg = read_config()
    ctrl = Controller(cfg, tmp_path)
    try:
        job = ctrl.start(cfg)
        with pytest.raises(ValueError, match="previous"):
            ctrl.start(cfg)
    finally:
        ctrl.close()
    assert not ctrl.worker.is_alive()
    assert ctrl.snapshot()["status"] == "cancelled"
    assert ctrl.reports()[0]["id"] == job["id"]
    assert (Path(tmp_path) / job["id"] / "report.html").is_file()


@pytest.mark.parametrize("at_poll", [True, False])
def test_windows_pipe_close_is_a_terminal_event_at_poll_or_receive(at_poll):
    from lslbench.bench import _read_worker

    class Closed:
        def poll(self, timeout):
            if at_poll:
                error = OSError("The pipe has been ended")
                error.winerror = 109
                raise error
            return True

        def recv(self):
            raise EOFError

    assert _read_worker(Closed(), .1) == ("closed", None)


def test_pipe_does_not_swallow_unrelated_os_errors():
    from lslbench.bench import _read_worker

    class Broken:
        def poll(self, timeout):
            raise PermissionError("Test failure")

    with pytest.raises(PermissionError):
        _read_worker(Broken(), .1)


def test_example_in_quick_start_covers_the_reported_settings():
    from lslbench.settings import BASE
    cfg = read_config(BASE / "examples" / "work-time.json")
    runs = plan(cfg)
    assert {(s["channels"], s["rate"]) for s, in runs} == {(64, 500)}
    assert [s["work_ms"] for s, in runs] == [
        t for t in (1, 10, 20, 21, 22, 23, 24, 25, 30, 80) for _ in range(2)]
    assert cfg["limits"]["result_ms"] == 25 and cfg["recovery"]["enabled"]


def test_default_wait_and_backward_compatible_profiles():
    limits = read_config()["limits"]
    assert limits["max_gap_ms"] == 50 and limits["check_delays"] and limits["freshness"]
    assert limits["age_ms"] == 250 and limits["result_ms"] == 500
    assert limits["persistence_ms"] == 3000
    old = {key: value for key, value in limits.items() if key not in ("max_gap_ms", "check_delays", "persistence_ms", "freshness")}
    legacy = validate(dict(read_config(), limits=old))
    assert legacy["limits"]["check_delays"] and "max_gap_ms" not in legacy["limits"]
    assert "persistence_ms" not in legacy["limits"] and not legacy["limits"]["freshness"]
    for change in ({"max_gap_ms": 0}, {"max_gap_ms": -50}, {"check_delays": "no"}):
        with pytest.raises(ValueError):
            validate(dict(read_config(), limits={**limits, **change}))


def test_live_preview_returns_only_timing_and_keeps_test_settings(tmp_path, monkeypatch):
    cfg = read_config()
    ctrl = Controller(cfg, tmp_path)
    sender = dict(name="Sensor", source_id="demo", rate=500, channels=64)
    stats = dict(read_size=25, read_count=60, typical_gap_ms=50, push_samples=None,
                 oldest_at_read_ms=58, latest_at_read_ms=10)

    def capture(config, specs, cancel, progress):
        assert config["mode"] == "real" and config["duration"] == 3
        assert len(specs) == 1 and specs[0]["source_id"] == "demo"
        p = config["processing"]
        assert p["delay_ms"] == p["window_samples"] == p.get("window_ms", 0) == 0
        assert p["pull_max_samples"] == 32 and p["pull_timeout_ms"] == 5
        return dict(cleanup="clean", streams=[dict(stats, series={"rx": [123]}, name="Sensor")])

    monkeypatch.setattr("lslbench.server.run_case", capture)
    with pytest.raises(ValueError):
        ctrl.preview(dict(sender=sender, pull_timeout_ms=-1))
    assert ctrl.preview(dict(sender=sender, pull_timeout_ms=5, pull_max_samples=32)) == stats
    assert ctrl.cfg == read_config() and ctrl.snapshot()["phase"] == "idle"
    assert not list(tmp_path.iterdir())


def test_preview_is_exclusive_and_quit_closes_the_receiver(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    ctrl = Controller(read_config(), tmp_path)
    opened = threading.Event()
    request = dict(sender=dict(name="Signal", rate=500, channels=2))

    def capture(config, specs, cancel, progress):
        opened.set()
        assert cancel.wait(5)

    monkeypatch.setattr("lslbench.server.run_case", capture)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(ctrl.preview, request)
        assert opened.wait(5)
        with pytest.raises(ValueError, match="previous test"):
            ctrl.start(read_config())
        with pytest.raises(ValueError, match="previous test"):
            ctrl.preview(request)
        ctrl.close()
        with pytest.raises(ValueError, match="stopped"):
            future.result(timeout=5)
