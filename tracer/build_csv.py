#!/usr/bin/env python3
"""Write the CSVs.

Test CSVs come from the runtime trace; the overall CSV is a static inventory of the repo.

Usage:
    python build_csv.py --repo SWE-agent --runtime runtime.json --out-dir output
    python build_csv.py --repo SWE-agent --out-dir output    # overall CSV only
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from sinks import EXEC_SITES, LLM_SITES, RESPONSE_USE, assigned_name, find_sites
from ts_index import Index

COLUMNS = [
    "Test_func",
    "test_file_name/path",
    "line_number_that_calls_some_production_code",
    "focal_method_file_name/path",
    "focal_method_name_that_calls_llm",
    "line_number_that_calls_the_llm",
    "total_lines_focal_meth_contains",
    "focal_method_file_name/path",
    "focal_method_name_that_execute_the_model_response",
    "line_number_that_execute_the_llm_response",
    "total_lines_of_focal_meth_that_execute_the_model_response_contains",
]
OVERALL_COLUMNS = COLUMNS[3:]
EXTRA = ["llm_call_chain", "execution_call_chain", "model_response_code_reached", "reaches"]


def site_cells(index: Index, hit) -> list:
    f = index.enclosing(hit["file"], hit["line"])
    return [hit["file"], f.qname if f else hit["func"], hit["line"], f.n_lines if f else ""]


def build(repo: Path, runtime: Path, out_dir: Path):
    data = json.loads(runtime.read_text())
    index = Index(repo)

    groups = defaultdict(lambda: {"llm": [], "exec": [], "model": []})
    for h in data["hits"]:
        groups[(h["test_file"], h["test_func"], h["test_line"])][h["kind"]].append(h)

    rows = []
    for (tfile, tfunc, tline), g in sorted(groups.items()):
        base = [tfunc, tfile, tline]
        model = "; ".join(sorted({h["func"] for h in g["model"]}))
        ex = sorted(g["exec"], key=lambda h: (h["file"], h["line"]))
        exec_cells = site_cells(index, ex[0]) if ex else ["", "", "", ""]
        exec_chain = ex[0]["chain"] if ex else ""
        if g["llm"]:
            for h in sorted(g["llm"], key=lambda h: (h["file"], h["line"])):
                reaches = "llm+execution" if ex else "llm"
                rows.append(base + site_cells(index, h) + exec_cells + [h["chain"], exec_chain, model, reaches])
        elif ex:
            rows.append(base + ["", "", "", ""] + exec_cells + ["", exec_chain, model, "execution"])
        else:
            rows.append(base + ["", "", "", ""] + ["", "", "", ""] + ["", "", model, "model_response_code"])

    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "llm_trace.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        w.writerows(r[:len(COLUMNS)] for r in rows)
    with (out_dir / "llm_trace_detailed.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS[:7] + ["focal_method_file_name/path (execution)"] + COLUMNS[8:] + EXTRA)
        w.writerows(rows)

    with (out_dir / "test_outcomes.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["test_id", "outcome"])
        w.writerows(sorted(data["outcomes"].items()))

    tests = {(r[1], r[0]) for r in rows}
    print(f"{len(rows)} rows, {len(tests)} tests -> {out_dir / 'llm_trace.csv'}")


def build_overall(repo: Path, out_dir: Path):
    """Every LLM call site in the repo, paired with the method that executes its response."""
    index = Index(repo)

    def sites(specs):
        out = []
        for rel, lines in sorted(find_sites(repo, specs).items()):
            src = (repo / rel).read_text().splitlines()
            for line in sorted(lines):
                f = index.enclosing(rel, line)
                out.append((rel, f.qname if f else "", line, f.n_lines if f else "", src[line - 1]))
        return out

    execs = sites(EXEC_SITES)
    rows, unknown = [], []
    for rel, qname, line, n, text in sites(LLM_SITES):
        use = RESPONSE_USE.get((qname, assigned_name(text)))
        if use is None:
            unknown.append(f"{rel}:{line} {qname}")
            continue
        status, how = use
        llm = [rel, qname, line, n]
        if status == "executed":
            rows += [llm + list(e[:4]) + [status, how] for e in execs]
        else:
            rows.append(llm + ["", "", "", ""] + [status, how])
    if unknown:
        raise SystemExit("LLM call sites with no entry in sinks.RESPONSE_USE (read the code, then add one):\n  "
                         + "\n  ".join(unknown))

    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "llm_trace_overall.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(OVERALL_COLUMNS)
        w.writerows(r[:len(OVERALL_COLUMNS)] for r in rows)
    with (out_dir / "llm_trace_overall_detailed.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(OVERALL_COLUMNS[:4] + ["focal_method_file_name/path (execution)"] + OVERALL_COLUMNS[5:]
                   + ["response_executed", "how_the_response_is_used"])
        w.writerows(rows)
    print(f"{len(rows)} rows, {len({(r[0], r[2]) for r in rows})} LLM call sites -> {out_dir / 'llm_trace_overall.csv'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--runtime", type=Path, help="runtime trace; omit to write only the overall CSV")
    ap.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args()
    repo = a.repo.resolve()
    if a.runtime:
        build(repo, a.runtime, a.out_dir)
    build_overall(repo, a.out_dir)


if __name__ == "__main__":
    main()
