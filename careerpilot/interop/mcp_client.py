"""Synchronous M2 search callback backed by a local MCP stdio connection."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter

from pydantic import TypeAdapter
from careerpilot.schemas import CandidateEvidence, Id


class McpEvidenceSearch:
    def __init__(self, paths, *, timeout=25):
        self.paths = [str(Path(path).resolve()) for path in paths]
        self.timeout = timeout
        self.calls = []

    def __call__(self, fact_key):
        key = TypeAdapter(Id).validate_python(fact_key)
        started = perf_counter()
        # Colab owns an event loop; the specialist interface is synchronous.
        status = "failed"
        error = None
        rows = []
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                rows = pool.submit(lambda: asyncio.run(asyncio.wait_for(
                    self._query(key), timeout=self.timeout))).result()
            status = "success"
            return rows
        except BaseException as exc:
            # Record the innermost cause (anyio wraps failures in exception groups).
            while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
                exc = exc.exceptions[0]
            error = type(exc).__name__
            raise
        finally:
            self.calls.append({"tool": "find_candidate_evidence", "fact_key": key,
                               "status": status, "records": len(rows), "error": error,
                               "duration_ms": round((perf_counter()-started)*1000, 2)})

    async def _query(self, fact_key):
        from mcp import StdioServerParameters

        root = Path(__file__).resolve().parents[2]
        parameters = StdioServerParameters(
            command=sys.executable, args=["-m", "careerpilot.interop.mcp_server"],
            env={"PYTHONPATH": str(root),
                 "CAREERPILOT_MCP_EVIDENCE_PATHS": json.dumps(self.paths)},
        )
        # The server's stderr must go to a real file: in Colab, sys.stderr is a
        # notebook stream without a file descriptor, and the subprocess cannot start.
        with tempfile.TemporaryFile(mode="w+") as errlog:
            return await self._call(parameters, fact_key, errlog)

    async def _call(self, parameters, fact_key, errlog):
        from mcp import ClientSession
        from mcp.client.stdio import stdio_client

        async with stdio_client(parameters, errlog=errlog) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool("find_candidate_evidence", {"fact_key": fact_key})
                if result.isError:
                    raise RuntimeError("mcp_evidence_tool_failed")
                payload = json.loads(next(item.text for item in result.content if item.type == "text"))
                return TypeAdapter(list[CandidateEvidence]).validate_python(payload["evidence"])
