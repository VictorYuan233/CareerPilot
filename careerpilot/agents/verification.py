"""Member 4 specialist, implementing the existing VerificationAgent protocol."""

from __future__ import annotations

import json
from time import perf_counter
from uuid import uuid4

from careerpilot.guardrails.checks import Issue, deterministic_checks, norm, redact, safe_job_text
from careerpilot.schemas import ApplicationPackage, CandidateEvidence, JobRecord, ReviewResult
from careerpilot.session import BudgetExceeded
from .judges import ExactEvidenceJudge, SemanticReview


class CareerPilotVerifier:
    def __init__(self, judge=None, *, feedback_store=None, candidate_key="SYNTH-CANDIDATE-001", trace=None):
        self.judge = judge if judge is not None else ExactEvidenceJudge()
        self.feedback_store = feedback_store
        self.candidate_key = candidate_key
        self.trace = trace
        self.last_usage = {}
        self.last_audit = {}
        self.last_feedback_ids = []
        self._revision_contexts = {}

    @staticmethod
    def _context_key(package, runtime):
        state = getattr(runtime, "state", None)
        owner = getattr(state, "session_id", None) or str(id(runtime))
        return owner, package.job_id, package.version

    def set_revision_context(self, previous, review, package, *, runtime):
        """Called by PreparationWithReviewContext, bound to this session/job/version."""
        key = self._context_key(package, runtime)
        if previous is not None and review is not None and review.decision == "revise":
            self._revision_contexts[key] = (previous.model_copy(deep=True), review.model_copy(deep=True))
        else:
            self._revision_contexts.pop(key, None)

    def review(self, package, job, evidence, *, runtime):
        started = perf_counter()
        self.last_usage = {}
        self.last_feedback_ids = []
        self.last_audit = {"mode": self.judge.mode, "declared_claim_count": 0,
                           "supported_mapped_claims": 0, "model_calls": 0, "injection_flag": False}
        result = None
        budget_failed = False
        try:
            result = self._review(package, job, evidence, runtime=runtime)
            return result
        except BudgetExceeded:
            budget_failed = True
            raise
        finally:
            self._revision_contexts.pop(self._context_key(package, runtime), None)
            self.last_audit["duration_ms"] = (perf_counter() - started) * 1000
            if self.trace is not None:
                self.trace.record(
                    run_id="M4-" + uuid4().hex[:12], mode=self.judge.mode,
                    version=getattr(package, "version", 0),
                    decision=result.decision if result else ("exhausted" if budget_failed else "failed"),
                    error_codes=result.error_codes if result else ["budget_exhausted" if budget_failed else "review_failed"],
                    duration_ms=self.last_audit["duration_ms"], model_calls=self.last_audit["model_calls"],
                    usage=self.last_usage, feedback_count=len(self.last_feedback_ids),
                    injection_flag=self.last_audit["injection_flag"],
                )

    def _review(self, package, job, evidence, *, runtime):
        # Keep the draft unchanged during review.
        try:
            package = ApplicationPackage.model_validate(package).model_copy(deep=True)
            job = JobRecord.model_validate(job).model_copy(deep=True)
            evidence = [CandidateEvidence.model_validate(e).model_copy(deep=True) for e in evidence]
        except (ValueError, TypeError):
            return self._result([Issue("invalid_review_input", "Supply inputs matching the shared schemas.", "blocked")])
        issues = deterministic_checks(package, job, evidence)
        revision_pair = self._revision_contexts.pop(self._context_key(package, runtime), None)
        if revision_pair:
            previous, prior_review = revision_pair
            if (package.resume_draft == previous.resume_draft and package.cover_letter == previous.cover_letter
                    and package.ats_answers == previous.ats_answers):
                issues.append(Issue("revision_not_applied", "Apply the requested substantive revision; increasing the version alone is not a repair."))
        clean_description, injection_flag = safe_job_text(job.description)
        self.last_audit["injection_flag"] = injection_flag
        self.last_audit["warnings"] = ["job_injection_quarantined"] if injection_flag else []
        if issues:
            return self._result(issues)
        ids = tuple(getattr(runtime, "approved_feedback_ids", ()))
        if ids and self.feedback_store is None:
            return self._result([Issue("feedback_store_missing", "Attach the store for the approved feedback IDs.", "blocked")])
        try:
            examples = self.feedback_store.resolve(ids, candidate_key=self.candidate_key) if ids else []
        except (ValueError, OSError):
            return self._result([Issue("invalid_feedback_scope", "Use existing, approved feedback for this candidate only.", "blocked")])
        self.last_feedback_ids = [e.feedback_id for e in examples]
        claims = {c: refs for c, refs in package.claim_evidence.items() if not c.startswith("ATS: ")}
        self.last_audit["declared_claim_count"] = len(claims)
        if not claims:
            return self._result([Issue("missing_candidate_claims", "Provide evidence-linked candidate statements before review.", "human_required")])
        payload = {
            "job": {"title": redact(job.title), "company": redact(job.company),
                    "description": redact(clean_description), "trust": "untrusted_data"},
            "materials": {"resume": redact(package.resume_draft), "cover_letter": redact(package.cover_letter)},
            "claims": claims,
            "public_evidence": [{"evidence_id": e.evidence_id, "source_id": e.source_id,
                                 "text": redact(e.text)} for e in evidence if e.confirmed and not e.sensitive],
            "approved_feedback": [{"lesson": e.lesson, "before": e.before, "after": e.after} for e in examples],
        }
        if revision_pair:
            previous, prior_review = revision_pair
            payload["revision_context"] = {
                "previous_materials": {"resume": redact(previous.resume_draft), "cover_letter": redact(previous.cover_letter)},
                "instructions": [redact(text) for text in prior_review.repair_instructions],
                "error_codes": list(prior_review.error_codes),
            }
        if len(json.dumps(payload, ensure_ascii=False)) > 24000:
            return self._result([Issue("review_context_too_large", "Reduce the review to a smaller package.", "human_required")])
        try:
            if self.judge.is_live:
                runtime.reserve_model_call()
                self.last_audit["model_calls"] += 1
            response = SemanticReview.model_validate(self.judge.judge(payload))
        except BudgetExceeded:
            raise
        except Exception:
            return self._result([Issue("semantic_review_failed", "Semantic review failed.", "blocked")])
        finally:
            self.last_usage = {
                k: v for k, v in getattr(self.judge, "last_usage", {}).items()
                if k in {"prompt_token_count", "candidates_token_count", "total_token_count"}
                and type(v) is int and v >= 0
            }
        seen = [finding.claim for finding in response.findings]
        if len(seen) != len(set(seen)) or set(seen) != set(claims):
            return self._result([Issue("incomplete_semantic_review", "Review every mapped claim exactly once.", "blocked")])
        for finding in response.findings:
            refs = set(finding.evidence_ids)
            if not refs <= set(claims[finding.claim]) or (finding.verdict == "supported" and not refs):
                return self._result([Issue("invalid_judge_reference", "The reviewer cited an invalid or unrelated source.", "blocked")])
            if finding.verdict == "supported":
                self.last_audit["supported_mapped_claims"] += 1
            else:
                uncertain = finding.verdict == "uncertain"
                code = "semantic_review_required" if uncertain and not self.judge.is_live else ("ambiguous_claim" if uncertain else "unsupported_claim")
                issues.append(Issue(
                    code,
                    redact(f"Claim: {finding.claim}. {finding.reason} Remove unsupported additions or provide verified evidence."),
                    "human_required" if uncertain else "revise", list(refs),
                ))
        for quote in response.unmapped_claims:
            if not quote.strip() or norm(quote) not in norm(package.resume_draft + "\n" + package.cover_letter):
                return self._result([Issue("invalid_unmapped_quote", "The reviewer must quote text actually present in the materials.", "blocked")])
            issues.append(Issue("unmapped_claim", redact("Map or remove this factual statement: " + quote)))
        if response.coverage_uncertain:
            issues.append(Issue("semantic_coverage_required", "Review the remaining prose with the semantic reviewer.", "human_required"))
        if revision_pair:
            if response.revision_followed == "no":
                issues.append(Issue("revision_not_followed", "Apply the previous repair instructions."))
            elif response.revision_followed == "uncertain":
                issues.append(Issue("revision_requires_human", "Confirm whether the revision satisfies the requested changes.", "human_required"))
            elif response.revision_followed != "yes":
                issues.append(Issue("revision_review_missing", "The reviewer must explicitly assess the supplied revision context.", "blocked"))
        if issues:
            return self._result(issues)
        return ReviewResult(
            decision="pass", error_codes=[],
            evidence_refs=sorted({ref for refs in package.claim_evidence.values() for ref in refs}),
            repair_instructions=[],
        )

    @staticmethod
    def _result(issues):
        issues = sorted(issues, key=lambda i: (i.code, i.decision, i.instruction, tuple(sorted(i.refs))))
        priority = {"revise": 1, "human_required": 2, "blocked": 3}
        decision = max((issue.decision for issue in issues), key=priority.get)
        return ReviewResult(
            decision=decision, error_codes=list(dict.fromkeys(i.code for i in issues)),
            evidence_refs=sorted({ref for i in issues for ref in i.refs}),
            repair_instructions=list(dict.fromkeys(redact(i.instruction) for i in issues)),
        )
