"""Start the CareerPilot demo interface locally: python run_ui.py [--live]"""

import argparse
from pathlib import Path

from careerpilot.config import RuntimeConfig
from careerpilot.showcase import load_api_key
from careerpilot.ui import build_app
from careerpilot.ui.render import CSS

ROOT = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="use Gemini (needs GOOGLE_API_KEY in .env or the environment)")
    parser.add_argument("--model", default="gemini-3.1-flash-lite")
    parser.add_argument("--max-model-calls", type=int, default=7)
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args()
    if args.live:
        if load_api_key(ROOT) is None:
            raise SystemExit("--live needs GOOGLE_API_KEY in .env or the environment")
        config = RuntimeConfig(mode="live", model=args.model, max_model_calls=args.max_model_calls,
                               max_output_tokens=4096, timeout_seconds=60)
    else:
        config = RuntimeConfig(max_model_calls=args.max_model_calls)
    demo = build_app(config, ROOT, ROOT / "local-data" / "ui")
    kwargs = {"server_port": args.port, "share": False}
    try:
        demo.launch(css=CSS, **kwargs)
    except TypeError:
        demo.launch(**kwargs)


if __name__ == "__main__":
    main()
