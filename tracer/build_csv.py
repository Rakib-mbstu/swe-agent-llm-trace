#!/usr/bin/env python3
"""Turn the runtime trace into the CSVs.

Usage:
    python build_csv.py --repo SWE-agent --runtime runtime.json --out-dir output
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--runtime", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args()
    build(a.repo.resolve(), a.runtime, a.out_dir)


if __name__ == "__main__":
    main()
