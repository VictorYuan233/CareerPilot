"""Read-only access to explicitly selected public evidence files."""

from pydantic import TypeAdapter

from careerpilot.guardrails.checks import pii_kinds
from careerpilot.guardrails.threats import instruction_signals
from careerpilot.schemas import Id
from careerpilot.tools.retrieval import JsonEvidenceStore


class PublicEvidenceService:
    def __init__(self, paths):
        self.store = JsonEvidenceStore(paths)

    def lookup(self, fact_key):
        key = TypeAdapter(Id).validate_python(fact_key)
        return [row for row in self.store.search(key)
                if row.confirmed and not row.sensitive
                and not pii_kinds(row.text + " " + row.provenance)
                and not instruction_signals(row.text + " " + row.provenance)]
