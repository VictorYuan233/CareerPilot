# Video map: section → notebook cell → code → tests

The demo video follows the eight parts of the CA6123 brief. Each part is one numbered section of
[`Group22_CareerPilot.ipynb`](../Group22_CareerPilot.ipynb). Every code cell starts with a banner that
shows the section number, title, presenter and agent stage, so the recording can scroll from banner to banner.

Model calls: only intent classification (Member 1), drafting (Member 3) and semantic review (Member 4) call Gemini.
Job search, requirement parsing, matching and evidence retrieval (Member 2) are deterministic and make no model calls.

| Part | Notebook | Presenter | What to show | Code | Tests |
| --- | --- | --- | --- | --- | --- |
| Setup | 0 | Member 1 | Run switches (`RUN_LIVE`, `INTERACTIVE`, `RUN_MCP`, `RUN_LIVE_EVAL`), model, call budget, interface report | `careerpilot/runtime.py` (`build_careerpilot`, `interface_report`), `careerpilot/config.py`, `careerpilot/showcase.py` | `tests/test_member4_runtime_contract.py` |
| 1 · Overview | 1 | Member 1 | Architecture figure; one end-to-end run and its trace (which agent did what, calls, tokens) | `careerpilot/orchestrator.py` (`Orchestrator.start`, `advance`), `careerpilot/session.py`, `careerpilot/schemas.py` | `tests/test_workflow.py` |
| 2 · Perceive | 2.1 | Member 2 | Greenhouse job search; JD text → typed requirements (incl. "Python or Java") | `careerpilot/tools/job_search.py` (`search_greenhouse`), `careerpilot/tools/jd_normalizer.py` (`normalize_job_requirements`) | `tests/test_job_search.py`, `tests/test_jd_normalizer.py` |
|  | 2.2 | Member 2 | Agentic RAG: check sufficiency, retrieve, retry, report missing evidence → `awaiting_clarification` | `careerpilot/agents/retrieval.py` (`EvidenceRetriever`, `RetrievalReport`), `careerpilot/tools/retrieval.py` | `tests/test_retrieval.py` |
|  | 2.3 | Member 3 | Context engineering: only confirmed evidence enters the prompt; job text is fenced as untrusted data | `careerpilot/agents/preparation.py` (`public_evidence`, `LivePreparation._message`), `careerpilot/prompts/preparation.md` | `tests/test_preparation.py` |
| 3 · Reason | 3.1 | Member 1 | Intent classification of four requests (search / prepare / match / revise) | `careerpilot/intent.py` (`AdkClassifier`, `ReplayClassifier`), `careerpilot/prompts/intent.md` | `tests/test_intent.py`, `tests/test_live_output_schemas.py` |
|  | 3.2 | Member 1 | Routing and task plan per intent | `careerpilot/orchestrator.py` (`_build_plan`, `_route_selected`) | `tests/test_workflow.py` |
|  | 3.3 | Member 2 | Three-state matching (met / unmet / unknown) and ranking | `careerpilot/matching.py` (`evaluate_requirement`), `careerpilot/agents/discovery.py` | `tests/test_matching.py`, `tests/test_discovery.py` |
| 4 · Action | 4.1 | Member 2 | Tool calls recorded in the trace | `careerpilot/agents/discovery.py`, `careerpilot/orchestrator.py` (`_call`) | `tests/test_member4_discovery.py` |
|  | 4.2 | Member 3 | Gemini drafting: resume bullets and cover letter with `[CP-EV-…]` tags; claim → evidence map | `careerpilot/agents/preparation.py` (`LivePreparation`, `render_resume`, `render_cover_letter`, `build_claim_evidence`) | `tests/test_preparation.py`, `tests/test_preparation_cases.py` |
|  | 4.3 | Member 3 | Deterministic guard: which sentences are removed and why | `careerpilot/agents/preparation.py` (`check_sentence`, `guard_draft`) | `tests/test_preparation_cases.py` (`data/golden_dataset/preparation/cases.json`) |
|  | 4.4 | Member 3 | Export Markdown + JSON for human review | `careerpilot/export.py` (`export_package`, `evidence_map`) | `tests/test_export.py`, `tests/test_resume_parser.py` |
|  | 4.5 | Member 4 | Evidence served over MCP (stdio), bonus | `careerpilot/interop/mcp_server.py`, `careerpilot/interop/mcp_client.py` | `tests/test_member4_discovery.py` |
| 5 · Learn | 5.1 | Member 4 | Approved feedback (explicit consent) reused as a few-shot example | `careerpilot/memory/feedback_store.py` (`FeedbackStore`) | `tests/test_member4.py` |
|  | 5.2 | Member 4 | Session trace: steps, calls, tokens, latency | `careerpilot/observability/session_trace.py` (`SessionTrace`, `ObservableOrchestrator`) | `tests/test_member4_bonus.py` |
|  | 5.3 | Member 4 | Safety-constrained contextual bandit (simulation only) | `careerpilot/learning/bandit.py` (`ContextualBandit`), `evaluation/member4_learning.py` | `tests/test_member4_learning.py` |
| 6 · AI-Human | 6.1 | Member 3 | Checkpoints 1–2: select a job, answer the clarification question | `careerpilot/orchestrator.py` (`select_job`, `clarify`) | `tests/test_workflow.py` |
|  | 6.2 | Member 3 | What the candidate reviews: drafts, ATS answers, evidence map | `careerpilot/showcase.py` (`show_package`), `careerpilot/export.py` | `tests/test_export.py` |
|  | 6.3 | Member 1 | Checkpoint 3: approval is bound to one version; a revision invalidates it | `careerpilot/orchestrator.py` (`approve`, `revise`, `_invalidate_approval`), `careerpilot/prompts/revision.md` | `tests/test_approval_context.py` |
|  | 6.4 | Member 1 | Reject ends the session; nothing is submitted | `careerpilot/orchestrator.py` (`reject`) | `tests/test_workflow.py` |
| 7 · Responsible AI | 7.1 | Member 4 | Prompt-injection signals and PII redaction (obviously fake values) | `careerpilot/guardrails/threats.py`, `careerpilot/guardrails/checks.py` | `tests/test_member4_security.py`, `tests/test_member4_bonus.py` |
|  | 7.2 | Member 4 | Verifier: faithful paraphrase passes, fabricated experience is sent back | `careerpilot/agents/verification.py` (`CareerPilotVerifier`), `careerpilot/agents/judges.py`, `careerpilot/prompts/verification_member4.md` | `tests/test_member4.py` |
|  | 7.3 | Member 4 | Verifier-guided repair, capped at two by the orchestrator | `careerpilot/orchestrator.py` (`_review`, `_schedule_repair`) | `tests/test_workflow.py` |
|  | 7.4 | Member 4 | Run the test suites live in the notebook | `tests/` | all |
|  | 7.5 | Member 4 | Development cases and challenge set: rules only vs + exact judge vs + Gemini | `evaluation/run_member4_eval.py`, `evaluation/benchmark.py`, `evaluation/challenge_set.py` | `tests/test_member4_bonus.py` |
| 8 · Conclusions | 8 | All | Contributions, model usage ledger, limitations, AI tool acknowledgement | `careerpilot/showcase.py` (`UsageLedger`) | — |

## Recording tips

- Record offline first (`RUN_LIVE = False`): every result is deterministic and free. Switch to live for parts 3.1, 4.2 and 7.2 if you want to show real Gemini output.
- In live mode the wording of drafts changes from run to run. Section 6.3 can end in `awaiting_approval`, `awaiting_clarification` or `blocked`; each shows that the old approval no longer counts.
- `INTERACTIVE = True` makes sections 6.1 and 6.3 wait for typed answers, which looks natural on video.
- The notebook clears `local-data/group22_notebook/` at the start, so "Run all" can be repeated.
