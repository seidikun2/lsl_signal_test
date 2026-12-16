"""Known clocks, sent payloads and physical trigger brackets, no network required."""

import json

import numpy as np
import pytest

from lslbench.analysis import PLOT_POINTS, analyze
from lslbench.transmission import signal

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


def test_freshness_uses_read_endpoints_but_keeps_all_row_statistics():
    s = capture(500, duration=1)
    s["received"] = np.repeat(s["received"][49::50], 50)
    ordinary, = trial(s, simulated=False)["streams"]
    assert ordinary["status"] == "fail"
    fresh, = trial(s, simulated=False, freshness=True)["streams"]
    assert fresh["status"] == "pass"
    assert fresh["age_checked_ms"] == pytest.approx(6)
    assert fresh["age_ms"] == ordinary["age_ms"] > 90
    assert fresh["age_over"] == 0
    s["received"][-50:] += .25
    late, = trial(s, simulated=False, freshness=True, age_ms=250)["streams"]
    assert late["age_over"] == 1
    assert late["first_violation_s"] == pytest.approx(.998)


def test_freshness_checks_absolute_extremes_without_moving_time_stamps():
    s = capture()
    s["correction"][-1] += .3  # last stamp is in the future
    row, = trial(s, simulated=False, freshness=True, age_ms=250)["streams"]
    assert row["age_checked_ms"] == pytest.approx(294)
    assert row["status"] == "fail" and row["age_over"] == 1
    assert row["age_max_ms"] == pytest.approx(6)


def test_fresh_result_peak_and_receiver_time_are_independent():
    s = capture()
    s.update(window_samples=500, step_samples=50, skipped=0, update_pending=False)
    s["processing_start"] = np.full(len(s["received"]), np.nan)
    s["processing_start"][499::50] = s["received"][499::50] + .003
    s["processing_end"] = s["processing_start"] + .01
    s["processing_end"][-1] += .49
    row, = trial(s, simulated=False, freshness=True, age_ms=250, result_ms=500)["streams"]
    assert row["status"] == "fail" and row["result_over"] == 1
    assert row["result_ms"] == pytest.approx(19)
    assert row["result_checked_ms"] == pytest.approx(509)
    assert row["read_to_result_ms"] == pytest.approx(13)
    assert row["late_at_read"] == 0
    assert row["steps_in_same_read"] == 0
    assert trial(s, simulated=False, freshness=True, result_ms=509)["status"] == "pass"


def test_skips_can_be_forced_by_arrivals_even_with_a_fast_worker():
    s = capture(500, duration=2)
    s["received"] = np.repeat(s["received"][49::50], 50)
    s.update(window_samples=500, step_samples=25, skipped=10, update_pending=False)
    s["processing_start"] = np.full(1000, np.nan)
    s["processing_start"][499::50] = s["received"][499::50]
    s["processing_end"] = s["processing_start"] + .001
    row, = trial(s, simulated=False, freshness=True, age_ms=250, result_ms=500)["streams"]
    assert row["status"] == "fail"
    assert row["steps_in_same_read"] == row["skipped"] == 10
    assert row["updates"] == 11 and row["result_over"] == row["age_over"] == 0
    late, = trial(s, simulated=False, freshness=True, result_ms=5)["streams"]
    assert late["late_at_read"] == late["result_over"] == 11


def test_source_order_failure_is_distinct_from_clock_correction_and_silence():
    s = capture()
    s["timestamps"][2] = s["timestamps"][1]
    row, = trial(s, simulated=False, freshness=True, age_ms=1000)["streams"]
    assert row["status"] == "fail" and row["repeats"] == 1 and row["drift_ms"] is None
    assert not any("Clock correction" in reason for reason in row["issues"])
    s = capture()
    s["received"][2000:] += .35
    row, = trial(s, simulated=False, freshness=True, age_ms=1000)["streams"]
    assert row["age_over"] == 0 and row["status"] == "fail"
    assert "Prolonged gap between deliveries." in row["issues"]


def test_delay_and_pause_are_independent_and_group_boundaries_are_counted_once():
    s = capture(rate=500, duration=1)
    # Twenty groups a second, 25 samples in each. Constant 10 ms after the final sample.
    s["received"] = np.repeat(s["timestamps"][24::25] + .010, 25)
    row, = trial(s, simulated=False, max_gap_ms=60, check_delays=False)["streams"]
    assert row["status"] == "pass" and row["age_ms"] > 50
    assert row["typical_gap_ms"] == pytest.approx(50)
    assert row["longest_gap_ms"] == pytest.approx(50)
    assert row["max_silence_ms"] == pytest.approx(58)  # includes the initial wait
    assert len(row["series"]["gap_ms"]) == 19
    assert row["pauses_over"] == 0
    strict, = trial(s, simulated=False, max_gap_ms=50, check_delays=False)["streams"]
    assert strict["pauses_over"] == 1 and strict["status"] == "fail"
    assert strict["first_violation_s"] == pytest.approx(.050)
    assert trial(s, simulated=False, max_gap_ms=60, check_delays=True)["status"] == "fail"


def test_one_group_does_not_invent_an_interval_or_hide_a_stopped_source():
    s = capture(rate=500, duration=.1)
    s["received"][:] = s["start"] + .025
    row, = trial(s, simulated=False, max_gap_ms=50, check_delays=False)["streams"]
    assert row["status"] == "fail" and row["pauses_over"] == 1
    assert row["max_silence_ms"] == pytest.approx(75)
    assert row["longest_gap_ms"] is None and row["typical_gap_ms"] is None


def test_a_long_gap_can_fail_even_if_delay_limits_are_off():
    s = capture(rate=500, duration=2)
    s["received"][400:450] = s["received"][450]
    row, = trial(s, max_gap_ms=50, check_delays=False)["streams"]
    assert row["status"] == "fail"
    assert row["longest_gap_ms"] == pytest.approx(102)
    assert row["pauses_over"] == 1
    assert trial(s, max_gap_ms=200, check_delays=False)["status"] == "pass"


def test_delay_breakdown_uses_one_observation_and_marks_unreliable_device_time():
    s = capture()
    s["processing_start"] = s["received"] + .002
    s["processing_start"][10] += .005
    s["processing_end"] = s["processing_start"] + .003
    s["processing_end"][20] += .004
    row, = trial(s)["streams"]
    assert row["slowest"] == pytest.approx(dict(before_send=4, delivery=2, queue=7, work=3))
    assert sum(row["slowest"].values()) == pytest.approx(row["result_max_ms"])
    live, = trial(s, simulated=False)["streams"]
    assert live["slowest"] == pytest.approx(dict(to_app=6, queue=7, work=3))
    s["timestamps"][1] = s["timestamps"][0]
    invalid, = trial(s, simulated=False)["streams"]
    assert invalid["slowest"] == pytest.approx(dict(queue=7, work=3))


def test_live_estimates_compare_both_ends_of_each_read_on_the_receiver_clock():
    s = capture(rate=500, duration=1)
    s["received"] = np.repeat(s["timestamps"][24::25] + .010, 25)
    s["timestamps"] += .3
    s["correction"][:] = -.3
    row, = trial(s, simulated=False)["streams"]
    assert row["read_size"] == 25 and row["read_count"] == 20
    assert row["oldest_at_read_ms"] == pytest.approx(58)
    assert row["latest_at_read_ms"] == pytest.approx(10)
    assert row["push_samples"] is None and row["latency_ms"] is None


@pytest.mark.parametrize("problem", ["duplicate", "future", "offset"])
def test_unreliable_device_clock_keeps_only_the_receiver_timing_in_preview(problem):
    s = capture(rate=500, duration=1)
    s["received"] = np.repeat(s["timestamps"][24::25] + .010, 25)
    if problem == "duplicate":
        s["timestamps"][1] = s["timestamps"][0]
    elif problem == "future":
        s["timestamps"] += .011
    else:
        s["correction"][1] = -.003
    row, = trial(s, simulated=False)["streams"]
    assert row["oldest_at_read_ms"] is row["latest_at_read_ms"] is None
    assert row["read_size"] == 25 and row["typical_gap_ms"] == pytest.approx(50)
