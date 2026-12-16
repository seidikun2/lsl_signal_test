"""Integration tests exercise actual LSL discovery, sockets, clocks and cleanup."""

import math
import threading
import uuid

import numpy as np
import pytest
from pylsl import StreamInfo, StreamOutlet, local_clock

from lslbench import reception
from lslbench import transmission


def quiet(fraction, message):
    assert 0 <= fraction <= 1
    assert message


def spec(name, rate=100, channels=1, **kwargs):
    return dict(name=name, channels=channels, rate=rate, **kwargs)


def assert_released(token):
    assert not any(token in s["name"] for s in reception.discover(0.55))


def test_sample_window_excludes_stop_even_with_fractional_roundoff():
    assert transmission.sample_count(spec("A", 100), 1.1) == 110
    assert transmission.sample_count(spec("A", 100, ppm=1), 1.1) == 111
    assert transmission.sample_count(spec("A", 0.1), 1) == 1


def test_loopback_multirate_and_cleanup_between_rounds():
    token = uuid.uuid4().hex
    group = [
        spec(token + "A", 1000, 32, kind="EEG", offset_s=0, ppm=500),
        spec(token + "B", 127.5, 6, kind="IMU", offset_s=0.05, ppm=-1000),
        spec(token + "C", 512, kind="EMG", offset_s=0.08, ppm=0),
        spec(token + "D", 50, kind="Sensor", offset_s=0.1, ppm=0),
    ]
    duration = 0.3
    for _ in range(2):
        data = reception.capture(group, duration, True, threading.Event(), quiet)
        assert len(data) == len(group)
        for stream, cfg in zip(data, group):
            rate = cfg["rate"] * (1 + cfg["ppm"] / 1e6)
            seq = np.arange(math.ceil(rate * duration))
            assert stream["sent"] == len(seq)
            assert stream["start"] == data[0]["start"] + cfg["offset_s"]
            np.testing.assert_array_equal(stream["index"], seq)
            np.testing.assert_array_equal(stream["values"], transmission.signal(cfg, seq))
            np.testing.assert_array_equal(stream["timestamps"], stream["start"] + seq / rate)
            assert np.all(stream["received"] >= stream["pushed"])
            assert np.all(stream["pushed"] >= stream["timestamps"])
            assert not stream["correction"].any()
        assert_released(token)


def test_cancel_with_sender_waiting_to_start():
    token = uuid.uuid4().hex
    stop = threading.Event()

    def cancel_after_setup(fraction, message):
        if fraction > 0:
            stop.set()

    with pytest.raises(InterruptedError):
        reception.capture([spec(token, offset_s=60)], 1, True, stop, cancel_after_setup)
    assert_released(token)


def test_failure_releases_outlet_even_with_traceback(monkeypatch):
    token = uuid.uuid4().hex

    def fail(*args):
        raise ArithmeticError("producer failed")

    monkeypatch.setattr(transmission, "signal", fail)
    with pytest.raises(RuntimeError, match="Failed to transmit") as error:
        reception.capture([spec(token)], 1, True, threading.Event(), quiet)
    assert isinstance(error.value.__cause__, ArithmeticError)
    assert_released(token)


def test_real_receiver_preserves_raw_samples_and_external_outlets():
    token = uuid.uuid4().hex
    outlets = [
        StreamOutlet(StreamInfo(token, "Sensor", 2, 100, "double64", token + suffix))
        for suffix in ("A", "B")
    ]
    streams = [s for s in reception.discover() if s["name"] == token]
    assert {s["source_id"] for s in streams} == {token + "A", token + "B"}
    request = spec(token, channels=2)
    with pytest.raises(ValueError, match="ambiguous"):
        reception.capture([request], 0.1, False, threading.Event(), quiet)
    request["source_id"] = token + "A"
    stop = threading.Event()

    def external_source():
        while not stop.wait(0.01):
            timestamp = local_clock() - 0.05
            outlets[0].push_sample([timestamp, 42], timestamp=timestamp)

    producer = threading.Thread(target=external_source)
    producer.start()
    try:
        stream, = reception.capture([request], 1.1, False, stop, quiet)
    finally:
        stop.set()
        producer.join()
    assert "sent" not in stream and "index" not in stream and "pushed" not in stream
    assert len(stream["timestamps"]) > 0
    np.testing.assert_array_equal(stream["values"][:, 0], stream["timestamps"])
    assert np.all(stream["values"][:, 1] == 42)
    assert np.all(stream["received"] > stream["timestamps"])
    assert np.isfinite(stream["correction"]).all()
    assert len([s for s in reception.discover() if s["name"] == token]) == 2


def test_reject_incompatible_metadata_without_fallback(monkeypatch):
    info = StreamInfo("device", "Sensor", 2, 127.5, "int16", "origin")
    monkeypatch.setattr(reception, "resolve_streams", lambda **kwargs: [info])
    for request in [spec("device", 127.5, 1), spec("device", 128, 2)]:
        with pytest.raises(ValueError, match="mismatch"):
            reception.capture([request], 1, False, threading.Event(), quiet)
    wrong = spec("device", 127.5, 2, source_id="other")
    with pytest.raises(RuntimeError, match="not found"):
        reception.capture([wrong], 1, False, threading.Event(), quiet)


@pytest.mark.parametrize("window", [0, 100])
def test_processing_with_real_sockets_and_cleanup(window):
    token = uuid.uuid4().hex
    policy = dict(delay_ms=1, block_samples=10, window_samples=window,
                  pull_max_samples=128, pull_timeout_ms=10)
    data, = reception.capture([spec(token, rate=500, channels=64, push_samples=2)],
                              .5, True, threading.Event(), quiet, policy)
    assert len(data["timestamps"]) == 250
    finish = data["processing_end"]
    valid = np.isfinite(finish)
    if window:
        assert 0 < valid.sum() <= 16
        assert np.flatnonzero(valid)[0] >= window - 1
    else:
        assert valid.all()
    assert np.all(finish[valid] >= data["processing_start"][valid])
    assert np.all(data["processing_start"][valid] >= data["received"][valid])
    assert not any(t.name == "signal-consumer" for t in threading.enumerate())
    assert_released(token)


def test_cancellation_interrupts_consumer():
    token = uuid.uuid4().hex
    stop = threading.Event()

    def cancel(fraction, message):
        if fraction > 0:
            stop.set()

    with pytest.raises(InterruptedError):
        reception.capture([spec(token, rate=500)], 2, True, stop, cancel,
                          dict(delay_ms=1000, block_samples=1))
    assert not any(t.name == "signal-consumer" for t in threading.enumerate())
    assert_released(token)
