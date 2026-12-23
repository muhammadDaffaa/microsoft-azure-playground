"""Model Context Protocol (MCP) surface for Azure Playground.

Safety boundary (deliberate):
- Streamable HTTP only, mounted by app.main at /mcp. Exposure decision
  (Phase 0, 23 Dec 2026): MCP is private by default — the default
  Host/Origin allowlist covers Pi LAN/Tailscale/localhost only, so the
  public VM host is rejected unless MCP_ALLOWED_HOSTS/ORIGINS are set
  deliberately in the deployment environment.
- Read + simulate only. No tool writes SQLite, calls Azure/ARM, reads files,
  runs shell commands, or accepts credentials. Scenario runs are ephemeral
  (the REST lab endpoint is the only path that records a run).
- Catalog/scenario facts are the same docs-validated data the web UI uses;
  catalog-only behaviour stays MISSING and scenario answers never leak
  before a prediction is submitted to run_scenario.
- Transport security is an explicit Host/Origin allowlist (DNS-rebinding
  protection stays on). Wildcards are rejected at startup.
"""
from __future__ import annotations

import copy
import os
from typing import Annotated, Any, Callable, Literal

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from app.engine import ATTACKS, CONTROLS, run_scenario, simulate
from app.simcore import (effective_routes_view as _effective_routes_view,
                         ping as _simcore_ping,
                         validate_topology as _validate_topology)
from app.regions import REGIONS, communication, region_availability

MAX_NODES = 100
ServiceId = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")]
Query = Annotated[str, Field(max_length=120)]


class NodeInput(BaseModel):
    """One canvas node. az 0 = global/nonregional lane, 1-3 = AZ 1-3."""

    service: ServiceId
    az: int = Field(default=0, ge=0, le=3)
    id: str | None = Field(default=None, max_length=80)
    config: dict = Field(default_factory=dict, max_length=32)
    name: str | None = Field(default=None, max_length=80)
    down: bool = False


class ControlsInput(BaseModel):
    waf: bool = False
    private_endpoint: bool = False
    private_dns_linked: bool = True
    managed_identity: bool = False
    ddos: bool = False
    backup: bool = False


READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

# Hosts this deployment is actually served on (Pi LAN + Tailscale + local dev).
# Override with MCP_ALLOWED_HOSTS / MCP_ALLOWED_ORIGINS (comma-separated);
# wildcards are refused so a typo cannot silently open the endpoint.
_DEFAULT_HOSTS = [
    "192.168.1.6", "192.168.1.6:*",
    "100.72.191.116", "100.72.191.116:*",
    "raspberry-pi-hermes", "raspberry-pi-hermes:*",
    "localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*",
]
_DEFAULT_ORIGINS = [
    "http://192.168.1.6:8030", "http://100.72.191.116:8030",
    "http://raspberry-pi-hermes:8030",
    "http://localhost:8030", "http://127.0.0.1:8030",
    "http://localhost:8000", "http://127.0.0.1:8000",
]


def _allowlist(env_name: str, default: list[str]) -> list[str]:
    raw = os.environ.get(env_name, "").strip()
    values = [v.strip() for v in raw.split(",") if v.strip()] if raw else list(default)
    if not values or any(v == "*" or v.startswith("*.") for v in values):
        raise RuntimeError(f"{env_name} must be a non-empty explicit allowlist (no wildcards)")
    return values


def transport_security() -> TransportSecuritySettings:
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=_allowlist("MCP_ALLOWED_HOSTS", _DEFAULT_HOSTS),
        allowed_origins=_allowlist("MCP_ALLOWED_ORIGINS", _DEFAULT_ORIGINS),
        validate_host=True,
        validate_origin=True,
    )


def public_scenario(scenario: dict) -> dict[str, Any]:
    """Scenario copy with the graded answer removed (predict-before-reveal)."""
    out = copy.deepcopy(scenario)
    out["decisions"] = [
        {k: v for k, v in d.items() if k not in ("correct", "outcomeOptions")}
        for d in out.get("decisions", [])
    ]
    return out


def build_mcp_server(
    *,
    catalog: list[dict],
    by_id: dict[str, dict],
    presets: list[dict],
    scenarios: dict[str, dict],
    validate_fn: Callable[[list[dict], dict], dict],
) -> MCPServer:
    """Build the MCP server over the same in-memory truth as the REST API."""
    mcp = MCPServer(
        "azure-architecture-playground",
        title="Azure Playground",
        description=(
            "Docs-validated Azure service catalog, Architecture what-if labs, and a "
            "deterministic architecture simulator. Educational model only; "
            "no real Azure resources are touched."
        ),
        instructions=(
            "Use catalog_search/catalog_get for service facts (cite source_url "
            "and checked_at; catalog-only behaviour is MISSING, never invent it). "
            "Use validate_design and simulate_design to test an architecture, "
            "and list_scenarios/get_scenario/run_scenario for predict-reveal labs. "
            "All tools are read/simulate only."
        ),
        version="0.3.0",
    )

    def _catalog_rows(query: str, depth: str, category: str, scope: str) -> list[dict]:
        rows = catalog
        if query:
            q = query.lower()
            rows = [s for s in rows
                    if q in (s["name"] + " " + s["category"] + " " + s["az700_domain"]).lower()]
        if depth:
            rows = [s for s in rows if s["depth"] == depth]
        if category:
            rows = [s for s in rows if s["category"].lower() == category.lower()]
        if scope:
            rows = [s for s in rows if s["scope"] == scope]
        return rows

    @mcp.tool(annotations=READ_ONLY)
    def playground_info() -> dict[str, Any]:
        """Counts, controls, attacks, and the safety boundary of this server."""
        return {
            "catalog": len(catalog),
            "playable": sum(1 for s in catalog if s["depth"] == "playable"),
            "catalog_only": sum(1 for s in catalog if s["depth"] != "playable"),
            "scenarios": sorted(scenarios),
            "regions": len(REGIONS),
            "presets": [p["id"] for p in presets],
            "controls": CONTROLS,
            "attacks": {k: v["label"] for k, v in ATTACKS.items()},
            "checked_at": "2026-12-22",
            "boundary": "read/simulate only; no Azure calls, no DB writes; private allowlist by default",
        }

    @mcp.tool(annotations=READ_ONLY)
    def catalog_search(
        query: Query = "",
        depth: Literal["", "playable", "catalog-only"] = "",
        category: Query = "",
        scope: Literal["", "global", "regional", "missing"] = "",
        limit: int = Field(default=25, ge=1, le=100),
    ) -> dict[str, Any]:
        """Search the docs-validated Azure catalog (name/category/domain)."""
        rows = _catalog_rows(query, depth, category, scope)
        return {"count": len(rows), "returned": min(len(rows), limit),
                "services": rows[:limit]}

    @mcp.tool(annotations=READ_ONLY)
    def catalog_get(service_id: ServiceId) -> dict[str, Any]:
        """One catalog service with purpose, AZ model, scope, and provenance."""
        svc = by_id.get(service_id)
        if svc is None:
            return {"error": "service not in catalog", "service_id": service_id,
                    "claim_status": "MISSING"}
        return svc

    @mcp.tool(annotations=READ_ONLY)
    def list_regions(
        query: Query = "",
        area: Literal["", "Americas", "Europe", "Middle East", "Africa",
                      "Asia Pacific"] = "",
        limit: int = Field(default=60, ge=1, le=100),
    ) -> dict[str, Any]:
        """World regions snapshot: AZ count, paired region, geography, flags."""
        rows = REGIONS
        if query:
            q = query.lower()
            rows = [r for r in rows if q in (
                r["id"] + " " + r["name"] + " " + r["location"] + " "
                + r["geography"]).lower()]
        if area:
            rows = [r for r in rows if r["area"] == area]
        return {"count": len(rows), "returned": min(len(rows), limit),
                "regions": rows[:limit], "checked_at": "2026-12-22"}

    @mcp.tool(name="region_availability", annotations=READ_ONLY)
    def region_availability_tool(region_id: ServiceId) -> dict[str, Any]:
        """Category-policy availability model for one region (not a guarantee)."""
        result = region_availability(region_id, catalog)
        if result is None:
            return {"error": "region not in snapshot", "region_id": region_id,
                    "claim_status": "MISSING"}
        return result

    @mcp.tool(annotations=READ_ONLY)
    def region_communication(
        primary_region_id: ServiceId, secondary_region_id: ServiceId,
    ) -> dict[str, Any]:
        """How two regions communicate: Front Door, global peering, Virtual WAN."""
        result = communication(primary_region_id, secondary_region_id)
        if result is None:
            return {"error": "region not in snapshot",
                    "primary_region_id": primary_region_id,
                    "secondary_region_id": secondary_region_id,
                    "claim_status": "MISSING"}
        return result

    @mcp.tool(annotations=READ_ONLY)
    def list_presets() -> dict[str, Any]:
        """Starter architectures (node service + AZ) for validate/simulate."""
        return {"presets": presets}

    @mcp.tool(annotations=READ_ONLY)
    def list_scenarios() -> dict[str, Any]:
        """Architecture what-if labs (answers are never included here)."""
        return {"scenarios": [
            {"id": s["id"], "title": s["title"], "question": s["question"],
             "objective": s["objective"], "weak_area": s.get("weakArea")}
            for s in scenarios.values()]}

    @mcp.tool(annotations=READ_ONLY)
    def get_scenario(scenario_id: ServiceId) -> dict[str, Any]:
        """Full lab definition with the graded answer removed."""
        scenario = scenarios.get(scenario_id)
        if scenario is None:
            return {"error": "scenario not found", "scenario_id": scenario_id,
                    "claim_status": "MISSING"}
        return public_scenario(scenario)

    @mcp.tool(annotations=READ_ONLY)
    def validate_design(
        nodes: list[NodeInput] = Field(max_length=MAX_NODES),
        controls: ControlsInput = ControlsInput(),
    ) -> dict[str, Any]:
        """Rule checks (single-AZ tiers, missing controls) over a design."""
        return validate_fn(
            [n.model_dump(exclude_none=True) for n in nodes],
            controls.model_dump(),
        )

    @mcp.tool(annotations=READ_ONLY)
    def simulate_design(
        nodes: list[NodeInput] = Field(max_length=MAX_NODES),
        controls: ControlsInput = ControlsInput(),
        down_zones: list[int] = Field(default_factory=list, max_length=3),
        mode: Literal["flow", "attack"] = "flow",
        attack: Literal["ddos", "sqli", "credential", "exfil", "ransomware"] | None = None,
        seed: int = Field(default=42, ge=0, le=1_000_000),
    ) -> dict[str, Any]:
        """Deterministic flow/attack simulation. Same inputs = same event log."""
        zones = sorted({z for z in down_zones if z in (1, 2, 3)})
        if len(zones) != len(set(down_zones)):
            return {"error": "down_zones must be a subset of [1, 2, 3]"}
        try:
            return simulate(
                {"nodes": [n.model_dump(exclude_none=True) for n in nodes],
                 "controls": controls.model_dump(),
                 "down_zones": zones, "seed": seed},
                by_id, mode, attack,
            )
        except ValueError as exc:
            return {"error": str(exc)}

    @mcp.tool(name="run_scenario", annotations=READ_ONLY)
    def run_scenario_tool(
        scenario_id: ServiceId,
        prediction: str | None = Field(default=None, max_length=200),
        controls: ControlsInput | None = None,
    ) -> dict[str, Any]:
        """Reveal a lab outcome and grade a prediction. Ephemeral: nothing is saved."""
        scenario = scenarios.get(scenario_id)
        if scenario is None:
            return {"error": "scenario not found", "scenario_id": scenario_id,
                    "claim_status": "MISSING"}
        override = controls.model_dump() if controls is not None else {}
        result = run_scenario(scenario, by_id, prediction, override)
        result["persisted"] = False
        return result

    @mcp.tool(name="diagnostics_ping", annotations=READ_ONLY)
    def diagnostics_ping_tool(
        topology: dict[str, Any],
        source: str = Field(max_length=128),
        destination: str = Field(max_length=255),
    ) -> dict[str, Any]:
        """Simcore ICMP ping over a topology dict; hop-by-hop events, read-only."""
        if len(topology.get("resources") or []) > 200 or \
                len(topology.get("connections") or []) > 400:
            return {"error": "topology too large (<=200 resources, <=400 connections)"}
        findings = _validate_topology(topology)
        if findings:
            return {"error": "invalid topology", "findings": findings}
        return _simcore_ping(topology, source, destination)

    @mcp.tool(name="diagnostics_effective_routes", annotations=READ_ONLY)
    def diagnostics_effective_routes_tool(
        topology: dict[str, Any],
        subnet_id: str = Field(max_length=128),
        destination_ip: str | None = Field(default=None, max_length=64),
    ) -> dict[str, Any]:
        """Simcore effective routes for a subnet (+ optional selection trace)."""
        if len(topology.get("resources") or []) > 200:
            return {"error": "topology too large (<=200 resources)"}
        findings = _validate_topology(topology)
        if findings:
            return {"error": "invalid topology", "findings": findings}
        try:
            return _effective_routes_view(topology, subnet_id, destination_ip)
        except ValueError as exc:
            return {"error": str(exc)}

    # --- Resources: stable, citable context (same truth as the tools) ---
    @mcp.resource("azure://catalog", mime_type="application/json",
                  description="Full docs-validated catalog with provenance per service.")
    def catalog_resource() -> dict[str, Any]:
        return {"count": len(catalog), "services": catalog}

    @mcp.resource("azure://catalog/{service_id}", mime_type="application/json",
                  description="One catalog service by id (MISSING if absent).")
    def service_resource(service_id: str) -> dict[str, Any]:
        return by_id.get(service_id) or {
            "error": "service not in catalog", "service_id": service_id,
            "claim_status": "MISSING"}

    @mcp.resource("azure://scenarios", mime_type="application/json",
                  description="Architecture what-if labs, answers removed.")
    def scenarios_resource() -> dict[str, Any]:
        return {"scenarios": [public_scenario(s) for s in scenarios.values()]}

    @mcp.resource("azure://regions", mime_type="application/json",
                  description="World regions snapshot with provenance.")
    def regions_resource() -> dict[str, Any]:
        return {"count": len(REGIONS), "regions": REGIONS,
                "checked_at": "2026-12-22"}

    @mcp.resource("azure://presets", mime_type="application/json",
                  description="Starter architectures for validate/simulate.")
    def presets_resource() -> dict[str, Any]:
        return {"presets": presets}

    # --- Prompts: guided, fact-gated workflows ---
    @mcp.prompt()
    def design_review(goal: str = "Azure networking design") -> str:
        """Review an Azure design with catalog facts and simulation evidence."""
        return (
            f"Review this Azure architecture goal: {goal}\n"
            "1. Use catalog_search to pick playable services only; cite source_url "
            "and checked_at for every service fact. Catalog-only behaviour is "
            "MISSING — say so, never invent it.\n"
            "2. Propose nodes (service + AZ 0-3) and controls, then call "
            "validate_design and simulate_design (flow, then AZ 2 down, then one "
            "attack) and quote the event-log outcome.\n"
            "3. End with one recommendation, its risks, and what would change it. "
            "This is an educational model, not a real Azure deployment."
        )

    @mcp.prompt()
    def az700_lab(scenario_id: str = "az2-down-web") -> str:
        """Run one predict-reveal architecture lab without leaking the answer early."""
        return (
            f"Run the Playground lab '{scenario_id}' as predict -> reveal -> debrief.\n"
            "1. Call get_scenario and present the question and options. Do NOT "
            "call run_scenario until the learner commits to a prediction.\n"
            "2. Then call run_scenario with that prediction, explain the "
            "event log step by step, and cite the grading source_url.\n"
            "3. Finish with the debrief quiz and a teach-back question; name the "
            "weak area if the prediction was wrong."
        )

    return mcp


def streamable_http_app(server: MCPServer) -> Any:
    """Stateless JSON Streamable HTTP app with a bounded request body."""
    return server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        max_request_body_size=256 * 1024,
        max_sessions=100,
        transport_security=transport_security(),
    )
