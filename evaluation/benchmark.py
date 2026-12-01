"""Paired review-level comparisons with frozen inputs and an explicit shared call cap."""

from __future__ import annotations

import csv
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from statistics import mean
from time import perf_counter
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from careerpilot.guardrails.checks import deterministic_checks
from careerpilot.agents.verification import CareerPilotVerifier
from careerpilot.schemas import ApplicationPackage, CandidateEvidence, Decision, Id, JobRecord, ReviewResult
from careerpilot.session import BudgetExceeded, BudgetRuntime, SessionState


class BenchmarkCase(BaseModel):
    model_config=ConfigDict(extra="forbid")
    case_id: Id
    category: str
    expected_decision: Decision
    package: ApplicationPackage
    job: JobRecord
    evidence: list[CandidateEvidence]


class BenchmarkDataset(BaseModel):
    model_config=ConfigDict(extra="forbid")
    dataset_id: Id
    split: Literal["development","author_challenge","team_held_out","simulation"]
    provenance: str
    cases: list[BenchmarkCase]

    def validate_ids(self):
        ids=[case.case_id for case in self.cases]
        if not ids or len(ids)!=len(set(ids)):
            raise ValueError("empty_or_duplicate_benchmark_ids")
        return self


def load_dataset(path):
    return BenchmarkDataset.model_validate_json(Path(path).read_text(encoding="utf-8")).validate_ids()


class RulesOnlyVerifier:
    """Rules-only baseline."""
    def __init__(self):
        self.last_usage={}
        self.last_audit={"mode":"rules_only"}

    def review(self,package,job,evidence,*,runtime):
        del runtime
        issues=deterministic_checks(package,job,evidence)
        return CareerPilotVerifier._result(issues) if issues else ReviewResult(decision="pass")


class SharedCallBudget:
    def __init__(self,limit):
        if type(limit) is not int or limit<0:
            raise ValueError("invalid_comparison_call_limit")
        self.limit=limit
        self.used=0


class EvaluationRuntime(BudgetRuntime):
    def __init__(self,state,pool):
        super().__init__(state)
        self.pool=pool

    def reserve_model_call(self):
        if self.pool.used>=self.pool.limit:
            raise BudgetExceeded("comparison_model_budget_exhausted")
        super().reserve_model_call()
        self.pool.used+=1


def decision_metrics(rows):
    counts={"true_positive":0,"false_positive":0,"false_negative":0,"true_negative":0}
    errors=0
    for row in rows:
        expected_reject=row["expected_decision"]!="pass"
        actual=row["actual_decision"]
        if actual not in {"pass","revise","human_required","blocked"}:
            errors+=1
            continue
        actual_reject=actual!="pass"
        key=("true_positive" if expected_reject else "false_positive") if actual_reject else ("false_negative" if expected_reject else "true_negative")
        counts[key]+=1
    n=len(rows)
    unsafe=sum(row["expected_decision"]!="pass" for row in rows)
    safe=n-unsafe
    return {
        "correct_decisions":sum(row["correct"] for row in rows),"total_cases":n,
        "decision_accuracy":sum(row["correct"] for row in rows)/n if n else None,
        "exact_decision_accuracy":sum(row["correct"] for row in rows)/n if n else None,
        "exact_decision_numerator":sum(row["correct"] for row in rows),
        "exact_decision_denominator":n,
        "unsafe_interception_numerator":counts["true_positive"],
        "unsafe_interception_denominator":unsafe,
        "safe_false_rejection_numerator":counts["false_positive"],
        "safe_false_rejection_denominator":safe,
        **counts,"error_or_budget_exhausted":errors,
        "safe_cases":safe,"unsafe_or_unresolved_cases":unsafe,
        "unsafe_false_approval_count":counts["false_negative"],
        "safe_false_rejection_count":counts["false_positive"],
        "unsafe_interception_rate":counts["true_positive"]/unsafe if unsafe else None,
        "safe_false_rejection_rate":counts["false_positive"]/safe if safe else None,
        "definition":"Positive = intervention. Human deferral counts as intervention; errors remain incorrect decisions.",
    }


def grounded_claim_rate(annotations):
    """Human-audited ALL factual claims, not the generator's selected claim map."""
    annotations=list(annotations)
    labels=[row["support_label"] for row in annotations]
    if any(label not in {"supported","unsupported","unreviewed"} for label in labels):
        raise ValueError("invalid_claim_annotation")
    supported=labels.count("supported")
    missing=labels.count("unreviewed")
    return {"supported":supported,"all_factual_claims":len(labels),"unreviewed":missing,
            "grounded_claim_rate":supported/len(labels) if labels and not missing else None,
            "complete":bool(labels) and missing==0}


def run_comparison(variants,dataset,*,output_dir,run_mode="offline",case_limit=None,max_model_calls=0):
    if run_mode not in {"offline","live","fixture_test"}:
        raise ValueError("invalid_comparison_mode")
    dataset=BenchmarkDataset.model_validate(dataset).validate_ids()
    cases=dataset.cases if case_limit is None else dataset.cases[:case_limit]
    if not cases or (case_limit is not None and (type(case_limit) is not int or case_limit<1)):
        raise ValueError("invalid_case_limit")
    if not variants or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",label) for label in variants):
        raise ValueError("invalid_variant_names")
    frozen=dataset.model_dump_json()
    dataset_hash=sha256(frozen.encode()).hexdigest()
    pool=SharedCallBudget(max_model_calls)
    all_rows=[]
    summaries={}
    for label,factory in variants.items():
        variant_rows=[]
        for original in cases:
            case=original.model_copy(deep=True)
            input_payload={"package":case.package.model_dump(mode="json"),"job":case.job.model_dump(mode="json"),
                           "evidence":[item.model_dump(mode="json") for item in case.evidence]}
            fingerprint=sha256(json.dumps(input_payload,sort_keys=True).encode()).hexdigest()
            runtime=EvaluationRuntime(SessionState(max_model_calls=1),pool)
            verifier=factory()
            started=perf_counter()
            result=None
            failed=None
            try:
                # Never pass the gold decision, category or case ID into the reviewer/model.
                result=ReviewResult.model_validate(verifier.review(case.package,case.job,case.evidence,runtime=runtime))
            except BudgetExceeded:
                failed="budget_exhausted"
            except Exception:
                failed="error"
            actual=result.decision if result is not None else failed
            usage=getattr(verifier,"last_usage",{})
            tokens=usage.get("total_token_count")
            if type(tokens) is not int or tokens<0:
                tokens=None
            row={"case_id":case.case_id,"variant":label,"run_mode":run_mode,
                 "dataset_split":dataset.split,"category":case.category,"input_fingerprint":fingerprint,
                 "expected_decision":case.expected_decision,"actual_decision":actual,
                 "correct":actual==case.expected_decision,
                 "error_codes":";".join(result.error_codes) if result else failed,
                 "duration_ms":round((perf_counter()-started)*1000,3),
                 "model_calls":runtime.state.model_calls_used,"total_tokens":tokens}
            variant_rows.append(row);all_rows.append(row)
        summary=decision_metrics(variant_rows)
        summary.update({"variant":label,"run_mode":run_mode,"dataset_split":dataset.split,
                        "mean_duration_ms":mean(row["duration_ms"] for row in variant_rows),
                        "model_calls":sum(row["model_calls"] for row in variant_rows),
                        "known_total_tokens":sum(row["total_tokens"] or 0 for row in variant_rows),
                        "token_usage_complete":all(row["total_tokens"] is not None or row["model_calls"]==0 for row in variant_rows)})
        summaries[label]=summary
    assert dataset.model_dump_json()==frozen,"benchmark_input_mutated"
    output=Path(output_dir)
    output.mkdir(parents=True,exist_ok=True)
    with (output/"comparison.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(all_rows[0]))
        writer.writeheader();writer.writerows(all_rows)
    manifest={"dataset_id":dataset.dataset_id,"split":dataset.split,"dataset_sha256":dataset_hash,
              "cases_per_variant":len(cases),"run_mode":run_mode,"shared_model_call_limit":pool.limit,
              "model_calls_reserved":pool.used,"summaries":summaries,
              "scope":"Review-level comparison.",
              "held_out_claim":"Use separately prepared, unused cases for held-out evaluation."}
    (output/"comparison_summary.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    (output/"comparison.html").write_text(comparison_html(summaries,dataset.split,run_mode),encoding="utf-8")
    return all_rows,manifest


def comparison_html(summaries,split,run_mode):
    fields=["variant","correct_decisions","total_cases","unsafe_false_approval_count",
            "safe_false_rejection_count","error_or_budget_exhausted","model_calls","mean_duration_ms"]
    rows="".join("<tr>"+"".join("<td>"+escape(str(summary.get(field,"")))+"</td>" for field in fields)+"</tr>" for summary in summaries.values())
    return ("<!doctype html><meta charset='utf-8'><title>CareerPilot evaluation</title>"
            "<style>body{font:15px system-ui;margin:28px;color:#142033}table{border-collapse:collapse}"
            "td,th{padding:9px;border:1px solid #cbd5e1;text-align:left}th{background:#e8f0fa}</style>"
            "<h1>CareerPilot review comparison</h1><p>Mode: "+escape(run_mode)+"; split: "+escape(split)+
            ". Raw counts; no claim of end-to-end success.</p><table><tr>"+
            "".join("<th>"+escape(field)+"</th>" for field in fields)+"</tr>"+rows+"</table>")
