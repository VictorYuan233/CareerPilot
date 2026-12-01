"""Do not accept source text, prompts or exception messages in the operational log."""

import json
from datetime import datetime, timezone
from pathlib import Path


class Member4Trace:
    def __init__(self, path):
        self.path = Path(path)

    def record(self, *, run_id, mode, version, decision, error_codes, duration_ms,
               model_calls=0, usage=None, feedback_count=0, injection_flag=False):
        event = {
            "schema_version": 1,
            "timestamp": datetime.now(timezone.utc).isoformat(), "run_id": run_id,
            "agent": "verification", "mode": mode, "package_version": version,
            "decision": decision, "error_codes": list(error_codes),
            "duration_ms": round(duration_ms, 3), "model_calls": model_calls,
            "usage": {k: v for k, v in (usage or {}).items()
                      if k in {"prompt_token_count", "candidates_token_count", "total_token_count"}
                      and type(v) is int and v >= 0},
            "feedback_count": feedback_count, "injection_flag": bool(injection_flag),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event) + "\n")
        return event
