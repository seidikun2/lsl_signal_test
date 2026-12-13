"""Known clocks, sent payloads and physical trigger brackets, no network required."""

import json

import numpy as np
import pytest

from analysis import PLOT_POINTS, analyze
from transmission import signal

LIMITS = dict(drift_ppm=100, drift_ms=2, latency_ms=5, age_ms=15, sync_ms=5)


def capture(rate=1000, ppm=0, offset=0, duration=4, drop=()):
    effective = rate * (1 + ppm * 1e-6)
    count = int(np.ceil(duration * effective))
    index = np.delete(np.arange(count), list(drop))
    start = 100000.0 + offset
    timestamps = start + index / effective
    stream = dict(
        name="A", kind="EEG", channels=3, rate=rate, offset_s=offset, ppm=ppm, trigger=None,
        timestamps=timestamps, received=timestamps + 0.006, pushed=timestamps + 0.004,
        start=start, correction=np.zeros(len(index)), index=index, sent=count, duration=duration,
    )
    stream["values"] = signal(stream, index)
    return stream


def trial(*streams, simulated=True, **limits):
    report = analyze(list(streams), simulated, {**LIMITS, **limits})
    json.dumps(report, allow_nan=False)
    return report


@pytest.mark.parametrize("ppm", [-1200, 1200])
def test_frequency_and_accumulated_drift_keep_sign(ppm):
    s = capture(731.5, ppm)
    r = trial(s)["streams"][0]
    assert r["status"] == "fail"
    assert r["drift_ppm"] == pytest.approx(ppm)
    assert r["rate_hz"] == pytest.approx(731.5 * (1 + ppm / 1e6))
    assert r["drift_ms"] == pytest.approx((s["timestamps"][-1] - s["start"]) * ppm / 1000)
    assert r["peak_drift_ms"] == abs(r["drift_ms"])
    assert r["first_violation_s"] == pytest.approx(2000 / abs(ppm), abs=.002)
    assert r["jitter_ms"] < 1e-6
    assert r["max_error"] == 0
    assert r["reconstructed"] is True


def test_transport_distinct_from_age_and_extrema_visible():
    s = capture(rate=5000)
    # A single slow chunk must remain visible even below the P95 acceptance line.
    s["received"][19995:] += .012
    r = trial(s)["streams"][0]
    assert r["status"] == "pass"
    assert r["latency_ms"] == pytest.approx(2)
    assert r["age_ms"] == pytest.approx(6)
    assert max(r["series"]["latency"]) == pytest.approx(14)
    assert r["age_max_ms"] == pytest.approx(18)
    assert r["series"]["tx"] == r["series"]["rx"]
    assert all(len(trace) <= PLOT_POINTS for trace in r["series"].values())
    assert trial(s, latency_ms=1)["status"] == "fail"
    assert trial(s, age_ms=5)["status"] == "fail"


def test_reconstruction_detects_nonplotted_channel_damage_and_loss():
    s = capture(drop=[0, 840, 3999])
    s["values"][40, 2] += 3
    r = trial(s)["streams"][0]
    assert r["status"] == "fail"
    assert r["missing"] == 3
    assert r["mismatches"] == 1
    assert r["max_error"] == pytest.approx(3)
    assert r["reconstructed"] is False
    assert r["drift_ppm"] == 0
    assert r["first_violation_s"] == 0
    assert r["series"]["rx"][840] is None
    assert r["series"]["tx"][840] is not None


def test_duplicate_ordinal_does_not_conceal_missing_sample():
    s = capture()
    s["index"][41] = 40
    r = trial(s)["streams"][0]
    assert r["missing"] == 1
    assert r["rate_hz"] is None
    assert r["status"] == "fail"


@pytest.mark.parametrize("value", [np.nan, np.inf, -1, 0])
def test_invalid_or_nonincreasing_timestamps_never_pass(value):
    s = capture()
    s["timestamps"][1] = s["timestamps"][0] + value
    snapshot = s["timestamps"].copy()
    report = trial(s, capture(rate=128))
    assert report["status"] == "fail"
    assert report["sync"]["status"] == "unknown"
    assert report["streams"][0]["rate_hz"] is None
    np.testing.assert_equal(s["timestamps"], snapshot)


def test_reference_unavailable_on_real_capture():
    s = capture()
    # Remote clock is 350 ms ahead, receiver maps it onto its local clock.
    s["timestamps"] += 0.350
    s["correction"] -= 0.350
    report = trial(s, simulated=False)
    assert report["status"] == "pass"
    assert report["sync"]["status"] == "na"
    r = report["streams"][0]
    for key in ("latency_ms", "missing", "sent", "mismatches", "max_error", "reconstructed"):
        assert r[key] is None
    assert r["age_ms"] == pytest.approx(6)
    assert r["drift_ppm"] == 0
    assert trial(s, capture(rate=128), simulated=False)["status"] == "unknown"


def test_discontinuity_is_not_proof_of_loss_or_drift_in_a_real_capture():
    r = trial(capture(drop=[400]), simulated=False)["streams"][0]
    assert r["status"] == "unknown"
    assert r["gaps"] == 1
    assert r["rate_hz"] is None
    assert r["missing"] is None
    assert r["drift_ppm"] is None
    assert r["drift_ms"] is None


def test_empty_short_and_ended_early():
    for sim in (True, False):
        assert trial(capture(1, duration=1, drop=[0]), simulated=sim)["status"] == "fail"
        assert trial(capture(1, duration=1), simulated=sim)["status"] == "unknown"
        assert trial(capture(10, drop=range(16, 40)), simulated=sim)["status"] == "fail"


def test_multirate_sync_compares_common_time_not_sample_number():
    sources = [capture(1000), capture(128, offset=.15), capture(50, offset=1)]
    report = trial(*sources, sync_ms=0)
    assert report["status"] == "pass"
    assert report["sync"]["max_ms"] == 0
    assert trial(capture(50), capture(128, offset=5))["sync"]["status"] == "unknown"
    a, b = capture(1000, ppm=1000), capture(128, ppm=-1000, offset=.2)
    report = trial(a, b, drift_ppm=2000, drift_ms=10)
    assert report["status"] == "fail"
    assert all(r["status"] == "pass" for r in report["streams"])
    assert report["sync"]["max_ms"] == pytest.approx(7.8, abs=.005)
    assert report["sync"]["first_violation_s"] == pytest.approx(2.6, abs=.002)


def pulses(rate, times=(.5, 1.5, 2.5), correction=0):
    s = capture(rate)
    s["trigger"] = 2
    s["timestamps"] -= correction
    s["correction"] += correction
    s["values"][:, 1] = 0
    for t in times:
        s["values"][round(t * rate), 1] = 1
    return s


def test_real_pulses_use_clock_correction_and_sampling_bounds():
    a = pulses(2000, correction=.1)
    report = trial(a, pulses(1000), simulated=False)
    assert report["status"] == "pass"
    assert report["sync"]["count"] == 3
    assert report["sync"]["max_ms"] == pytest.approx(0)
    assert report["sync"]["upper_ms"] == pytest.approx(1)
    # 50 Hz can hide up to 20 ms of skew even for apparently identical edges.
    sync = trial(a, pulses(50), simulated=False)["sync"]
    assert sync["status"] == "unknown"
    assert sync["upper_ms"] == pytest.approx(20)
    sync = trial(a, pulses(1000, (.5, 1.510, 2.5)), simulated=False)["sync"]
    assert sync["status"] == "fail"
    assert sync["max_ms"] == pytest.approx(10)
    assert sync["lower_ms"] == pytest.approx(9)
    assert sync["first_violation_s"] == pytest.approx(1.510)


@pytest.mark.parametrize("times", [(), (.5,), (.5, 2.5), (1.1, 2.1, 3.1)])
def test_real_pulses_cannot_be_matched_unambiguously(times):
    sync = trial(pulses(1000), pulses(1000, times), simulated=False)["sync"]
    assert sync["status"] == "unknown"
    assert sync["max_ms"] is None


def test_inclusive_limits_despite_clock_roundoff():
    assert trial(capture(ppm=-100), drift_ppm=100, latency_ms=2, age_ms=6)["status"] == "pass"
    report = trial(pulses(1000), pulses(2000), simulated=False, sync_ms=1)
    assert report["status"] == "pass"


def test_recovered_pause_not_hidden_by_percentile():
    source = capture(duration=12)
    source["received"][4000:4350] = source["received"][4350]
    row = trial(source)["streams"][0]
    assert row["age_ms"] == pytest.approx(6)
    assert row["latency_ms"] == pytest.approx(2)
    assert row["max_silence_ms"] == pytest.approx(351)
    assert row["status"] == "fail"
    assert row["first_violation_s"] == pytest.approx(4.255)


def test_received_payload_order_is_part_of_reconstruction():
    source = capture()
    for key in ("values", "index"):
        source[key][[0, 1]] = source[key][[1, 0]]
    row = trial(source)["streams"][0]
    assert row["max_error"] == 0 and row["missing"] == 0
    assert row["reconstructed"] is False
    assert row["status"] == "fail"


def test_consumer_backlog_is_not_oscillator_drift_or_transport():
    s = capture(rate=500, duration=1)
    s["processing_start"] = s["received"] + s["index"] * .001
    s["processing_end"] = s["processing_start"] + .003
    row, = trial(s)["streams"]
    assert row["drift_ms"] == row["drift_ppm"] == 0
    assert row["latency_ms"] == pytest.approx(2)
    assert row["queue_growth_ms"] == pytest.approx(450)
    assert row["processing_ms"] == pytest.approx(3)
    assert row["result_max_ms"] == pytest.approx(508)
    assert row["status"] == "fail" and row["unfinished"] == 0
    assert row["pending_at_end"] > 0 and row["result_over"] > 400
    assert row["series"]["result_age"][-1] == pytest.approx(508)


def test_unfinished_queue_must_fail_even_if_completed_results_meet_budget():
    s = capture()
    s["processing_start"] = s["received"].copy()
    s["processing_end"] = s["received"] + .001
    s["processing_end"][-2:] = np.nan
    s["rejected"] = 1
    row, = trial(s)["streams"]
    assert row["status"] == "fail" and row["unfinished"] == 2 and row["rejected"] == 1
    assert row["result_ms"] == pytest.approx(7)
    assert row["series"]["queue"][-1] is None


def test_timed_live_corrects_both_clock_stamps_and_ordinary_live_hides_transit():
    s = capture()
    s["received"] += .25
    s["correction"][:] = .25
    ordinary, = trial(s, simulated=False)["streams"]
    assert ordinary["latency_ms"] is None
    s["timed"] = True
    row, = trial(s, simulated=False)["streams"]
    assert row["age_ms"] == pytest.approx(6)
    assert row["latency_ms"] == pytest.approx(2)
    assert row["sender_wait_ms"] == pytest.approx(4)
    assert row["reconstructed"] is None


def test_peak_deadline_checks_a_single_late_row():
    s = capture()
    s["received"][-1] += .02
    row, = trial(s)["streams"]
    assert row["status"] == "pass" and row["age_over"] == row["latency_over"] == 1
    row, = analyze([s], True, LIMITS, strict_timing=True)["streams"]
    assert row["status"] == "fail"
    assert row["first_violation_s"] == pytest.approx(3.999)


def test_newest_sample_is_younger_than_the_whole_read():
    s = capture(500, duration=1)
    s["received"] = np.repeat(s["received"][49::50], 50)
    row, = trial(s)["streams"]
    assert row["read_count"] == 10 and row["read_size"] == 50
    assert row["newest_age_ms"] == pytest.approx(6)
    assert row["age_ms"] > 90 and row["latency_ms"] > 90
    assert row["drift_ms"] == 0


def test_online_uses_only_window_endpoints_and_counts_skips_separately():
    s = capture()
    s.update(window_samples=500, skipped=6, update_pending=False)
    s["processing_start"] = np.full(len(s["received"]), np.nan)
    s["processing_start"][499::100] = s["received"][499::100] + .002
    s["processing_end"] = s["processing_start"] + .01
    row, = trial(s)["streams"]
    assert row["result_ms"] == pytest.approx(18)
    assert row["update_period_ms"] == pytest.approx(100)
    assert row["status"] == "fail" and row["skipped"] == 6 and row["missing"] == 0
    assert row["updates"] == len(row["series"]["work_time"]) == 36
    assert row["unfinished"] is None
    s["skipped"] = 0
    assert trial(s)["status"] == "pass"
    s["processing_start"][:] = np.nan
    assert trial(s)["status"] == "unknown"
