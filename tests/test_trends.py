"""Never combine different processing times or infer unmeasured boundaries."""
import csv
import threading

import pytest

from lslbench import bench
from lslbench.lessons import lesson
from lslbench.settings import plan, validate
from lslbench.trends import boundary, comparisons, describe


def test_independent_slices_and_reversals():
    points = [dict(channels=[c], rates=[f], work_ms=t, level=level)
              for c in (32, 64) for f in (250, 500)
              for t, level in [(10, "pass"), (20, "recovered"), (30, "fail")]]
    work, = [v for v in comparisons(points) if v["axis"] == "processing"]
    assert "All 4" in work["context"]
    assert work["initial"]["last"] == 10 and work["final"]["last"] == 20
    assert "First failure at 30 ms" in describe(work)
    vals = [(1, "fail"), (2, "unknown"), (3, "pass")]
    result = boundary(vals)
    assert result == dict(first=1, last=None, reversal=True, incomplete=True)
    assert boundary([(1, "unknown")])["first"] is None
    assert boundary([(1, "pass"), (3, "pass")])["first"] is None


@pytest.mark.parametrize("bad", [[], "1 5", [1, -2], [None], [1001], [float("nan")]])
def test_processing_times_must_be_valid(bad):
    cfg = lesson("window")
    cfg["sweep"]["processing_ms"] = bad
    with pytest.raises(ValueError):
        validate(cfg)


def test_processing_time_is_an_independent_dimension_in_both_modes():
    for key in ["window", "skew"]:
        cfg = lesson(key)
        cfg["sweep"]["processing_ms"] = [20, 1, 1]
        cfg["processing"] = dict(window_ms=500, step_ms=50)
        cfg = validate(cfg)
        assert cfg == validate(cfg)
        groups = plan(cfg)
        assert [{s["work_ms"] for s in group} for group in groups] == [{1}, {1}, {20}, {20}]
        assert len(groups[0]) == (2 if key == "skew" else 1)


def test_retry_keeps_cost_fixed_and_preserves_every_point(tmp_path, monkeypatch):
    cfg = lesson("window")
    cfg["sweep"].update(processing_ms=[1, 5, 15], rates=[250, 500])
    cfg = validate(cfg)
    calls = []

    def measure(config, specs, cancel, progress):
        s = specs[0]
        t = config["processing"]["delay_ms"]
        assert s["work_ms"] == t
        calls.append((t, s["rate"], s["retry"]))
        late = t == 15 or t == 5 and not s["retry"]
        status = "fail" if late else "pass"
        row = dict(name=s["name"], count=200, channels=64, rate=s["rate"], status=status,
                   result_ms=32 if late else 12, issues=["Result age p95 exceeds the limit."] if late else [])
        return dict(status=status, cleanup="clean", streams=[row], sync=dict(status="na", max_ms=None))

    monkeypatch.setattr(bench, "run_case", measure)
    data = bench.execute(cfg, tmp_path, threading.Event(), lambda *_: None)
    assert len(calls) == 20
    assert calls[12:] == [(t, r, True) for t, r, _ in calls[4:12]]
    assert [g["rounds"] for g in data["grid"]] == [[1,2], [3,4], [5,6], [7,8], [9,10], [11,12]]
    assert [p["level"] for p in data["operating_points"]] == ["pass"]*2+["recovered"]*2+["fail"]*2
    with (tmp_path/"metrics.csv").open(encoding="utf-8-sig") as file:
        csv_rows = list(csv.DictReader(file))
    assert [float(row["work_ms"]) for row in csv_rows] == [t for t, _, _ in calls]
    html = (tmp_path/"report.html").read_text(encoding="utf-8")
    assert html.count('class="matrix"') == 3
    assert "First failure at 5 ms" in html and "First failure at 15 ms" in html
    assert "What this can affect" not in html and "Outside" not in html
    assert "Recording to feedback" in html and "pull_chunk(timeout=0" in html
    assert "checked for data more often" in html


def test_long_work_range_shows_every_value_without_repeating_the_grid(tmp_path, monkeypatch):
    cfg = lesson("window")
    cfg.update(repeats=1)
    cfg["sweep"]["processing_ms"] = list(range(1, 21))

    def measure(config, specs, cancel, progress):
        s, = specs
        row = dict(name=s["name"], count=200, status="pass", issues=[], result_ms=s["work_ms"])
        return dict(status="pass", cleanup="clean", streams=[row], sync=dict(status="na", max_ms=None))

    monkeypatch.setattr(bench, "run_case", measure)
    bench.execute(validate(cfg), tmp_path, threading.Event(), lambda *_: None)
    sheet = (tmp_path / "summary.html").read_text(encoding="utf-8")
    assert sheet.count('class="matrix sweep"') == 1
    assert all(f'<b class="pass">{n} ✓</b>' in sheet for n in range(1, 21))
    assert "All measurements and trends by setting" in sheet
