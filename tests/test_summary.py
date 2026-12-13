"""Decision-level regression tests for the one-page handout."""
import json

from bench import failure, summarize
from settings import read_config, validate
from summary import compact, groups, load_run, standalone


def sample(status="pass", name="EMG 01", age=4):
    return dict(name=name, channels=1, rate=512, kind="EMG", ppm=0,
                reconstructed=True, status=status, drift_ppm=0, peak_drift_ms=0,
                age_ms=age, latency_ms=1, series=dict(rx=[123456789]),
                issues=["Sample age p95 exceeds the limit."] if age > 15 else [])


def report(cfg, rows, status="pass"):
    trial = dict(number=1, streams=rows, channels=1, rate=512, status=status,
                 sync=dict(status="na", max_ms=None))
    return dict(created="2026-03-03T00:00:00Z", duration=1, repeats=cfg["repeats"],
                cases=[trial], mode=cfg["mode"], test=cfg["test"], limits=cfg["limits"],
                **summarize(cfg, [trial], False))


def test_summary_hides_waveforms_and_lists_failed_senders_individually(tmp_path):
    cfg = read_config()
    data = report(cfg, [sample(), sample(name="EMG 02"), sample("fail", "EMG 03", 17.93)], "fail")
    data["label"] = "<img onerror=alert()>"
    (tmp_path / "metrics.json").write_text(json.dumps(data), encoding="utf-8")
    overview = load_run(tmp_path)
    assert "series" not in overview["cases"][0]["streams"][0]
    assert "series" in data["cases"][0]["streams"][0]
    html = standalone([overview])
    assert "123456789" not in html and "<img" not in html and "&lt;img" in html
    assert "EMG × 2" in html and "EMG 03" in html
    assert 'class="excess"' in html and "17.93 !" in html


def test_combine_pass_failure_and_incomplete_grid():
    cfg = read_config()
    first = report(cfg, [sample()])
    sweep = validate(dict(cfg, test="stress", repeats=2, sweep=dict(channels=[1, 2], rates=[512])))
    incomplete = report(sweep, [sample()])
    assert [row[4] for row in groups(incomplete)] == ["unknown", "unknown"]
    broken = dict(first, status="fail", cases=[dict(failure("stream missing"),
                  requested=[dict(name="Lost source", channels=12, rate=245)])])
    html = standalone([first, incomplete, broken])
    assert "Lost source" in html and "stream missing" in html
    assert "<b>6</b>Planned trials" in html
    assert "<b>1</b>Failed" in html
    assert "<b>3</b>Review / unfinished" in html


def test_live_sync_unknown_does_not_claim_verified_integrity():
    source = sample()
    source.update(reconstructed=None, latency_ms=None)
    d = report(read_config(), [source], "unknown")
    d["mode"] = "real"
    d["cases"][0]["sync"].update(status="unknown", method="No common pulse.")
    html = standalone([compact(d)])
    assert "Skew unavailable" in html and "No common pulse." in html
    assert "Exact" not in html and "Mismatch" not in html
