"""Grade timing on the original timeline. Never change timestamps or discard observations."""
import numpy as np


def episodes(bad, starts, ends, tolerance_ms):
    """Intervals in seconds. A good observation closes an episode, including at a read boundary."""
    bad = np.asarray(bad, dtype=bool)
    total, late = len(bad), int(bad.sum())
    record = dict(total=total, late=late, episodes=0, longest_ms=0., state="ok")
    if not late:
        return record
    edges = np.diff(np.r_[False, bad, False].astype(np.int8))
    first, last = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1) - 1
    longest = round(float(np.max(ends[last] - starts[first])) * 1000, 6)
    if longest >= tolerance_ms:
        state = "persistent" if tolerance_ms else "strict"
    elif late > max(2, total // 20):
        state = "frequent"
    elif bad[-1]:
        state = "unresolved"
    else:
        state = "brief"
    record.update(episodes=len(first), longest_ms=longest, state=state)
    return record


def missed_updates(indices, window, hop, skipped, rate, tolerance_ms):
    """Place coalesced updates back on the requested schedule, one slot per due result."""
    due = (indices + 1 - window) // hop
    total = len(indices) + skipped
    if not len(due) or due[0] < 0 or due[-1] != total - 1 or np.any(np.diff(due) <= 0):
        return None
    missed = np.ones(total, dtype=bool)
    missed[due] = False
    slots = np.arange(total + 1) * (hop / rate)
    return episodes(missed, slots[:-1], slots[1:], tolerance_ms)
