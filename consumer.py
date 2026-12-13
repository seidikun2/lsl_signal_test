"""An instrumented, bounded application consumer downstream of the LSL read."""
from queue import Empty, Full, Queue
import threading
import time

import numpy as np
from pylsl import local_clock


class Consumer:
    """One shared worker. Queue all blocks or coalesce requests for the latest window."""

    def __init__(self, readers, delay_ms, block_samples, capacity=4096, window_samples=0):
        self.delay = delay_ms / 1000
        self.block = block_samples
        self.window = window_samples
        self.lock = threading.Lock()
        self.jobs = Queue(maxsize=capacity)
        self.halt = threading.Event()
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._run, name="signal-consumer")
        self.error = None
        for reader in readers:
            reader.accepted = 0
            reader.window = self.window
            reader.next_end = self.window
            reader.skipped = 0
            reader.queued = reader.busy = False
            reader.rejected = 0
            for key in ("processing_start", "processing_end"):
                reader.data[key] = np.full_like(reader.data["received"], np.nan)
        self.thread.start()

    def submit(self, reader, final=False):
        if self.window:
            # One request per source, resolved to the newest endpoint at service time.
            with self.lock:
                reader.accepted = reader.count
                if reader.accepted >= reader.next_end and not reader.queued:
                    try:
                        self.jobs.put_nowait((reader, None, None))
                        reader.queued = True
                    except Full:
                        reader.rejected += 1
            return
        first = reader.accepted
        last = reader.count
        if not final:
            last -= (last - first) % self.block
        if last == first:
            return
        try:
            # One entry may cover multiple complete, same-source blocks. The data
            # already reside in a fixed capture buffer, with no mutable ring slots.
            self.jobs.put_nowait((reader, first, last))
        except Full:
            reader.rejected += last - first
        reader.accepted = last

    def _run(self):
        try:
            while not self.halt.is_set():
                try:
                    reader, first, last = self.jobs.get(timeout=.01)
                except Empty:
                    if self.closed.is_set() and self.jobs.empty():
                        return
                    continue
                data = reader.data
                if self.window:
                    with self.lock:
                        reader.queued, reader.busy = False, True
                        last = reader.accepted
                        reader.skipped += (last - reader.next_end) // self.block
                        reader.next_end = last + self.block
                    first = last - self.window
                for begin in range(first, last, self.window or self.block):
                    part = slice(first, last) if self.window else slice(begin, min(begin + self.block, last))
                    # An online result is dated at the newest sample of its window.
                    target = last - 1 if self.window else part
                    started = local_clock()
                    # A real data access plus a controllable wall-clock workload.
                    # Waiting releases the GIL, so this models a busy consumer,
                    # not a CPU benchmark or a delay applied to the receiver.
                    np.mean(data["values"][part], axis=0, dtype=np.float64)
                    if self.halt.wait(self.delay):
                        return
                    finished = local_clock()
                    data["processing_start"][target] = started
                    data["processing_end"][target] = finished
                    reader.busy = False
        except Exception as exc:
            self.error = exc

    def drain(self, readers, stop, timeout=1.0):
        for reader in readers:
            self.submit(reader, final=True)
        self.closed.set()
        deadline = time.monotonic() + timeout
        while self.thread.is_alive() and time.monotonic() < deadline:
            if stop.is_set():
                raise InterruptedError()
            self.thread.join(.01)
        self.close()
        if self.error is not None:
            raise RuntimeError("The processing loop failed.") from self.error

    def close(self):
        self.halt.set()
        self.thread.join()
