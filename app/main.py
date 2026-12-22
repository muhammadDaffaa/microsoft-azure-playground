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
app = FastAPI(title="Azure Architecture Playground")

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS designs(id INTEGER PRIMARY KEY,name TEXT,graph_json TEXT,created_at REAL,updated_at REAL)")
    return c

@app.get("/health")
def health():
    return {"status":"ok","catalog":len(CATALOG),
            "playable":sum(1 for s in CATALOG if s["depth"]=="playable"),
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

@app.get("/")
def index(): return FileResponse(BASE / "static" / "index.html")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
