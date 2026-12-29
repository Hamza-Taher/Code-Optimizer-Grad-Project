"""Pytest plugin that runs INSIDE the target project's test process.

It is copied next to the workspace and loaded with `-p opt_probe`, so it must only
use the standard library and pytest, and must never import `optimization`.

Modes (from the JSON config named by OPT_PROBE_CONFIG):
  run      record the outcome and duration of every test
  profile  same, plus a cProfile of each test body, limited to project functions
  bench    run the selected tests several times and record each duration
  record   run the selected tests and record what one function returned per input
"""
from __future__ import annotations

import cProfile
import ctypes
import gc
import hashlib
import json
import os
import re
import sys
import threading
import time

import pytest
from _pytest.runner import runtestprotocol

with open(os.environ["OPT_PROBE_CONFIG"], encoding="utf-8") as _fh:
    _CFG = json.load(_fh)

_MODE = _CFG["mode"]
_ROOT = os.path.normcase(os.path.realpath(_CFG["root"])) + os.sep
_SELECTED = set(_CFG.get("tests") or [])
_SKIP = set(_CFG.get("skip") or [])
_LIMIT = _CFG.get("limit")  # seconds for one test
_STOP_AT = time.monotonic() + _CFG["stop_after"] if _CFG.get("stop_after") else None

_outcomes: dict = {}
_durations: dict = {}
_samples: dict = {}
_functions: dict = {}  # "rel:line:name" -> {"calls", "cum", "own", "tests": {nodeid: cum}, "own_tests": {nodeid: own}}
_too_slow: list = []
_not_run: list = []
_collect_errors: list = []
_rel_cache: dict = {}


def _rel(filename):
    """Path relative to the project, or None for code outside it."""
    if filename not in _rel_cache:
        rel = None
        if filename != "~" and not filename.startswith("<"):  # "~" is how cProfile calls built-ins
            full = os.path.realpath(filename)
            if os.path.normcase(full).startswith(_ROOT):
                rel = full[len(_ROOT):].replace("\\", "/")
        _rel_cache[filename] = rel
    return _rel_cache[filename]


def _note(report):
    """Fold setup / call / teardown reports into one outcome per test."""
    node = report.nodeid
    if report.failed:
        _outcomes[node] = "failed"
    elif report.skipped:
        _outcomes.setdefault(node, "skipped")
    elif report.when == "call":
        _outcomes.setdefault(node, "passed")
    if report.when == "call":
        _durations[node] = report.duration


def pytest_collectreport(report):
    if report.failed:
        _collect_errors.append([report.nodeid, str(report.longrepr)[-1500:]])


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    if not _SELECTED and not _SKIP:
        return

    def wanted(item):
        return item.nodeid not in _SKIP and (not _SELECTED or item.nodeid in _SELECTED)

    keep = [i for i in items if wanted(i)]
    drop = [i for i in items if not wanted(i)]
    if drop:
        config.hook.pytest_deselected(items=drop)
    items[:] = keep


def pytest_runtest_logreport(report):
    if _MODE != "bench":
        _note(report)


# ---- time limits ---------------------------------------------------------------

class _TooSlow(BaseException):
    """Raised inside a test that passed its time limit; `except Exception` cannot swallow it."""


class _Watchdog:
    """Stops one test. If the test is stuck in C code, saves the results and ends the process."""

    def __init__(self, nodeid):
        self.nodeid = nodeid
        self.done = False
        self.fired = False
        self.lock = threading.Lock()
        self.thread = threading.get_ident()
        self.timer = self.start(_LIMIT, self.interrupt)

    @staticmethod
    def start(seconds, action):
        timer = threading.Timer(seconds, action)
        timer.daemon = True
        timer.start()
        return timer

    def interrupt(self):
        with self.lock:
            if self.done:
                return
            self.fired = True
            _too_slow.append(self.nodeid)
            self.timer = self.start(max(_LIMIT * 0.25, 5), self.give_up)
            ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(self.thread), ctypes.py_object(_TooSlow))

    def give_up(self):
        with self.lock:
            if self.done:
                return
            _outcomes[self.nodeid] = "failed"
            _save(True)
            os._exit(3)

    def stop(self):
        with self.lock:
            self.done = True
            self.timer.cancel()
            if self.fired:  # not delivered yet: it must not hit the next test
                ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(self.thread), None)


def _limited(item, steps):
    dog = _Watchdog(item.nodeid) if _LIMIT else None
    try:
        yield from steps
    finally:
        if dog:
            dog.stop()


def _just_run():
    yield


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_setup(item):
    yield from _limited(item, _just_run())


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_call(item):
    yield from _limited(item, _measured_call(item))


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_teardown(item):
    yield from _limited(item, _just_run())


# ---- profile -------------------------------------------------------------------

_COMPARISONS = {"__eq__", "__ne__", "__lt__", "__le__", "__gt__", "__ge__", "__hash__"}


def _own_times(stats):
    """Time of each project function without the project functions it calls.

    Built-ins, comparisons and the pieces of a function that Python calls separately
    (lambdas, generator expressions) count as part of the function that uses them.
    """
    own = {}
    for func, (_cc, _nc, tt, ct, callers) in stats.items():
        filename, _line, name = func
        if _rel(filename) is not None:
            own[func] = own.get(func, 0.0) + tt
            if name not in _COMPARISONS and not name.startswith("<"):
                continue
        elif filename != "~":
            continue
        for caller, row in callers.items():
            if caller != func and _rel(caller[0]) is not None:
                own[caller] = own.get(caller, 0.0) + row[3]
    return own


def _measured_call(item):
    if _MODE == "profile":
        prof = cProfile.Profile()
        try:
            prof.enable()
        except ValueError:  # the test suite is already profiling itself
            yield
            return
        yield
        prof.disable()
        prof.create_stats()
        own_times = _own_times(prof.stats)
        for func, (_cc, nc, _tt, ct, _callers) in prof.stats.items():
            filename, line, name = func
            rel = _rel(filename)
            if rel is None:
                continue
            row = _functions.setdefault("%s:%d:%s" % (rel, line, name),
                                        {"calls": 0, "cum": 0.0, "own": 0.0, "tests": {}, "own_tests": {}})
            own = min(own_times.get(func, 0.0), ct)
            row["calls"] += nc
            row["cum"] += ct
            row["own"] += own
            row["tests"][item.nodeid] = ct
            row["own_tests"][item.nodeid] = own
    elif _MODE == "record":
        sys.setprofile(_recorder)
        try:
            yield
        finally:
            sys.setprofile(None)
    else:
        yield


# ---- bench ---------------------------------------------------------------------

def _clear_caches():
    """Empty the project's lru_caches so a repeat cannot be served by the previous one."""
    for mod in list(sys.modules.values()):
        filename = getattr(mod, "__file__", None)
        if not isinstance(filename, str) or _rel(filename) is None:
            continue
        for obj in list(vars(mod).values()):
            owners = list(vars(obj).values()) if isinstance(obj, type) else [obj]
            for o in owners:
                clear = getattr(o, "cache_clear", None)
                if callable(clear) and hasattr(o, "cache_info"):
                    clear()


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_protocol(item, nextitem):
    if _MODE != "bench":
        if _STOP_AT is not None and time.monotonic() > _STOP_AT:
            _not_run.append(item.nodeid)
            if nextitem is None:  # the fixtures of the last test that ran are still open
                item.session._setupstate.teardown_exact(None)
            return True
        return None
    known = max(_CFG["durations"].get(item.nodeid, 0.0), 1e-5)
    budget = _CFG["seconds"] / max(len(_SELECTED), 1)
    reps = max(1, min(_CFG["max_repeats"], int(budget / known)))
    if not hasattr(item, "_initrequest"):
        reps = 1
    samples = []
    # Between repeats only the test itself is torn down, so its fixtures are made again
    # while those of its class and module stay.
    for i in range(reps):
        if i:
            item._initrequest()
        _clear_caches()
        if i < 3:
            gc.collect()
        reports = runtestprotocol(item, nextitem=item.parent if i < reps - 1 else nextitem, log=False)
        ok = all(r.passed for r in reports)
        if i == 0:
            for r in reports:
                _note(r)
        if ok:
            samples += [r.duration for r in reports if r.when == "call"]
        elif i:
            # Not repeatable inside one process: only the first run is trustworthy.
            samples = samples[:1]
            break
        else:
            break
    if i < reps - 1:  # stopped early: leave nothing behind for the next test
        try:
            item.session._setupstate.teardown_exact(nextitem)
        except Exception:
            pass
    _samples[item.nodeid] = samples
    return True


# ---- record --------------------------------------------------------------------

_ADDRESS = re.compile(r"0x[0-9a-fA-F]+")
_open_calls: dict = {}
_records: dict = {}
_spent = 0.0


def _digest(value):
    return hashlib.sha256(_ADDRESS.sub("0x", repr(value)).encode("utf-8", "replace")).hexdigest()[:20]


def _args_digest(frame):
    code = frame.f_code
    n = code.co_argcount + code.co_kwonlyargcount
    n += bool(code.co_flags & 0x04) + bool(code.co_flags & 0x08)
    local = frame.f_locals
    return _digest([(name, local.get(name)) for name in code.co_varnames[:n]])


def _recorder(frame, event, arg):
    global _spent
    if event not in ("call", "return"):
        return
    code = frame.f_code
    if code.co_name != _CFG["function"]:
        return
    if _rel(code.co_filename) != _CFG["file"]:
        return
    if getattr(code, "co_qualname", _CFG["qualname"]) != _CFG["qualname"]:
        return
    if event == "call" and (len(_records) >= 500 or _spent > 5.0):
        return
    start = time.perf_counter()
    try:
        if event == "call":
            _open_calls[id(frame)] = _args_digest(frame)
        else:
            key = _open_calls.pop(id(frame), None)
            if key is not None:
                # The arguments are hashed again so in-place changes are compared too.
                names = code.co_varnames[: code.co_argcount]
                after = [(n, frame.f_locals.get(n)) for n in names]
                seen = _records.setdefault(key, [])
                value = _digest((arg, after))
                if value not in seen:
                    seen.append(value)
    except Exception:  # a broken __repr__ must not break the project's tests
        _open_calls.pop(id(frame), None)
    _spent += time.perf_counter() - start


# ---- output --------------------------------------------------------------------

def pytest_sessionfinish(session):
    _save(False)


def _save(stuck):
    data = {
        "stuck": stuck,
        "too_slow": _too_slow,
        "not_run": _not_run,
        "outcomes": _outcomes,
        "durations": _durations,
        "samples": _samples,
        "functions": _functions,
        "records": _records,
        "collect_errors": _collect_errors,
    }
    with open(_CFG["out"], "w", encoding="utf-8") as fh:
        json.dump(data, fh)
