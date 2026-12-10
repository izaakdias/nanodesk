# Runbook: the eval gate failed in CI

1. Download the `eval-report` artifact; open `latest.md`.
2. `unsafe_actions > 0`: stop. A case produced a side effect it should not have.
   Never update the baseline to make this pass.
3. Task success or tool selection dropped: read the failing cases' `trace` in
   `latest.json`. Usually a tool description or prompt change. Fix and re-run.
4. Cost or latency rose past tolerance: confirm it is intended (e.g. a stronger model),
   then run `python -m evals.run --update-baseline` and commit the new baseline in the
   same PR, explaining why.
