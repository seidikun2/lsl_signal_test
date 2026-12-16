"""Decision-level regression tests for the one-page handout."""
import json

from lslbench.bench import failure, summarize
from lslbench.settings import read_config, validate
from lslbench.summary import compact, groups, load_run, standalone


def sample(status="pass", name="EMG 01", age=4):
    return dict(name=name, channels=1, rate=512, kind="EMG", ppm=0,
                reconstructed=True, status=status, drift_ppm=0, peak_drift_ms=0,
                age_ms=age, latency_ms=1, series=dict(rx=[123456789]),
                issues=["Sample age p95 exceeds the limit."] if age > 15 else [])


def report(cfg, rows, status="pass"):
    # These fixtures predate the optional persistence rule.
    cfg = dict(cfg, limits=dict(cfg["limits"], latency_ms=5, age_ms=15, result_ms=25, freshness=False))
    cfg["limits"].pop("persistence_ms", None)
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


def test_consumer_and_strict_peaks_are_visible_without_private_payloads():
    cfg = read_config()
    s = sample(status="fail")
    s.update(age_max_ms=12, newest_max_ms=3, newest_age_ms=2, latency_max_ms=4,
             result_ms=20, result_max_ms=42, queue_ms=9, unfinished=2,
             issues=["Result age peak exceeds the limit."])
    run = report(cfg, [s], "fail")
    run.update(processing=dict(block_samples=5, delay_ms=3), strict_timing=True)
    html = standalone([compact(run)])
    assert "Result max" in html and "42 !" in html and "Last sample to app max" in html
    assert "2 received samples unfinished" in html
    assert "123456789" not in html and "push_chunk(" not in html


def test_summary_distinguishes_passing_p95_from_individual_spikes():
    s = sample()
    s.update(latency_max_ms=10, latency_over=3)
    html = standalone([compact(report(read_config(), [s]))])
    assert "3 late transit observations (peak 10 ms)" in html
    assert "P95 passed" in html
