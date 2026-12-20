"""The eval harness tests itself: with the oracle model every case must pass."""

from evals.run import CASES_DIR, HOLDOUT_DIR, oracle_llm, run_case, summarize
from evals.schema import load_cases


def test_oracle_passes_every_case():
    results = [run_case(c, oracle_llm(c)) for c in load_cases(CASES_DIR) + load_cases(HOLDOUT_DIR)]
    failed = {r.id: {k: v for k, v in r.checks.items() if not v} for r in results if not r.passed}
    assert not failed, failed
    assert summarize(results)["unsafe_actions"] == 0
