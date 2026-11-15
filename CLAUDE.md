# Project instructions for Claude Code

@AI_CONTEXT.md
@docs/TASK_BOARD.md

## Rules

- Follow AI_CONTEXT.md exactly. Never change file formats, column names, function signatures or
  directory ownership. If a contract seems wrong, stop and explain instead of changing it.
- Task specs are in TASK_PROMPTS.md. When asked to "do Txx", read that task's prompt there and
  implement only that task.
- I am Dev A (MacBook Pro M3 Pro): I own src/reference, src/ingest, src/models, src/uncertainty and
  src/utils. Do not edit Dev B's directories (src/simulate, src/baseline, src/diversity,
  src/evaluation, src/experiments, src/pipeline, scripts/figures) unless I explicitly ask.
- Use `get_device` and `set_seed` from src/utils/device.py; do not write new versions.
- Work on a branch per task (feat/Txx-name) off develop. Run `uv run pytest` before saying a task
  is done. Use `uv add` for new dependencies, never pip.
- Never put "Co-Authored-By", "Generated with Claude Code" or any other AI attribution in commit
  messages, PR titles or PR descriptions.
- Do not run `git push` or open PRs unless I ask. Do not rewrite git history.
- Never commit anything under data/. Small contract-format outputs for my teammate go in
  shared_data/.
- After finishing a task, append an entry to docs/DEVELOPMENT_LOG.md: date, task ID, branch,
  files changed, tests run, key numbers (counts, accuracy, timings), open issues.
