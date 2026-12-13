"""Bounded LSL capture. Keep acquisition, submission and read times separate."""

import math
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

import numpy as np
from pylsl import StreamInlet, cf_string, local_clock, resolve_streams
from pylsl.util import LostError, TimeoutError as LSLTimeout

import transmission


def _numeric(info):
    return info.channel_format() != cf_string and 0 < info.nominal_srate() < math.inf


def discover(timeout=1.0):
    """List regular numeric streams without opening any inlets."""
    return [
        dict(name=info.name(), kind=info.type(), channels=info.channel_count(),
             rate=info.nominal_srate(), source_id=info.source_id(), uid=info.uid())
        for info in resolve_streams(wait_time=timeout) if _numeric(info)
    ]


def _check(stop):
    if stop.is_set():
        raise InterruptedError("Test cancelled.")


def _select(infos, specs, identities):
    chosen = []
    for pos, spec in enumerate(specs):
        name = spec["name"]
        source = identities[pos] if identities else spec.get("source_id")
        matches = [
            info for info in infos
            if (identities or info.name() == name)
            and (not source or info.source_id() == source)
        ]
        if not matches:
            raise LookupError(f"Stream '{name}' not found. Check the source and network.")
        if len(matches) > 1:
            raise ValueError(f"Stream '{name}' is ambiguous. Specify a unique source_id.")
        info = matches[0]
        if not _numeric(info):
            raise ValueError(f"Stream '{name}' must be numeric and have a fixed sampling rate.")
        count = spec["channels"] + (2 if identities else 0)
        if info.channel_count() != count or not math.isclose(info.nominal_srate(), spec["rate"]):
            raise ValueError(
                f"Configuration mismatch for '{name}'. The source reports "
                f"{info.channel_count()} channels at {info.nominal_srate():g} Hz."
            )
        if any(other.uid() == info.uid() for other in chosen):
            raise ValueError(f"Stream '{name}' was selected more than once.")
        chosen.append(info)
    return chosen


def _resolve(specs, identities, stop):
    # One network discovery per attempt for the entire multirate cohort.
    for attempt in range(3):
        _check(stop)
        infos = resolve_streams(wait_time=0.55 if identities else 1.0)
        _check(stop)
        try:
            return _select(infos, specs, identities)
        except LookupError as exc:
            if attempt == 2:
                raise RuntimeError(str(exc)) from exc


class _Reader:
    """Preallocate a bounded window even for an outlet exceeding its advertised rate."""

    def __init__(self, spec, info, duration, simulated):
        self.spec = spec
        self.simulated = simulated
        self.inlet = StreamInlet(
            info, max_buflen=max(1, math.ceil(2 / spec["rate"])),
            recover=False, processing_flags=0, as_numpy=True,
        )
        self.count = 0
        self.offset = 0.0
        self.expected = (transmission.sample_count(spec, duration) if simulated
                         else math.ceil(duration * spec["rate"]))
        capacity = math.ceil(self.expected * 1.1) + 32
        self.data = {
            "values": np.empty((capacity, spec["channels"]), dtype=self.inlet.np_dtype),
            "timestamps": np.empty(capacity),
            "received": np.empty(capacity),
            "correction": np.empty(capacity),
        }
        if simulated:
            self.data["index"] = np.empty(capacity)  # Keep malformed values detectable.
            self.data["pushed"] = np.empty(capacity)
        self.chunk = min(4096, max(1, 131072 // info.channel_count()))

    def close(self):
        try:
            self.inlet.close_stream()
        finally:
            self.inlet = None

    def open(self):
        try:
            self.inlet.open_stream(timeout=2.0)
            if not self.simulated:
                self.offset = self.inlet.time_correction(timeout=2.5)
        except (LSLTimeout, LostError) as exc:
            raise RuntimeError(
                f"Failed to connect or estimate the clock offset for '{self.spec['name']}'."
            ) from exc

    def pull(self, refresh):
        try:
            if refresh:
                self.offset = self.inlet.time_correction(timeout=0.01)
            samples, stamps = self.inlet.pull_chunk(timeout=0, max_samples=self.chunk)
            now = local_clock()
        except (LostError, LSLTimeout) as exc:
            raise RuntimeError(f"Lost connection to '{self.spec['name']}'.") from exc
        if not len(stamps):
            return False
        end = self.count + len(stamps)
        data = self.data
        if end > len(data["timestamps"]):
            raise RuntimeError(
                f"'{self.spec['name']}' exceeded the capture buffer. Check the advertised rate."
            )
        rows = slice(self.count, end)
        data["timestamps"][rows] = stamps
        data["received"][rows] = now
        data["correction"][rows] = self.offset
        if self.simulated:
            data["index"][rows] = samples[:, -2]
            data["pushed"][rows] = samples[:, -1]
            samples = samples[:, :-2]
        data["values"][rows] = samples
        self.count = end
        return len(stamps) == self.chunk

    def result(self, start, duration):
        arrays = {key: values[:self.count] for key, values in self.data.items()}
        return dict(self.spec, **arrays, start=start, duration=duration)


def _publish(outlet, spec, start, duration, cancel):
    try:
        return transmission.send(outlet, spec, start, duration, cancel)
    except Exception as exc:
        # Futures keep exception tracebacks alive. Release native outlet references
        # even while a caller is still handling a failed push.
        traceback.clear_frames(exc.__traceback__)
        del outlet
        raise RuntimeError(f"Failed to transmit '{spec['name']}'.") from exc


def _collect(readers, senders, start, end, stop, progress):
    refresh_at = start + 1
    report_at = start
    while True:
        _check(stop)
        now = local_clock()
        if not senders and now >= end:
            return
        refresh = not senders and now >= refresh_at
        if refresh:
            refresh_at = now + 1
        backlog = False
        for reader in readers:
            backlog |= reader.pull(refresh)
        if now >= report_at:
            count = sum(reader.count for reader in readers)
            progress(min(1.0, (now - start) / (end - start)), f"{count} samples received")
            report_at = now + 0.15
        for sender in senders:
            if sender.done():
                sender.result()  # Propagate producer failures while peers are active.
        if now >= end:
            if all(sender.done() for sender in senders):
                # If a sample is missing, allow for late delivery without waiting forever.
                if all(r.count >= r.expected for r in readers) or now > end + 1:
                    return
            if now > end + 3:
                raise RuntimeError("Senders could not keep up with the requested load.")
        if not backlog:
            time.sleep(0.0005)


def capture(specs, duration, simulated, stop, progress):
    """Capture one case. A real outlet is never started, modified or stopped here."""
    _check(stop)
    if not specs:
        raise ValueError("Select at least one stream.")
    progress(0, "Searching for LSL streams...")
    with ExitStack() as cleanup:
        identities = []
        outlets = []
        cleanup.callback(outlets.clear)  # Release pylsl's native outlet handles last.
        if simulated:
            for spec in specs:
                identity = f"lsl-test-{uuid.uuid4().hex}"
                identities.append(identity)
                outlets.append(transmission.create_outlet(spec, identity))
        infos = _resolve(specs, identities, stop)
        progress(0, "Connecting receivers..." if simulated else "Estimating LSL clock offsets...")
        readers = []
        for spec, info in zip(specs, infos):
            reader = _Reader(spec, info, duration, simulated)
            cleanup.callback(reader.close)
            readers.append(reader)
        pool = cleanup.enter_context(ThreadPoolExecutor(max_workers=len(specs)))
        list(pool.map(_Reader.open, readers))
        _check(stop)
        if simulated:
            if not all(outlet.wait_for_consumers(0.5) for outlet in outlets):
                raise RuntimeError("A sender did not detect a connected receiver.")
        else:
            for reader in readers:
                reader.inlet.flush()  # Exclude samples queued during clock setup only.
        cancel = threading.Event()
        cleanup.callback(cancel.set)  # Stop producer threads before joining the pool.
        start = local_clock() + (0.05 if simulated else 0.0)
        starts = [start + (s.get("offset_s", 0) if simulated else 0) for s in specs]
        senders = [
            pool.submit(_publish, outlet, spec, when, duration, cancel)
            for outlet, spec, when in zip(outlets, specs, starts)
        ]
        _collect(readers, senders, start, max(starts) + duration, stop, progress)
        result = [reader.result(when, duration) for reader, when in zip(readers, starts)]
        for stream, sender in zip(result, senders):
            stream["sent"] = sender.result()
        return result
