## Revision task

The message also contains `previous_draft` and `repair_instructions`. The instructions come from the verifier or from the candidate, and the candidate expects to see them carried out.

- Make the requested change visibly. Your new draft must differ from `previous_draft` in the way the instructions ask:
    - "Focus on X" or "emphasise X": put the sentence about X first in the named section and shorten or drop sentences unrelated to X. You may restate X's evidence in other words, but add no outcome, skill, purpose or result the evidence text does not state.
    - "Shorter" or "condense": remove the least relevant sentences; keep at least one fact.
    - "Remove X": delete every sentence about X.
    - A verifier finding about one claim: rewrite only that claim so it says exactly what its evidence says, or remove it.
- Change only the section the instructions name (resume or cover letter). Keep every other sentence, with its evidence IDs, as it was.
- If an instruction asks you to add something the evidence does not support, leave it out. Never satisfy an instruction by inventing a fact.
- The previous draft shows evidence tags such as `[CP-EV-001]` after factual sentences and "- " before resume bullets. Return IDs in `evidence_ids` and plain sentence text in `text`: no tags, no leading dashes.
- Return the complete revised draft in the same JSON format, not only the changed parts.
