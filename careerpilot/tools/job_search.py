"""Member 2 · Read-only Greenhouse search and conservative JD normalization.

Only explicitly mandatory, recognized requirements are structured. Ambiguous
or unsupported conditions keep the listing incomplete for three-state matching.
"""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Mapping

from ..schemas import JobRecord
from .jd_normalizer import normalize_job_requirements


GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true"


class JobSearchError(RuntimeError):
    """A board could not be searched or its fixture could not be read."""


class _TextExtractor(HTMLParser):
    """Convert common Greenhouse HTML descriptions into readable plain text."""

    BLOCK_TAGS = {"address", "article", "br", "div", "h1", "h2", "h3", "h4", "li", "p", "section"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript"}:
            self.skip_depth += 1
            return
        if self.skip_depth == 0 and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript"} and self.skip_depth:
            self.skip_depth -= 1
            return
        if self.skip_depth == 0 and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip_depth == 0:
            self.parts.append(data)


def html_to_text(value: str) -> str:
    """Strip HTML tags, decode entities and collapse excessive whitespace."""
    parser = _TextExtractor()
    parser.feed(value or "")
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _default_http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "CareerPilot/1.0 (read-only public job discovery)"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        status = getattr(response, "status", 200)
        if status != 200:
            raise JobSearchError(f"http_status_{status}")
        return response.read()


def _safe_id(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.:-]+", "-", value).strip("-.:_")
    return cleaned[:96]


def _normalize_job(raw: object, *, board_token: str, company: str) -> JobRecord | None:
    """Normalize one public Greenhouse listing; skip malformed records safely."""
    if not isinstance(raw, dict):
        return None

    raw_id = raw.get("id")
    title = raw.get("title")
    url = raw.get("absolute_url")
    if raw_id is None or not isinstance(title, str) or not title.strip():
        return None
    if not isinstance(url, str) or not url.startswith("https://boards.greenhouse.io/"):
        return None
    if not isinstance(company, str) or not company.strip():
        return None

    location_data = raw.get("location")
    location = location_data.get("name", "") if isinstance(location_data, dict) else ""
    content = raw.get("content") or ""
    if not isinstance(content, str):
        content = ""

    job_id = _safe_id(f"gh:{board_token}:{raw_id}")
    if not job_id:
        return None

    requirements, requirements_complete = normalize_job_requirements(html_to_text(content))

    return JobRecord(
        job_id=job_id,
        title=html.unescape(title).strip(),
        company=company.strip(),
        location=html_to_text(str(location)),
        source_url=url,
        description=html_to_text(content),
        fetched_at=datetime.now(timezone.utc),
        status="open",
        requirements=requirements,
        requirements_complete=requirements_complete,
        role_aliases=[],
    )


def _read_fixture(path: str | Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise JobSearchError("fixture_not_found") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise JobSearchError("fixture_unreadable") from exc

    if not isinstance(data, dict) or not isinstance(data.get("boards"), dict):
        raise JobSearchError("fixture_invalid_shape")
    return data["boards"]


def search_greenhouse(
    boards: Mapping[str, str],
    *,
    mode: str = "replay",
    fixture_path: str | Path | None = None,
    limit: int = 50,
    timeout: float = 15,
    http_get: Callable[[str, float], bytes] | None = None,
) -> tuple[list[JobRecord], list[dict[str, str]]]:
    """Search one or more Greenhouse boards and return jobs plus board errors.

    boards maps a caller-supplied company display name to its public board token.
    Replay fixtures use {"boards": {"board_token": {"jobs": [...]}}}.
    One failed board is reported but does not discard results from other boards.
    """
    if mode not in {"live", "replay"}:
        raise ValueError("mode must be 'live' or 'replay'")
    if limit < 1:
        raise ValueError("limit must be at least 1")
    if timeout <= 0:
        raise ValueError("timeout must be positive")

    fixture_boards = _read_fixture(fixture_path) if mode == "replay" and fixture_path else {}
    if mode == "replay" and fixture_path is None:
        raise JobSearchError("fixture_path_required")

    get_bytes = http_get or _default_http_get
    jobs: list[JobRecord] = []
    issues: list[dict[str, str]] = []

    for company, board_token in boards.items():
        if not isinstance(board_token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", board_token):
            issues.append({"board": str(board_token)[:80], "error": "invalid_board_token"})
            continue
        try:
            if mode == "replay":
                payload = fixture_boards.get(board_token)
                if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
                    raise JobSearchError("fixture_board_missing_or_invalid")
                raw_jobs = payload["jobs"]
            else:
                url = GREENHOUSE_URL.format(board_token=board_token)
                body = get_bytes(url, timeout)
                if isinstance(body, str):
                    body = body.encode("utf-8")
                try:
                    payload = json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise JobSearchError("invalid_json") from exc
                if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
                    raise JobSearchError("invalid_api_shape")
                raw_jobs = payload["jobs"]

            added = 0
            for raw in raw_jobs:
                if added >= limit:
                    break
                try:
                    record = _normalize_job(raw, board_token=board_token, company=company)
                except (TypeError, ValueError):
                    record = None
                if record is not None:
                    jobs.append(record)
                    added += 1
        except urllib.error.HTTPError as exc:
            issues.append({"board": board_token, "error": f"http_status_{exc.code}"})
        except (TimeoutError, urllib.error.URLError, OSError) as exc:
            reason = "timeout" if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError) else "network_error"
            issues.append({"board": board_token, "error": reason})
        except JobSearchError as exc:
            issues.append({"board": board_token, "error": str(exc)})
        except Exception:
            # Keep one provider's unexpected response from aborting other boards.
            issues.append({"board": board_token, "error": "unexpected_provider_error"})

    # Board token + ATS ID should be unique; retain the first valid occurrence.
    unique: dict[str, JobRecord] = {}
    for job in jobs:
        unique.setdefault(job.job_id, job)
    return list(unique.values()), issues
