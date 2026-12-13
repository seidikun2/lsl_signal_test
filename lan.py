"""Publish ordinary LSL sources for a second computer running the real receiver."""

import math
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from pylsl import StreamInfo, StreamOutlet, local_clock

from settings import validate
from transmission import frequency, signal


def _publish(outlet, spec, start, stop):
    rate = frequency(spec)
    chunk = max(1, round(0.004 * rate))
    first = 0
    try:
        while not stop.is_set():
            indices = np.arange(first, first + chunk)
            stamps = start + indices / rate
            values = signal(spec, indices)
            delay = stamps[-1] - local_clock()
            if delay < -3:
                raise RuntimeError(f"Sender '{spec['name']}' is overloaded. Reduce the load.")
            if stop.wait(max(0, delay)):
                break
            outlet.push_chunk(values, timestamp=stamps.tolist())
            first += chunk
    except Exception as exc:
        # A failed native push can otherwise remain reachable through a future.
        traceback.clear_frames(exc.__traceback__)
        del outlet
        raise


def broadcast(cfg, stop=None):
    """Emit the configured channels only. Runs until Ctrl+C, cancellation or error."""
    # The selected profile may describe a stress sweep or a real recording.
    # Check the volume of the actual simultaneous senders before opening outlets.
    specs = validate({**cfg, "mode": "simulated", "test": "sync",
                      "duration": 1, "repeats": 1})["senders"]
    if stop is None:
        stop = threading.Event()
    identity = uuid.uuid4().hex[:12]
    outlets = []
    with ThreadPoolExecutor(max_workers=len(specs)) as pool:
        try:
            for number, spec in enumerate(specs, 1):
                source = f"bench-{identity}-{number:02}"
                info = StreamInfo(spec["name"], spec["kind"], spec["channels"],
                                  spec["rate"], "float32", source)
                outlets.append(StreamOutlet(info, max_buffered=max(1, math.ceil(2 / spec["rate"]))))
                print(f"{spec['name']} | {spec['channels']} ch | {spec['rate']:g} Hz | {source}",
                      flush=True)
            print("LSL broadcast active. Press Ctrl+C to stop.", flush=True)
            start = local_clock() + 0.1
            futures = [
                pool.submit(_publish, outlet, spec, start + spec["offset_s"], stop)
                for spec, outlet in zip(specs, outlets)
            ]
            while not stop.wait(0.1):
                for job in futures:
                    if job.done():
                        job.result()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            outlets.clear()  # Each worker holds its own reference until it stops.
    print("LSL broadcast stopped.", flush=True)
