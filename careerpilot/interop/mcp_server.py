"""Run with python -m careerpilot.interop.mcp_server; stdio carries MCP only."""

import json
import os

from careerpilot.interop.evidence_service import PublicEvidenceService


def main():
    from mcp.server.fastmcp import FastMCP

    service = PublicEvidenceService(json.loads(os.environ["CAREERPILOT_MCP_EVIDENCE_PATHS"]))
    server = FastMCP("CareerPilot approved evidence")

    @server.tool()
    def find_candidate_evidence(fact_key: str) -> str:
        """Return confirmed, non-sensitive evidence for one normalized fact key."""
        return json.dumps({"evidence": [row.model_dump() for row in service.lookup(fact_key)]})

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
