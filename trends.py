"""Compare measured settings along one axis at a time. Never interpolate a pass."""

from collections import defaultdict


AXES = ("channels", "rate", "processing")
UNITS = (" ch", " Hz", " ms of work")


def coordinates(p):
    # A synchronization test always keeps the complete stream group together.
    return (p["channels"][0], p["rates"][0], p["work_ms"])


def boundary(rows, allow_recovery=False):
    """Describe the first transition on an ordered list of (value, decision)."""
    passing = {"pass", "recovered"} if allow_recovery else {"pass"}
    known = [(x, state in passing) for x, state in rows if state != "unknown"]
    first = next((i for i, (_, ok) in enumerate(known) if not ok), len(known))
    return dict(last=known[first-1][0] if first else None,
                first=known[first][0] if first < len(known) else None,
                reversal=any(ok for _, ok in known[first:]),
                incomplete=len(known) != len(rows))


def comparisons(points):
    """Compare one parameter at a time with all other settings held fixed."""
    for axis in (2, 1, 0):
        groups = defaultdict(list)
        for p in points:
            key = coordinates(p)
            fixed = tuple((i, x) for i, x in enumerate(key) if i != axis)
            groups[fixed].append((key[axis], p["level"]))
        identical = defaultdict(list)
        for fixed, values in groups.items():
            if len(values) >= 2:
                identical[tuple(sorted(values))].append(fixed)
        for values, settings in identical.items():
            if len(settings) == len(groups) and len(settings) > 1:
                context = f"All {len(settings)} combinations of the other settings"
            else:
                context = " / ".join(" · ".join(f"{x:g}{UNITS[i]}" for i, x in fixed)
                                     for fixed in settings)
            yield dict(axis=AXES[axis], unit=UNITS[axis], context=context, rows=values,
                       initial=boundary(values), final=boundary(values, True))


def describe(line):
    """Highlight a reversal or missing evidence before suggesting a narrower test."""
    parts = []
    for key in ("initial", "final"):
        if key == "final" and line["initial"] == line["final"]:
            continue
        b = line[key]
        lo, hi, unit = b["last"], b["first"], line["unit"]
        phase = "Including retries, " if key == "final" else ""
        if hi is None:
            message = (f"all measured settings passed through {lo:g}{unit}." if lo is not None
                       else "no complete results.")
        elif lo is None:
            message = f"even the smallest setting failed at {hi:g}{unit}."
        else:
            message = f"{lo:g}{unit} passed. First failure at {hi:g}{unit}."
        if b["reversal"]:
            message += " A higher value passed again. Repeat this range."
        if b["incomplete"]:
            message += " Some points are unverified."
        text = phase + message
        parts.append(text[0].upper() + text[1:])
    return " ".join(parts)
