# CareerPilot · CA6123 Group 22

CareerPilot is a four-agent system that prepares job applications from a candidate's own evidence.
It searches job listings, turns job descriptions into typed requirements, checks which requirements the
candidate's evidence meets, drafts a resume and cover letter in which every factual sentence cites its evidence,
and has an independent verifier review the draft. A person approves the exact version that leaves the system.
**CareerPilot never submits an application.** All candidates, employers and jobs in this repository are fictional.

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/VictorYuan233/CareerPilot/blob/ui-gradio/Group22_CareerPilot.ipynb)

![Architecture](docs/figures/overall_architecture.png)

## Start here

| What | Where |
| --- | --- |
| Demo notebook (the video follows it section by section) | [`Group22_CareerPilot.ipynb`](Group22_CareerPilot.ipynb) |
| Which notebook section, code file and test belong to each video part | [`docs/video_map.md`](docs/video_map.md) |
| Interactive demo interface (Gradio) | first cell after Setup in the notebook, or `python run_ui.py` (`--live` for Gemini) |
| Video plan: who presents what, timing, what to click | [`docs/video_plan.md`](docs/video_plan.md) |
| Command-line demo | `python run_careerpilot.py` |
| Design sources and provenance | [`docs/provenance.md`](docs/provenance.md) |

## The four agents

| Member | Agent | Main code | Notes |
| --- | --- | --- | --- |
| Member 1 | Orchestrator: intent classification, routing, budgets, human checkpoints, repair limit | [`orchestrator.py`](careerpilot/orchestrator.py), [`intent.py`](careerpilot/intent.py), [`schemas.py`](careerpilot/schemas.py), [`session.py`](careerpilot/session.py) | [Integration guide](docs/integration.md) |
| Member 2 | Discovery: Greenhouse job search, JD normalisation, three-state matching, agentic RAG retrieval | [`agents/discovery.py`](careerpilot/agents/discovery.py), [`agents/retrieval.py`](careerpilot/agents/retrieval.py), [`tools/job_search.py`](careerpilot/tools/job_search.py), [`tools/jd_normalizer.py`](careerpilot/tools/jd_normalizer.py), [`matching.py`](careerpilot/matching.py) | [Member 2 handoff](docs/member2-handoff.md) |
| Member 3 | Preparation: Gemini drafting with evidence citations, deterministic evidence guard, resume parser, export | [`agents/preparation.py`](careerpilot/agents/preparation.py), [`prompts/preparation.md`](careerpilot/prompts/preparation.md), [`prompts/revision.md`](careerpilot/prompts/revision.md), [`tools/resume_parser.py`](careerpilot/tools/resume_parser.py), [`export.py`](careerpilot/export.py) | [Module notes](docs/preparation.md), [Member 3 handoff](docs/member3-handoff.md) |
| Member 4 | Verification and responsible AI: semantic judge, guardrails, feedback memory, observability, evaluation, MCP, contextual bandit | [`agents/verification.py`](careerpilot/agents/verification.py), [`agents/judges.py`](careerpilot/agents/judges.py), [`guardrails/`](careerpilot/guardrails/), [`memory/`](careerpilot/memory/), [`observability/`](careerpilot/observability/), [`learning/`](careerpilot/learning/), [`interop/`](careerpilot/interop/), [`evaluation/`](evaluation/) | [Interface alignment](docs/team-interface-alignment.md) |

The agents share one typed contract, assembled by [`runtime.py`](careerpilot/runtime.py):

| Owner | Interface |
| --- | --- |
| Member 1 | `start`, `select_job`, `clarify`, `approve`, `revise`, `reject` |
| Member 2 | `discover(goal, evidence, *, runtime)`, `match(goal, jobs, evidence, *, runtime)` |
| Member 3 | `prepare(goal, job, evidence, previous, review, *, runtime) -> ApplicationPackage` |
| Member 4 | `review(package, job, evidence, *, runtime) -> ReviewResult` |

Only three steps call Gemini: intent classification, drafting and semantic review. Search, parsing, matching and retrieval are deterministic.

## Run in Colab

1. Open the notebook with the badge above and choose **Runtime → Run all**. The first cell clones this repository and installs the requirements.
2. The default run is offline: synthetic fixtures, no API key, no cost.
3. For live Gemini calls, add `GOOGLE_API_KEY` under **Secrets** (key icon in the left bar), allow notebook access, and set `RUN_LIVE = True` in section 0.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements-full.txt -r requirements-ui.txt
python run_careerpilot.py              # offline demo, stops at awaiting_approval
python run_ui.py                       # demo interface at http://127.0.0.1:7860
python -m pytest -q                    # test suites
jupyter notebook Group22_CareerPilot.ipynb
```

For live mode put `GOOGLE_API_KEY=...` in a `.env` file (git-ignored) or export it, then:

```bash
python run_careerpilot.py --live --model gemini-3.1-flash-lite --max-model-calls 7
```

## Safety choices

- Every factual sentence must cite confirmed evidence; the Member 3 guard removes sentences that do not, and the Member 4 verifier sends unsupported claims back for repair (at most two repairs).
- Job descriptions are treated as untrusted data and screened for injected instructions; personal data is redacted from traces.
- Approval is bound to one package version. Any revision invalidates it. Rejection ends the session.
- Feedback is reused only with the candidate's explicit consent. Bandit learning runs in simulation only.
- Live mode has a per-session model-call budget; the configured model is never silently replaced.

## Team and acknowledgements

| Member | Name | Role |
| --- | --- | --- |
| Member 1 | Yu Qiushi | Orchestrator |
| Member 2 | Yang Zihao | Discovery and retrieval |
| Member 3 | Yuan Yijun | Application preparation |
| Member 4 | Yang Wenbo | Verification and responsible AI |

Design ideas come from the AutoJobApply project (see [`docs/provenance.md`](docs/provenance.md)); no upstream source code was imported.
AI tools assisted parts of the work; each use is listed in the AI tool acknowledgement at the end of
[`Group22_CareerPilot.ipynb`](Group22_CareerPilot.ipynb) and on the final slide of the demo video. Gemini 3.1 Flash-Lite is part
of the application itself, not an assistance tool. Every member reviewed, tested and can explain the submitted code.
