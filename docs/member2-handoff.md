# Member 2 handoff · discovery and matching

**Branch:** `feature/member2-discovery`

## Implemented

| File | Responsibility |
| --- | --- |
| `careerpilot/tools/job_search.py` | Read-only Greenhouse public-board search, HTML cleanup, normalized `JobRecord` output, offline fixture replay, per-board error isolation |
| `careerpilot/tools/jd_normalizer.py` | Conservative extraction of recognized skills and experience thresholds from explicit qualification sections |
| `careerpilot/tools/retrieval.py` | File-backed candidate evidence source using exact fact-key lookup and stable evidence IDs |
| `careerpilot/agents/retrieval.py` | Evidence sufficiency assessment, bounded retries and unresolved-gap reporting |
| `careerpilot/agents/discovery.py` | Implements the shared `DiscoveryAgent` protocol by combining ATS discovery, the evidence retriever and the existing three-state matcher |
| `careerpilot/prompts/search.md` | Search source rules and conservative JD normalization policy |
| `careerpilot/prompts/matching.md` | Evidence matching, three-state decisions and bounded retrieval policy |
| `careerpilot/prompts/discovery.md` | Combined compatibility guidance for discovery and matching |
| `tests/test_job_search.py` | Greenhouse normalization, structured requirements, replay, malformed rows, timeout, partial failure and deduplication |
| `tests/test_jd_normalizer.py` | Mandatory-section extraction, unknown requirements, optional skills and conservative completeness |
| `tests/test_retrieval.py` | Sufficiency, retry limits, explicit negative facts, JSON evidence source and retrieval errors |
| `tests/test_discovery.py` | Discovery and matching protocol integration |

## Public API

```python
from careerpilot.agents import Discovery, EvidenceRetriever
from careerpilot.config import RuntimeConfig

discovery = Discovery(
    {"Example Company": "example-board-token"},
    mode="replay",
    fixture_path="data/fixtures/greenhouse.json",
    candidate_evidence_paths=["local-data/profile.json"],
)
```

For a live public Greenhouse board, set `mode="live"`. No API key or candidate login is used. The default HTTP client is read-only and has a timeout. Tests can inject an `http_get(url, timeout)` function.

Replay fixture shape:

```json
{
  "boards": {
    "example-board-token": {
      "jobs": [
        {
          "id": 123,
          "title": "Software Engineering Intern",
          "absolute_url": "https://boards.greenhouse.io/example/jobs/123",
          "location": {"name": "Singapore"},
          "content": "<p>Public job description</p>"
        }
      ]
    }
  }
}
```

## Safety and integration notes

- Company display names are supplied by the caller; they are never guessed from a board token.
- JD normalization recognizes a deliberately small set of canonical skills and minimum-experience statements. It extracts them only from clearly labeled qualification sections or explicit mandatory sentences.
- `requirements_complete=True` is emitted only when a recognized qualification section is present and every non-optional line in that section maps to a supported fact. Unknown requirements keep the listing incomplete, so the matcher returns `unknown` rather than claiming a complete assessment.
- This is a conservative deterministic first pass, not a general-purpose semantic JD parser. Add canonical fact mappings only when they match the candidate profile's fact-key vocabulary.
- A missing or failed board is reported in `Discovery.last_search_issues`; successful results from other boards remain available.
- Evidence retrieval joins by exact `fact_key`. Similar wording alone never establishes a qualification.
- Retrieval retries are bounded (0–3). An unresolved fact remains `unknown` and is available in `Discovery.last_retrieval_report` for orchestrator clarification.
- The existing deterministic matcher remains the sole owner of eligibility decisions, preserving its `eligible / ineligible / unknown` contract.
- `JsonEvidenceStore` reads only the candidate JSON files explicitly passed through `candidate_evidence_paths`. Each file must contain an `evidence` array of validated `CandidateEvidence` records. It retrieves exact `fact_key` matches and preserves stable IDs, provenance, confirmation state and typed values. If any configured source is invalid or conflicting, retrieval fails closed and the affected requirement stays unknown.
- `EvidenceRetriever` checks sufficiency, retries unresolved keys within its configured budget, and merges retrieved records into the session evidence list before matching. Conflicting duplicate evidence IDs are rejected.
- The file-backed store is a real local retrieval source over normalized candidate evidence; it is not a vector database or an embedding-based search engine. An approved semantic/vector RAG backend can be injected through `EvidenceRetriever(search_fn=...)`. No private candidate source is accessed implicitly.

## Verification status

A GitHub Actions workflow at `.github/workflows/python-tests.yml` is configured to run the full suite on pushes and pull requests using Python 3.12. Focused Member 2 checks were exercised in an isolated harness using copied module code and lightweight shared-schema/matcher stubs; these checks are not a substitute for running the project in full. The complete repository pytest suite has not been executed, and no GitHub CI status is currently exposed for the latest branch commit. Run the commands below from the actual repository checkout before treating the branch as fully verified.

```bash
python -m pytest -q tests/test_job_search.py tests/test_retrieval.py tests/test_discovery.py
python -m pytest -q
```
