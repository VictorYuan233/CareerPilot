"""Categorical contextual Thompson sampling with binary rewards."""

from pathlib import Path
import json
import os
import random
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

Action = Literal["source_first", "minimal_edit", "job_focus"]
ACTIONS = ("source_first", "minimal_edit", "job_focus")


class Context(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    family: Literal["software", "data", "other"]
    error: Literal["safety", "factual", "citation", "style", "none"]
    coverage: Literal["rich", "sparse"]
    history: Literal["initial", "retry"]
    phase: Literal["repair", "feedback"]
    environment: Literal["offline", "live", "simulation"]

    @property
    def key(self):
        return "|".join(self.model_dump().values())


class LearningConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    approved_actions: tuple[Action, ...] = ()
    explicit_action_consent: bool = False
    training: bool = False
    seed: int | None = None
    reward_max_repairs: int = Field(default=1, ge=0, le=2)
    reward_max_calls: int = Field(default=7, ge=0, le=100)

    @model_validator(mode="after")
    def consent(self):
        if self.approved_actions and not self.explicit_action_consent:
            raise ValueError("Approve the finite strategy menu before exploration.")
        return self


class Counts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alpha: int = Field(default=1, ge=1, strict=True)
    beta: int = Field(default=1, ge=1, strict=True)


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    token: str
    owner: str
    context: Context
    action: Action
    version: int = Field(ge=1)
    start_repairs: int = Field(ge=0, le=2)


class PolicyData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1] = 1
    contexts: dict[str, dict[Action, Counts]] = Field(default_factory=dict)
    pending: dict[str, Choice] = Field(default_factory=dict)
    settled: dict[str, dict] = Field(default_factory=dict)


class ContextualBandit:
    def __init__(self, path, *, training=False, seed=None):
        self.path = Path(path)
        self.training = training
        self.rng = random.Random(seed)
        self.data = self._load()

    def _load(self):
        return (PolicyData.model_validate_json(self.path.read_text(encoding="utf-8"))
                if self.path.exists() else PolicyData())

    def _save(self):
        if not self.training:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + "." + uuid4().hex + ".tmp")
        try:
            temp.write_text(self.data.model_dump_json(indent=2), encoding="utf-8")
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)

    def counts(self, context, action):
        return self.data.contexts.get(context.key, {}).get(action, Counts())

    def pending_for(self, owner):
        return next((choice for choice in self.data.pending.values() if choice.owner == owner), None)

    def choose(self, context, allowed, *, owner, version=1, start_repairs=0):
        if not allowed:
            return None
        if not set(allowed) <= set(ACTIONS):
            raise ValueError("Unknown strategy.")
        if self.training:
            self.data = self._load()
        existing = self.pending_for(owner)
        if existing is not None:
            if existing.action not in allowed:
                raise ValueError("Pending strategy is outside the current action mask.")
            return existing
        action = max(allowed, key=lambda a: self.rng.betavariate(
            self.counts(context, a).alpha, self.counts(context, a).beta))
        choice = Choice(token=uuid4().hex, owner=owner, context=context, action=action,
                        version=version, start_repairs=start_repairs)
        self.data.pending[choice.token] = choice
        self._save()
        return choice

    def finish(self, choice, reward, *, reason):
        """None censors a trial. Only the selected arm receives an observation."""
        if reward is not None and (type(reward) is not int or reward not in {0, 1}):
            raise ValueError("Beta-Bernoulli rewards must be 0 or 1.")
        if self.training:
            self.data = self._load()
        if choice.token in self.data.settled:
            return False
        if self.data.pending.get(choice.token) != choice:
            raise ValueError("No matching pending choice.")
        if reward is not None and self.training:
            table = self.data.contexts.setdefault(choice.context.key, {})
            counts = table.setdefault(choice.action, Counts())
            counts.alpha += reward
            counts.beta += 1 - reward
        self.data.pending.pop(choice.token)
        self.data.settled[choice.token] = {"reward": reward, "reason": reason,
                                           "action": choice.action, "context": choice.context.key}
        self._save()
        return True

    def probabilities(self, context, allowed=ACTIONS, *, draws=2000, seed=42):
        """Monte Carlo selection probabilities, not posterior mean rewards."""
        rng = random.Random(seed)
        totals = dict.fromkeys(allowed, 0)
        for _ in range(draws):
            action = max(allowed, key=lambda a: rng.betavariate(
                self.counts(context, a).alpha, self.counts(context, a).beta))
            totals[action] += 1
        return {a: count / draws for a, count in totals.items()}

    def summary(self, context):
        return {action: {**self.counts(context, action).model_dump(),
                         "mean_reward": self.counts(context, action).alpha /
                         (self.counts(context, action).alpha + self.counts(context, action).beta)}
                for action in ACTIONS}
