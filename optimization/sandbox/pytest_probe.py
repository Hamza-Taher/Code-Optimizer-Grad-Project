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
import gc
import hashlib
import json
import os
import re
import sys
import time

import pytest
from _pytest.runner import runtestprotocol

with open(os.environ["OPT_PROBE_CONFIG"], encoding="utf-8") as _fh:
    _CFG = json.load(_fh)

_MODE = _CFG["mode"]
_ROOT = os.path.normcase(os.path.realpath(_CFG["root"])) + os.sep
_SELECTED = set(_CFG.get("tests") or [])

_outcomes: dict = {}
_durations: dict = {}
_samples: dict = {}
_functions: dict = {}  # "rel:line:name" -> {"calls", "cum", "tests": {nodeid: cum}}
_collect_errors: list = []
_rel_cache: dict = {}


def _rel(filename):
    """Path relative to the project, or None for code outside it."""
    if filename not in _rel_cache:
        rel = None
        if not filename.startswith("<"):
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
    if not _SELECTED:
        return
    keep = [i for i in items if i.nodeid in _SELECTED]
    drop = [i for i in items if i.nodeid not in _SELECTED]
    if drop:
        config.hook.pytest_deselected(items=drop)
    items[:] = keep


def pytest_runtest_logreport(report):
    if _MODE != "bench":
        _note(report)


# ---- profile -------------------------------------------------------------------

@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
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
        for (filename, line, name), (_cc, nc, _tt, ct, _callers) in prof.stats.items():
            rel = _rel(filename)
            if rel is None:
                continue
            row = _functions.setdefault("%s:%d:%s" % (rel, line, name), {"calls": 0, "cum": 0.0, "tests": {}})
            row["calls"] += nc
            row["cum"] += ct
            row["tests"][item.nodeid] = ct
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
        return None
    known = max(_CFG["durations"].get(item.nodeid, 0.0), 1e-5)
    budget = _CFG["seconds"] / max(len(_SELECTED), 1)
    reps = max(1, min(_CFG["max_repeats"], int(budget / known)))
    if not hasattr(item, "_initrequest"):
        reps = 1
    samples = []
    for i in range(reps):
        if i:
            item._initrequest()
        _clear_caches()
        if i < 3:
            gc.collect()
        reports = runtestprotocol(item, nextitem=item if i < reps - 1 else nextitem, log=False)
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
    data = {
        "outcomes": _outcomes,
        "durations": _durations,
        "samples": _samples,
        "functions": _functions,
        "records": _records,
        "collect_errors": _collect_errors,
    }
    with open(_CFG["out"], "w", encoding="utf-8") as fh:
        json.dump(data, fh)
