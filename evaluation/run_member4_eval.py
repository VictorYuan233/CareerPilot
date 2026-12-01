"""Shared review-level evaluation runner. Report real counts and label each mode."""

import csv
import json
from pathlib import Path
from statistics import mean
from time import perf_counter
from careerpilot.session import BudgetExceeded, BudgetRuntime, SessionState
from evaluation.benchmark import decision_metrics
from hashlib import sha256


def run_review_eval(verifier_factory, cases, *, label, output_dir, max_cases=None):
    """A new bounded session per case. A factory can select a real baseline or full verifier."""
    cases = list(cases)
    if max_cases is not None:
        cases = cases[:max_cases]
    rows = []
    for case in cases:
        verifier = verifier_factory()
        runtime = BudgetRuntime(SessionState(max_model_calls=1))
        started = perf_counter()
        try:
            result = verifier.review(case.package, case.job, case.evidence, runtime=runtime)
            actual, codes = result.decision, result.error_codes
        except BudgetExceeded:
            actual, codes = 'budget_exhausted', ['budget_exhausted']
        except Exception:
            actual, codes = 'error', ['review_failed']
        audit = getattr(verifier, "last_audit", {})
        usage = getattr(verifier, "last_usage", {})
        rows.append({
            "case_id": case.case_id, "variant": label, "tag": case.tag,
            "expected": case.expected, "actual": actual,
            "correct": actual == case.expected,
            "error_codes": ";".join(codes),
            "duration_ms": round((perf_counter()-started)*1000, 3),
            "model_calls": runtime.state.model_calls_used,
            "total_tokens": usage.get("total_token_count"),
            "supported_mapped_claims": audit.get("supported_mapped_claims"),
            "declared_claim_count": audit.get("declared_claim_count"),
        })
    summary = {
        "variant": label, "dataset_type": "development_not_held_out",
        "correct": sum(row["correct"] for row in rows), "total": len(rows),
        "accuracy": sum(row["correct"] for row in rows)/len(rows) if rows else None,
        "mean_duration_ms": mean(row["duration_ms"] for row in rows) if rows else None,
        "model_calls": sum(row["model_calls"] for row in rows),
        "known_total_tokens": sum(row["total_tokens"] or 0 for row in rows),
        "token_usage_complete": all(row["total_tokens"] is not None or row["model_calls"] == 0 for row in rows),
        "note": "Metrics cover review decisions; claim counts cover mapped statements.",
    }
    summary.update(decision_metrics([{**r, 'expected_decision': r['expected'], 'actual_decision': r['actual']} for r in rows]))
    canonical = json.dumps([{'id': c.case_id, 'expected': c.expected, 'package': c.package.model_dump(mode='json'),
                            'job': c.job.model_dump(mode='json'), 'evidence': [e.model_dump(mode='json') for e in c.evidence]}
                           for c in cases], sort_keys=True)
    summary.update({'dataset_id': 'CAREERPILOT-M4-DEV', 'split': 'development',
                    'provenance': 'Author-visible synthetic development cases',
                    'dataset_sha256': sha256(canonical.encode()).hexdigest()})
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    if rows:
        with (output/(label+".csv")).open("w", encoding="utf-8-sig", newline="") as stream:
            writer=csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    (output/(label+"_summary.json")).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return rows, summary
