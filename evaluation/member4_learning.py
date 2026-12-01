"""Development-visible simulator for the strategy learner, not Gemini evaluation."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import random

from careerpilot.learning.bandit import ACTIONS, Context, ContextualBandit

# Synthetic user-acceptance probabilities, specified by the simulator author.
# They are never passed into choose(). They are not measured CareerPilot results.
SIMULATOR = {
    "software": {"source_first": .85, "minimal_edit": .35, "job_focus": .60},
    "data": {"source_first": .35, "minimal_edit": .55, "job_focus": .90},
}


def run_simulation(output_dir, *, episodes=240, evaluation_episodes=120, seed=42):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    # Each run starts a new experiment rather than retraining a previous result.
    policy_path = output / ("simulation_policy_" + str(seed) + ".json")
    if policy_path.exists():
        raise ValueError("Use a fresh output directory for a reproducible experiment.")
    policy = ContextualBandit(policy_path, training=True, seed=seed)
    rng = random.Random(seed + 1)
    contexts = {family: Context(family=family, error="citation", coverage="rich",
                                history="initial", phase="repair", environment="simulation")
                for family in SIMULATOR}
    before = {family: policy.probabilities(context) for family, context in contexts.items()}
    first_transition = None
    for index in range(episodes):
        family = list(contexts)[index % len(contexts)]
        choice = policy.choose(contexts[family], ACTIONS, owner="train-" + str(index))
        prior = policy.summary(contexts[family])
        reward = int(rng.random() < SIMULATOR[family][choice.action])
        policy.finish(choice, reward, reason="simulated_feedback")
        if first_transition is None:
            first_transition = {"mode": "simulation", "consent": "synthetic simulator feedback; no human approval",
                                "context": family, "selected_action": choice.action, "reward": reward,
                                "before": prior, "after": policy.summary(contexts[family])}
    frozen = ContextualBandit(policy_path, training=False, seed=seed + 2)
    digest = hashlib.sha256(policy_path.read_bytes()).hexdigest()
    results = {"static_source_first": 0, "uniform_random": 0, "frozen_learned": 0}
    rows = []
    evaluation_rng = random.Random(seed + 1000)
    random_policy_rng = random.Random(seed + 1001)
    for index in range(evaluation_episodes):
        family = list(contexts)[index % len(contexts)]
        uniform = evaluation_rng.random()
        choice = frozen.choose(contexts[family], ACTIONS, owner="eval-" + str(index))
        actions = {"static_source_first": "source_first",
                   "uniform_random": random_policy_rng.choice(ACTIONS), "frozen_learned": choice.action}
        for variant, action in actions.items():
            reward = int(uniform < SIMULATOR[family][action])
            results[variant] += reward
            rows.append({"episode": index, "family": family, "variant": variant,
                         "action": action, "reward": reward})
        frozen.finish(choice, None, reason="evaluation_no_update")
    assert digest == hashlib.sha256(policy_path.read_bytes()).hexdigest()
    report = {
        "scope": "Development-visible synthetic bandit simulator; no Gemini or real human feedback.",
        "training_episodes": episodes, "evaluation_episodes": evaluation_episodes,
        "reward_model": SIMULATOR, "seed": seed, "policy_frozen_during_evaluation": True,
        "model_calls": 0, "before_selection_probabilities": before,
        "selection_probability_draws": 2000,
        "split": "simulation", "first_transition": first_transition,
        "frozen_policy_sha256_before": digest,
        "frozen_policy_sha256_after": hashlib.sha256(policy_path.read_bytes()).hexdigest(),
        "after_selection_probabilities": {family: frozen.probabilities(context) for family, context in contexts.items()},
        "posterior": {family: frozen.summary(context) for family, context in contexts.items()},
        "evaluation": {name: {"successes": count, "total": evaluation_episodes,
                               "success_rate": count / evaluation_episodes} for name, count in results.items()},
    }
    (output / "learning_simulation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    with (output / "learning_scores.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("local-data/member4/learning_demo"))
    args = parser.parse_args()
    print(json.dumps(run_simulation(args.out), indent=2))


if __name__ == "__main__":
    main()
