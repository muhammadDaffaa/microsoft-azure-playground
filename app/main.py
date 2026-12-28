"""Azure Playground — FastAPI + SQLite.
Public VM deployment (anonymous sessions, no login) or private LAN/Tailscale,
selected by PUBLIC_SESSIONS; see README "Deployment truth".
No Azure credentials, no ARM calls. Catalog facts carry source_url + checked_at.
Blast radius: writes only its own SQLite DB (designs) under DATA_DIR.
MCP at /mcp (Streamable HTTP) is read/simulate only: no DB writes, no Azure.
"""
import hashlib, hmac, json, os, re, secrets, sqlite3, time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from app.mcp_api import (ControlsInput, NodeInput, build_mcp_server,
                         public_scenario, streamable_http_app)
from app.engine import ATTACKS, CONTROLS, run_scenario, simulate, validate_scenario
from app.regions import REGIONS, communication, region_availability
from app.pricing import estimate as cost_estimate
from app.registry import build_registry
from app.labs import get_lab, list_labs, public_lab, validate_lab
from app.simcore import (ENGINE_VERSION as _ENGINE_VERSION,
                         dns_lookup as _dns_lookup,
                         effective_routes_view as _effective_routes_view,
                         http_test as _http_test, nsg_trace as _nsg_trace,
                         ping as _ping, snapshot_hash as _snapshot_hash,
                         tcp_test as _tcp_test,
                         traceroute as _traceroute, validate_topology as _validate_topology,
                         collect_issues as _collect_issues)
from app.resource_config import (SCHEMAS as CONFIG_SCHEMAS, clean_config,
                                 config_findings, schemas_payload)
from app.connected import import_azure_snapshot
from app.governance import (build_governance, clean_relationships,
                            relationships_from_topology)

BASE = Path(__file__).parent
DATA = Path(os.environ.get("DATA_DIR", BASE / "data")); DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / "playground.db"
CATALOG = json.loads((BASE / "catalog.json").read_text())
BY_ID = {s["id"]: s for s in CATALOG}
PRESETS = [
 {"id":"web-3tier","name":"Web app 3-tier","nodes":[
   {"service":"front-door","az":0},{"service":"application-gateway-v2","az":1},
   {"service":"app-service","az":1},{"service":"app-service","az":2},
   {"service":"sql-database","az":2},{"service":"key-vault","az":3}]},
 {"id":"hub-spoke","name":"Hub-spoke hybrid","nodes":[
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
 {"id":"private-api","name":"Private API + data","nodes":[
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
        findings.append({"severity":"info","msg":"Entry tier without Azure WAF (AWAF) — set AWAF Prevention in ① Setup"})
    findings += config_findings(nodes, BY_ID)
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
    title="Azure Playground", version="0.3.0", lifespan=lifespan,
    description="Docs-validated Azure catalog + deterministic architecture simulator. "
                "REST under /api, MCP (Streamable HTTP, read/simulate only) at /mcp. "
                "Educational model; no real Azure resources.")

# Public deployment (Alex, 23 Dec 2026): no login. Each visitor gets
# an anonymous session cookie; projects/designs/runs are scoped to
# that session (owner = SHA-256 of the cookie token, raw token never
# stored), so concurrent users cannot see or overwrite each other.
# Enable with PUBLIC_SESSIONS=1 (VM compose). Private Pi deployment
# (flag off) keeps one shared workspace, including pre-existing rows.
def _public_sessions() -> bool:
    return (os.environ.get("PUBLIC_SESSIONS") == "1"
            or os.environ.get("PUBLIC_READONLY") == "1")
SESSION_COOKIE = "pg_session"
ACCOUNT_COOKIE = "pg_account"
MAX_PER_SESSION = 50

def _owner(request: Request) -> str:
    if not _public_sessions():
        return "private"
    return getattr(request.state, "owner", "anonymous")

def _owner_where(request: Request):
    """(sql_fragment, params) scoping a query to the caller."""
    if _public_sessions():
        return "owner=?", (_owner(request),)
    return "(owner='private' OR owner IS NULL)", ()

# --- Public-deployment guards (M0.5): payload bound + rate limiting. -------
# Limits (per client IP + session cookie, sliding 60 s window):
#   writes (POST/PUT/DELETE /api/*)  RATE_LIMIT_WRITE_PER_MIN   default 300
#   simulate/cost/scenario-run       RATE_LIMIT_SIMULATE_PER_MIN default 120
# Request bodies over MAX_BODY_BYTES (default 512 KiB) -> 413.
# In-memory per process: correct for the single-container deployment;
# a multi-replica deployment must move this to the edge (documented limit).
import collections as _collections
_rate_buckets = _collections.defaultdict(_collections.deque)

def _rate_limit(request: Request):
    path, method = request.url.path, request.method
    if not path.startswith("/api/"):
        return None
    if path in ("/api/simulate", "/api/cost", "/api/validate-topology") or path.startswith("/api/diagnostics/") or path.endswith("/run") \
            or (path.startswith("/api/mvp-labs/") and path.endswith("/validate")) \
            or (path.startswith("/api/simulation-runs/") and path.endswith("/replay")):
        return "simulate", int(os.environ.get("RATE_LIMIT_SIMULATE_PER_MIN", "120"))
    if path.startswith("/api/account/") and method == "POST":
        return "auth", int(os.environ.get("RATE_LIMIT_AUTH_PER_MIN", "10"))
    if method in ("POST", "PUT", "DELETE"):
        return "write", int(os.environ.get("RATE_LIMIT_WRITE_PER_MIN", "300"))
    return None

@app.middleware("http")
async def guards(request: Request, call_next):
    max_body = int(os.environ.get("MAX_BODY_BYTES", str(512 * 1024)))
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > max_body:
        return JSONResponse({"detail": f"request body over {max_body} bytes"},
                            status_code=413)
    limit = _rate_limit(request)
    if limit:
        bucket, per_min = limit
        client = request.client.host if request.client else "unknown"
        session = request.cookies.get(SESSION_COOKIE, "anon")
        # Auth attempts are limited per client IP alone: keying by the
        # session cookie too would let an attacker reset the bucket by
        # rotating cookies between passphrase/recovery-code guesses.
        key = (bucket, client) if bucket == "auth" else \
            (bucket, client, hashlib.sha256(session.encode()).hexdigest()[:16])
        now = time.time()
        window = _rate_buckets[key]
        while window and window[0] <= now - 60:
            window.popleft()
        if len(window) >= per_min:
            return JSONResponse(
                {"detail": f"rate limit: {per_min} {bucket} requests/minute"},
                status_code=429, headers={"Retry-After": "60"})
        window.append(now)
    return await call_next(request)

@app.middleware("http")
async def anonymous_session(request: Request, call_next):
    token = request.cookies.get(SESSION_COOKIE, "")
    fresh = not re.fullmatch(r"[A-Za-z0-9_-]{32,64}", token or "")
    if fresh:
        token = secrets.token_urlsafe(32)
    request.state.owner = hashlib.sha256(token.encode()).hexdigest()
    request.state.account_handle = None
    clear_account_cookie = False
    # Optional account (23 Dec 2026): a server-side account session maps
    # this browser to the workspace owner claimed at registration, so the
    # same projects are reachable from another device.  Anonymous use
    # remains the default; no account is required.
    account_token = request.cookies.get(ACCOUNT_COOKIE, "")
    if (_public_sessions() and request.url.path.startswith("/api/")
            and re.fullmatch(r"[A-Za-z0-9_-]{32,64}", account_token or "")):
        token_hash = hashlib.sha256(account_token.encode()).hexdigest()
        with db() as c:
            row = c.execute(
                "SELECT a.handle, a.owner FROM account_sessions s "
                "JOIN accounts a ON a.id=s.account_id "
                "WHERE s.token_hash=? AND s.expires_at>?",
                (token_hash, time.time())).fetchone()
        if row:
            request.state.owner = row["owner"]
            request.state.account_handle = row["handle"]
        else:
            clear_account_cookie = True
    response = await call_next(request)
    https = (request.headers.get("x-forwarded-proto") == "https"
             or request.url.scheme == "https")
    if fresh and _public_sessions():
        response.set_cookie(SESSION_COOKIE, token, max_age=180*24*3600,
                            path="/", httponly=True, samesite="lax",
                            secure=https)
    if clear_account_cookie:
        response.delete_cookie(ACCOUNT_COOKIE, path="/", httponly=True,
                               samesite="lax", secure=https)
    return response

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS designs(id INTEGER PRIMARY KEY,name TEXT,graph_json TEXT,created_at REAL,updated_at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY,name TEXT,project_json TEXT,created_at REAL,updated_at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS scenario_runs(id INTEGER PRIMARY KEY,scenario_id TEXT,prediction TEXT,correct INTEGER,outcome_key TEXT,weak_area TEXT,log_json TEXT,created_at REAL)")
    # M1.4: persisted diagnostics + lab-validation runs, session-scoped.
    c.execute("CREATE TABLE IF NOT EXISTS simulation_runs(id INTEGER PRIMARY KEY,owner TEXT,kind TEXT,lab_id TEXT,request_json TEXT,topology_json TEXT,result_json TEXT,snapshot_hash TEXT,engine_version TEXT,outcome TEXT,replay_of INTEGER,created_at REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS simulation_runs_owner_id ON simulation_runs(owner,id)")
    # Optional accounts + read-only share links.  Passphrases are scrypt
    # hashes; account/share tokens are stored only as SHA-256 hashes.
    c.execute("CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY,handle TEXT UNIQUE COLLATE NOCASE,passphrase_hash TEXT,owner TEXT UNIQUE,created_at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS account_sessions(token_hash TEXT PRIMARY KEY,account_id INTEGER,created_at REAL,expires_at REAL)")
    # Account recovery codes (28 Dec 2026): single-use, shown once at
    # registration/regeneration, stored only as SHA-256 hashes (the
    # codes themselves carry ~80 bits of entropy, like session tokens).
    c.execute("CREATE TABLE IF NOT EXISTS account_recovery_codes(account_id INTEGER,code_hash TEXT,created_at REAL,used_at REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS account_recovery_codes_account ON account_recovery_codes(account_id,used_at)")
    c.execute("CREATE TABLE IF NOT EXISTS project_shares(id INTEGER PRIMARY KEY,project_id INTEGER,owner TEXT,token_hash TEXT UNIQUE,permission TEXT,created_at REAL,expires_at REAL,revoked_at REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS project_shares_project ON project_shares(project_id,owner)")
    # Phase 8: project version history (previous version snapshotted on
    # every update/restore; owner-scoped; capped per project).
    c.execute("CREATE TABLE IF NOT EXISTS project_revisions(id INTEGER PRIMARY KEY,project_id INTEGER,owner TEXT,name TEXT,project_json TEXT,created_at REAL)")
    c.execute("CREATE INDEX IF NOT EXISTS project_revisions_project ON project_revisions(project_id,owner,id)")
    for table in ("designs", "projects", "scenario_runs"):
        cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        if "owner" not in cols:  # anonymous-session isolation migration
            try:
                c.execute(f"ALTER TABLE {table} ADD COLUMN owner TEXT")
            except sqlite3.OperationalError as e:
                if "duplicate column" not in str(e):
                    raise  # concurrent first requests can race the migration
    return c

def _check_cap(c, table, request):
    where, params = _owner_where(request)
    n = c.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()[0]
    if n >= MAX_PER_SESSION:
        raise HTTPException(409, f"Limit {MAX_PER_SESSION} saved items per "
                                 "browser session; delete one first")

# --- Simulation run persistence (M1.4) ------------------------------------
# Every successful diagnostics result and every lab validation is stored
# session-owner scoped (same owner logic as projects/designs), capped at
# the latest MAX_SIMULATION_RUNS per session. The stored result is the
# full result without run_id/replay metadata, so replay can compare a
# fresh deterministic re-execution against it exactly.
MAX_SIMULATION_RUNS = 100

def _run_outcome(kind, result):
    if kind == "lab-validation":
        return "passed" if result.get("passed") else "failed"
    # nsg-trace reports decision; effective-routes has neither -> "ok".
    return result.get("outcome") or result.get("decision") or "ok"

def _persist_run(request, kind, topology, request_fields, result,
                 lab_id=None, replay_of=None):
    snapshot = result.get("snapshot_hash") or _snapshot_hash(
        topology, {"kind": kind, **(request_fields or {})})
    engine = result.get("engine_version") or _ENGINE_VERSION
    with db() as c:
        cur = c.execute(
            "INSERT INTO simulation_runs(owner,kind,lab_id,request_json,"
            "topology_json,result_json,snapshot_hash,engine_version,"
            "outcome,replay_of,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (_owner(request), kind, lab_id, json.dumps(request_fields),
             json.dumps(topology), json.dumps(result), snapshot, engine,
             _run_outcome(kind, result), replay_of, time.time()))
        run_id = cur.lastrowid
        where, params = _owner_where(request)  # keep latest 100/session
        c.execute(f"DELETE FROM simulation_runs WHERE {where} AND id NOT IN "
                  f"(SELECT id FROM simulation_runs WHERE {where} "
                  f"ORDER BY id DESC LIMIT {MAX_SIMULATION_RUNS})",
                  (*params, *params))
    return run_id

def _run_summary(row):
    return {"id": row["id"], "kind": row["kind"], "lab_id": row["lab_id"],
            "request": json.loads(row["request_json"]),
            "snapshot_hash": row["snapshot_hash"],
            "engine_version": row["engine_version"],
            "outcome": row["outcome"], "replay_of": row["replay_of"],
            "created_at": row["created_at"]}

def _get_run(request, run_id):
    where, params = _owner_where(request)
    with db() as c:
        return c.execute(
            f"SELECT * FROM simulation_runs WHERE id=? AND {where}",
            (run_id, *params)).fetchone()

@app.get("/health")
def health():
    return {"status":"ok","catalog":len(CATALOG),
            "playable":sum(1 for s in CATALOG if s["depth"]=="playable"),
            "scenarios":len(SCENARIOS),"regions":len(REGIONS),"engine":_ENGINE_VERSION,
            "config_schemas":len(CONFIG_SCHEMAS),
            "mcp":{"endpoint":"/mcp","transport":"streamable-http",
                   "tools":14,"mode":"read-simulate-only"},
            "checked_at":"2026-12-28"}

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

@app.get("/api/registry")
def registry():
    """Resource type registry: capabilities/ports/schemas at honest status."""
    return build_registry(CATALOG, CONFIG_SCHEMAS)

@app.get("/api/config-schemas")
def config_schemas():
    """Per-resource settings (network/App Service/data/...) for the inspector."""
    return schemas_payload(CATALOG)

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
def save_design(d: Design, request: Request):
    now = time.time()
    with db() as c:
        _check_cap(c, "designs", request)
        cur = c.execute("INSERT INTO designs(name,graph_json,created_at,updated_at,owner) VALUES(?,?,?,?,?)",
                        (d.name[:120], json.dumps(d.graph), now, now, _owner(request)))
        return {"id": cur.lastrowid, "name": d.name}

@app.get("/api/designs")
def list_designs(request: Request):
    where, params = _owner_where(request)
    with db() as c:
        return {"designs":[dict(r) for r in c.execute(
            f"SELECT id,name,created_at,updated_at FROM designs WHERE {where} ORDER BY id DESC LIMIT 100", params)]}

@app.get("/api/designs/{did}")
def get_design(did: int, request: Request):
    where, params = _owner_where(request)
    with db() as c:
        r = c.execute(f"SELECT * FROM designs WHERE id=? AND {where}", (did, *params)).fetchone()
    if not r: raise HTTPException(404, "design not found")
    d = dict(r); d.pop("owner", None); d["graph"] = json.loads(d.pop("graph_json")); return d

# --- User simulation projects: design + edges + controls + regions + sim setup.
# Stored only in this app's SQLite. Nodes must be playable catalog services so a
# saved project always simulates; catalog-only behaviour stays MISSING.
REGION_IDS = {r["id"] for r in REGIONS}
# Real-world hierarchy: Management Group -> Subscription -> Resource Group ->
# resource. Educational model only; names/IDs are the user's, never real Azure.
DEFAULT_HIERARCHY = {
 "management_groups":[
  {"id":"mg-root","name":"Tenant Root Group","parent_id":None},
  {"id":"mg-platform","name":"Platform","parent_id":"mg-root"},
  {"id":"mg-landing-zones","name":"Landing Zones","parent_id":"mg-root"}],
 "subscriptions":[
  {"id":"sub-platform","name":"Platform","management_group_id":"mg-platform"},
  {"id":"sub-production","name":"Production","management_group_id":"mg-landing-zones"}],
 "resource_groups":[
  {"id":"rg-hub-network","name":"rg-hub-network","subscription_id":"sub-platform","region_id":"indonesiacentral"},
  {"id":"rg-app-prod","name":"rg-app-prod","subscription_id":"sub-production","region_id":"indonesiacentral"},
  {"id":"rg-data-prod","name":"rg-data-prod","subscription_id":"sub-production","region_id":"indonesiacentral"}]}
ROLE_RG = {"entry":"rg-hub-network","network":"rg-hub-network","security":"rg-hub-network",
           "ops":"rg-hub-network","compute":"rg-app-prod","messaging":"rg-app-prod",
           "data":"rg-data-prod","catalog":"rg-app-prod"}

def clean_hierarchy(h, default_region: str = "indonesiacentral") -> dict:
    h = DEFAULT_HIERARCHY if h is None else h
    if not isinstance(h, dict): raise HTTPException(422, "hierarchy must be an object")
    def rows(key, limit):
        out, ids = [], set()
        for r in h.get(key) or []:
            if not isinstance(r, dict): raise HTTPException(422, f"{key} entries must be objects")
            rid, name = str(r.get("id") or "").strip(), str(r.get("name") or "").strip()
            if not rid or len(rid) > 64 or not name or len(name) > 90:
                raise HTTPException(422, f"{key} needs id (<=64) and name (<=90)")
            if rid in ids: raise HTTPException(422, f"duplicate {key} id {rid}")
            ids.add(rid); out.append((rid, name, r))
        if len(out) > limit: raise HTTPException(422, f"too many {key} (max {limit})")
        return out, ids
    mg_rows, mg_ids = rows("management_groups", 20)
    mgs = []
    for rid, name, r in mg_rows:
        parent = r.get("parent_id") or None
        if parent is not None and str(parent) not in mg_ids:
            raise HTTPException(422, f"management group {rid} parent MISSING")
        mgs.append({"id": rid, "name": name, "parent_id": str(parent) if parent else None})
    parent_of = {m["id"]: m["parent_id"] for m in mgs}
    for m in mgs:  # cycle check
        seen, cur = set(), m["id"]
        while cur:
            if cur in seen: raise HTTPException(422, "management group cycle")
            seen.add(cur); cur = parent_of.get(cur)
    sub_rows, _ = rows("subscriptions", 20)
    subs = []
    for rid, name, r in sub_rows:
        if str(r.get("management_group_id") or "") not in mg_ids:
            raise HTTPException(422, f"subscription {rid} management group MISSING")
        subs.append({"id": rid, "name": name,
                     "management_group_id": str(r["management_group_id"])})
    rg_rows, _ = rows("resource_groups", 50)
    sub_ids = {s["id"] for s in subs}; rgs = []
    for rid, name, r in rg_rows:
        if str(r.get("subscription_id") or "") not in sub_ids:
            raise HTTPException(422, f"resource group {rid} subscription MISSING")
        region = str(r.get("region_id") or default_region)
        if region not in REGION_IDS:
            raise HTTPException(422, f"resource group {rid} region MISSING in snapshot")
        rgs.append({"id": rid, "name": name, "subscription_id": str(r["subscription_id"]),
                    "region_id": region})
    if not rgs: raise HTTPException(422, "hierarchy needs at least one resource group")
    return {"management_groups": mgs, "subscriptions": subs, "resource_groups": rgs}

AWAF_MODES = ("Prevention", "Detection", "Off")

def default_setup(hierarchy: dict, controls: dict | None = None) -> dict:
    """Landing Zone setup target: MG -> Subscription -> RG (+ AWAF mode).

    Prefers the workload chain (rg-app-prod) so new resources land in the
    landing-zone RG by default; falls back to the first RG chain.
    """
    rgs = hierarchy["resource_groups"]
    rg = next((r for r in rgs if r["id"] == "rg-app-prod"), rgs[0])
    sub = next(x for x in hierarchy["subscriptions"] if x["id"] == rg["subscription_id"])
    return {"management_group_id": sub["management_group_id"],
            "subscription_id": sub["id"], "resource_group_id": rg["id"],
            "awaf_mode": "Prevention" if (controls or {}).get("waf", True) else "Off"}

def clean_setup(setup, hierarchy: dict, controls: dict) -> dict:
    """Validate the ① Setup target chain; broken chain = 422, never guessed."""
    if setup is None:
        return default_setup(hierarchy, controls)
    if not isinstance(setup, dict):
        raise HTTPException(422, "setup must be an object")
    mg_id = str(setup.get("management_group_id") or "")
    sub_id = str(setup.get("subscription_id") or "")
    rg_id = str(setup.get("resource_group_id") or "")
    awaf = str(setup.get("awaf_mode") or "Prevention")
    if awaf not in AWAF_MODES:
        raise HTTPException(422, f"awaf_mode must be one of {AWAF_MODES}")
    sub = next((x for x in hierarchy["subscriptions"] if x["id"] == sub_id), None)
    rg = next((x for x in hierarchy["resource_groups"] if x["id"] == rg_id), None)
    if mg_id not in {m["id"] for m in hierarchy["management_groups"]}:
        raise HTTPException(422, "setup management group MISSING in hierarchy")
    if sub is None or sub["management_group_id"] != mg_id:
        raise HTTPException(422, "setup subscription is not under the setup management group")
    if rg is None or rg["subscription_id"] != sub_id:
        raise HTTPException(422, "setup resource group is not under the setup subscription")
    return {"management_group_id": mg_id, "subscription_id": sub_id,
            "resource_group_id": rg_id, "awaf_mode": awaf}

PROJECT_SCHEMA_VERSION = 3  # frontend current; v4 opt-in (governance+relationships)
MAX_PROJECT_SCHEMA_VERSION = 4
LEGACY_SCHEMA_VERSION = 2   # legacy payloads keep storing/reading as v2
# Topology (v3) resource types: every type in the registry — MVP dotted
# types (azure.virtualNetwork, azure.subnet, hybrid.host, core.internet...)
# plus catalog types (azure.catalog.<service-id>). Unknown type = 422.
REGISTRY_TYPES = {t["type"] for t in build_registry(CATALOG, CONFIG_SCHEMAS)["types"]}
MAX_TOPOLOGY_RESOURCES = 200
MAX_TOPOLOGY_CONNECTIONS = 400

class Project(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    schema_version: int | None = None
    nodes: list[dict] = Field(default_factory=list, max_length=100)
    edges: list[list] = Field(default_factory=list, max_length=400)
    connections: list[dict] = Field(default_factory=list, max_length=400)
    # Schema v3: nested topology + canvas layout (additive; legacy fields
    # above stay empty for v3 so the old UI does not crash).
    topology: dict | None = None
    layout: dict | None = None
    controls: dict = {}
    region_a: str = "indonesiacentral"; region_b: str = "southeastasia"
    down_zones: list[int] = Field(default_factory=list, max_length=3)
    attack: str | None = None
    hierarchy: dict | None = None
    setup: dict | None = None
    governance: dict | None = None       # schema v4 scope objects
    relationships: list[dict] | None = None  # schema v4 typed relationships
    # Optimistic concurrency (M2): the updated_at the client last saw.
    # Transport-only — clean_project never stores it in the document.
    expected_updated_at: float | None = None

def _endpoint_id(ref) -> str:
    """Topology connection endpoint: "resource-id" (simcore shape) or the
    legacy {"resource": "resource-id"} object; normalized to the string."""
    if isinstance(ref, dict):
        ref = ref.get("resource")
    return str(ref) if ref is not None else ""

def clean_topology(topology, layout) -> tuple[dict, dict]:
    """Validate schema-v3 topology/layout; returns normalized copies.

    Resources keep their full dict (id/type/parent_id/config + any extra
    UI fields) so export -> re-import round-trips losslessly; only config
    defaults and connection endpoints are normalized.
    """
    if not isinstance(topology, dict):
        raise HTTPException(422, "schema_version 3 requires a topology object")
    resources = topology.get("resources")
    connections = topology.get("connections") or []
    if not isinstance(resources, list):
        raise HTTPException(422, "topology.resources must be a list")
    if not isinstance(connections, list):
        raise HTTPException(422, "topology.connections must be a list")
    if len(resources) > MAX_TOPOLOGY_RESOURCES:
        raise HTTPException(422, f"too many topology resources "
                                 f"(max {MAX_TOPOLOGY_RESOURCES})")
    if len(connections) > MAX_TOPOLOGY_CONNECTIONS:
        raise HTTPException(422, f"too many topology connections "
                                 f"(max {MAX_TOPOLOGY_CONNECTIONS})")
    clean_resources, ids = [], set()
    for r in resources:
        if not isinstance(r, dict):
            raise HTTPException(422, "topology resources must be objects")
        rid = str(r.get("id") or "").strip()
        if not rid or len(rid) > 128:
            raise HTTPException(422, "topology resource needs id (1-128 chars)")
        if rid in ids:
            raise HTTPException(422, f"duplicate topology resource id {rid}")
        ids.add(rid)
        if r.get("type") not in REGISTRY_TYPES:
            raise HTTPException(422, f"unknown topology resource type "
                                     f"{r.get('type')!r} (not in registry)")
        if not isinstance(r.get("config") or {}, dict):
            raise HTTPException(422, f"resource {rid} config must be an object")
        parent = r.get("parent_id")
        if parent is not None and (not isinstance(parent, str) or not parent.strip()):
            raise HTTPException(422, f"resource {rid} parent_id must be a "
                                     "resource id or null")
        clean = dict(r)
        clean["id"] = rid
        clean["parent_id"] = parent.strip() if isinstance(parent, str) else None
        clean["config"] = r.get("config") or {}
        clean_resources.append(clean)
    parent_of = {r["id"]: r["parent_id"] for r in clean_resources}
    for r in clean_resources:
        if r["parent_id"] is not None and r["parent_id"] not in ids:
            raise HTTPException(422, f"resource {r['id']} parent "
                                     f"{r['parent_id']!r} MISSING in topology")
        seen, cur = set(), r["id"]  # parent cycle check
        while cur:
            if cur in seen:
                raise HTTPException(422, "topology parent cycle")
            seen.add(cur); cur = parent_of.get(cur)
    clean_connections, conn_ids = [], set()
    for i, c in enumerate(connections):
        if not isinstance(c, dict):
            raise HTTPException(422, "topology connections must be objects")
        cid = str(c.get("id") or f"conn-{i+1}").strip()
        if not cid or len(cid) > 128:
            raise HTTPException(422, "topology connection id must be 1-128 chars")
        if cid in conn_ids:
            raise HTTPException(422, f"duplicate topology connection id {cid}")
        conn_ids.add(cid)
        if not isinstance(c.get("type"), str) or not c["type"].strip() \
                or len(c["type"]) > 128:
            raise HTTPException(422, f"connection {cid} needs a type")
        if not isinstance(c.get("config") or {}, dict):
            raise HTTPException(422, f"connection {cid} config must be an object")
        ends = {}
        for end in ("from", "to"):
            ref = _endpoint_id(c.get(end))
            if ref not in ids:
                raise HTTPException(422, f"connection {cid} {end} resource "
                                         f"{ref!r} MISSING in topology")
            ends[end] = ref
        if ends["from"] == ends["to"]:
            raise HTTPException(422, f"connection {cid} connects a resource "
                                     "to itself")
        clean_connections.append({**c, "id": cid, "type": c["type"].strip(),
                                  "from": ends["from"], "to": ends["to"],
                                  "config": c.get("config") or {}})
    clean_layout = {}
    if layout is not None:
        if not isinstance(layout, dict):
            raise HTTPException(422, "layout must be an object of "
                                     "resource_id -> {x, y}")
        for rid, pos in layout.items():
            if str(rid) not in ids:
                raise HTTPException(422, f"layout resource {rid!r} MISSING "
                                         "in topology")
            if not isinstance(pos, dict) or any(
                    not isinstance(pos.get(k), (int, float))
                    or isinstance(pos.get(k), bool) for k in ("x", "y")):
                raise HTTPException(422, f"layout {rid} must be {{x, y}} numbers")
            clean_layout[str(rid)] = dict(pos)
    return ({"resources": clean_resources, "connections": clean_connections},
            clean_layout)

def clean_project(p: Project) -> dict:
    if p.schema_version is not None and not 1 <= p.schema_version <= MAX_PROJECT_SCHEMA_VERSION:
        raise HTTPException(422, f"unsupported project schema_version "
                                 f"{p.schema_version} (supported: 1-{MAX_PROJECT_SCHEMA_VERSION})")
    if p.region_a not in REGION_IDS or p.region_b not in REGION_IDS:
        raise HTTPException(422, "unknown region (MISSING in snapshot)")
    if p.attack is not None and p.attack not in ATTACKS:
        raise HTTPException(422, "unknown attack")
    hierarchy = clean_hierarchy(p.hierarchy, p.region_a)
    if p.schema_version in (3, 4) or p.topology is not None:
        # Schema v3 (topology + layout); v4 adds governance + typed
        # relationships additively. Legacy version + topology = ambiguous.
        if p.schema_version not in (None, 3, 4):
            raise HTTPException(422, "topology requires schema_version 3 or 4")
        if p.nodes or p.edges or p.connections:
            raise HTTPException(422, "schema_version 3/4 uses topology; legacy "
                                     "nodes/edges/connections must be empty")
        topology, layout = clean_topology(p.topology, p.layout)
        controls = {k: bool(v) for k, v in p.controls.items() if k in CONTROLS}
        setup = clean_setup(p.setup, hierarchy, controls)
        controls["waf"] = setup["awaf_mode"] == "Prevention"
        version = 4 if p.schema_version == 4 else PROJECT_SCHEMA_VERSION
        extra = {}
        if version == 4:
            try:
                extra["governance"] = build_governance(hierarchy, p.governance)
                extra["relationships"] = clean_relationships(
                    p.relationships,
                    {r["id"] for r in topology["resources"]}) \
                    or relationships_from_topology(topology)
            except ValueError as e:
                raise HTTPException(422, str(e))
        return {"name": p.name.strip(), "schema_version": version, **extra,
                "topology": topology, "layout": layout,
                # Legacy fields stay present-but-empty so the old UI and
                # export/import of the GET payload keep working.
                "nodes": [], "edges": [], "connections": [], "findings": [],
                "controls": controls, "setup": setup,
                "region_a": p.region_a, "region_b": p.region_b,
                "down_zones": sorted({z for z in p.down_zones if z in (1, 2, 3)}),
                "attack": p.attack, "hierarchy": hierarchy}
    if p.layout:
        raise HTTPException(422, "layout requires schema_version 3 topology")
    rg_ids = {r["id"] for r in hierarchy["resource_groups"]}
    nodes, ids = [], set()
    for i, n in enumerate(p.nodes):
        svc = BY_ID.get(n.get("service"))
        if not svc: raise HTTPException(422, f"unknown service {n.get('service')}")
        if svc["depth"] != "playable":
            raise HTTPException(422, f"{svc['name']} is catalog-only — behaviour MISSING, cannot simulate")
        az = n.get("az", 1)
        if az not in (0, 1, 2, 3): raise HTTPException(422, "az must be 0-3")
        nid = str(n.get("id") or f"n{i+1}")
        if nid in ids: raise HTTPException(422, f"duplicate node id {nid}")
        ids.add(nid)
        rname = str(n.get("name") or svc["name"]).strip()
        if not rname or len(rname) > 80:
            raise HTTPException(422, "resource name must be 1-80 chars")
        rg = str(n.get("resource_group_id") or ROLE_RG.get(svc["role"], ""))
        if rg not in rg_ids: rg = hierarchy["resource_groups"][0]["id"]
        if n.get("resource_group_id") and str(n["resource_group_id"]) not in rg_ids:
            raise HTTPException(422, f"resource group {n['resource_group_id']} MISSING in hierarchy")
        try:
            cfg = clean_config(svc["id"], n.get("config") or {})
        except ValueError as e:
            raise HTTPException(422, f"{svc['name']} config: {e}")
        node = {"id": nid, "service": svc["id"], "az": az,
                "name": rname, "resource_group_id": rg, "config": cfg,
                "down": bool(n.get("down"))}
        for k in ("x", "y"):
            if isinstance(n.get(k), (int, float)): node[k] = max(0.0, min(100.0, float(n[k])))
        nodes.append(node)
    edges = []
    for e in p.edges:
        if len(e) != 2 or str(e[0]) not in ids or str(e[1]) not in ids or str(e[0]) == str(e[1]):
            raise HTTPException(422, "edge must connect two project nodes")
        edges.append([str(e[0]), str(e[1])])
    # Typed connections (schema v2). Legacy edges upgrade to visual links:
    # explicitly non-semantic, never reinterpreted as connectivity.
    connections, findings = [], []
    for i, c in enumerate(p.connections):
        if not isinstance(c, dict) or c.get("kind") not in (
                "containment", "association", "connectivity", "visual"):
            raise HTTPException(422, "connection kind must be containment|"
                                     "association|connectivity|visual")
        for end in ("from", "to"):
            ref = (c.get(end) or {}).get("resource") if isinstance(c.get(end), dict) \
                else c.get(end)
            if str(ref) not in ids:
                raise HTTPException(422, f"connection {end} resource {ref!r} "
                                         "MISSING in project nodes")
        connections.append({"id": str(c.get("id") or f"conn-{i+1}"),
                            "kind": c["kind"], "type": str(c.get("type") or "visual-link"),
                            "from": c["from"], "to": c["to"],
                            "config": c.get("config") or {}})
    if edges and not connections:
        connections = [{"id": f"legacy-{i+1}", "kind": "visual",
                        "type": "visual-link",
                        "from": {"resource": a}, "to": {"resource": b}, "config": {}}
                       for i, (a, b) in enumerate(edges)]
        findings.append({"severity": "info", "code": "legacy-edges-visual",
                         "msg": "legacy link(s) upgraded to visual connections — "
                                "no network semantics; re-wire as typed "
                                "connections to simulate"})
    controls = {k: bool(v) for k, v in p.controls.items() if k in CONTROLS}
    setup = clean_setup(p.setup, hierarchy, controls)
    controls["waf"] = setup["awaf_mode"] == "Prevention"  # AWAF setup is authoritative
    return {"name": p.name.strip(), "schema_version": LEGACY_SCHEMA_VERSION,
            "nodes": nodes, "edges": edges, "connections": connections,
            "findings": findings,
            "controls": controls, "setup": setup,
            "region_a": p.region_a, "region_b": p.region_b,
            "down_zones": sorted({z for z in p.down_zones if z in (1, 2, 3)}),
            "attack": p.attack, "hierarchy": hierarchy}

@app.post("/api/projects", status_code=201)
def create_project(p: Project, request: Request):
    proj, now = clean_project(p), time.time()
    with db() as c:
        _check_cap(c, "projects", request)
        cur = c.execute("INSERT INTO projects(name,project_json,created_at,updated_at,owner) VALUES(?,?,?,?,?)",
                        (proj["name"], json.dumps(proj), now, now, _owner(request)))
        return {"id": cur.lastrowid, **proj, "updated_at": now}

@app.get("/api/projects")
def list_projects(request: Request):
    where, params = _owner_where(request)
    with db() as c:
        return {"projects": [dict(r) for r in c.execute(
            f"SELECT id,name,created_at,updated_at FROM projects WHERE {where} ORDER BY updated_at DESC LIMIT 100", params)]}

@app.get("/api/projects/{pid}")
def get_project(pid: int, request: Request):
    where, params = _owner_where(request)
    with db() as c:
        r = c.execute(f"SELECT * FROM projects WHERE id=? AND {where}", (pid, *params)).fetchone()
    if not r: raise HTTPException(404, "project not found")
    proj = json.loads(r["project_json"])
    proj.setdefault("hierarchy", DEFAULT_HIERARCHY)  # pre-hierarchy projects
    for rg in proj["hierarchy"].get("resource_groups", []):  # pre-RG-region projects
        rg.setdefault("region_id", proj.get("region_a", "indonesiacentral"))
    if "setup" not in proj:  # pre-setup projects
        proj["setup"] = default_setup(proj["hierarchy"], proj.get("controls"))
    version = proj.get("schema_version") or 1
    if version >= PROJECT_SCHEMA_VERSION:
        # v3: returned intact (topology/layout untouched) so the GET payload
        # is exactly what export/import re-POSTs. Only fill absent defaults.
        proj.setdefault("topology", {"resources": [], "connections": []})
        proj.setdefault("layout", {})
        for key in ("nodes", "edges", "connections", "findings"):
            proj.setdefault(key, [])
    elif version < LEGACY_SCHEMA_VERSION:
        # v1 legacy document: upgrade in the response to v2 (stored copy
        # upgrades on next save). Edges become visual links with a finding.
        # v2 documents are returned as stored — never relabelled v3.
        proj["connections"] = proj.get("connections") or [
            {"id": f"legacy-{i+1}", "kind": "visual", "type": "visual-link",
             "from": {"resource": a}, "to": {"resource": b}, "config": {}}
            for i, (a, b) in enumerate(proj.get("edges") or [])]
        proj.setdefault("findings", []).append(
            {"severity": "info", "code": "legacy-edges-visual",
             "msg": "legacy project upgraded to schema v2 on read; links are "
                    "visual only, no network semantics"})
        proj["schema_version"] = LEGACY_SCHEMA_VERSION
    return {"id": r["id"], **proj,
            "created_at": r["created_at"], "updated_at": r["updated_at"]}

REVISION_CAP = 20

def _snapshot_revision(c, pid, request):
    """Snapshot the current stored version before it is replaced."""
    where, params = _owner_where(request)
    r = c.execute(f"SELECT name,project_json FROM projects WHERE id=? AND {where}",
                  (pid, *params)).fetchone()
    if not r: raise HTTPException(404, "project not found")
    c.execute("INSERT INTO project_revisions(project_id,owner,name,project_json,created_at) VALUES(?,?,?,?,?)",
              (pid, _owner(request), r["name"], r["project_json"], time.time()))
    c.execute("""DELETE FROM project_revisions WHERE project_id=? AND owner=?
                 AND id NOT IN (SELECT id FROM project_revisions
                                WHERE project_id=? AND owner=?
                                ORDER BY id DESC LIMIT ?)""",
              (pid, _owner(request), pid, _owner(request), REVISION_CAP))

def _expected_updated_at(p: Project, request: Request) -> float | None:
    """Client revision token: body field wins, else If-Match header.
    Missing/invalid = legacy client (allowed; frontend always sends)."""
    if p.expected_updated_at is not None:
        return p.expected_updated_at
    raw = (request.headers.get("if-match") or "").strip().strip('"')
    try:
        return float(raw) if raw else None
    except ValueError:
        return None

def _conflict(pid: int, row) -> HTTPException:
    return HTTPException(409, {
        "code": "save-conflict",
        "message": "This project changed since you opened it. "
                   "Reload the latest version or save your work as a copy.",
        "project_id": pid,
        "current_name": row["name"],
        "current_updated_at": row["updated_at"],
    })

@app.put("/api/projects/{pid}")
def update_project(pid: int, p: Project, request: Request):
    proj = clean_project(p)
    expected = _expected_updated_at(p, request)
    where, params = _owner_where(request)
    now = time.time()
    with db() as c:
        row = c.execute(f"SELECT name,updated_at FROM projects WHERE id=? AND {where}",
                        (pid, *params)).fetchone()
        if not row: raise HTTPException(404, "project not found")
        if expected is not None and abs(row["updated_at"] - expected) > 1e-9:
            raise _conflict(pid, row)  # stale: no snapshot, no overwrite
        _snapshot_revision(c, pid, request)
        if expected is not None:
            cur = c.execute(
                f"UPDATE projects SET name=?,project_json=?,updated_at=? "
                f"WHERE id=? AND {where} AND updated_at=?",
                (proj["name"], json.dumps(proj), now, pid, *params, row["updated_at"]))
            if not cur.rowcount:  # raced between check and update
                fresh = c.execute(f"SELECT name,updated_at FROM projects WHERE id=? AND {where}",
                                  (pid, *params)).fetchone()
                if not fresh: raise HTTPException(404, "project not found")
                raise _conflict(pid, fresh)
        else:
            cur = c.execute(f"UPDATE projects SET name=?,project_json=?,updated_at=? WHERE id=? AND {where}",
                            (proj["name"], json.dumps(proj), now, pid, *params))
            if not cur.rowcount: raise HTTPException(404, "project not found")
    return {"id": pid, **proj, "updated_at": now}

@app.get("/api/projects/{pid}/revisions")
def list_revisions(pid: int, request: Request):
    where, params = _owner_where(request)
    with db() as c:
        if not c.execute(f"SELECT id FROM projects WHERE id=? AND {where}",
                         (pid, *params)).fetchone():
            raise HTTPException(404, "project not found")
        rows = c.execute(
            "SELECT id,name,created_at,project_json FROM project_revisions "
            "WHERE project_id=? AND owner=? ORDER BY id DESC LIMIT ?",
            (pid, _owner(request), REVISION_CAP)).fetchall()
    revisions = []
    for r in rows:
        try:
            doc = json.loads(r["project_json"])
            resources = (doc.get("topology") or {}).get("resources")
            if not isinstance(resources, list):
                resources = doc.get("nodes") or []
            count = len(resources) if isinstance(resources, list) else 0
        except (ValueError, AttributeError):
            count = 0
        revisions.append({"id": r["id"], "name": r["name"],
                          "created_at": r["created_at"],
                          "resource_count": count})
    return {"revisions": revisions, "count": len(revisions)}

@app.post("/api/projects/{pid}/revisions/{rid}/restore")
def restore_revision(pid: int, rid: int, request: Request):
    where, params = _owner_where(request)
    with db() as c:
        rev = c.execute(
            "SELECT name,project_json FROM project_revisions "
            "WHERE id=? AND project_id=? AND owner=?",
            (rid, pid, _owner(request))).fetchone()
        if not rev: raise HTTPException(404, "revision not found")
        _snapshot_revision(c, pid, request)  # restore is itself undoable
        now = time.time()
        cur = c.execute(f"UPDATE projects SET name=?,project_json=?,updated_at=? WHERE id=? AND {where}",
                        (rev["name"], rev["project_json"], now, pid, *params))
        if not cur.rowcount: raise HTTPException(404, "project not found")
    # updated_at is the client's new save-conflict token after restore.
    return {"id": pid, "restored_revision": rid, "name": rev["name"],
            "updated_at": now}

@app.post("/api/projects/{pid}/duplicate", status_code=201)
def duplicate_project(pid: int, request: Request):
    src = get_project(pid, request); now = time.time()
    proj = {k: src[k] for k in ("schema_version","nodes","edges","connections",
            "topology","layout",
            "findings","controls","region_a","region_b","down_zones","attack",
            "hierarchy","setup","governance","relationships") if k in src}
    proj["name"] = (src["name"] + " copy")[:120]
    with db() as c:
        _check_cap(c, "projects", request)
        cur = c.execute("INSERT INTO projects(name,project_json,created_at,updated_at,owner) VALUES(?,?,?,?,?)",
                        (proj["name"], json.dumps(proj), now, now, _owner(request)))
        return {"id": cur.lastrowid, **proj}

@app.delete("/api/projects/{pid}")
def delete_project(pid: int, request: Request):
    where, params = _owner_where(request)
    with db() as c:
        cur = c.execute(f"DELETE FROM projects WHERE id=? AND {where}", (pid, *params))
        if not cur.rowcount: raise HTTPException(404, "project not found")
        c.execute("DELETE FROM project_revisions WHERE project_id=? AND owner=?",
                  (pid, _owner(request)))
    return {"deleted": pid}

# --- Optional accounts, read-only sharing, connected snapshot import -----
class AccountCredentials(BaseModel):
    handle: str = Field(max_length=32)
    passphrase: str = Field(max_length=128)

class RecoverRequest(BaseModel):
    handle: str = Field(max_length=32)
    recovery_code: str = Field(max_length=64)
    new_passphrase: str = Field(max_length=128)

class RegenerateRecoveryRequest(BaseModel):
    passphrase: str = Field(max_length=128)

class ShareRequest(BaseModel):
    expires_days: int = Field(default=30, ge=1, le=90)

class ConnectedImport(BaseModel):
    snapshot: Any

def _clean_handle(handle: str) -> str:
    handle = handle.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,31}", handle):
        raise HTTPException(422, "handle must be 3-32 chars: letters, digits, _ or -")
    return handle

def _check_passphrase(passphrase: str):
    if not 12 <= len(passphrase) <= 128:
        raise HTTPException(422, "passphrase must be 12-128 characters")

def _hash_passphrase(passphrase: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(passphrase.encode(), salt=salt, n=16384, r=8, p=1,
                            dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"

def _verify_passphrase(passphrase: str, stored: str) -> bool:
    try:
        _, n, r, p, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.scrypt(passphrase.encode(),
                                salt=bytes.fromhex(salt_hex),
                                n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)

RECOVERY_CODE_COUNT = 8
# Unambiguous alphabet (no 0/O/1/I/L): 16 chars x log2(31) ~= 79 bits.
_RECOVERY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

def _new_recovery_codes() -> list[str]:
    codes = set()
    while len(codes) < RECOVERY_CODE_COUNT:
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(16))
        codes.add("-".join(raw[i:i + 4] for i in range(0, 16, 4)))
    return sorted(codes)

def _recovery_code_hash(code: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9]", "", code or "").upper()
    return hashlib.sha256(normalized.encode()).hexdigest()

def _store_recovery_codes(c, account_id: int) -> list[str]:
    """Replace the account's codes with a fresh set; return them once."""
    codes = _new_recovery_codes()
    c.execute("DELETE FROM account_recovery_codes WHERE account_id=?",
              (account_id,))
    now = time.time()
    c.executemany(
        "INSERT INTO account_recovery_codes(account_id,code_hash,created_at,used_at) VALUES(?,?,?,NULL)",
        [(account_id, _recovery_code_hash(code), now) for code in codes])
    return codes

def _account_response(request: Request, handle: str, account_id: int,
                      status_code: int = 200, recovery_codes=None):
    token = secrets.token_urlsafe(32)
    now = time.time()
    with db() as c:
        c.execute("INSERT INTO account_sessions(token_hash,account_id,created_at,expires_at) VALUES(?,?,?,?)",
                  (hashlib.sha256(token.encode()).hexdigest(), account_id,
                   now, now + 30 * 24 * 3600))
    body = {"handle": handle, "authenticated": True}
    if recovery_codes is not None:
        body["recovery_codes"] = recovery_codes
    response = JSONResponse(body, status_code=status_code)
    https = (request.headers.get("x-forwarded-proto") == "https"
             or request.url.scheme == "https")
    response.set_cookie(ACCOUNT_COOKIE, token, max_age=30*24*3600, path="/",
                        httponly=True, samesite="lax", secure=https)
    return response

@app.post("/api/account/register", status_code=201)
def register_account(body: AccountCredentials, request: Request):
    """Claim the current anonymous workspace under a handle+passphrase."""
    if not _public_sessions():
        raise HTTPException(409, "accounts require the public-session deployment")
    if getattr(request.state, "account_handle", None):
        raise HTTPException(409, "already logged in")
    handle = _clean_handle(body.handle)
    _check_passphrase(body.passphrase)
    try:
        with db() as c:
            cur = c.execute(
                "INSERT INTO accounts(handle,passphrase_hash,owner,created_at) VALUES(?,?,?,?)",
                (handle, _hash_passphrase(body.passphrase), _owner(request),
                 time.time()))
            account_id = cur.lastrowid
            recovery_codes = _store_recovery_codes(c, account_id)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "handle taken or workspace already claimed")
    return _account_response(request, handle, account_id, status_code=201,
                             recovery_codes=recovery_codes)

@app.post("/api/account/login")
def login_account(body: AccountCredentials, request: Request):
    if not _public_sessions():
        raise HTTPException(409, "accounts require the public-session deployment")
    handle = _clean_handle(body.handle)
    _check_passphrase(body.passphrase)
    with db() as c:
        row = c.execute("SELECT * FROM accounts WHERE handle=?",
                        (handle,)).fetchone()
    # Verify against a dummy hash for unknown handles (timing hygiene).
    stored = row["passphrase_hash"] if row else _hash_passphrase("dummy-passphrase")
    if not row or not _verify_passphrase(body.passphrase, stored):
        raise HTTPException(401, "invalid handle or passphrase")
    return _account_response(request, row["handle"], row["id"])

@app.get("/api/account/me")
def account_me(request: Request):
    handle = getattr(request.state, "account_handle", None)
    remaining = None
    if handle:
        with db() as c:
            row = c.execute(
                "SELECT COUNT(*) AS n FROM account_recovery_codes rc "
                "JOIN accounts a ON a.id=rc.account_id "
                "WHERE a.handle=? AND rc.used_at IS NULL",
                (handle,)).fetchone()
        remaining = row["n"] if row else 0
    return {"authenticated": bool(handle), "handle": handle,
            "anonymous_workspace": not handle,
            "recovery_codes_remaining": remaining}

@app.post("/api/account/recovery-codes")
def regenerate_recovery_codes(body: RegenerateRecoveryRequest,
                              request: Request):
    """Replace recovery codes (also the path for pre-recovery accounts).

    Requires a logged-in account session plus the current passphrase, so
    a stolen session cookie alone cannot mint new codes.  All previous
    codes stop working immediately.
    """
    handle = getattr(request.state, "account_handle", None)
    if not _public_sessions() or not handle:
        raise HTTPException(401, "log in first")
    with db() as c:
        row = c.execute("SELECT * FROM accounts WHERE handle=?",
                        (handle,)).fetchone()
        if not row or not _verify_passphrase(body.passphrase,
                                             row["passphrase_hash"]):
            raise HTTPException(401, "invalid passphrase")
        codes = _store_recovery_codes(c, row["id"])
    return {"recovery_codes": codes}

@app.post("/api/account/recover")
def recover_account(body: RecoverRequest, request: Request):
    """Reset a forgotten passphrase with a single-use recovery code.

    No email exists on these accounts, so the code is the only proof.
    On success the code is burned, every existing account session is
    revoked, and a fresh session is issued to this browser.  Failures
    are generic (unknown handle and wrong/used code look identical).
    """
    if not _public_sessions():
        raise HTTPException(409, "accounts require the public-session deployment")
    handle = _clean_handle(body.handle)
    _check_passphrase(body.new_passphrase)
    code_hash = _recovery_code_hash(body.recovery_code)
    with db() as c:
        row = c.execute("SELECT * FROM accounts WHERE handle=?",
                        (handle,)).fetchone()
        code_row = None
        if row:
            code_row = c.execute(
                "SELECT rowid FROM account_recovery_codes "
                "WHERE account_id=? AND code_hash=? AND used_at IS NULL",
                (row["id"], code_hash)).fetchone()
        if not row or not code_row:
            raise HTTPException(401, "invalid handle or recovery code")
        now = time.time()
        burned = c.execute(
            "UPDATE account_recovery_codes SET used_at=? "
            "WHERE rowid=? AND used_at IS NULL", (now, code_row["rowid"]))
        if not burned.rowcount:
            raise HTTPException(401, "invalid handle or recovery code")
        c.execute("UPDATE accounts SET passphrase_hash=? WHERE id=?",
                  (_hash_passphrase(body.new_passphrase), row["id"]))
        c.execute("DELETE FROM account_sessions WHERE account_id=?",
                  (row["id"],))
    return _account_response(request, row["handle"], row["id"])

@app.post("/api/account/logout")
def logout_account(request: Request):
    token = request.cookies.get(ACCOUNT_COOKIE, "")
    if token:
        with db() as c:
            c.execute("DELETE FROM account_sessions WHERE token_hash=?",
                      (hashlib.sha256(token.encode()).hexdigest(),))
    response = JSONResponse({"authenticated": False})
    https = (request.headers.get("x-forwarded-proto") == "https"
             or request.url.scheme == "https")
    response.delete_cookie(ACCOUNT_COOKIE, path="/", httponly=True,
                           samesite="lax", secure=https)
    return response

@app.post("/api/projects/{pid}/share", status_code=201)
def create_share(pid: int, body: ShareRequest, request: Request):
    get_project(pid, request)  # owner check: other sessions 404
    token = secrets.token_urlsafe(32)
    now = time.time()
    expires_at = now + body.expires_days * 24 * 3600
    with db() as c:
        cur = c.execute(
            "INSERT INTO project_shares(project_id,owner,token_hash,permission,created_at,expires_at) VALUES(?,?,?,?,?,?)",
            (pid, _owner(request),
             hashlib.sha256(token.encode()).hexdigest(), "read", now, expires_at))
        share_id = cur.lastrowid
    return {"id": share_id, "project_id": pid, "permission": "read",
            "expires_at": expires_at, "share_path": f"/?share={token}"}

@app.get("/api/projects/{pid}/shares")
def list_shares(pid: int, request: Request):
    get_project(pid, request)
    with db() as c:
        rows = c.execute(
            "SELECT id,project_id,permission,created_at,expires_at,revoked_at "
            "FROM project_shares WHERE project_id=? AND owner=? ORDER BY id DESC",
            (pid, _owner(request))).fetchall()
    return {"shares": [dict(r) for r in rows]}

@app.delete("/api/projects/{pid}/shares/{share_id}")
def revoke_share(pid: int, share_id: int, request: Request):
    get_project(pid, request)
    with db() as c:
        cur = c.execute(
            "UPDATE project_shares SET revoked_at=? WHERE id=? AND project_id=? AND owner=? AND revoked_at IS NULL",
            (time.time(), share_id, pid, _owner(request)))
        if not cur.rowcount:
            raise HTTPException(404, "share not found")
    return {"revoked": share_id}

def _shared_project_row(token: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,64}", token or ""):
        raise HTTPException(404, "shared project not found")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with db() as c:
        share = c.execute(
            "SELECT * FROM project_shares WHERE token_hash=? AND revoked_at IS NULL AND expires_at>?",
            (token_hash, time.time())).fetchone()
        if not share:
            raise HTTPException(404, "shared project not found")
        row = c.execute("SELECT * FROM projects WHERE id=?",
                        (share["project_id"],)).fetchone()
    if not row:
        raise HTTPException(404, "shared project not found")
    return share, row

@app.get("/api/shared/{token}")
def get_shared_project(token: str):
    share, row = _shared_project_row(token)
    proj = json.loads(row["project_json"])
    return {"permission": "read", "expires_at": share["expires_at"],
            "project": {"id": row["id"], **proj,
                        "created_at": row["created_at"],
                        "updated_at": row["updated_at"]}}

@app.post("/api/shared/{token}/copy", status_code=201)
def copy_shared_project(token: str, request: Request):
    _, row = _shared_project_row(token)
    proj = json.loads(row["project_json"])
    proj["name"] = (str(proj.get("name") or row["name"]) + " (shared copy)")[:120]
    now = time.time()
    with db() as c:
        _check_cap(c, "projects", request)
        cur = c.execute(
            "INSERT INTO projects(name,project_json,created_at,updated_at,owner) VALUES(?,?,?,?,?)",
            (proj["name"], json.dumps(proj), now, now, _owner(request)))
        return {"id": cur.lastrowid, **proj}

@app.post("/api/connected/import")
def connected_import(body: ConnectedImport):
    """Read-only Azure snapshot import; no credentials, no ARM calls."""
    try:
        return import_azure_snapshot(body.snapshot)
    except ValueError as e:
        raise HTTPException(422, str(e))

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
        {"id":"catalog","name":"Docs-validated catalog","role":"125 services, 47 playable; catalog-only behaviour MISSING"},
        {"id":"scenario-data","name":"Scenario-as-data (JSON)","role":"What-if question, initial state, injects, predict A/B/C, facts+provenance, debrief"},
        {"id":"engine","name":"Pure simulation engine","role":"Deterministic state -> flow/attack/failure event log; same inputs = same result"},
        {"id":"canvas","name":"Region/AZ canvas","role":"Packet-Tracer style: drag devices, link tool, packet animation over the event log"},
        {"id":"controls","name":"Control toggles","role":"Azure WAF (AWAF), Private Endpoint, Private DNS link, Managed Identity, DDoS, Backup — re-run flips outcome"},
        {"id":"landing-zone-setup","name":"① Landing Zone setup","role":"Setup first: Management Group -> Subscription -> Resource Group -> Region + Azure WAF (AWAF) mode; new resources land in the setup RG, AWAF applies to Front Door/App Gateway"},
        {"id":"text-twin","name":"Event log + text twin","role":"Numbered steps from the same log; accessibility + shareable debrief"},
        {"id":"debrief","name":"Predict -> reveal -> debrief","role":"Prediction graded vs simulated outcome, quiz, teach-back, weak-area tag"},
        {"id":"persistence","name":"SQLite (Pi)","role":"Saved designs + scenario runs; anonymous-session scoped on the public VM, no Azure credentials"},
        {"id":"world","name":"World regions","role":"60 public regions, availability category model, multi-region communication paths"},
        {"id":"mcp","name":"MCP server (/mcp)","role":"Streamable HTTP tools/resources/prompts for agents; read/simulate only, Host/Origin allowlist"},
        {"id":"resource-config","name":"Per-resource config","role":"Inspector settings per node (VNet CIDR, App Service plan/network/identity, WAF mode, data public access...); config overrides global controls in simulation"},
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
def scenario_run(sid: str, r: ScenarioRun, request: Request):
    if sid not in SCENARIOS: raise HTTPException(404, "scenario not found (MISSING)")
    result = run_scenario(SCENARIOS[sid], BY_ID, r.prediction, r.controls)
    with db() as c:
        cur = c.execute(
            "INSERT INTO scenario_runs(scenario_id,prediction,correct,outcome_key,weak_area,log_json,created_at,owner) VALUES(?,?,?,?,?,?,?,?)",
            (sid, r.prediction,
             None if not result["grading"] else int(result["grading"]["correct"]),
             result["outcome_key"],
             None if not result["grading"] else result["grading"]["weak_area"],
             json.dumps(result["log"]), time.time(), _owner(request)))
        result["run_id"] = cur.lastrowid
        where, params = _owner_where(request)  # keep latest 100 runs/session
        c.execute(f"DELETE FROM scenario_runs WHERE {where} AND id NOT IN "
                  f"(SELECT id FROM scenario_runs WHERE {where} ORDER BY id DESC LIMIT 100)",
                  (*params, *params))
    return result

@app.get("/api/runs")
def runs(request: Request, limit: int = 20):
    where, params = _owner_where(request)
    with db() as c:
        return {"runs":[dict(r) for r in c.execute(
            "SELECT id,scenario_id,prediction,correct,outcome_key,weak_area,created_at "
            f"FROM scenario_runs WHERE {where} ORDER BY id DESC LIMIT ?",
            (*params, max(1,min(limit,100))))]}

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

# --- Diagnostics API (simcore views; bounded) -----------------------------
# All endpoints are views over app.simcore; invalid topology -> 422 with
# findings. Successful results persist as simulation runs (M1.4 below).
# Rate-limited in the simulate bucket (see guards above).
class DiagnosticRequest(BaseModel):
    topology: dict
    source: str | None = Field(default=None, max_length=128)
    destination: str | None = Field(default=None, max_length=255)
    destination_host: str | None = Field(default=None, max_length=255)
    destination_port: int | None = Field(default=None, ge=1, le=65535)
    subnet_id: str | None = Field(default=None, max_length=128)
    destination_ip: str | None = Field(default=None, max_length=64)
    endpoint_id: str | None = Field(default=None, max_length=128)
    direction: Literal["inbound", "outbound"] = "inbound"
    packet: dict | None = None
    scheme: Literal["http", "https"] = "http"

def _checked_topology(topology) -> dict:
    topo = topology or {}
    resources = topo.get("resources") or []
    connections = topo.get("connections") or []
    if not isinstance(resources, list) or len(resources) > 200:
        raise HTTPException(422, "topology.resources must be a list of <=200")
    if not isinstance(connections, list) or len(connections) > 400:
        raise HTTPException(422, "topology.connections must be a list of <=400")
    findings = _validate_topology(topo)
    if findings:
        raise HTTPException(422, {"findings": findings})
    return topo

@app.post("/api/validate-topology")
def validate_topology_endpoint(r: DiagnosticRequest):
    """Canvas-wide validation summary (M2): all design issues at once.

    Read-only view over simcore collect_issues (validate_topology + NSG
    rule validation); invalid designs return 200 with issues, only a
    malformed/oversized topology is a 422. Nothing is saved or repaired.
    """
    topo = r.topology or {}
    resources = topo.get("resources") or []
    connections = topo.get("connections") or []
    if not isinstance(resources, list) or len(resources) > 200:
        raise HTTPException(422, "topology.resources must be a list of <=200")
    if not isinstance(connections, list) or len(connections) > 400:
        raise HTTPException(422, "topology.connections must be a list of <=400")
    issues = _collect_issues(topo)
    return {"valid": not issues, "issues": issues}

def _execute_diagnostic(kind, topology, f):
    """Run one diagnostic over simcore. Shared by the endpoints and by
    simulation-run replay, so replay is the same computation, not a copy.
    f = request fields (everything except topology)."""
    if kind == "tcp" and f.get("destination_port") is None:
        raise HTTPException(422, "destination_port is required for tcp test")
    topo = _checked_topology(topology)
    if kind == "ping":
        return _ping(topo, f.get("source"), f.get("destination"),
                     f.get("destination_host"))
    if kind == "traceroute":
        return _traceroute(topo, f.get("source"), f.get("destination"),
                           f.get("destination_host"))
    if kind == "tcp":
        return _tcp_test(topo, f.get("source"), f.get("destination"),
                         f.get("destination_port"), f.get("destination_host"))
    if kind == "http":
        return _http_test(topo, f.get("source"), f.get("destination_host"),
                          f.get("scheme") or "http")
    if kind == "dns":
        return _dns_lookup(topo, f.get("source"),
                           f.get("destination_host") or f.get("destination"))
    if kind == "effective-routes":
        try:
            return _effective_routes_view(topo, f.get("subnet_id"),
                                          f.get("destination_ip"))
        except ValueError as e:
            raise HTTPException(422, str(e))
    if kind == "nsg-trace":
        if not f.get("packet"):
            raise HTTPException(422, "packet is required for nsg-trace")
        try:
            return _nsg_trace(topo, f.get("endpoint_id"),
                              f.get("direction") or "inbound", f["packet"])
        except (ValueError, KeyError) as e:
            raise HTTPException(422, f"nsg-trace: {e}")
    raise HTTPException(404, f"unknown diagnostic kind {kind!r}")

def _diagnostic(kind, r: DiagnosticRequest, request: Request):
    """Successful diagnostics persist as simulation runs (M1.4) and the
    response gains run_id; 422s persist nothing."""
    fields = r.model_dump(exclude={"topology"})
    result = _execute_diagnostic(kind, r.topology, fields)
    run_id = _persist_run(request, kind, r.topology, fields, result)
    return {**result, "run_id": run_id}

@app.post("/api/diagnostics/ping")
def diagnostics_ping(r: DiagnosticRequest, request: Request):
    return _diagnostic("ping", r, request)

@app.post("/api/diagnostics/traceroute")
def diagnostics_traceroute(r: DiagnosticRequest, request: Request):
    return _diagnostic("traceroute", r, request)

@app.post("/api/diagnostics/tcp")
def diagnostics_tcp(r: DiagnosticRequest, request: Request):
    return _diagnostic("tcp", r, request)

@app.post("/api/diagnostics/http")
def diagnostics_http(r: DiagnosticRequest, request: Request):
    return _diagnostic("http", r, request)

@app.post("/api/diagnostics/dns")
def diagnostics_dns(r: DiagnosticRequest, request: Request):
    return _diagnostic("dns", r, request)

@app.post("/api/diagnostics/effective-routes")
def diagnostics_effective_routes(r: DiagnosticRequest, request: Request):
    return _diagnostic("effective-routes", r, request)

@app.post("/api/diagnostics/nsg-trace")
def diagnostics_nsg_trace(r: DiagnosticRequest, request: Request):
    return _diagnostic("nsg-trace", r, request)

# --- Simulation runs (M1.4): list/detail/replay, session-scoped -----------
@app.get("/api/simulation-runs")
def list_simulation_runs(request: Request, limit: int = 50):
    where, params = _owner_where(request)
    with db() as c:
        rows = c.execute(
            "SELECT id,kind,lab_id,request_json,snapshot_hash,"
            "engine_version,outcome,replay_of,created_at "
            f"FROM simulation_runs WHERE {where} ORDER BY id DESC LIMIT ?",
            (*params, max(1, min(limit, MAX_SIMULATION_RUNS)))).fetchall()
    runs = [_run_summary(r) for r in rows]
    return {"runs": runs, "count": len(runs)}

@app.get("/api/simulation-runs/{run_id}")
def get_simulation_run(run_id: int, request: Request):
    row = _get_run(request, run_id)
    if not row:
        raise HTTPException(404, "simulation run not found")
    return {**_run_summary(row),
            "topology": json.loads(row["topology_json"]),
            "result": json.loads(row["result_json"])}

@app.post("/api/simulation-runs/{run_id}/replay")
def replay_simulation_run(run_id: int, request: Request):
    """Re-execute the stored diagnostic/lab validation deterministically,
    persist the replay as a new run, and report whether it matches the
    original (snapshot hash, outcome, events/checks, full result)."""
    row = _get_run(request, run_id)
    if not row:
        raise HTTPException(404, "simulation run not found")
    kind = row["kind"]
    topology = json.loads(row["topology_json"])
    fields = json.loads(row["request_json"])
    stored = json.loads(row["result_json"])
    for key in ("run_id", "replay_of", "matches_original",
                "replay_comparison"):
        stored.pop(key, None)
    if kind == "lab-validation":
        lab_id = row["lab_id"] or fields.get("lab_id")
        if get_lab(lab_id) is None:
            raise HTTPException(404, "lab not found (MISSING)")
        fresh = validate_lab(lab_id, topology, fields.get("answers"))
    else:
        try:
            fresh = _execute_diagnostic(kind, topology, fields)
        except Exception as e:
            # Stored run no longer executes (e.g. engine/topology rules
            # changed): replay still persists, matches_original=false.
            detail = e.detail if isinstance(e, HTTPException) else str(e)
            fresh = {"outcome": "invalid-configuration",
                     "explanation": f"replay could not re-execute the "
                                    f"stored {kind} run: {detail}",
                     "events": [], "findings": detail,
                     "snapshot_hash": _snapshot_hash(
                         topology, {"kind": kind, **fields}),
                     "engine_version": _ENGINE_VERSION}
    comparison = {
        "snapshot_hash": fresh.get("snapshot_hash")
                         == row["snapshot_hash"],
        "outcome": _run_outcome(kind, fresh) == row["outcome"],
        "result": fresh == stored,
    }
    if "events" in fresh or "events" in stored:
        comparison["events"] = fresh.get("events") == stored.get("events")
    if "checks" in fresh or "checks" in stored:
        comparison["checks"] = fresh.get("checks") == stored.get("checks")
        comparison["score"] = fresh.get("score") == stored.get("score") \
            and fresh.get("passed") == stored.get("passed")
    matches = all(comparison.values())
    new_run_id = _persist_run(request, kind, topology, fields, fresh,
                              lab_id=row["lab_id"], replay_of=run_id)
    return {**fresh, "run_id": new_run_id, "replay_of": run_id,
            "matches_original": matches, "replay_comparison": comparison}

# --- MVP labs (Milestone 3): eight simcore labs + validator ---------------
@app.get("/api/mvp-labs")
def mvp_labs():
    labs = list_labs()
    return {"labs": labs, "count": len(labs)}

@app.get("/api/mvp-labs/{lab_id}")
def mvp_lab(lab_id: str):
    lab = get_lab(lab_id)
    if lab is None:
        raise HTTPException(404, "lab not found (MISSING)")
    return public_lab(lab)

class LabValidateRequest(BaseModel):
    # Any, not dict: an invalid topology must grade as failed checks with
    # findings, not a generic 422 (cidr-overlap starts invalid on purpose).
    topology: Any = None
    answers: Any = None

@app.post("/api/mvp-labs/{lab_id}/validate")
def mvp_lab_validate(lab_id: str, r: LabValidateRequest, request: Request):
    lab = get_lab(lab_id)
    if lab is None:
        raise HTTPException(404, "lab not found (MISSING)")
    result = validate_lab(lab_id, r.topology, r.answers)
    fields = {"lab_id": lab_id, "answers": r.answers,
              "simulation_request": lab["request"]}
    run_id = _persist_run(request, "lab-validation", r.topology, fields,
                          result, lab_id=lab_id)
    return {**result, "run_id": run_id}

class CostRequest(BaseModel):
    nodes: list = Field(max_length=100)
    region: str = Field(default="indonesiacentral", max_length=64)
    currency: str = Field(default="USD", max_length=3)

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

# Cutover (23 Dec 2026, owner approved): workspace is the only UI surface
# at /. Classic UI removed 23 Dec 2026 (owner decision). Legacy page URLs
# /classic and /workspace redirect to /; /workspace/assets/* stays mounted
# below because the root bundle references those asset URLs.
_ws = BASE / "static" / "workspace"
if not (_ws / "index.html").exists():
    _dev = BASE.parent / "frontend" / "dist"
    if (_dev / "index.html").exists():
        _ws = _dev

@app.get("/")
def index():
    page = _ws / "index.html"
    if not page.exists():
        return JSONResponse(
            {"detail": "Workspace bundle not built."}, status_code=404)
    return FileResponse(page, headers={"Cache-Control": "no-cache"})

@app.get("/classic")
@app.get("/classic/")
@app.get("/workspace")
@app.get("/workspace/")
def legacy_ui_redirect():
    return RedirectResponse(url="/", status_code=307)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
if (_ws / "index.html").exists():
    app.mount("/workspace", StaticFiles(directory=_ws, html=True), name="workspace")
# MCP last: Mount("/") matches every path, so REST/static routes stay first.
# Endpoint is /mcp (streamable_http_path inside the mounted app).
app.mount("/", mcp_app)
