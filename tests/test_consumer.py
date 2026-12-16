"""Deterministic worker scheduling, drain and bounded queue tests."""

from types import SimpleNamespace
import threading

import numpy as np

from lslbench.consumer import Consumer


def reader(n):
    return SimpleNamespace(count=0, data=dict(received=np.zeros(n), values=np.ones((n, 2))))


def test_full_queue_marks_rejections_and_joins_worker(monkeypatch):
    stream = reader(10)
    idle = threading.Event()
    release = threading.Event()
    original = Consumer._run

    def gated(worker):
        idle.set()
        release.wait(5)
        original(worker)

    monkeypatch.setattr(Consumer, "_run", gated)
    worker = Consumer([stream], 1, 2, capacity=1)
    try:
        assert idle.wait(2)
        stream.count = 5
        worker.submit(stream)
        assert stream.accepted == 4
        stream.count = 10
        worker.submit(stream)
        assert stream.rejected == 6
        release.set()
        worker.drain([stream], threading.Event())
        assert np.isfinite(stream.data["processing_end"]).sum() == 4
    finally:
        release.set()
        worker.close()
    assert not worker.thread.is_alive()


def test_online_window_coalesces_late_requests_and_skips_whole_steps():
    stream = reader(200)
    worker = Consumer([stream], 1, 25, window_samples=100)
    try:
        stream.count = 181
        worker.submit(stream)
        worker.drain([stream], threading.Event())
        assert stream.skipped == 3
        assert np.flatnonzero(np.isfinite(stream.data["processing_end"])).tolist() == [180]
        assert not stream.busy and not stream.queued
    finally:
        worker.close()


def test_late_updates_keep_the_original_deadlines():
    stream = reader(260)
    worker = Consumer([stream], 0, 50, window_samples=100)
    try:
        # After serving endpoint 140 the next deadline is 150, not 190.
        stream.count = 140
        worker.submit(stream)
        for _ in range(1000):
            if np.isfinite(stream.data["processing_end"][139]):
                break
            threading.Event().wait(.001)
        assert stream.next_end == 150
        stream.count = 210
        worker.submit(stream)
        worker.drain([stream], threading.Event())
        assert stream.skipped == 1 and stream.next_end == 250
    finally:
        worker.close()
