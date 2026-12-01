"""Run from an unpacked project: python run_careerpilot.py."""
import argparse
import json
import os
from pathlib import Path

from careerpilot.config import RuntimeConfig
from careerpilot.integrated_demo import run_demo


def main():
    parser = argparse.ArgumentParser(description='CareerPilot four-member synthetic integration demo')
    parser.add_argument('--output-dir', type=Path, help='Private output directory; default: local-data/integrated_demo/<run>')
    parser.add_argument('--live', action='store_true', help='Explicitly enable M1/M3/M4 model calls; fixture jobs remain synthetic')
    parser.add_argument('--model', help='Course-approved model ID; required with --live')
    parser.add_argument('--max-model-calls', type=int, default=7, help='Live session call cap (default 7)')
    parser.add_argument('--approve-package', action='store_true', help='Explicitly approve this synthetic demo package after a passing review')
    args = parser.parse_args()
    if args.live:
        if not args.model or not os.environ.get('GOOGLE_API_KEY'):
            parser.error('--live requires --model and GOOGLE_API_KEY; install requirements-live.txt first')
        config = RuntimeConfig(mode='live', model=args.model, max_model_calls=args.max_model_calls,
                               max_output_tokens=4096, timeout_seconds=60)
    else:
        config = RuntimeConfig()
    result = run_demo(args.output_dir, config=config, approve_package=args.approve_package)
    print(json.dumps(result.summary, indent=2, ensure_ascii=False))
    return 0 if result.state.status in {'awaiting_approval', 'completed'} else 1


if __name__ == '__main__':
    raise SystemExit(main())
