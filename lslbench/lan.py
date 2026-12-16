"""Publish ordinary LSL sources for a second computer running the real receiver."""

import math
import signal as signals
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

import numpy as np
from pylsl import StreamInfo, StreamOutlet, local_clock

from lslbench.settings import validate
from lslbench.transmission import TIMED_PROTOCOL, frequency, push_size, signal


def _publish(outlet, spec, start, stop, timed):
    rate = frequency(spec)
    chunk = push_size(spec)
    first = 0
    try:
        while not stop.is_set():
            indices = np.arange(first, first + chunk)
            stamps = start + indices / rate
            values = signal(spec, indices)
            if timed:
                packet = np.empty((len(indices), spec["channels"] + 1), dtype=np.float64)
                packet[:, :-1] = values
                values = packet
            delay = stamps[-1] - local_clock()
            if delay < -3:
                raise RuntimeError(f"Sender '{spec['name']}' is overloaded. Reduce the load.")
            if stop.wait(max(0, delay)):
                break
            times = stamps.tolist()
            if timed:
                values[:, -1] = local_clock()
            outlet.push_chunk(values, timestamp=times)
            first += chunk
    except Exception as exc:
        # A failed native push can otherwise remain reachable through a future.
        traceback.clear_frames(exc.__traceback__)
        del outlet
        raise


def broadcast(cfg, stop=None, timed=False):
    """Optionally include a submission timestamp for a clock-mapped LAN probe."""
    # The selected profile may describe a stress sweep or a real recording.
    # Check the volume of the actual simultaneous senders before opening outlets.
    specs = validate({**cfg, "mode": "simulated", "test": "sync",
                      "duration": 1, "repeats": 1})["senders"]
    specs = [dict(s, push_samples=cfg.get("push_samples", 0)) for s in specs]
    if stop is None:
        stop = threading.Event()
    identity = uuid.uuid4().hex[:12]
    outlets = []
    interrupted = False

    def request_shutdown(*_):
        # The terminal and the executable launcher can both deliver Ctrl+C.
        # Only set a flag here. Never interrupt a lock or the thread cleanup.
        nonlocal interrupted
        interrupted = True

    with ExitStack() as stack:
        if threading.current_thread() is threading.main_thread():
            previous = signals.signal(signals.SIGINT, request_shutdown)
            stack.callback(signals.signal, signals.SIGINT, previous)
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=len(specs)))
        try:
            for number, spec in enumerate(specs, 1):
                prefix = TIMED_PROTOCOL if timed else "bench"
                source = f"{prefix}-{identity}-{number:02}"
                info = StreamInfo(spec["name"], spec["kind"], spec["channels"] + int(timed),
                                  spec["rate"], "double64" if timed else "float32", source)
                if timed:
                    info.desc().append_child_value("bench_protocol", TIMED_PROTOCOL)
                    info.desc().append_child_value("push_samples", str(push_size(spec)))
                outlets.append(StreamOutlet(info, max_buffered=max(1, math.ceil(2 / spec["rate"]))))
                print(f"{spec['name']} | {spec['channels']} ch | {spec['rate']:g} Hz | {source}",
                      flush=True)
            print("LSL broadcast active. Press Ctrl+C to stop.", flush=True)
            start = local_clock() + 0.1
            futures = [
                pool.submit(_publish, outlet, spec, start + spec["offset_s"], stop, timed)
                for spec, outlet in zip(specs, outlets)
            ]
            while not interrupted and not stop.wait(0.1):
                for job in futures:
                    if job.done():
                        job.result()
        finally:
            stop.set()
            outlets.clear()  # Each worker holds its own reference until it stops.
    print("LSL broadcast stopped.", flush=True)
