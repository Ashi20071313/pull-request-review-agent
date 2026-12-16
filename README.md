# Pull Request Review Agent

Paste a public GitHub pull request URL, choose a review focus and step limit, then watch the tool calls as they run. Findings include severity, changed file, added line, explanation and suggested fix. Copy individual findings for human review or download the results as JSON. The app performs read-only GitHub requests.

[Open the hosted demo on Render](https://pull-request-review-agent.onrender.com/) and select **Run sample**. Live model reviews on the deployed service require an OpenAI API key configured in Render.

## Run locally

Use Python 3.12 or newer. The app has no third-party Python dependencies.

```powershell
python app.py
```

Open `http://127.0.0.1:8000`. Choose a **Sample change** and select **Run sample** to see the full flow without credentials. The five cases use the same tools and dispatcher as live reviews with a deterministic caller.

For live reviews, set `OPENAI_API_KEY` in the server environment before starting the app. The browser never receives that key. `OPENAI_MODEL` defaults to `gpt-4.1-mini` and can be set to a Chat Completions model that supports strict tool calling. If `REVIEW_ACCESS_CODE` is set, the UI prompts for that code on live runs.

## How it works

| Tool | Behavior |
| --- | --- |
| `get_pr_diff` | Reads a public PR and verifies that its base and head were stable while fetching the file patches. |
| `get_file(path)` | Retrieves a changed file at its PR head using the Git blob SHA. |
| `run_linter(path)` | Parses Python source with the standard-library AST library. It returns diagnostics on added lines and never imports or executes PR code. |
| `report_finding(severity, file, line, message, fix)` | Validates the fields and checks that the finding points to an added line. It records findings in memory for this request. |

The loop sends JSON tool schemas to the model, dispatches at most one tool per model turn, and appends the result to the conversation. It stops when the model finishes or reaches the selected limit of one to six steps. The server streams newline-delimited JSON containing tool starts, tool results and the validated final findings. A step-limited result can contain partial findings. Large patches are clipped, line findings require a visible addition in GitHub's original patch, and the API accepts at most 30 changed files. Python is the only linter target. The Security focus in offline mode does not simulate a security model.

Integration references are available in the [GitHub pull requests REST docs](https://docs.github.com/en/rest/pulls/pulls) and the [OpenAI function-calling guide](https://developers.openai.com/api/docs/guides/function-calling).

## Checks and benchmark

```powershell
python -m unittest -v
python benchmark.py
```

The AST linter with the deterministic tool caller matched **5 of 5 planted bugs** with **0 false positives**, both on local fixtures and on the five published GitHub diffs. A match requires the expected file, added line and bug signature. Each extra or unmatched finding counts as a false positive. A live model evaluation has yet to be run.

| Sample branch | Planted problem | Location | GitHub PR |
| --- | --- | --- | --- |
| `sample/nullable-label` | Missing null check | `labels.py:2` | [#1](https://github.com/Ashi20071313/pull-request-review-agent/pull/1) |
| `sample/unused-import` | Unused import | `totals.py:1` | [#3](https://github.com/Ashi20071313/pull-request-review-agent/pull/3) |
| `sample/mutable-default` | Mutable function default | `collections_demo.py:1` | [#5](https://github.com/Ashi20071313/pull-request-review-agent/pull/5) |
| `sample/duplicate-key` | Duplicate dictionary key | `colors.py:4` | [#4](https://github.com/Ashi20071313/pull-request-review-agent/pull/4) |
| `sample/bare-except` | Overbroad exception handler | `counts.py:4` | [#2](https://github.com/Ashi20071313/pull-request-review-agent/pull/2) |

The duplicate-key case substitutes for the assignment's planted SQL injection. The companion `pr-review-agent.bundle` contains `main` and five independent sample branches. Each branch changes the single fixture file listed above. Its `main` includes the app and the unmodified fixture files.

## Publish the sample branches

Clone the bundle, attach a new public GitHub repository that you own, then push `main` and the five sample branches. Leave the sample branches unmerged so their diffs remain available.

```powershell
git clone --branch main .\pr-review-agent.bundle pr-review-agent-git
cd pr-review-agent-git
git remote add github https://github.com/YOUR-ACCOUNT/YOUR-REPO.git
git push github main
git push github 'refs/remotes/origin/sample/*:refs/heads/sample/*'
```

Open one pull request per `sample/*` branch targeting `main`. For example, with an authenticated GitHub CLI, run `gh pr create --repo YOUR-ACCOUNT/YOUR-REPO --base main --head sample/nullable-label --title "Allow a missing display label" --body "Planted-bug review fixture."` and repeat for the other four branches using the table above.

## Deploy

Deploy the repository's `main` branch as a Docker web service on a host that supports Python containers and streamed HTTP responses. The included Dockerfile binds to `0.0.0.0` and reads the platform's `PORT` value, defaulting to `8000`. Use `/healthz` as the health check. Set `OPENAI_API_KEY` as a host secret for live reviews and configure `REVIEW_ACCESS_CODE` before exposing a paid model endpoint. For a small assignment demo, put the service behind the hosting provider's TLS proxy and disable response buffering for `/api/review`.

```powershell
docker build -t pr-review-agent .
docker run --rm -p 127.0.0.1:8000:8000 pr-review-agent
```

The Docker command starts the offline demo. On a local Docker run with credentials already exported, add `--env OPENAI_API_KEY --env REVIEW_ACCESS_CODE` before the image name to enable and protect live reviews.
