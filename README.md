# swe-agent-llm-trace

Traces each test in [SWE-agent](https://github.com/SWE-agent/SWE-agent) from the test line that calls production code, to the method that calls the LLM, to the method that executes the model response. Output is a CSV.

## How it works

1. **Sites.** `tracer/sinks.py` finds the relevant lines in SWE-agent by matching source text, so no line numbers are hardcoded:
   - LLM call: any `model.query(` (which includes scripted test models such as `PredeterminedTestModel`) and `litellm.completion(`
   - Execution of the model response: `self._env.communicate(` in `sweagent/agent/` (inside `DefaultAgent.handle_action`)
   - Model-response code: the `query` methods in `sweagent/agent/models.py` and the parsers in `sweagent/tools/parsing.py`
2. **Runtime trace.** `tracer/runtime_plugin.py` is a pytest plugin. It runs the test suite and records each time a test reaches one of these sites, along with the test line it came from and the call chain.
3. **CSV.** `tracer/build_csv.py` uses Tree-sitter to find the focal method around each site (its qualified name and line count) and writes the CSVs.

Scripted test models count as LLM calls. Tests that reach model-response code but no LLM call (for example, parser tests on hand-written responses) are included with the LLM and execution columns left blank.

## Requirements

- Python 3.11+
- An installed SWE-agent checkout with its test dependencies
- Docker, which some SWE-agent tests need (see *Limitations*)

## Setup and run

```bash
# 1. SWE-agent (skip if you already have a checkout)
git clone https://github.com/SWE-agent/SWE-agent.git
cd SWE-agent
git checkout 3ea751c087f3          # commit used for the results in output/
pip install -e .
cd ..

# 2. This tool
git clone <this repository>
cd swe-agent-llm-trace
pip install -r requirements.txt

# 3. Run
bash run.sh ../SWE-agent           # writes to ./output
bash run.sh ../SWE-agent /tmp/out  # or to another directory
```

## Output

| File | Content |
|---|---|
| `llm_trace.csv` | The 11 required columns, one row per (test, test line, LLM-calling focal method) |
| `llm_trace_detailed.csv` | The same rows plus the call chains, the model-response code reached, and what the row reaches (`llm`, `llm+execution`, `execution`, `model_response_code`) |
| `test_outcomes.csv` | Outcome of every test in the run |
| `runtime_trace.json` | Raw trace |

Columns in `llm_trace.csv`:

1. `Test_func`
2. `test_file_name/path`
3. `line_number_that_calls_some_production_code`: the line in the test that leads to the site
4. `focal_method_file_name/path`
5. `focal_method_name_that_calls_llm`
6. `line_number_that_calls_the_llm`
7. `total_lines_focal_meth_contains`
8. `focal_method_file_name/path` (the method that executes the response)
9. `focal_method_name_that_execute_the_model_response`
10. `line_number_that_execute_the_llm_response`
11. `total_lines_of_focal_meth_that_execute_the_model_response_contains`

The execution columns are filled only when that test line actually executed a model response during the run.

## Results in `output/`

These come from SWE-agent commit `3ea751c087f3`, run without Docker. There are 36 rows covering 23 tests in `tests/test_agent.py`, `tests/test_models.py` and `tests/test_parsing.py`.

## Limitations

- **Docker tests.** Tests in `test_run_single.py`, `test_run_batch.py`, `test_run_replay.py` and `test_env.py` start a Docker container. Without Docker they fail before the agent runs, so they don't appear in the CSV. Run `run.sh` on a machine with Docker to include them. `test_outcomes.csv` lists the tests that did not pass.
- **Network tests.** Some tests (for example, `test_run_hooks.py`) call the GitHub API and can fail on rate limits. None of them reach model code.
- **Coverage.** Only paths that the tests actually execute are recorded. Tests marked `xfail` are still traced up to the point where they stop.
