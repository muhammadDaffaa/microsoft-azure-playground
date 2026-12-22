"""Azure Architecture Playground Phase 1 — FastAPI + SQLite, LAN/Tailscale only.
No Azure credentials, no ARM calls. Catalog facts carry source_url + checked_at.
Blast radius: writes only its own SQLite DB (designs) under DATA_DIR.
"""
import json, os, sqlite3, time
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from app.engine import ATTACKS, CONTROLS, run_scenario, simulate, validate_scenario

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
app = FastAPI(title="Azure Architecture Playground")

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS designs(id INTEGER PRIMARY KEY,name TEXT,graph_json TEXT,created_at REAL,updated_at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS scenario_runs(id INTEGER PRIMARY KEY,scenario_id TEXT,prediction TEXT,correct INTEGER,outcome_key TEXT,weak_area TEXT,log_json TEXT,created_at REAL)")
    return c

@app.get("/health")
def health():
    return {"status":"ok","catalog":len(CATALOG),
            "playable":sum(1 for s in CATALOG if s["depth"]=="playable"),
            "scenarios":len(SCENARIOS),"engine":"dynamic-v1",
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
    nodes: list; controls: dict = {}

@app.post("/api/validate")
def validate(g: Graph):
    """Rule checks over playable metadata only. Findings cite the catalog source."""
    findings, tiers = [], {}
    for n in g.nodes:
        s = BY_ID.get(n.get("service"))
        if not s: findings.append({"severity":"warn","msg":f"Unknown service {n.get('service')} — MISSING in catalog"}); continue
        tiers.setdefault(s["role"], []).append((s, n.get("az", 0)))
    for role in ("entry","compute","data"):
        if role not in tiers: findings.append({"severity":"warn","msg":f"No {role} tier in design"})
    for role, items in tiers.items():
        azs = {az for _, az in items if az in (1,2,3)}
        zonal_only = all(s["az_model"] == "zonal" for s, _ in items)
        if len(azs) == 1 and zonal_only:
            findings.append({"severity":"high","msg":f"{role} tier zonal in single AZ {list(azs)[0]} — AZ failure = tier down",
                             "source":"https://learn.microsoft.com/en-us/azure/reliability/availability-zones-service-support"})
    if "data" in tiers and not g.controls.get("private_endpoint"):
        findings.append({"severity":"warn","msg":"Data tier without Private Endpoint control — check public network access"})
    if "compute" in tiers and not g.controls.get("managed_identity"):
        findings.append({"severity":"warn","msg":"Compute without Managed Identity control — secrets likely in config"})
    if "entry" in tiers and not g.controls.get("waf"):
        findings.append({"severity":"info","msg":"Entry tier without WAF control"})
    if "ops" not in tiers:
        findings.append({"severity":"info","msg":"No ops/monitoring tier (Monitor/Network Watcher)"})
    return {"findings": findings, "checked_at": "2026-12-22"}

@app.get("/api/components")
def components():
    """Prototype component map — what each dynamic piece does."""
    return {"components":[
        {"id":"catalog","name":"Docs-validated catalog","role":"93 services, 47 playable AZ-700; catalog-only behaviour MISSING"},
        {"id":"scenario-data","name":"Scenario-as-data (JSON)","role":"What-if question, initial state, injects, predict A/B/C, facts+provenance, debrief"},
        {"id":"engine","name":"Pure simulation engine","role":"Deterministic state -> flow/attack/failure event log; same inputs = same result"},
        {"id":"canvas","name":"Region/AZ canvas","role":"Drag-free tap-to-move nodes across AZ 1-3 + global lane; animation is a view over the log"},
        {"id":"controls","name":"Control toggles","role":"WAF, Private Endpoint, Private DNS link, Managed Identity, DDoS, Backup — re-run flips outcome"},
        {"id":"text-twin","name":"Event log + text twin","role":"Numbered steps from the same log; accessibility + shareable debrief"},
        {"id":"debrief","name":"Predict -> reveal -> debrief","role":"Prediction graded vs simulated outcome, quiz, teach-back, weak-area tag"},
        {"id":"persistence","name":"SQLite (Pi)","role":"Saved designs + scenario runs; LAN/Tailscale only, no Azure credentials"},
    ],"controls":CONTROLS,"attacks":{k:v["label"] for k,v in ATTACKS.items()}}

@app.get("/api/scenarios")
def scenarios():
    return {"scenarios":[{"id":s["id"],"title":s["title"],"question":s["question"],
                           "objective":s["objective"],"weak_area":s.get("weakArea")}
                          for s in SCENARIOS.values()]}

@app.get("/api/scenarios/{sid}")
def scenario(sid: str):
    if sid not in SCENARIOS: raise HTTPException(404, "scenario not found (MISSING)")
    s = dict(SCENARIOS[sid])
    # Never leak the correct answer before prediction.
    s["decisions"] = [{k:v for k,v in d.items() if k not in ("correct","outcomeOptions")}
                      for d in s.get("decisions",[])]
    return s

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
    nodes: list; controls: dict = {}; down_zones: list = []
    mode: str = "flow"; attack: str | None = None; seed: int = 42

@app.post("/api/simulate")
def simulate_endpoint(r: Simulate):
    try:
        return simulate({"nodes":r.nodes,"controls":r.controls,
                         "down_zones":r.down_zones,"seed":r.seed},
                        BY_ID, r.mode, r.attack)
    except ValueError as e:
        raise HTTPException(422, str(e))

@app.get("/")
def index(): return FileResponse(BASE / "static" / "index.html")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
