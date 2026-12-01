"""Optional context bridge; does not change M1 or M3 public protocols."""


class PreparationWithReviewContext:
    def __init__(self, preparation, verifier):
        self.preparation = preparation
        self.verifier = verifier

    @property
    def last_usage(self):
        return getattr(self.preparation, "last_usage", {})

    @property
    def last_report(self):
        return getattr(self.preparation, "last_report", None)

    def prepare(self, goal, job, evidence, previous, review, *, runtime):
        package = self.preparation.prepare(goal, job, evidence, previous, review, runtime=runtime)
        self.verifier.set_revision_context(previous, review, package, runtime=runtime)
        return package
