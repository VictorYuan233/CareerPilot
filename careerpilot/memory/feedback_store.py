"""Local, candidate-scoped feedback. Approval requires an explicit caller decision."""

from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from careerpilot.guardrails.checks import redact, pii_kinds
from careerpilot.guardrails.threats import instruction_signals
from careerpilot.schemas import Id


class FeedbackExample(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feedback_id: Id
    candidate_key: Id
    category: str = Field(min_length=1, max_length=100)
    lesson: str = Field(min_length=1, max_length=1000)
    before: str = Field(max_length=1000)
    after: str = Field(max_length=1000)
    approved: bool = False
    status: Literal["pending", "approved", "quarantined"] = "pending"


class FeedbackStore:
    def __init__(self, path):
        self.path = Path(path)

    def _load(self):
        if not self.path.exists():
            return {}
        rows = json.loads(self.path.read_text(encoding="utf-8"))
        result = {}
        for row in rows:
            # Accept old approved records without weakening new status checks.
            if "status" not in row:
                row["status"] = "approved" if row.get("approved") is True else "pending"
            item = FeedbackExample.model_validate(row)
            if item.approved != (item.status == "approved"):
                raise ValueError("inconsistent_feedback_status")
            text = "\n".join([item.category, item.lesson, item.before, item.after])
            if pii_kinds(text) or instruction_signals(text):
                raise ValueError("unsafe_feedback_record")
            if item.feedback_id in result:
                raise ValueError("duplicate_feedback_id")
            result[item.feedback_id] = item
        return result

    def _save(self, rows):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + "." + uuid4().hex + ".tmp")
        try:
            temp.write_text(json.dumps([r.model_dump() for r in rows.values()], ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)

    def propose(self, *, candidate_key, category, lesson, before="", after=""):
        combined = "\n".join([category, lesson, before, after])
        if instruction_signals(combined):
            raise ValueError("instruction_like_feedback_rejected")
        quarantined = bool(pii_kinds(combined))
        item = FeedbackExample(
            feedback_id="CP-FB-" + uuid4().hex[:12], candidate_key=candidate_key,
            category=redact(category), lesson=redact(lesson), before=redact(before), after=redact(after),
            status="quarantined" if quarantined else "pending",
        )
        rows = self._load()
        rows[item.feedback_id] = item
        self._save(rows)
        return item

    def approve(self, feedback_id, *, candidate_key, explicit_consent=False):
        if explicit_consent is not True:
            raise ValueError("explicit_feedback_consent_required")
        rows = self._load()
        item = rows.get(feedback_id)
        if item is None or item.candidate_key != candidate_key:
            raise ValueError("feedback_missing_or_wrong_candidate")
        if item.status == "quarantined":
            raise ValueError("quarantined_feedback_requires_new_safe_proposal")
        item.approved = True
        item.status = "approved"
        self._save(rows)

    def resolve(self, approved_ids, *, candidate_key):
        rows = self._load()
        examples = []
        for identifier in dict.fromkeys(approved_ids):
            item = rows.get(identifier)
            if item is None or not item.approved or item.status != "approved" or item.candidate_key != candidate_key:
                raise ValueError("feedback_not_approved_or_wrong_scope")
            examples.append(item.model_copy(deep=True))
        return examples

    def lookup_for(self, candidate_key):
        """Member 3 handoff: feedback_lookup(ids) -> before/after/note dictionaries."""
        def lookup(approved_ids):
            examples = self.resolve(approved_ids, candidate_key=candidate_key)
            return [{"before": item.before, "after": item.after, "note": item.lesson}
                    for item in examples[:3]]
        return lookup
