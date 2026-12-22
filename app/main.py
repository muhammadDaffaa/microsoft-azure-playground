"""Azure Architecture Playground Phase 1 — FastAPI + SQLite, LAN/Tailscale only.
No Azure credentials, no ARM calls. Catalog facts carry source_url + checked_at.
Blast radius: writes only its own SQLite DB (designs) under DATA_DIR.
MCP at /mcp (Streamable HTTP) is read/simulate only: no DB writes, no Azure.
"""
import json, os, sqlite3, time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from app.mcp_api import (ControlsInput, NodeInput, build_mcp_server,
                         public_scenario, streamable_http_app)
from app.engine import ATTACKS, CONTROLS, run_scenario, simulate, validate_scenario
from app.regions import REGIONS, communication, region_availability
from app.pricing import estimate as cost_estimate

BASE = Path(__file__).parent
DATA = Path(os.environ.get("DATA_DIR", BASE / "data")); DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / "playground.db"
CATALOG = json.loads((BASE / "catalog.json").read_text())
BY_ID = {s["id"]: s for s in CATALOG}
PRESETS = [
 {"id":"web-3tier","name":"Web app 3-tier (AZ-700)","nodes":[
   {"service":"front-door","az":0},{"service":"application-gateway-v2","az":1},
   {"service":"app-service","az":1},{"service":"app-service","az":2},
   {"service":"sql-database","az":2},{"service":"key-vault","az":3}]},
 {"id":"hub-spoke","name":"Hub-spoke hybrid (AZ-700)","nodes":[
   {"service":"vpn-gateway","az":1},{"service":"firewall","az":1},{"service":"firewall","az":2},
   {"service":"bastion","az":1},{"service":"virtual-network","az":2},
   {"service":"virtual-machines","az":2},{"service":"virtual-machines","az":3},
   {"service":"dns-private-resolver","az":3}]},
 {"id":"landing-zone","name":"Azure Landing Zone (hub + spoke)","nodes":[
   {"service":"ms-entra-id","az":0},{"service":"policy","az":0},
   {"service":"ms-defender-for-cloud","az":0},
   {"service":"virtual-network","az":1},{"service":"vpn-gateway","az":1},
   {"service":"firewall","az":1},{"service":"bastion","az":1},
   {"service":"virtual-network","az":2},
   {"service":"application-gateway-v2","az":2},{"service":"app-service","az":2},
   {"service":"dns-private-resolver","az":3},{"service":"private-link-service","az":3},
   {"service":"sql-database","az":3},{"service":"monitor-logs","az":1}]},
 {"id":"multi-region","name":"Multi-region active-active","nodes":[
   {"service":"front-door","az":0},{"service":"virtual-network","az":1},
   {"service":"application-gateway-v2","az":1},{"service":"app-service","az":1},
   {"service":"virtual-network","az":2},{"service":"app-service","az":2},
   {"service":"sql-database","az":2},{"service":"virtual-wan","az":3}]},
 {"id":"private-api","name":"Private API + data (AZ-700)","nodes":[
   {"service":"api-management","az":1},{"service":"container-apps","az":1},
   {"service":"container-apps","az":2},{"service":"service-bus","az":3},
   {"service":"cosmos-db","az":3},{"service":"private-link-service","az":2},
   {"service":"key-vault","az":3},{"service":"monitor-logs","az":3}]},
]
SCENARIOS = {}
for _p in sorted((BASE / "scenarios").glob("*.json")):
    _s = json.loads(_p.read_text())
    _errs = validate_scenario(_s, BY_ID)
    if _errs:
        raise RuntimeError(f"invalid scenario {_p.name}: {_errs}")
    SCENARIOS[_s["id"]] = _s

def validate_design(nodes, controls):
    """Rule checks over playable metadata only. Shared by REST + MCP."""
    findings, tiers = [], {}
    controls = controls or {}
    for n in nodes:
        svc = BY_ID.get(n.get("service"))
        if not svc:
            findings.append({"severity":"warn","msg":f"Unknown service {n.get('service')} — MISSING in catalog"})
            continue
        tiers.setdefault(svc["role"], []).append((svc, n.get("az", 0)))
    for role in ("entry","compute","data"):
        if role not in tiers: findings.append({"severity":"warn","msg":f"No {role} tier in design"})
    for role, items in tiers.items():
        azs = {az for _, az in items if az in (1,2,3)}
        zonal_only = all(svc["az_model"] == "zonal" for svc, _ in items)
        if len(azs) == 1 and zonal_only:
            findings.append({"severity":"high","msg":f"{role} tier zonal in single AZ {list(azs)[0]} — AZ failure = tier down",
                             "source":"https://learn.microsoft.com/en-us/azure/reliability/availability-zones-service-support"})
    if "data" in tiers and not controls.get("private_endpoint"):
        findings.append({"severity":"warn","msg":"Data tier without Private Endpoint control — check public network access"})
    if "compute" in tiers and not controls.get("managed_identity"):
        findings.append({"severity":"warn","msg":"Compute without Managed Identity control — secrets likely in config"})
    if "entry" in tiers and not controls.get("waf"):
        findings.append({"severity":"info","msg":"Entry tier without WAF control"})
    if "ops" not in tiers:
        findings.append({"severity":"info","msg":"No ops/monitoring tier (Monitor/Network Watcher)"})
    return {"findings": findings, "checked_at": "2026-12-22"}

mcp_server = build_mcp_server(catalog=CATALOG, by_id=BY_ID, presets=PRESETS,
                              scenarios=SCENARIOS, validate_fn=validate_design)
mcp_app = streamable_http_app(mcp_server)

@asynccontextmanager
async def lifespan(app):
    # Mounted MCP app lifespan never runs by itself; host app owns it.
    async with mcp_server.session_manager.run():
        yield

app = FastAPI(
    title="Azure Architecture Playground", version="0.3.0", lifespan=lifespan,
    description="Docs-validated Azure catalog + deterministic AZ-700 simulator. "
                "REST under /api, MCP (Streamable HTTP, read/simulate only) at /mcp. "
                "Educational model; no real Azure resources.")

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS designs(id INTEGER PRIMARY KEY,name TEXT,graph_json TEXT,created_at REAL,updated_at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS scenario_runs(id INTEGER PRIMARY KEY,scenario_id TEXT,prediction TEXT,correct INTEGER,outcome_key TEXT,weak_area TEXT,log_json TEXT,created_at REAL)")
    return c

@app.get("/health")
def health():
    return {"status":"ok","catalog":len(CATALOG),
            "playable":sum(1 for s in CATALOG if s["depth"]=="playable"),
            "scenarios":len(SCENARIOS),"regions":len(REGIONS),"engine":"dynamic-v2",
            "mcp":{"endpoint":"/mcp","transport":"streamable-http",
                   "tools":12,"mode":"read-simulate-only"},
            "checked_at":"2026-12-22"}

@app.get("/api/catalog")
def catalog(q: str = "", depth: str = "", category: str = ""):
    rows = CATALOG
    if q: rows = [s for s in rows if q.lower() in (s["name"]+" "+s["category"]+" "+s["az700_domain"]).lower()]
    if depth: rows = [s for s in rows if s["depth"] == depth]
    if category: rows = [s for s in rows if s["category"] == category]
    return {"count": len(rows), "services": rows}

@app.get("/api/catalog/{sid}")
def service(sid: str):
    if sid not in BY_ID: raise HTTPException(404, "service not in catalog (MISSING)")
    return BY_ID[sid]

@app.get("/api/presets")
def presets(): return {"presets": PRESETS}

@app.get("/api/regions")
def regions(): return {"count": len(REGIONS), "regions": REGIONS,
                       "checked_at": "2026-12-22"}

@app.get("/api/regions/{rid}/availability")
def availability(rid: str):
    r = region_availability(rid, CATALOG)
    if not r: raise HTTPException(404, "region not in snapshot (MISSING)")
    return r

@app.get("/api/regions/{a}/communication/{b}")
def region_communication(a: str, b: str):
    r = communication(a, b)
    if not r: raise HTTPException(404, "region not in snapshot (MISSING)")
    return r

class Design(BaseModel):
    name: str; graph: dict

@app.post("/api/designs")
def save_design(d: Design):
    now = time.time()
    with db() as c:
        cur = c.execute("INSERT INTO designs(name,graph_json,created_at,updated_at) VALUES(?,?,?,?)",
                        (d.name[:120], json.dumps(d.graph), now, now))
        return {"id": cur.lastrowid, "name": d.name}

@app.get("/api/designs")
def list_designs():
    with db() as c:
        return {"designs":[dict(r) for r in c.execute("SELECT id,name,created_at,updated_at FROM designs ORDER BY id DESC LIMIT 100")]}

@app.get("/api/designs/{did}")
def get_design(did: int):
    with db() as c:
        r = c.execute("SELECT * FROM designs WHERE id=?", (did,)).fetchone()
    if not r: raise HTTPException(404, "design not found")
    d = dict(r); d["graph"] = json.loads(d.pop("graph_json")); return d

class Graph(BaseModel):
    nodes: list[NodeInput] = Field(max_length=100)
    controls: ControlsInput = ControlsInput()

@app.post("/api/validate")
def validate(g: Graph):
    """Rule checks over playable metadata only. Findings cite the catalog source."""
    return validate_design([n.model_dump(exclude_none=True) for n in g.nodes],
                           g.controls.model_dump())

@app.get("/api/components")
def components():
    """Prototype component map — what each dynamic piece does."""
    return {"components":[
        {"id":"catalog","name":"Docs-validated catalog","role":"93 services, 47 playable AZ-700; catalog-only behaviour MISSING"},
        {"id":"scenario-data","name":"Scenario-as-data (JSON)","role":"What-if question, initial state, injects, predict A/B/C, facts+provenance, debrief"},
        {"id":"engine","name":"Pure simulation engine","role":"Deterministic state -> flow/attack/failure event log; same inputs = same result"},
        {"id":"canvas","name":"Region/AZ canvas","role":"Packet-Tracer style: drag devices, link tool, packet animation over the event log"},
        {"id":"controls","name":"Control toggles","role":"WAF, Private Endpoint, Private DNS link, Managed Identity, DDoS, Backup — re-run flips outcome"},
        {"id":"text-twin","name":"Event log + text twin","role":"Numbered steps from the same log; accessibility + shareable debrief"},
        {"id":"debrief","name":"Predict -> reveal -> debrief","role":"Prediction graded vs simulated outcome, quiz, teach-back, weak-area tag"},
        {"id":"persistence","name":"SQLite (Pi)","role":"Saved designs + scenario runs; LAN/Tailscale only, no Azure credentials"},
        {"id":"world","name":"World regions","role":"60 public regions, availability category model, multi-region communication paths"},
        {"id":"mcp","name":"MCP server (/mcp)","role":"Streamable HTTP tools/resources/prompts for agents; read/simulate only, Host/Origin allowlist"},
    ],"controls":CONTROLS,"attacks":{k:v["label"] for k,v in ATTACKS.items()}}

@app.get("/api/scenarios")
def scenarios():
    return {"scenarios":[{"id":s["id"],"title":s["title"],"question":s["question"],
                           "objective":s["objective"],"weak_area":s.get("weakArea")}
                          for s in SCENARIOS.values()]}

@app.get("/api/scenarios/{sid}")
def scenario(sid: str):
    if sid not in SCENARIOS: raise HTTPException(404, "scenario not found (MISSING)")
    # Never leak the correct answer before prediction.
    return public_scenario(SCENARIOS[sid])

class ScenarioRun(BaseModel):
    prediction: str | None = None; controls: dict = {}

@app.post("/api/scenarios/{sid}/run")
def scenario_run(sid: str, r: ScenarioRun):
    if sid not in SCENARIOS: raise HTTPException(404, "scenario not found (MISSING)")
    result = run_scenario(SCENARIOS[sid], BY_ID, r.prediction, r.controls)
    with db() as c:
        cur = c.execute(
            "INSERT INTO scenario_runs(scenario_id,prediction,correct,outcome_key,weak_area,log_json,created_at) VALUES(?,?,?,?,?,?,?)",
            (sid, r.prediction,
             None if not result["grading"] else int(result["grading"]["correct"]),
             result["outcome_key"],
             None if not result["grading"] else result["grading"]["weak_area"],
             json.dumps(result["log"]), time.time()))
        result["run_id"] = cur.lastrowid
    return result

@app.get("/api/runs")
def runs(limit: int = 20):
    with db() as c:
        return {"runs":[dict(r) for r in c.execute(
            "SELECT id,scenario_id,prediction,correct,outcome_key,weak_area,created_at "
            "FROM scenario_runs ORDER BY id DESC LIMIT ?", (max(1,min(limit,100)),))]}

class Simulate(BaseModel):
    nodes: list[NodeInput] = Field(max_length=100)
    controls: ControlsInput = ControlsInput()
    down_zones: list[int] = Field(default_factory=list, max_length=3)
    mode: Literal["flow", "attack"] = "flow"
    attack: Literal["ddos", "sqli", "credential", "exfil", "ransomware"] | None = None
    seed: int = Field(default=42, ge=0, le=1_000_000)

@app.post("/api/simulate")
def simulate_endpoint(r: Simulate):
    try:
        return simulate({"nodes":[n.model_dump(exclude_none=True) for n in r.nodes],
                         "controls":r.controls.model_dump(),
                         "down_zones":r.down_zones,"seed":r.seed},
                        BY_ID, r.mode, r.attack)
    except ValueError as e:
        raise HTTPException(422, str(e))

class CostRequest(BaseModel):
    nodes: list; region: str = "indonesiacentral"; currency: str = "USD"

@app.post("/api/cost")
def cost(r: CostRequest):
    """Retail Prices baseline ESTIMATE (PAYG, 730 h/mo, cache 24h, 0-token).
    Usage-metered services are MISSING/excluded, never guessed."""
    import re
    if not re.fullmatch(r"[a-z0-9]+", r.region or ""):
        raise HTTPException(422, "invalid region")
    if not re.fullmatch(r"[A-Z]{3}", r.currency or ""):
        raise HTTPException(422, "invalid currency")
    return cost_estimate(r.nodes, BY_ID, region=r.region, currency=r.currency,
                         db_path=str(DB))

@app.get("/")
def index(): return FileResponse(BASE / "static" / "index.html",
                                  headers={"Cache-Control": "no-cache"})
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
# MCP last: Mount("/") matches every path, so REST/static routes stay first.
# Endpoint is /mcp (streamable_http_path inside the mounted app).
app.mount("/", mcp_app)
