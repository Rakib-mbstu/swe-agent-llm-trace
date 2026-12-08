"""pytest plugin: for every test, record which test line reaches an LLM call site, an execution
site, or model-response code, by running the test.

Env: TRACE_REPO (SWE-agent repo root), TRACE_OUT (json output path). Needs Python 3.11+.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from sinks import EXEC_SITES, LLM_SITES, MODEL_RESPONSE_FUNCS, find_sites  # noqa: E402

REPO = Path(os.environ["TRACE_REPO"]).resolve()
OUT = os.environ["TRACE_OUT"]

SITES: dict[str, dict[int, str]] = {}
for kind, specs in (("llm", LLM_SITES), ("exec", EXEC_SITES)):
    for rel, lines in find_sites(REPO, specs).items():
        for ln in lines:
            SITES.setdefault(str(REPO / rel), {})[ln] = kind
MODEL_FUNCS = {str(REPO / rel): names for rel, names in MODEL_RESPONSE_FUNCS.items()}
PROD_PREFIX = str(REPO / "sweagent") + os.sep

hits: set[tuple] = set()
chains: dict[tuple, str] = {}
outcomes: dict[str, str] = {}
_state = {"item": None, "code": None}
_code_has_site: dict = {}


def _test_frame(frame):
    code = _state["code"]
    f = frame
    while f is not None:
        if f.f_code is code:
            return f
        f = f.f_back
    return None


def _chain(frame, stop):
    parts, f = [], frame
    while f is not None and f is not stop:
        if f.f_code.co_filename.startswith(PROD_PREFIX):
            parts.append(f"{f.f_code.co_qualname}:{f.f_lineno}")
        f = f.f_back
    return " -> ".join(reversed(parts))


def _record(frame, kind, file, line, func):
    tf = _test_frame(frame)
    if tf is None:
        return
    item = _state["item"]
    key = (str(Path(item.path).resolve().relative_to(REPO)), item.originalname or item.name, tf.f_lineno, kind, os.path.relpath(file, REPO), line, func)
    if key not in hits:
        hits.add(key)
        if kind != "model":
            chains[key] = _chain(frame, tf)


def _local(frame, event, arg):
    if event == "line":
        kind = SITES[frame.f_code.co_filename].get(frame.f_lineno)
        if kind:
            _record(frame, kind, frame.f_code.co_filename, frame.f_lineno, frame.f_code.co_qualname)
    return _local


def _trace(frame, event, arg):
    code = frame.f_code
    lines = SITES.get(code.co_filename)
    if not lines:
        return None
    has = _code_has_site.get(code)
    if has is None:
        has = any(ln in lines for _, _, ln in code.co_lines() if ln)
        _code_has_site[code] = has
    return _local if has else None


def _profile(frame, event, arg):
    if event == "call" and frame.f_code.co_name in MODEL_FUNCS.get(frame.f_code.co_filename, ()):
        _record(frame, "model", frame.f_code.co_filename, frame.f_code.co_firstlineno, frame.f_code.co_qualname)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    fn = getattr(item, "obj", None)
    fn = getattr(fn, "__func__", fn)
    _state["item"], _state["code"] = item, getattr(fn, "__code__", None)
    sys.setprofile(_profile)
    sys.settrace(_trace)
    try:
        yield
    finally:
        sys.settrace(None)
        sys.setprofile(None)
        _state["item"] = _state["code"] = None


def pytest_runtest_logreport(report):
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        outcomes[report.nodeid] = report.outcome if not hasattr(report, "wasxfail") else "xfailed"


def pytest_sessionfinish(session):
    keys = ["test_file", "test_func", "test_line", "kind", "file", "line", "func"]
    rows = [dict(zip(keys, k), chain=chains.get(k, "")) for k in sorted(hits, key=str)]
    with open(OUT, "w") as fh:
        json.dump({"hits": rows, "outcomes": outcomes}, fh, indent=1)
