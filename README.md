# Pull Request Review Agent

Paste a public GitHub pull request URL to review its changes. The page shows which tools ran and lists each finding with a severity, file, line, and suggested fix. You can copy findings into your own review or download them as JSON. The app only reads from GitHub.

[Try the demo](https://pull-request-review-agent.onrender.com/). Pick a sample and click **Run sample**. The samples work without an API key.

## Run it locally

From the project folder, run this with Python 3.12 or newer. There are no packages to install.

```powershell
python app.py
```

Open [localhost:8000](http://localhost:8000/). For live PR reviews, create a [Gemini API key](https://aistudio.google.com/api-keys) and set `GEMINI_API_KEY` in the server environment. The default model is `gemini-3.5-flash-lite`. Set `GEMINI_MODEL` to use a different tool-calling model. The app also supports `GROQ_API_KEY` with `GROQ_MODEL` and `OPENAI_API_KEY` with `OPENAI_MODEL`. If you set multiple keys, it tries the settings in that order and uses the first configured provider for the whole review.

## How a review runs

The model can call four Python functions. Each result goes back to the model before it picks its next step.

| Tool | What it does |
| --- | --- |
| `get_pr_diff` | Reads the changed files and their diffs. |
| `get_file` | Opens a changed file at the PR’s head commit. |
| `run_linter` | Checks added Python lines without running the code. |
| `report_finding` | Saves a finding after checking its fields and line number. |

A review ends when the model finishes or reaches the step limit of up to six calls. Each PR can have up to 30 changed files. Large diffs may be shortened, and the built-in linter checks Python only.

## Sample PRs and results

The linter and scripted tool caller caught **5 of 5 planted bugs with 0 false positives** on both the local fixtures and the published PRs. A finding had to match the expected file, line, and issue. The live model still needs its own benchmark.

| PR | Planted bug | Location |
| --- | --- | --- |
| [#1](https://github.com/Ashi20071313/pull-request-review-agent/pull/1) | Missing `None` check | `labels.py:2` |
| [#2](https://github.com/Ashi20071313/pull-request-review-agent/pull/2) | Bare `except` | `counts.py:4` |
| [#3](https://github.com/Ashi20071313/pull-request-review-agent/pull/3) | Unused import | `totals.py:1` |
| [#4](https://github.com/Ashi20071313/pull-request-review-agent/pull/4) | Duplicate dictionary key | `colors.py:4` |
| [#5](https://github.com/Ashi20071313/pull-request-review-agent/pull/5) | Mutable default argument | `collections_demo.py:1` |

The duplicate-key case replaces the SQL injection example in the assignment. The Git bundle includes `main` and all five sample branches.

```powershell
python -m unittest -v
python benchmark.py
```

## Deploy

On Render, create a Docker web service from `main` and set the health check path to `/healthz`. Add `GEMINI_API_KEY` under **Environment** to enable live reviews with Gemini. Set `REVIEW_ACCESS_CODE` to require a code before someone can use the live review endpoint. The built-in samples run without either setting.

To run the container locally, use these commands and open [localhost:8000](http://localhost:8000/).

```powershell
docker build -t pr-review-agent .
docker run --rm -p 127.0.0.1:8000:8000 pr-review-agent
```
