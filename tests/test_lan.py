"""Exercise the two-computer protocol locally with ordinary LSL outlets."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from lslbench.lan import broadcast
from lslbench.reception import capture, discover
from lslbench.settings import read_config


def test_broadcast_two_external_streams_without_instrumentation():
    token = uuid.uuid4().hex
    config = read_config()
    config["senders"] = [
        dict(name=token + "A", kind="EEG", channels=4, rate=255.5),
        dict(name=token + "B", kind="IMU", channels=3, rate=50, offset_s=0.1),
    ]
    stop = threading.Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        producer = pool.submit(broadcast, config, stop)
        try:
            requests = [s for s in discover() if s["name"].startswith(token)]
            assert len(requests) == 2
            assert len({s["source_id"] for s in requests}) == 2
            requests.sort(key=lambda s: s["name"])
            data = capture(requests, 0.5, False, threading.Event(), lambda *_: None)
            for stream, cfg in zip(data, config["senders"]):
                assert stream["name"] == cfg["name"]
                assert stream["rate"] == cfg["rate"]
                assert stream["values"].shape[1] == cfg["channels"]
                assert "pushed" not in stream and "index" not in stream
                assert len(stream["timestamps"]) > 2
                np.testing.assert_allclose(np.diff(stream["timestamps"]), 1 / cfg["rate"],
                                           rtol=0, atol=1e-7)
        finally:
            stop.set()
            producer.result(timeout=5)
    assert not any(s["name"].startswith(token) for s in discover(0.55))


def test_timed_probe_carries_submission_clock_outside_the_signal():
    token = uuid.uuid4().hex
    config = read_config()
    config.update(senders=[dict(name=token, kind="EEG", channels=3, rate=500)], push_samples=5)
    stop = threading.Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        producer = pool.submit(broadcast, config, stop, timed=True)
        try:
            request, = [s for s in discover() if s["name"] == token]
            assert request["timed"] and request["channels"] == 3
            data, = capture([request], .4, False, threading.Event(), lambda *_: None)
            assert data["push_samples"] == 5 and data["timed"]
            assert data["values"].shape[1] == 3
            assert np.all(data["timestamps"] <= data["pushed"])
            assert 0 < np.count_nonzero(np.diff(data["pushed"])) < len(data["received"])
        finally:
            stop.set()
            producer.result(timeout=5)
    assert not any(s["name"] == token for s in discover(.55))


def test_repeated_interrupts_stop_all_senders_and_restore_handler():
    import signal

    class InterruptOnce(threading.Event):
        def wait(self, timeout=None):
            if threading.current_thread() is threading.main_thread():
                signal.raise_signal(signal.SIGINT)
                signal.raise_signal(signal.SIGINT)
                return False
            return super().wait(timeout)

    config = read_config()
    config["senders"] = config["senders"][:2]
    stop = InterruptOnce()
    before = signal.getsignal(signal.SIGINT)
    broadcast(config, stop, timed=True)
    assert stop.is_set()
    assert signal.getsignal(signal.SIGINT) == before
