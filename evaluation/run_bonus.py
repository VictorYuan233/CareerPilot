"""Paired review-level comparison on frozen inputs."""

import argparse
import json
from pathlib import Path

from careerpilot.agents.judges import AdkSemanticJudge
from careerpilot.agents.verification import CareerPilotVerifier
from careerpilot.config import RuntimeConfig
from evaluation.benchmark import RulesOnlyVerifier,load_dataset,run_comparison
from evaluation.challenge_set import write_challenge_dataset


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode",choices=["offline","live"],default="offline")
    parser.add_argument("--model",default="gemini-3.1-flash-lite")
    parser.add_argument("--dataset",type=Path)
    parser.add_argument("--out",type=Path,default=Path("local-data/member4/reports/comparison"))
    parser.add_argument("--case-limit",type=int)
    parser.add_argument("--max-model-calls",type=int,default=8)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    dataset=load_dataset(args.dataset) if args.dataset else write_challenge_dataset(args.out/"author_challenges_private.json")
    if args.mode=="live":
        config=RuntimeConfig(mode="live",model=args.model,max_model_calls=args.max_model_calls,
                             max_output_tokens=4096,timeout_seconds=60)
        factories={"rules_only":RulesOnlyVerifier,
                   "rules_plus_gemini":lambda:CareerPilotVerifier(AdkSemanticJudge(config))}
        call_limit=args.max_model_calls
        case_limit=args.case_limit if args.case_limit is not None else min(8,len(dataset.cases))
    else:
        factories={"rules_only":RulesOnlyVerifier,"offline_exact":CareerPilotVerifier}
        call_limit=0
        case_limit=args.case_limit
    _,manifest=run_comparison(factories,dataset,output_dir=args.out,run_mode=args.mode,
                              case_limit=case_limit,max_model_calls=call_limit)
    print(json.dumps(manifest,indent=2))


if __name__=="__main__":
    main()
