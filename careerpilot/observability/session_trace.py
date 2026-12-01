"""Whole-session metadata traces around M1's unchanged orchestration policy."""

from __future__ import annotations

import csv
from html import escape
import json
from pathlib import Path
from uuid import uuid4

from careerpilot.guardrails.checks import redact
from careerpilot.orchestrator import Orchestrator

TOKEN_FIELDS = {"prompt_token_count", "candidates_token_count", "total_token_count"}


def clean_usage(reported):
    return {key: value for key, value in (reported or {}).items()
            if key in TOKEN_FIELDS and type(value) is int and value >= 0}


class SessionTrace:
    """Allowlisted metadata only: no prompt, source, answer or exception-message fields."""
    def __init__(self, path, *, mode="offline"):
        if mode not in {"offline", "live", "fixture_test"}:
            raise ValueError("invalid_trace_mode")
        self.path = Path(path)
        self.mode = mode

    def append(self, state, event, *, sequence):
        row = {
            "schema_version": 1,
            "session_id": state.session_id, "event_id": "EV-"+uuid4().hex[:12],
            "sequence": sequence, "timestamp": event.timestamp.isoformat(),
            "mode": self.mode, "agent": redact(event.agent), "tool": redact(event.tool),
            "outcome": event.outcome, "error_code": redact(event.error_code) if event.error_code else None,
            "duration_ms": round(event.duration_ms, 3), "model_calls": event.model_calls,
            "usage": clean_usage(event.model_usage),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row)+"\n")
        return row

    def read(self, session_id=None):
        if not self.path.exists():
            return []
        rows=[json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if session_id is not None:
            rows=[row for row in rows if row["session_id"]==session_id]
        return sorted(rows,key=lambda row:(row["session_id"],row["sequence"]))

    def export(self, session_id, directory):
        rows=self.read(session_id)
        output=Path(directory)
        output.mkdir(parents=True,exist_ok=True)
        flat=[{**{k:v for k,v in row.items() if k!="usage"},
               "total_tokens":row["usage"].get("total_token_count")} for row in rows]
        if flat:
            with (output/"session_trace.csv").open("w",encoding="utf-8-sig",newline="") as stream:
                writer=csv.DictWriter(stream,fieldnames=list(flat[0]))
                writer.writeheader(); writer.writerows(flat)
        report=trace_html(rows)
        (output/"session_trace.html").write_text(report,encoding="utf-8")
        summary={
            "session_id":session_id,"events":len(rows),
            "model_calls":sum(row["model_calls"] for row in rows),
            "known_total_tokens":sum(row["usage"].get("total_token_count",0) for row in rows),
            "token_usage_complete":all(row["model_calls"]==0 or "total_token_count" in row["usage"] for row in rows),
            "operation_duration_ms":round(sum(row["duration_ms"] for row in rows),3),
            "note":"Operation durations exclude human waiting time. Event count does not measure task correctness.",
        }
        (output/"session_trace_summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
        return report,summary


def trace_html(rows):
    fields=["sequence","agent","tool","outcome","duration_ms","model_calls","error_code"]
    table="".join("<tr>"+"".join("<td>"+escape(str(row.get(key,"")))+"</td>" for key in fields)+"</tr>" for row in rows)
    return ("<!doctype html><meta charset='utf-8'><title>CareerPilot session trace</title>"
            "<style>body{font:15px system-ui;margin:28px;color:#142033}table{border-collapse:collapse}"
            "td,th{padding:9px 12px;border:1px solid #cbd5e1;text-align:left}th{background:#e8f0fa}</style>"
            "<h1>CareerPilot session trace</h1><p>Operational metadata only; no candidate source text.</p><table><tr>"
            +"".join("<th>"+escape(key)+"</th>" for key in fields)+"</tr>"+table+"</table>")


class ObservableOrchestrator(Orchestrator):
    """Extends logging only. Inherited routing, budgets and approval checks stay active."""
    def __init__(self,*args,session_trace,**kwargs):
        super().__init__(*args,**kwargs)
        self.session_trace=session_trace
        self._trace_cursor={}
        for row in session_trace.read():
            self._trace_cursor[row["session_id"]]=max(
                self._trace_cursor.get(row["session_id"],0),row["sequence"])

    def _flush(self,state):
        start=self._trace_cursor.get(state.session_id,0)
        for index in range(start,len(state.trace)):
            self.session_trace.append(state,state.trace[index],sequence=index+1)
        self._trace_cursor[state.session_id]=len(state.trace)
        return state

    def _call(self,state,agent,tool,operation):
        before=len(state.trace)
        result=None
        try:
            result=super()._call(state,agent,tool,operation)
            return result
        finally:
            source={"classify":self.classifier,"prepare":self.preparation,"review":self.verification,
                    "discover":self.discovery,"match":self.discovery}.get(tool)
            for event in state.trace[before:]:
                if event.agent==agent and event.tool=="review" and result is not None:
                    event.outcome=result.decision
                if event.agent==agent and event.tool==tool and event.model_calls>0:
                    event.model_usage=clean_usage(getattr(source,"last_usage",{}))
            self._flush(state)

    def start(self,*args,**kwargs):
        return self._flush(super().start(*args,**kwargs))

    def advance(self,state):
        try: return super().advance(state)
        finally: self._flush(state)

    def approve(self,state,*args,**kwargs):
        try: return super().approve(state,*args,**kwargs)
        finally: self._flush(state)

    def reject(self,state):
        try: return super().reject(state)
        finally: self._flush(state)

    def revise(self,state,*args,**kwargs):
        try: return super().revise(state,*args,**kwargs)
        finally: self._flush(state)

    def clarify(self,state,*args,**kwargs):
        try: return super().clarify(state,*args,**kwargs)
        finally: self._flush(state)

    def select_job(self,state,*args,**kwargs):
        try: return super().select_job(state,*args,**kwargs)
        finally: self._flush(state)
