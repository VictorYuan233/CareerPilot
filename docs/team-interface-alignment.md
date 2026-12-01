# Team interface alignment

The canonical public assembly is `careerpilot.runtime.build_careerpilot(...)`. It delegates to the existing Member 4 composition root, then validates the unchanged shared Member 1 protocols before any workflow starts.

| Boundary | Implementations | Contract |
|---|---|---|
| Routing and checkpoints | Team Orchestrator through ObservableOrchestrator | Member 1 owns budgets, approval and at most two repairs. |
| Search and matching | Member 2 Discovery and EvidenceRetriever | Return JobRecord and MatchResult, preserve typed evidence IDs, expose unresolved facts. |
| Preparation | Member 3 LivePreparation; offline ReplayPreparation adapter | Return ApplicationPackage with sentence citations, exact ATS keys, and a new material version for a substantive edit. |
| Verification | Member 4 CareerPilotVerifier | Return shared ReviewResult; supply repair_instructions or human_required without modifying source evidence. |
| Feedback | Candidate-scoped FeedbackStore.lookup_for | Approved IDs only; before / after / note; package approval and reuse consent remain independent. |
| Revision context | PreparationWithReviewContext | Bind previous draft and review to the same session, job and package version; clear after review. |

`interface_report` checks discover, match, preparation adapter, actual Member 3 live preparation and review signatures, including keyword-only runtime. Cross-member tests exercise actual Member 3 code with a local replacement for model transport. Existing safety, unchanged-revision, repair limit, feedback scope and model budget regressions remain active.

The delivered project has one master notebook and one project ZIP without release labels. Material revision counters, schema versions and dataset identities have functional meaning and remain intact.
