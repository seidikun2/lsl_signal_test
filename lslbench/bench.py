"""One spawned worker per case. Only the supervisor persists results and owns the UI."""
import json
import multiprocessing as mp
import signal
import time
from datetime import datetime, timezone
from pathlib import Path

from lslbench.settings import plan
from lslbench.export import export, write
from lslbench import reconstruction


def _worker(pipe, stop, specs, duration, simulated, limits, processing, strict_timing, cpu_budget):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        from lslbench.reception import capture
        from lslbench.analysis import analyze

        def progress(fraction, message):
            pipe.send(("progress", (fraction, message)))

        streams = capture(specs, duration, simulated, stop, progress, processing)
        if stop.is_set():
            raise InterruptedError()
        progress(1, "Checking signals")
        result = analyze(streams, simulated, limits, strict_timing=strict_timing)
        reconstruction.checks(result, streams, cpu_budget)
        for row, spec in zip(result["streams"], specs):
            row.update(kind=spec["kind"], offset_s=spec["offset_s"], ppm=spec["ppm"],
                       trigger=spec["trigger"])
        pipe.send(("result", result))
    except InterruptedError:
        if not stop.is_set():
            pipe.send(("cancelled", None))
    except Exception as exc:
        if not stop.is_set():
            # Only validation/transport messages are intended for an external report.
            message = str(exc) if isinstance(exc, (ValueError, RuntimeError, LookupError)) else ""
            pipe.send(("error", message or "Data collection failed. Verify the source and retry."))
    finally:
        pipe.close()


def failure(message):
    return dict(status="fail", error=message, streams=[], sync={"status": "na", "max_ms": None})


def _read_worker(pipe, timeout):
    """Distinguish a quiet pipe from the worker closing its write handle."""
    try:
        if pipe.poll(timeout):
            return pipe.recv()
    except (EOFError, BrokenPipeError):
        return "closed", None
    except OSError as exc:
        # Windows PeekNamedPipe can report ERROR_BROKEN_PIPE on poll itself.
        if getattr(exc, "winerror", None) != 109:
            raise
        return "closed", None
    return "waiting", None


def run_case(cfg, specs, cancel, progress):
    ctx = mp.get_context("spawn")
    read, write = ctx.Pipe(duplex=False)
    stop = ctx.Event()
    child = ctx.Process(target=_worker, args=(
        write, stop, specs, cfg["duration"], cfg["mode"] == "simulated",
        cfg["limits"], cfg["processing"], cfg["strict_timing"], cfg["recovery"]["cpu_percent"]))
    child.start()
    write.close()
    deadline = time.monotonic() + 60 + cfg["duration"] + max(s["offset_s"] for s in specs)
    result = failure("The acquisition process ended without returning data.")
    forced = False
    terminal = False
    try:
        while True:
            if cancel.is_set():
                stop.set()
                result = None
                break
            if time.monotonic() > deadline:
                stop.set()
                result = failure("Acquisition or analysis timed out.")
                break
            kind, data = _read_worker(read, .1)
            if kind == "progress":
                progress(*data)
                continue
            if kind == "waiting":
                if child.is_alive():
                    continue
                # A final send and process exit can race a poll timeout.
                kind, data = _read_worker(read, 0)
                if kind == "waiting":
                    break
                if kind == "progress":
                    progress(*data)
                    continue
            terminal = True
            if kind != "closed":
                result = failure(data) if kind == "error" else data
            break
    finally:
        stop.set()
        # A cancellation may race the last (large) metrics message. Drain it
        # while the worker is closing, so send() never waits on a full pipe.
        until = time.monotonic() + 3
        # No more messages follow a terminal result. Poll only on early exit.
        while not terminal and child.is_alive() and time.monotonic() < until:
            kind, _ = _read_worker(read, .05)
            terminal = kind not in ("waiting", "progress")
        child.join(timeout=max(0, until - time.monotonic()))
        read.close()
        if child.is_alive():
            forced = True
            child.terminate()
            child.join(timeout=2)
        if child.is_alive():
            child.kill()
            child.join()
        code = child.exitcode
        child.close()
    if result is not None:
        if forced or code:
            result.update(status="fail", error=result.get("error") or
                          "The acquisition process required a forced shutdown or exited with an error.")
        result["cleanup"] = "forced" if forced else ("error" if code else "clean")
    return result


def summarize(cfg, cases, cancelled):
    """Do not infer a maximum between tested settings or approve partial repeats."""
    jobs = plan(cfg)
    total = len(jobs)
    status = ("cancelled" if cancelled else "fail" if any(c["status"] == "fail" for c in cases)
              else "unknown" if len(cases) != total or any(c["status"] != "pass" for c in cases)
              else "pass")
    grid = []
    if cfg["test"] == "stress":
        for i in range(0, total, cfg["repeats"]):
            specs = jobs[i]
            c, r = specs[0]["channels"], specs[0]["rate"]
            rows = cases[i:i + cfg["repeats"]]
            state = ("fail" if any(v["status"] == "fail" for v in rows)
                     else "pass" if len(rows) == cfg["repeats"] and all(v["status"] == "pass" for v in rows)
                     else "unknown")
            grid.append(dict(channels=c, rate=r, work_ms=specs[0]["work_ms"], load=c * r, status=state,
                             rounds=[v["number"] for v in rows]))
    return dict(status=status, planned=total, grid=grid,
                max_pass=max((p["load"] for p in grid if p["status"] == "pass"), default=None),
                min_fail=min((p["load"] for p in grid if p["status"] == "fail"), default=None))


def execute(cfg, directory: Path, cancel, update):
    directory.mkdir(exist_ok=True, parents=True)
    if any(directory.iterdir()):
        raise ValueError("Choose an empty output directory.")
    write(directory / "config.json", json.dumps(cfg, indent=2, ensure_ascii=False))
    keys = ("mode", "test", "limits", "duration", "repeats", "processing",
            "strict_timing", "push_samples", "recovery", "simulation")
    data = dict(created=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                cases=[], retests=[], label=cfg.get("label", ""), **{k: cfg[k] for k in keys})
    jobs = plan(cfg)
    enabled = cfg["recovery"]["enabled"]
    total = len(jobs)

    def processing(i):
        return dict(cfg["processing"], delay_ms=jobs[i][0]["work_ms"])

    def perform(i, policy=None, methods=None):
        retry = policy is not None
        policy = policy or processing(i)
        number = i + 1
        position = len(jobs) + len(data["retests"]) + 1 if retry else number
        stage = "After changes" if retry else "Original settings"
        def progress(fraction, message):
            update(position, total, fraction, f"{stage} · {policy['delay_ms']:g} ms processing · {message}")

        specs = [dict(s, retry=retry) for s in jobs[i]]
        progress(0, "Opening LSL connections")
        trial = run_case(dict(cfg, processing=policy), specs, cancel, progress)
        if trial is None:
            cancel.set()
            return
        if retry and any(s.get("reconnect") for s in trial["streams"]):
            methods = [*methods, "StreamInlet(recover=True) for sources with a stable ID"]
        trial.update(number=number, channels=specs[0]["channels"], rate=specs[0]["rate"],
                     phase="reconstruction" if retry else "baseline", methods=methods or [], processing=policy,
                     load=sum(s["channels"] * s["rate"] for s in specs),
                     names=[s["name"] for s in specs],
                     requested=[{k: s[k] for k in ("name", "channels", "rate")} for s in specs])
        data["retests" if retry else "cases"].append(trial)
        progress(1, "Connections closed")

    for i in range(len(jobs)):
        if cancel.is_set():
            break
        perform(i)
    if enabled and not cancel.is_set():
        # Complete every baseline before selecting entire failed settings.
        step = cfg["repeats"]
        failed = [i for i in range(0, len(jobs), step)
                  if any(c["status"] == "fail" for c in data["cases"][i:i + step])]
        total += len(failed) * step
        for start in failed:
            group = data["cases"][start:start + step]
            current = dict(cfg, processing=processing(start))
            policy, methods = reconstruction.retry_plan(current, jobs[start], group)
            for i in range(start, start + step):
                if cancel.is_set():
                    break
                perform(i, policy, methods)
            if cancel.is_set():
                break

    data.update(summarize(cfg, data["cases"], cancel.is_set()))
    reconstruction.qualify(data, cfg, jobs)
    export(directory, data)
    return data
