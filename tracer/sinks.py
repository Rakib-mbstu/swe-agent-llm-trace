"""Where SWE-agent calls the LLM and where it executes the model response.

Sites are located by matching source text, so the same definitions work across commits.
"""
from __future__ import annotations

import re
from pathlib import Path

# (glob under the repo root, regex for the line)
LLM_SITES = [
    ("sweagent/**/*.py", r"\bmodel\.query\("),
    ("sweagent/**/*.py", r"\blitellm\.completion\("),
]
EXEC_SITES = [
    ("sweagent/agent/*.py", r"\bself\._env\.communicate\("),
]
# Functions that produce a model response (scripted models included) or parse one.
MODEL_RESPONSE_FUNCS = {
    "sweagent/agent/models.py": {"query", "_query", "_single_query"},
    "sweagent/tools/parsing.py": {"__call__", "_parse_tool_call"},
}


def find_sites(repo: Path, specs) -> dict[str, set[int]]:
    """Return {relative file path: {line numbers}} for every line matching a spec."""
    out: dict[str, set[int]] = {}
    for glob, pattern in specs:
        rx = re.compile(pattern)
        for path in sorted(repo.glob(glob)):
            rel = str(path.relative_to(repo))
            for i, line in enumerate(path.read_text().splitlines(), start=1):
                if line.lstrip().startswith("#"):
                    continue
                if rx.search(line):
                    out.setdefault(rel, set()).add(i)
    return out
