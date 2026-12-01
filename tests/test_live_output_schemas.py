"""Gemini's response_schema rejects additionalProperties, which extra="forbid" emits.

Offline tests use local models that never validate the schema, so this check
guards every Pydantic model passed to ADK as ``output_schema``.
"""
from careerpilot.agents.judges import SemanticReview
from careerpilot.agents.preparation import DraftOutput
from careerpilot.intent import _GoalOutput


def _keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from _keys(item)


def test_model_output_schemas_have_no_additional_properties():
    for model in (_GoalOutput, SemanticReview, DraftOutput):
        assert "additionalProperties" not in set(_keys(model.model_json_schema())), model.__name__
