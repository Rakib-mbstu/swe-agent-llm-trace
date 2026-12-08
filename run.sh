#!/usr/bin/env bash
# Run the SWE-agent test suite under the tracer and write the CSVs.
# Usage: bash run.sh /path/to/SWE-agent [output_dir]
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "${1:?usage: bash run.sh /path/to/SWE-agent [output_dir]}" && pwd)"
OUT="$(mkdir -p "${2:-$HERE/output}" && cd "${2:-$HERE/output}" && pwd)"

[ -d "$REPO/sweagent" ] && [ -d "$REPO/tests" ] || { echo "Not a SWE-agent checkout: $REPO" >&2; exit 1; }
python3 -c "import sys; assert sys.version_info >= (3, 11)" || { echo "Python 3.11+ required" >&2; exit 1; }
python3 -c "import tree_sitter, tree_sitter_python" 2>/dev/null || {
  echo "Missing dependencies: pip install -r $HERE/requirements.txt" >&2; exit 1; }

echo "SWE-agent: $REPO (commit $(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo unknown))"

cd "$REPO"
# Failing tests do not stop the run; their outcome is recorded in test_outcomes.csv.
TRACE_REPO="$REPO" TRACE_OUT="$OUT/runtime_trace.json" PYTHONPATH="$HERE/tracer" \
  python3 -m pytest -q -p runtime_plugin -p no:cacheprovider tests || true

python3 "$HERE/tracer/build_csv.py" --repo "$REPO" --runtime "$OUT/runtime_trace.json" --out-dir "$OUT"
