# Video plan · CareerPilot · Group 22

Limit: one continuous video, **12 minutes maximum**; every member appears and narrates in their own voice; AI tool acknowledgement on the final slide (CA6123 brief §3–4).
Target: **11:30**, leaving 30 seconds of buffer.

The video follows the data flow of one workflow session in the demo interface (`Group22_CareerPilot.ipynb` → *Interactive demo interface*, or `python run_ui.py` locally). The brief lists eight parts; we cover all of them, in the order the agents run, and each segment opens with a title card naming its parts (for example "Parts 2 and 4 · Perceive and tool calling").

## Who presents what

| # | Time | Presenter | Brief parts | Where in the interface | Talking points |
|---|---|---|---|---|---|
| A | 0:00–2:40 | Member 1 · Yu Qiushi | 1 Overview · 3 Reason | Overview tab → Workflow step 1 | Motivation: tailoring applications is slow and tempts people to overstate. Architecture figure: four agents, three human checkpoints, nothing is ever submitted. Type the goal and press **Run agents**: the intent classifier (Gemini, structured output) returns a typed goal; the orchestrator builds a plan for that intent; the budget bar shows the call limit and the two-repair limit. |
| B | 2:40–5:20 | Member 2 · Yang Zihao | 2 Perceive · 4 Action (tools) | Workflow step 2 → Perceive tab | Job-board search tool (Greenhouse, read-only, live or replay). Perceive tab: the normaliser leaves "Python or Java" unresolved instead of guessing; retrieval table: Docker is a gap during discovery, so the agent will ask. What the drafting model receives: only confirmed evidence, job text fenced as untrusted. Back to the shortlist: eligible / unknown, each with its evidence IDs. Mention MCP: the same evidence lookup can be served over MCP (bonus). |
| C | 5:20–8:00 | Member 3 · Yuan Yijun | 6 AI-Human interaction · 4 Action (drafting) | Workflow steps 3–5 | Checkpoint 1: choose *Machine Learning Engineering Intern*. Checkpoint 2: the agent asks about Docker; answer **Yes**; the answer becomes confirmed evidence `CP-EV-UI-001`. Drafting: Gemini writes structured sentences, each citing evidence (hover a tag); the deterministic guard removes unsupported sentences. Checkpoint 3: approve version 1, then request a revision: the approval turns *invalidated* and the new version is reviewed again. Reject ends the session. |
| D | 8:00–10:40 | Member 4 · Yang Wenbo | 5 Learn · 7 Responsible AI | Workflow step 4 (verifier card) → Learn → Responsible AI | Verifier decision and repair count on the draft just made. Learn: save the correction as feedback with consent, tick **Reuse approved feedback**, run again: the verifier and drafting prompt load it (in-context learning); persisted trace (observability); bandit simulation (RL, synthetic). Responsible AI: injection quarantine and PII redaction; verifier check: *fabricated experience* → `revise · unsupported_claim`; run the guardrail test suites and the evaluation. |
| E | 10:40–11:30 | All, led by Member 1 | 8 Conclusions | Conclusions tab → final slide | Each member: one sentence on their contribution (about 10 s each). Novelty: the model writes, the rules decide what is true. Challenges: Gemini schema error found only in live mode; keeping four agents on one contract. Bonus features: agentic RAG, MCP, observability, evaluation, advanced guardrails, RL in simulation. **Final slide: AI tool acknowledgement.** |

Each segment is about 2 minutes 40 seconds, plus a short line in the conclusion, so the speaking time is close to equal.

## Recording tips

- **Mode.** Record in live mode (`RUN_LIVE = True`, about 30–40 model calls for the whole video). Live wording changes between runs, so rehearse once and keep the take that shows the points above. Offline mode is instant and free for rehearsal.
- **One session per segment.** Segments can be recorded separately and joined. Each presenter starts from **Run agents** and clicks through to their own step; offline this takes seconds, live about a minute.
- **Readability.** Zoom the browser to 125–150 % so tables are readable in the video (the brief penalises small text). Collapse the Gradio sidebar and close other tabs.
- **Faces.** Each presenter appears on camera (picture-in-picture is fine) and speaks in their own voice; no synthetic speech.
- **Code.** If a rubric point needs code, switch briefly to the matching notebook section (see [`video_map.md`](video_map.md)).
