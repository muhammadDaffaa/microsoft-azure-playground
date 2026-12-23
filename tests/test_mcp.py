import anyio
import os
import sys
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient
from mcp import Client

from app.main import app, db, mcp_server
from app.mcp_api import _allowlist

EXPECTED_TOOLS = {
    "playground_info", "catalog_search", "catalog_get", "list_presets",
    "list_regions", "region_availability", "region_communication",
            "list_scenarios", "get_scenario", "validate_design", "simulate_design",
    "run_scenario", "diagnostics_ping",
    "diagnostics_effective_routes",
}


def _run_count():
    with db() as c:
        return c.execute("SELECT COUNT(*) FROM scenario_runs").fetchone()[0]


def test_mcp_tools_resources_prompts_in_memory():
    async def main():
        async with Client(mcp_server) as client:
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == EXPECTED_TOOLS
            assert all(t.annotations.read_only_hint for t in tools)
            assert all(not t.annotations.destructive_hint for t in tools)
            assert all(not t.annotations.open_world_hint for t in tools)

            info = await client.call_tool("playground_info", {})
            assert info.structured_content["playable"] >= 40
            assert "no DB writes" in info.structured_content["boundary"]

            svc = await client.call_tool("catalog_get", {"service_id": "front-door"})
            assert svc.structured_content["scope"] == "global"
            missing = await client.call_tool("catalog_get", {"service_id": "nope"})
            assert missing.structured_content["claim_status"] == "MISSING"

            scenario = await client.call_tool(
                "get_scenario", {"scenario_id": "az2-down-web"})
            decision = scenario.structured_content["decisions"][0]
            assert "correct" not in decision and "outcomeOptions" not in decision

            regions = await client.call_tool(
                "list_regions", {"query": "indonesia"})
            assert regions.structured_content["regions"][0]["id"] == "indonesiacentral"
            assert regions.structured_content["regions"][0]["paired"] is None
            comm = await client.call_tool("region_communication", {
                "primary_region_id": "indonesiacentral",
                "secondary_region_id": "southeastasia"})
            assert comm.structured_content["paired"] is False

            sim = await client.call_tool("simulate_design", {
                "nodes": [{"service": "app-service", "az": 1}],
                "controls": {"waf": True},
                "mode": "attack", "attack": "sqli",
            })
            assert sim.structured_content["outcome"]["blocked"] is True

            before = _run_count()
            run = await client.call_tool("run_scenario", {
                "scenario_id": "az2-down-web",
                "prediction": decision["options"][1],
            })
            assert run.structured_content["persisted"] is False
            assert _run_count() == before  # MCP never writes SQLite

            resources = {str(r.uri) for r in (await client.list_resources()).resources}
            assert {"azure://catalog", "azure://scenarios", "azure://presets",
                    "azure://regions"} <= resources
            templates = {t.uri_template
                         for t in (await client.list_resource_templates()).resource_templates}
            assert "azure://catalog/{service_id}" in templates
            prompts = {p.name for p in (await client.list_prompts()).prompts}
            assert prompts == {"design_review", "az700_lab"}

    anyio.run(main)


def test_mcp_streamable_http_and_transport_security():
    headers = {"Accept": "application/json, text/event-stream",
               "Content-Type": "application/json"}
    with TestClient(app, base_url="http://127.0.0.1:8030") as client:
        assert client.get("/health").json()["mcp"]["endpoint"] == "/mcp"
        init = client.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                       "clientInfo": {"name": "pytest", "version": "1"}}})
        assert init.status_code == 200
        assert init.json()["result"]["serverInfo"]["name"] == "azure-architecture-playground"

        tools = client.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        assert tools.status_code == 200
        assert {t["name"] for t in tools.json()["result"]["tools"]} == EXPECTED_TOOLS

        call = client.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "catalog_search",
                       "arguments": {"query": "front door", "limit": 5}}})
        assert call.status_code == 200
        result = call.json()["result"]
        assert result["structuredContent"]["services"][0]["id"] == "front-door"

        bad_host = client.post("/mcp", headers={**headers, "Host": "evil.example.com"},
                               json={"jsonrpc": "2.0", "id": 4,
                                     "method": "tools/list", "params": {}})
        assert bad_host.status_code == 421

        bad_origin = client.post(
            "/mcp", headers={**headers, "Origin": "https://evil.example.com"},
            json={"jsonrpc": "2.0", "id": 5, "method": "tools/list", "params": {}})
        assert bad_origin.status_code == 403


def test_mcp_allowlist_rejects_wildcards(monkeypatch):
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "*")
    try:
        _allowlist("MCP_ALLOWED_HOSTS", ["localhost"])
    except RuntimeError as exc:
        assert "no wildcards" in str(exc)
    else:
        raise AssertionError("wildcard allowlist must fail closed")
