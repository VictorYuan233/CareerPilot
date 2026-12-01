"""HTML fragments for the demo interface.

Every fragment sets its own text and background colours, so it stays readable in
light and dark themes (Gradio and Colab both follow the system theme).
"""

from __future__ import annotations

import html
import re
from typing import Any, Iterable, Mapping, Sequence

INK = "#101828"
MUTED = "#475467"
LINE = "#D0D5DD"

CSS = """
.cp-card{background:#FFFFFF;color:#101828;border:1px solid #D0D5DD;border-radius:10px;padding:12px 14px;margin:4px 0}
.cp-card h4{margin:0 0 8px 0;font-size:15px;color:#101828}
.cp-muted{color:#475467;font-size:12.5px}
.cp-table{border-collapse:collapse;width:100%;font-size:13px;color:#101828;background:#FFFFFF}
.cp-table th{background:#F2F4F7;text-align:left;padding:6px 8px;border-bottom:1px solid #D0D5DD;color:#101828}
.cp-table td{padding:6px 8px;border-bottom:1px solid #EAECF0;vertical-align:top;color:#101828}
.cp-badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;margin:1px 2px}
.cp-ok{background:#D1FADF;color:#05603A}.cp-warn{background:#FEF0C7;color:#93370D}
.cp-bad{background:#FEE4E2;color:#912018}.cp-info{background:#D1E9FF;color:#194185}
.cp-grey{background:#EAECF0;color:#344054}
.cp-tag{background:#EEF4FF;color:#3538CD;border:1px solid #C7D7FE;border-radius:6px;padding:0 5px;
        font-family:ui-monospace,Menlo,monospace;font-size:12px;cursor:help;white-space:nowrap}
.cp-doc{white-space:pre-wrap;font-family:ui-monospace,Menlo,monospace;font-size:12.5px;line-height:1.5;
        background:#F9FAFB;color:#101828;border:1px solid #EAECF0;border-radius:8px;padding:10px}
.cp-steps{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0}
.cp-step{padding:4px 10px;border-radius:8px;font-size:12.5px;border:1px solid #D0D5DD;background:#FFFFFF;color:#475467}
.cp-step.done{background:#D1FADF;border-color:#A6F4C5;color:#05603A}
.cp-step.now{background:#175CD3;border-color:#175CD3;color:#FFFFFF;font-weight:700}
.cp-step.human{border-style:dashed}
.cp-banner{border-left:6px solid #175CD3;background:#F2F6FF;color:#101828;padding:10px 14px;border-radius:6px}
.cp-meter{height:10px;background:#EAECF0;border-radius:999px;overflow:hidden}
.cp-meter>div{height:10px;background:#175CD3}
.cp-card b,.cp-card strong,.cp-card li,.cp-card td,.cp-card th,.cp-card h4,.cp-card p,
.cp-banner b,.cp-banner strong{color:#101828 !important}
.cp-figure{background:#FFFFFF;border-radius:10px;padding:6px;text-align:center}
.cp-figure img{max-width:100%;height:auto}
"""

STATUS_STYLE = {
    "awaiting_selection": ("cp-info", "Checkpoint 1 · choose a job"),
    "awaiting_clarification": ("cp-warn", "Checkpoint 2 · the agent needs your answer"),
    "awaiting_approval": ("cp-info", "Checkpoint 3 · review and approve the draft"),
    "completed": ("cp-ok", "Completed · approved by the candidate"),
    "rejected": ("cp-grey", "Rejected by the candidate · nothing was sent"),
    "blocked": ("cp-bad", "Stopped safely"),
    "exhausted": ("cp-bad", "Stopped · repair or call budget used up"),
    "running": ("cp-info", "Running"),
}
DECISION_STYLE = {"pass": "cp-ok", "revise": "cp-warn", "human_required": "cp-warn", "blocked": "cp-bad"}
ELIGIBILITY_STYLE = {"eligible": "cp-ok", "unknown": "cp-warn", "ineligible": "cp-bad"}
HUMAN_STEPS = {"select_job", "clarify", "approve"}


def image_html(path, *, max_height: int = 460) -> str:
    """Embed a PNG in the page, so it shows without a file server (Colab proxies only the app)."""
    import base64
    from pathlib import Path
    data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
    return (f"<div class='cp-figure'><img alt='figure' style='max-height:{max_height}px' "
            f"src='data:image/png;base64,{data}'></div>")


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def badge(text: Any, style: str = "cp-grey") -> str:
    return f"<span class='cp-badge {style}'>{esc(text)}</span>"


def card(title: str, body: str, note: str = "") -> str:
    note_html = f"<div class='cp-muted'>{esc(note)}</div>" if note else ""
    return f"<div class='cp-card'><h4>{esc(title)}</h4>{note_html}{body}</div>"


def cell(value: Any) -> str:
    if isinstance(value, (list, tuple, set)):
        return esc(", ".join(str(v) for v in value) if value else "—")
    if isinstance(value, float):
        return esc(round(value, 3))
    if value is None or value == "":
        return "—"
    return esc(value)


def table(rows: Iterable[Mapping[str, Any]], columns: Sequence[str] | None = None, *,
          raw: Sequence[str] = ()) -> str:
    """Rows as an HTML table. Columns named in ``raw`` hold trusted HTML."""
    rows = [dict(row) for row in rows]
    if not rows:
        return "<div class='cp-muted'>Nothing to show yet.</div>"
    columns = list(columns or dict.fromkeys(key for row in rows for key in row))
    head = "".join(f"<th>{esc(c)}</th>" for c in columns)
    body = "".join("<tr>" + "".join(
        f"<td>{row.get(c, '') if c in raw else cell(row.get(c))}</td>" for c in columns) + "</tr>"
        for row in rows)
    return f"<table class='cp-table'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def empty(text: str) -> str:
    return f"<div class='cp-card cp-muted'>{esc(text)}</div>"


# ------------------------------------------------------------------ header
def status_banner(session) -> str:
    state = session.state
    mode = badge("LIVE · Gemini " + (session.config.model or ""), "cp-info") if session.live \
        else badge("OFFLINE · replay, no model calls", "cp-grey")
    if state is None:
        main = "Enter a goal and press <b>Run agents</b>."
    else:
        style, text = STATUS_STYLE.get(state.status, ("cp-grey", state.status))
        main = badge(text, style)
        if state.error_code:
            main += " " + badge(state.error_code, "cp-bad")
    message = f"<div style='margin-top:6px;color:#912018'>{esc(session.message)}</div>" if session.message else ""
    return f"<div class='cp-banner'>{mode} &nbsp; {main}{message}</div>"


def budget_html(state) -> str:
    if state is None:
        return ""
    limit = max(state.max_model_calls, 1)
    used = state.model_calls_used
    pct = min(100, round(100 * used / limit)) if state.max_model_calls else 0
    tokens = sum(e.model_usage.get("total_token_count", 0) for e in state.trace if e.model_usage)
    return (f"<div class='cp-card'><h4>Budget (enforced by the orchestrator)</h4>"
            f"<div class='cp-muted'>model calls {used} / {state.max_model_calls} · steps {state.steps_used} / "
            f"{state.max_steps} · repairs {state.repair_count} / {state.max_repairs} · tokens {tokens}</div>"
            f"<div class='cp-meter'><div style='width:{pct}%'></div></div></div>")


# ------------------------------------------------------------- Member 1
def goal_html(state) -> str:
    if state is None or state.goal is None:
        return empty("The intent classifier turns the request into a typed goal.")
    goal = state.goal
    rows = [{"field": "intent", "value": goal.intent},
            {"field": "target roles", "value": goal.target_roles},
            {"field": "location", "value": goal.location},
            {"field": "max years of experience", "value": goal.max_required_experience_years},
            {"field": "hard constraints", "value": goal.hard_constraints},
            {"field": "shortlist limit", "value": goal.limit}]
    return card("Typed goal (intent classification)", table(rows))


def plan_html(state) -> str:
    if state is None or not state.plan:
        return empty("The orchestrator plans the steps for the intent.")
    done_tools = {event.tool for event in state.trace}
    finished = state.status in {"completed", "rejected", "blocked", "exhausted"}
    chips, current_marked = [], False
    for step in state.plan:
        action = step.action
        done = action in done_tools or (action == "repair" and state.repair_count > 0) \
            or (action == "deliver_package" and state.status == "completed")
        css = "done" if done else ""
        if not done and not current_marked and not finished:
            css, current_marked = "now", True
        if action in HUMAN_STEPS:
            css += " human"
        label = action.replace("_", " ") + (" 👤" if action in HUMAN_STEPS else "")
        chips.append(f"<span class='cp-step {css}'>{esc(label)}</span>")
    return card("Plan (routing and task breakdown)", f"<div class='cp-steps'>{''.join(chips)}</div>",
                "Green: done · blue: current · dashed 👤: human checkpoint")


# ------------------------------------------------------------- Member 2
def shortlist_html(session) -> str:
    state = session.state
    if state is None or not state.matches:
        return empty("Ranked jobs appear here after discovery and matching.")
    rows = []
    for rank, match in enumerate(state.matches, start=1):
        job = session.job(match.job_id)
        rows.append({
            "#": rank,
            "job": f"<b>{esc(job.title if job else match.job_id)}</b><br><span class='cp-muted'>"
                   f"{esc(job.company if job else '')} · {esc(job.location if job else '')}</span>",
            "eligibility": badge(match.eligibility, ELIGIBILITY_STYLE.get(match.eligibility, "cp-grey")),
            "score": round(match.score, 1),
            "matched": match.matched_requirements,
            "gaps": match.gaps,
            "evidence": match.evidence_ids,
        })
    return card("Shortlist (three-state matching)", table(rows, raw=("job", "eligibility")),
                "eligible: every requirement backed by evidence · unknown: evidence missing or listing ambiguous "
                "· ineligible: evidence contradicts a requirement")


def job_choices(session) -> list[tuple[str, str]]:
    state = session.state
    if state is None:
        return []
    return [(f"{session.job(m.job_id).title if session.job(m.job_id) else m.job_id} ({m.eligibility})", m.job_id)
            for m in state.matches if m.eligibility != "ineligible"]


def retrieval_html(session) -> str:
    if session.run is None or not session.run.retrievals:
        return empty("Agentic RAG: per required fact, check the evidence, query the approved source, retry, report gaps.")
    parts = []
    for label, report in session.run.retrievals:
        rows = [{"fact key": key, "attempts": report.attempts_by_fact_key.get(key),
                 "result": badge("sufficient", "cp-ok") if key in report.sufficient_fact_keys
                 else badge("gap · ask the candidate", "cp-warn") if key in report.unresolved_fact_keys
                 else badge("contradicted", "cp-bad")}
                for key in report.attempts_by_fact_key]
        parts.append(f"<div style='margin-top:6px'><b>{esc(label)}</b></div>" + table(rows, raw=("result",)))
    return card("Evidence retrieval per required fact (agentic RAG)", "".join(parts),
                "Only confirmed, non-sensitive records from the approved evidence store are used. "
                "attempts = queries to the store after the existing evidence was checked.")


def jobs_html(session) -> str:
    state = session.state
    if state is None or not state.jobs:
        return empty("Listings found by the job-board search tool appear here.")
    rows = [{"job": job.title, "requirements": [r.label for r in job.requirements],
             "all conditions recorded": badge("yes", "cp-ok") if job.requirements_complete else badge("no · ambiguous", "cp-warn"),
             "source": job.source_url} for job in state.jobs]
    return card("Listings after search and normalisation (tool calls)", table(rows, raw=("all conditions recorded",)))


# ------------------------------------------------------------- Member 3
def question_html(session) -> str:
    state = session.state
    if state is None or state.status != "awaiting_clarification":
        return empty("If evidence is missing, the agent stops here and asks. It never guesses.")
    keys = session.open_fact_keys()
    questions = "".join(f"<li>{esc(q)}</li>" for q in state.pending_questions)
    hint = ("Answer Yes or No. Your answer is saved as confirmed evidence and matching runs again."
            if keys else "This gap is not a yes/no fact (the listing itself is ambiguous). Reject the job instead.")
    return card("The agent asks before it continues", f"<ul>{questions}</ul>", hint)


_TAGS = re.compile(r"\[((?:CP-[A-Za-z0-9_.:-]+)(?:\s*,\s*CP-[A-Za-z0-9_.:-]+)*)\]")


def cite(text: str, evidence: Mapping[str, Any]) -> str:
    """Escape a draft and turn each [CP-EV-…] tag into a chip whose tooltip is the source text."""
    out, last = [], 0
    for match in _TAGS.finditer(text):
        out.append(esc(text[last:match.start()]))
        chips = []
        for ident in [part.strip() for part in match.group(1).split(",")]:
            record = evidence.get(ident)
            tip = f"{record.text} (source {record.source_id})" if record else "unknown evidence ID"
            chips.append(f"<span class='cp-tag' title='{esc(tip)}'>{esc(ident)}</span>")
        out.append(" ".join(chips))
        last = match.end()
    out.append(esc(text[last:]))
    return "".join(out)


def package_html(session) -> str:
    state = session.state
    if state is None or state.package is None:
        return empty("The drafting agent writes the resume and cover letter; every fact cites evidence.")
    package = state.package
    evidence = {item.evidence_id: item for item in state.evidence}
    resume = f"<div class='cp-doc'>{cite(package.resume_draft, evidence)}</div>"
    letter = f"<div class='cp-doc'>{cite(package.cover_letter, evidence)}</div>"
    ats = table([{"question": q, "answer": a if a is not None else "UNANSWERED · candidate must confirm"}
                 for q, a in package.ats_answers.items()]) if package.ats_answers else \
        "<div class='cp-muted'>This listing asks no application questions.</div>"
    claims = table([{"claim": claim, "evidence": refs} for claim, refs in package.claim_evidence.items()])
    body = (f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:10px'>"
            f"<div><b>Resume</b>{resume}</div><div><b>Cover letter</b>{letter}</div></div>"
            f"<div style='margin-top:8px'><b>Application questions</b>{ats}</div>"
            f"<div style='margin-top:8px'><b>Claim → evidence map</b>{claims}</div>")
    return card(f"Application package · version {package.version}", body,
                "Hover over an evidence tag to see the record it cites.")


def guard_html(session) -> str:
    if session.state is None or session.state.package is None:
        return ""
    rows = session.guard_removals()
    if not session.live:
        return empty("Deterministic guard: in live mode, sentences that cite unknown evidence or add numbers, "
                     "skills or eligibility claims the evidence does not support are removed here.")
    if not rows:
        return card("Deterministic guard", "<div class='cp-muted'>Every sentence the model wrote passed the guard.</div>")
    return card("Deterministic guard removed these sentences before review", table(rows))


# ------------------------------------------------------------- Member 4
def review_html(state) -> str:
    if state is None or state.review is None:
        return empty("The independent verifier checks every claim against its cited evidence.")
    review = state.review
    body = (f"<div>{badge(review.decision, DECISION_STYLE.get(review.decision, 'cp-grey'))} "
            + "".join(badge(code, 'cp-warn') for code in review.error_codes) + "</div>")
    if review.repair_instructions:
        body += "<ul>" + "".join(f"<li>{esc(item)}</li>" for item in review.repair_instructions[:4]) + "</ul>"
    note = f"repairs used: {state.repair_count} of {state.max_repairs}"
    return card("Verifier decision", body, note)


def approvals_html(state) -> str:
    if state is None or not state.approvals:
        return empty("Human decisions are recorded here, bound to the exact package version.")
    rows = [{"decision": a.action.replace("_", " "), "job": a.job_id, "version": a.package_version,
             "still valid": badge("valid", "cp-ok") if a.valid else badge("invalidated", "cp-bad"),
             "feedback reused": a.feedback_ids} for a in state.approvals]
    return card("Human decisions", table(rows, raw=("still valid",)))


def trace_html(state) -> str:
    if state is None or not state.trace:
        return empty("Each agent step is traced with outcome, duration, model calls and tokens.")
    rows = [{"step": i, "agent": e.agent, "operation": e.tool,
             "outcome": badge(e.outcome, "cp-ok" if e.outcome in {"success", "pass", "accepted"} else "cp-warn"),
             "model calls": e.model_calls,
             "tokens": e.model_usage.get("total_token_count", "") if e.model_usage else "",
             "ms": round(e.duration_ms, 1), "error": e.error_code}
            for i, e in enumerate(state.trace, start=1)]
    return card("Trace · which agent did what", table(rows, raw=("outcome",)))
