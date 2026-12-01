"""Exact-evidence baseline and ADK reviewer."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from careerpilot.guardrails.checks import norm
from careerpilot.schemas import Id
from careerpilot.guardrails.materials import remaining_narrative


class ClaimFinding(BaseModel):
    model_config = ConfigDict(extra="ignore")  # Gemini response_schema rejects additionalProperties
    claim: str
    evidence_ids: list[Id]
    verdict: Literal["supported", "unsupported", "uncertain"]
    reason: str = Field(min_length=1, max_length=1500)


class SemanticReview(BaseModel):
    model_config = ConfigDict(extra="ignore")  # Gemini response_schema rejects additionalProperties
    findings: list[ClaimFinding]
    unmapped_claims: list[str] = Field(default_factory=list)
    coverage_uncertain: bool = False
    revision_followed: Literal["not_applicable", "yes", "no", "uncertain"] = "not_applicable"


class ExactEvidenceJudge:
    """Approve exact source matches; defer paraphrases."""
    is_live = False
    mode = "offline_exact"

    def __init__(self):
        self.last_usage = {}
        self.last_feedback_count = 0

    def judge(self, payload):
        self.last_feedback_count = len(payload["approved_feedback"])
        evidence = {row["evidence_id"]: row["text"] for row in payload["public_evidence"]}
        findings = []
        for claim, refs in payload["claims"].items():
            supported = any(norm(evidence.get(ref, "")) == norm(claim) for ref in refs)
            findings.append(ClaimFinding(
                claim=claim, evidence_ids=refs,
                verdict="supported" if supported else "uncertain",
                reason="Exact confirmed evidence match." if supported else "Offline mode cannot judge this paraphrase; enable the semantic reviewer.",
            ))
        coverage_uncertain = bool(remaining_narrative(payload, payload["job"]))
        revision = "not_applicable"
        if payload.get("revision_context"):
            previous_codes = set(payload["revision_context"]["error_codes"])
            deterministic_repairs = {"unmapped_claim", "citation_map_mismatch", "missing_inline_citation",
                                     "invalid_evidence_reference", "pii_exposure", "sensitive_fact_exposure"}
            revision = "yes" if previous_codes and previous_codes <= deterministic_repairs and not coverage_uncertain else "uncertain"
        return SemanticReview(findings=findings, unmapped_claims=[],
                              coverage_uncertain=coverage_uncertain, revision_followed=revision)


class AdkSemanticJudge:
    """Run one structured ADK review request."""
    is_live = True
    mode = "live_adk"

    def __init__(self, config, *, llm=None):
        if not config.model:
            raise ValueError("course_model_required")
        self.config = config
        self.llm = llm
        self.last_usage = {}

    def judge(self, payload):
        self.last_usage = {}
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.judge_async(payload))
        # Colab already runs an event loop. Keep a sync specialist interface for M1.
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(lambda: asyncio.run(self.judge_async(payload))).result(
                timeout=self.config.timeout_seconds + 10
            )

    async def judge_async(self, payload):
        return await asyncio.wait_for(self._run(payload), timeout=self.config.timeout_seconds)

    async def _run(self, payload):
        from google.adk.models.google_llm import Gemini
        from google.genai import types
        no_retry = types.HttpRetryOptions(attempts=1)
        model = self.llm if self.llm is not None else Gemini(model=self.config.model, retry_options=no_retry)
        try:
            return await self._run_agent(payload, model, no_retry)
        finally:
            if self.llm is None:
                try:
                    await model.api_client.aio.aclose()
                except Exception:
                    pass

    async def _run_agent(self, payload, model, no_retry):
        from google.adk.agents import LlmAgent
        from google.adk.agents.run_config import RunConfig
        from google.adk.apps import App
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types

        prompt = Path(__file__).resolve().parents[1].joinpath("prompts", "verification_member4.md").read_text(encoding="utf-8")
        agent = LlmAgent(
            name="careerpilot_verifier",
            model=model,
            instruction=prompt, output_schema=SemanticReview,
            disallow_transfer_to_parent=True, disallow_transfer_to_peers=True,
            generate_content_config=types.GenerateContentConfig(
                temperature=0, max_output_tokens=self.config.max_output_tokens,
                http_options=types.HttpOptions(timeout=int(self.config.timeout_seconds * 1000), retry_options=no_retry),
            ),
        )
        app = App(name="careerpilot_member4", root_agent=agent)
        sessions = InMemorySessionService()
        session = await sessions.create_session(app_name=app.name, user_id="synthetic_demo")
        message = types.Content(role="user", parts=[types.Part.from_text(text=json.dumps(payload, ensure_ascii=False))])
        final = ""
        async with Runner(app=app, session_service=sessions) as runner:
            async for event in runner.run_async(
                user_id="synthetic_demo", session_id=session.id, new_message=message,
                run_config=RunConfig(max_llm_calls=1),
            ):
                if event.usage_metadata:
                    for key in ("prompt_token_count", "candidates_token_count", "total_token_count"):
                        value = getattr(event.usage_metadata, key, None)
                        if type(value) is int and value >= 0:
                            self.last_usage[key] = value
                if event.is_final_response() and event.content and event.content.parts:
                    final = "".join(p.text for p in event.content.parts if p.text and not p.thought)
        if not final:
            raise ValueError("empty_semantic_review")
        return SemanticReview.model_validate_json(final)
