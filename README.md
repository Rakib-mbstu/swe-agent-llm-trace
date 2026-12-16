# swe-agent-llm-trace

Maps where [SWE-agent](https://github.com/SWE-agent/SWE-agent) calls the LLM and where it executes the model response. It writes two CSVs:

1. **Test CSV** (`llm_trace.csv`): traces each test from the test line that calls production code, to the method that calls the LLM, to the method that executes the model response.
2. **Overall CSV** (`llm_trace_overall.csv`): every method in SWE-agent's code that calls the LLM, including paths no test reaches, each paired with the method that executes its response where there is one.

## How it works

1. **Sites.** `tracer/sinks.py` finds the relevant lines in SWE-agent by matching source text, so no line numbers are hardcoded:
   - LLM call: any `model.query(` or `_model.query(` (which includes scripted test models such as `PredeterminedTestModel`) and `litellm.completion(`
   - Execution of the model response: `self._env.communicate(` in `sweagent/agent/` (inside `DefaultAgent.handle_action`)
   - Model-response code: the `query` methods in `sweagent/agent/models.py` and the parsers in `sweagent/tools/parsing.py`
2. **Runtime trace.** `tracer/runtime_plugin.py` is a pytest plugin. It runs the test suite and records each time a test reaches one of these sites, along with the test line it came from and the call chain.
3. **CSV.** `tracer/build_csv.py` uses Tree-sitter to find the focal method around each site (its qualified name and line count) and writes the CSVs.
4. **Overall CSV.** `build_csv.py` also lists every LLM call site in `sweagent/` statically, without running tests. How each call's response is used was decided by reading the code and is recorded in `RESPONSE_USE` in `tracer/sinks.py`, keyed by the focal method and the variable the response is assigned to. If a newer SWE-agent commit adds a call site with no entry there, the script stops and names it, so no site is paired by guesswork.

Scripted test models count as LLM calls. Tests that reach model-response code but no LLM call (for example, parser tests on hand-written responses) are included with the LLM and execution columns left blank.

## Requirements

- Python 3.11+
- An installed SWE-agent checkout with its test dependencies
- Docker, which some SWE-agent tests need (see *Limitations*)

## Setup

Clone both repositories side by side:

```bash
# SWE-agent, pinned to the commit used for the results in output/
git clone https://github.com/SWE-agent/SWE-agent.git
cd SWE-agent
git checkout 3ea751c087f3
pip install -e .
cd ..

# This tool
git clone https://github.com/Rakib-mbstu/swe-agent-llm-trace.git
cd swe-agent-llm-trace
pip install -r requirements.txt
```

If you already have a SWE-agent checkout with its dependencies installed, skip the first block and pass its path to `run.sh`.

## Run

From the `swe-agent-llm-trace` directory:

```bash
bash run.sh ../SWE-agent             # CSVs are written to ./output
bash run.sh ../SWE-agent /tmp/out    # or to another directory
```

The overall CSV needs no test run. To write only that:

```bash
python3 tracer/build_csv.py --repo ../SWE-agent --out-dir output
```

`run.sh` runs the full SWE-agent test suite under the tracer, then builds the CSVs. Start Docker first if you want the Docker-based tests included (see *Limitations*). A run takes about 10 minutes with Docker, and about a minute without it.

## Output

| File | Content |
|---|---|
| `llm_trace.csv` | The 11 required columns, one row per (test, test line, LLM-calling focal method) |
| `llm_trace_detailed.csv` | The same rows plus the call chains, the model-response code reached, and what the row reaches (`llm`, `llm+execution`, `execution`, `model_response_code`) |
| `llm_trace_overall.csv` | Overall CSV: columns 4 to 11 of the test CSV, one row per LLM call site in SWE-agent |
| `llm_trace_overall_detailed.csv` | The same rows plus whether the response is executed and how it is used |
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

## Overall CSV

`llm_trace_overall.csv` has 10 rows, one per LLM call site in SWE-agent commit `3ea751c087f3`. All model responses that SWE-agent executes go through one method: `DefaultAgent.handle_action` (line 963, 69 lines), which runs the action with `self._env.communicate(`.

| LLM call site | Response executed? | How the response is used |
|---|---|---|
| `DefaultAgent.forward` (agents.py:1042) | Yes | Parsed into an action and passed to `handle_action` |
| `AskColleagues.get_action` (action_sampler.py:89) | Yes | Final completion, returned to `forward` and then executed |
| `BinaryTrajectoryComparison.get_completions` (action_sampler.py:251, 259) | Yes | Candidate actions; the chosen one is returned to `forward` and executed |
| `LiteLLMModel._single_query` (models.py:722) | Yes | The `litellm.completion` API call behind every `LiteLLMModel` query; executed when the query comes from the agent's action path |
| `AskColleagues.get_action` (action_sampler.py:83) | No | Sampled actions are turned into a discussion for the final query |
| `BinaryTrajectoryComparison.get_action` (action_sampler.py:288) | No | Comparison verdict, read as the index of the better action |
| `Preselector.choose` (reviewer.py:284) | No | Read as indices of preselected submissions |
| `Chooser.choose` (reviewer.py:360) | No | Read as the index of the chosen submission |
| `Reviewer.review` (reviewer.py:429) | No | Read as a review score |

The action-sampler paths run only when `action_sampler` is set in the agent config (it is `None` by default), and the reviewer paths only with a retry agent (`type: retry`). No test in `tests/` uses either, so they appear only in the overall CSV.

## Results in `output/`

These come from SWE-agent commit `3ea751c087f3`, run with Docker (Docker Desktop on macOS, image `python:3.11`). There are 42 rows covering 29 tests in `tests/test_agent.py`, `tests/test_models.py`, `tests/test_parsing.py`, `tests/test_run_single.py`, `tests/test_run_batch.py` and `tests/test_run_replay.py`. Of the 131 tests, 127 passed, 3 were `xfail` and 1 failed (see *Limitations*).

- `test_run_single.py`, `test_run_batch.py` and `test_run_replay.py` reach the LLM call in `DefaultAgent.forward` (line 1042). `test_replay` and `test_run_ies_repo_ps_matrix` also execute a command through `DefaultAgent.handle_action` (line 963). The six parameter sets of `test_run_ies_repo_ps_matrix` start the run from the same test line, so they share one row.
- `test_run_single_raises_exception` passes but has no row: its hook raises in `on_instance_start`, before the agent queries the model.
- The `test_env.py` tests pass and exercise the environment directly, so they never reach model code and have no rows.

## Limitations

- **Docker tests.** Tests in `test_run_single.py`, `test_run_batch.py`, `test_run_replay.py` and `test_env.py` start a Docker container. Without Docker they fail before the agent runs and don't appear in the CSV.
- **Network tests.** Some tests clone `https://github.com/swe-agent/test-repo` or call the GitHub API, and unauthenticated API calls can hit rate limits. In the run in `output/`, `tests/test_env_utils.py::test_get_associated_commit_urls` failed with `HTTP 403: rate limit exceeded`. It does not reach model code, so the trace is unaffected.
- **Coverage.** Only paths that the tests actually execute are recorded. Tests marked `xfail` are still traced up to the point where they stop.
