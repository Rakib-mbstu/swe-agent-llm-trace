"""Where SWE-agent calls the LLM and where it executes the model response.

Sites are located by matching source text, so the same definitions work across commits.
"""
from __future__ import annotations

import re
from pathlib import Path

# (glob under the repo root, regex for the line)
LLM_SITES = [
    ("sweagent/**/*.py", r"\b_?model\.query\("),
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

# How each LLM call's response is used, keyed by (focal method, variable the response is assigned to).
# "executed": the response becomes the agent's action and is run by the method holding EXEC_SITES.
# Anything else is only read (to choose, score or discuss) and never executed.
RESPONSE_USE = {
    ("DefaultAgent.forward", "output"):
        ("executed", "parsed into an action and passed to handle_action"),
    ("AskColleagues.get_action", "final_completion"):
        ("executed", "returned as the chosen completion to DefaultAgent.forward, then handle_action"),
    ("AskColleagues.get_action", "completions"):
        ("not executed", "sampled actions turned into a colleague discussion for the final query"),
    ("BinaryTrajectoryComparison.get_completions", "completions"):
        ("executed", "candidate actions; the one chosen is returned to DefaultAgent.forward, then handle_action"),
    ("BinaryTrajectoryComparison.get_completions", "new_completions"):
        ("executed", "extra candidate actions; the one chosen is returned to DefaultAgent.forward, then handle_action"),
    ("BinaryTrajectoryComparison.get_action", "response"):
        ("not executed", "comparison verdict, interpreted as the index of the better action"),
    ("Preselector.choose", "response"):
        ("not executed", "interpreted as the indices of preselected submissions"),
    ("Chooser.choose", "response"):
        ("not executed", "interpreted as the index of the chosen submission"),
    ("Reviewer.review", "answer"):
        ("not executed", "interpreted as a review score for a submission"),
    ("LiteLLMModel._single_query", "response"):
        ("executed", "API call behind every LiteLLMModel query; executed in handle_action when the query comes from the agent's action path"),
}

_ASSIGNED = re.compile(r"^\s*(\w+)\s*(?::[^=]+)?=[^=]")


def assigned_name(line: str) -> str | None:
    """Variable a source line assigns to, e.g. 'output' for 'output = self.model.query(...)'."""
    m = _ASSIGNED.match(line)
    return m.group(1) if m else None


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
