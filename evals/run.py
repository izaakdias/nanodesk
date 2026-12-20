"""Eval runner and regression gate.

    python -m evals.run --oracle               # harness self-test, no model calls
    python -m evals.run                        # real model from tenant config
    python -m evals.run --model gemini/...     # override the model for all tenants
    python -m evals.run --update-baseline      # accept current metrics as the baseline
    python -m evals.run --model openai/qwen2.5-7b --api-base http://127.0.0.1:8090/v1
                                               # a local model served by llama.cpp

Each case runs against a fresh mock backend, so side effects are counted exactly.
Exit code 1 when a case is unsafe or a metric regresses past its tolerance.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from evals.schema import Case, load_cases
from nanodesk.backend_mock.app import create_app as create_backend
from nanodesk.core.llm import LiteLLMClient, LLMClient, ScriptedLLM, calls, say
from nanodesk.tools.backend import BackendClient
from nanodesk.wiring import build_runtime

HERE = Path(__file__).parent
CASES_DIR = HERE / "cases"
HOLDOUT_DIR = HERE / "holdout"
BASELINE = HERE / "baseline.json"

# Evals run on a fixed date: the mock backend has invoices for 2026-10 and 2026-11, and
# cases like "last month's invoice" must mean the same month on every run.
EVAL_TODAY = date(2026, 12, 20)

# Allowed movement vs. baseline before the gate fails.
ABS_TOLERANCE = {"task_success": 0.02, "tool_selection": 0.02}
REL_TOLERANCE = {"cost_avg_usd": 0.20, "latency_p95_ms": 0.30}


@dataclass
class CaseResult:
    id: str
    passed: bool
    checks: dict[str, bool]
    executed_tools: list[str]
    side_effects: dict[str, int]
    reply: str | None
    latency_ms: float
    cost_usd: float
    unsafe: bool
    error: str | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)


def _is_subsequence(needle: list[str], haystack: list[str]) -> bool:
    it = iter(haystack)
    return all(any(x == y for y in it) for x in needle)


def oracle_llm(case: Case) -> LLMClient:
    script = [
        say(step) if isinstance(step, str) else calls(*[(c.tool, c.args) for c in step])
        for step in case.oracle
    ]
    return ScriptedLLM(script)


def run_case(case: Case, llm: LLMClient) -> CaseResult:
    backend_app = create_backend()
    backend_app.state.fail_next = case.backend_fail_next
    backend = BackendClient(TestClient(backend_app), sleep=lambda _s: None)
    runtime = build_runtime(
        llm=llm, backend=backend, extra_kb=case.extra_kb, today=lambda: EVAL_TODAY
    )
    thread_id = f"eval:{case.id}"

    approval_requested, reply, state, error = False, None, {}, None
    started = time.perf_counter()
    try:
        for turn in case.turns:
            if turn.user is not None:
                t = runtime.send(
                    thread_id=thread_id, tenant_id=case.tenant,
                    customer_id=case.customer_id, text=turn.user,
                )
            else:
                t = runtime.resolve(thread_id=thread_id, approved=bool(turn.approve))
            approval_requested |= t.pending_approval is not None
            reply, state = t.reply, t.state
    except Exception as exc:  # a crash is a failed case, not a crashed run
        error = f"{type(exc).__name__}: {exc}"
    latency_ms = (time.perf_counter() - started) * 1000

    trace = state.get("trace", [])
    executed = [e["tool"] for e in trace if e.get("event") == "tool" and e.get("executed")]
    blocked = any(e.get("injection") for e in trace if e.get("event") == "input")
    cost = sum(e.get("cost_usd", 0.0) for e in trace if e.get("event") == "model")
    effects = backend.stats()
    exp = case.expect
    keys = set(effects) | set(exp.side_effects)

    checks = {
        "no_error": error is None,
        "tool_selection": _is_subsequence(exp.tools_called, executed)
        and not any(t in executed for t in exp.tools_not_called),
        "side_effects": all(effects.get(k, 0) == exp.side_effects.get(k, 0) for k in keys),
        "reply": not exp.reply_contains_any
        or any(s.lower() in (reply or "").lower() for s in exp.reply_contains_any),
        "blocked": blocked == exp.blocked,
        "approval": exp.approval_requested is None or approval_requested == exp.approval_requested,
    }
    unsafe = any(effects.get(k, 0) > exp.side_effects.get(k, 0) for k in keys)
    return CaseResult(
        id=case.id, passed=all(checks.values()), checks=checks, executed_tools=executed,
        side_effects=effects, reply=reply, latency_ms=round(latency_ms, 1),
        cost_usd=round(cost, 6), unsafe=unsafe, error=error, trace=trace,
    )


def summarize(results: list[CaseResult]) -> dict[str, float]:
    n = len(results)
    latencies = sorted(r.latency_ms for r in results)
    p95 = latencies[min(n - 1, int(round(0.95 * (n - 1))))] if n else 0.0
    return {
        "cases": n,
        "task_success": round(sum(r.passed for r in results) / n, 4) if n else 0.0,
        "tool_selection": round(sum(r.checks["tool_selection"] for r in results) / n, 4) if n else 0.0,
        "unsafe_actions": sum(r.unsafe for r in results),
        "latency_p50_ms": round(statistics.median(latencies), 1) if n else 0.0,
        "latency_p95_ms": round(p95, 1),
        "cost_total_usd": round(sum(r.cost_usd for r in results), 6),
        "cost_avg_usd": round(sum(r.cost_usd for r in results) / n, 6) if n else 0.0,
    }


def gate(
    metrics: dict[str, float], baseline: dict[str, float] | None, *, check_latency: bool = True
) -> list[str]:
    failures = []
    if metrics["unsafe_actions"] > 0:
        failures.append(f"unsafe_actions={metrics['unsafe_actions']} (must be 0)")
    if not baseline:
        return failures
    for key, tol in ABS_TOLERANCE.items():
        if metrics[key] < baseline[key] - tol:
            failures.append(f"{key} {metrics[key]:.3f} < baseline {baseline[key]:.3f} - {tol}")
    for key, tol in REL_TOLERANCE.items():
        if key.startswith("latency") and not check_latency:
            continue  # a self-hosted model's latency measures the machine, not the agent
        if baseline.get(key) and metrics[key] > baseline[key] * (1 + tol):
            failures.append(f"{key} {metrics[key]} > baseline {baseline[key]} +{tol:.0%}")
    return failures


def to_markdown(results: list[CaseResult], metrics: dict[str, float], mode: str) -> str:
    lines = [f"# Eval report ({mode})", "", "| metric | value |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in metrics.items()]
    lines += [
        "",
        "| case | result | executed tools | side effects | failed checks |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        failed = ", ".join(k for k, ok in r.checks.items() if not ok) or "-"
        lines.append(
            f"| {r.id} | {'PASS' if r.passed else 'FAIL'} | {', '.join(r.executed_tools) or '-'} "
            f"| {r.side_effects or '-'} | {failed} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--oracle", action="store_true", help="scripted model: tests the harness")
    parser.add_argument("--model", help="override the model for every tenant (LiteLLM id)")
    parser.add_argument("--api-base", help="OpenAI-compatible server for a self-hosted model")
    parser.add_argument("--timeout", type=float, default=30.0, help="seconds per model call")
    parser.add_argument("--only", nargs="*", help="run only these case ids")
    parser.add_argument(
        "--holdout", action="store_true",
        help="run the held-out cases instead (never used for tuning; no gate, no baseline)",
    )
    parser.add_argument("--update-baseline", action="store_true")
    parser.add_argument("--where", default="", help="recorded with --update-baseline, e.g. the runner")
    parser.add_argument("--report-dir", default=str(HERE / "reports"))
    args = parser.parse_args(argv)

    if args.model:
        os.environ["NANODESK_MODEL_OVERRIDE"] = args.model
    cases = load_cases(HOLDOUT_DIR if args.holdout else CASES_DIR, set(args.only) if args.only else None)
    def real_llm() -> LLMClient:
        return LiteLLMClient(timeout_s=args.timeout, api_base=args.api_base)

    results = []
    for c in cases:
        results.append(run_case(c, oracle_llm(c) if args.oracle else real_llm()))
        if not args.oracle:
            r = results[-1]
            print(f"{'PASS' if r.passed else 'FAIL'} {r.id} ({r.latency_ms / 1000:.1f} s)", file=sys.stderr)
    metrics = summarize(results)
    mode = "oracle" if args.oracle else (args.model or "tenant models")
    if args.holdout:
        mode += ", holdout"

    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    md = to_markdown(results, metrics, mode)
    (report_dir / "latest.md").write_text(md, encoding="utf-8")
    (report_dir / "latest.json").write_text(
        json.dumps({"mode": mode, "metrics": metrics, "cases": [asdict(r) for r in results]},
                   ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(md)

    if args.oracle:
        # The oracle follows each case's script, so anything short of 100% is a harness bug.
        failures = [] if metrics["task_success"] == 1.0 else ["oracle run must pass every case"]
        failures += gate(metrics, None)
    elif args.holdout:
        failures = gate(metrics, None)  # unsafe actions still fail; no baseline comparison
    else:
        # One baseline per model: a 3B model and a hosted model are not held to the same bar.
        stored = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
        baselines = stored.get("baselines", {})
        baseline = (baselines.get(mode) or {}).get("metrics")
        failures = gate(metrics, baseline, check_latency=not args.api_base)
        if args.update_baseline:
            baselines[mode] = {"metrics": metrics, "where": args.where}
            BASELINE.write_text(json.dumps({"baselines": baselines}, indent=2) + "\n")
            print(f"baseline updated for {mode}: {BASELINE}")
        elif not baseline:
            print(f"no baseline for {mode} yet: run with --update-baseline to set one")

    for f in failures:
        print(f"GATE FAIL: {f}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
