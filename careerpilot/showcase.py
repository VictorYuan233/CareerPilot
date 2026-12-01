"""Display helpers for the Group 22 notebook walkthrough.

Nothing here changes how CareerPilot behaves. Agents, tools and guardrails are
always called from their own modules; these helpers only load the API key,
format results as tables and keep a running count of model calls, so that each
video section of ``Group22_CareerPilot.ipynb`` stays short and readable.
"""

from __future__ import annotations

import html
import inspect
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


def in_colab() -> bool:
    return "google.colab" in sys.modules


def load_api_key(root: Path) -> str | None:
    """Put GOOGLE_API_KEY in the environment and return where it came from.

    Order: existing environment variable, ``<root>/.env`` (git-ignored), Colab
    Secrets. The key itself is never printed or returned.
    """
    if os.environ.get("GOOGLE_API_KEY"):
        return "environment variable"
    env_file = Path(root) / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() in {"GOOGLE_API_KEY", "GEMINI_API_KEY"} and value.strip():
                os.environ["GOOGLE_API_KEY"] = value.strip().strip('"').strip("'")
                return ".env file"
    if in_colab():
        from google.colab import userdata  # type: ignore

        try:
            value = userdata.get("GOOGLE_API_KEY")
        except Exception:  # secret missing, notebook access not granted, or prompt dismissed
            value = None
        if value:
            os.environ["GOOGLE_API_KEY"] = value
            return "Colab Secrets"
    return None


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _display_html(markup: str) -> None:
    try:
        from IPython.display import HTML, display

        display(HTML(markup))
    except ImportError:  # plain Python fallback
        print(markup)


def _cell(value: Any, limit: int) -> str:
    if isinstance(value, (list, tuple, set)):
        value = ", ".join(str(item) for item in value) if value else "—"
    elif isinstance(value, Mapping):
        value = ", ".join(f"{k}={v}" for k, v in value.items()) if value else "—"
    elif value is None:
        value = "—"
    elif isinstance(value, float):
        value = round(value, 3)
    text = str(value)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return html.escape(text)


def show_table(rows: Iterable[Mapping[str, Any]], *, columns: Sequence[str] | None = None,
               title: str | None = None, limit: int = 140) -> None:
    """Render a list of dictionaries as a compact HTML table."""
    rows = [dict(row) for row in rows]
    if not rows:
        _display_html(f"<p><em>{html.escape(title or 'No rows')}: empty</em></p>")
        return
    columns = list(columns or dict.fromkeys(key for row in rows for key in row))
    head = "".join(f"<th style='text-align:left;padding:4px 8px'>{html.escape(str(c))}</th>" for c in columns)
    body = "".join(
        "<tr>" + "".join(
            f"<td style='text-align:left;padding:4px 8px;vertical-align:top'>{_cell(row.get(c), limit)}</td>"
            for c in columns
        ) + "</tr>"
        for row in rows
    )
    caption = f"<caption style='text-align:left;font-weight:600;padding:4px 0'>{html.escape(title)}</caption>" if title else ""
    _display_html(f"<table style='border-collapse:collapse;font-size:13px'>{caption}<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")


def section_banner(number: int | str, title: str, speaker: str, stage: str = "") -> None:
    """Large heading shown at the top of each video section."""
    tag = f" · {html.escape(stage)}" if stage else ""
    _display_html(
        "<div style='border-left:6px solid #175CD3;padding:8px 14px;margin:6px 0;background:#F2F6FF;color:#101828'>"
        f"<div style='font-size:20px;font-weight:700;color:#101828'>{html.escape(str(number))} · {html.escape(title)}{tag}</div>"
        f"<div style='font-size:13px;color:#475467'>Presenter: {html.escape(speaker)}</div></div>"
    )


def show_text(label: str, text: str, *, max_lines: int | None = None) -> None:
    lines = text.splitlines()
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines] + [f"… ({len(text.splitlines()) - max_lines} more lines)"]
    _display_html(
        f"<div style='font-weight:600;margin-top:6px'>{html.escape(label)}</div>"
        f"<pre style='white-space:pre-wrap;font-size:12.5px;background:#F9FAFB;color:#101828;padding:8px;border:1px solid #EAECF0'>"
        f"{html.escape(chr(10).join(lines))}</pre>"
    )


def show_source(obj: Any, *, start: str | None = None, max_lines: int = 40) -> None:
    """Print the source of a function or class, optionally from a marker line."""
    source = inspect.getsource(obj)
    if start and start in source:
        source = source[source.index(start):]
    module = getattr(inspect.getmodule(obj), "__name__", "")
    show_text(f"Source: {module}.{getattr(obj, '__qualname__', obj)}", source, max_lines=max_lines)


def show_package(package, *, max_lines: int = 30) -> None:
    """Resume, cover letter, ATS answers and the claim-to-evidence map of a package."""
    show_text(f"Resume draft (version {package.version})", package.resume_draft, max_lines=max_lines)
    show_text("Cover letter", package.cover_letter, max_lines=max_lines)
    show_table(
        [{"question": q, "answer": a if a is not None else "UNANSWERED: candidate must confirm"}
         for q, a in package.ats_answers.items()],
        title="Application (ATS) questions",
    )
    show_table(
        [{"claim": claim, "evidence": refs} for claim, refs in package.claim_evidence.items()],
        title="Claim → evidence map", limit=110,
    )


def trace_rows(state) -> list[dict[str, Any]]:
    """One row per orchestrator step: which agent ran, what happened, what it cost."""
    return [
        {
            "step": index,
            "agent": event.agent,
            "operation": event.tool,
            "outcome": event.outcome,
            "model calls": event.model_calls,
            "tokens": event.model_usage.get("total_token_count", "") if event.model_usage else "",
            "ms": round(event.duration_ms, 1),
            "error": event.error_code,
        }
        for index, event in enumerate(state.trace, start=1)
    ]


def state_summary(state) -> dict[str, Any]:
    return {
        "status": state.status,
        "review": state.review.decision if state.review else None,
        "review codes": state.review.error_codes if state.review else [],
        "package version": state.package.version if state.package else None,
        "approved version": state.approved_version,
        "repairs": state.repair_count,
        "model calls": state.model_calls_used,
        "error": state.error_code,
    }


@dataclass
class UsageLedger:
    """Running total of model calls and tokens across the notebook's sessions."""

    rows: list[dict[str, Any]] = field(default_factory=list)

    def add_state(self, label: str, state) -> None:
        tokens = sum(e.model_usage.get("total_token_count", 0) for e in state.trace if e.model_usage)
        self.rows.append({"run": label, "model calls": state.model_calls_used, "tokens": tokens})

    def add(self, label: str, calls: int, usage: Mapping[str, int] | None = None) -> None:
        self.rows.append({"run": label, "model calls": calls,
                          "tokens": (usage or {}).get("total_token_count", 0)})

    def totals(self) -> dict[str, int]:
        return {"runs": len(self.rows),
                "model calls": sum(r["model calls"] for r in self.rows),
                "tokens": sum(r["tokens"] or 0 for r in self.rows)}

    def show(self) -> None:
        show_table(self.rows + [{"run": "TOTAL", **{k: v for k, v in self.totals().items() if k != "runs"}}],
                   title="Model usage in this notebook run")
