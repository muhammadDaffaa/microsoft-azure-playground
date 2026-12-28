"""Optional accounts, read-only share links, connected snapshot import."""
import os, sys, tempfile, uuid
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
os.environ["PUBLIC_SESSIONS"] = "1"
# Auth bucket is per client IP; the suite makes many auth calls from one
# test client.  The dedicated rate-limit test below lowers it again.
os.environ["RATE_LIMIT_AUTH_PER_MIN"] = "100000"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app

P = {"name": "Shared lab",
     "nodes": [{"id": "a", "service": "front-door", "az": 0, "x": 50, "y": 9}],
     "edges": [], "controls": {}, "region_a": "indonesiacentral",
     "region_b": "southeastasia", "down_zones": [], "attack": "sqli"}


def test_account_claim_login_and_share_link():
    a, b, guest = TestClient(app), TestClient(app), TestClient(app)
    pid = a.post("/api/projects", json=P).json()["id"]
    handle = "alex-" + uuid.uuid4().hex[:8]
    creds = {"handle": handle, "passphrase": "correct horse battery"}
    assert a.post("/api/account/register",
                  json={"handle": handle, "passphrase": "short"}).status_code == 422
    made = a.post("/api/account/register", json=creds)
    assert made.status_code == 201, made.text
    assert a.get("/api/account/me").json() == {
        "authenticated": True, "handle": handle, "anonymous_workspace": False,
        "recovery_codes_remaining": 8}
    # Same handle cannot be registered again from another browser.
    assert b.post("/api/account/register", json=creds).status_code == 409
    # Wrong passphrase rejected; correct login reaches the claimed workspace.
    assert b.post("/api/account/login", json={
        "handle": handle, "passphrase": "wrong horse battery"}).status_code == 401
    assert b.get("/api/projects").json()["projects"] == []
    assert b.post("/api/account/login", json=creds).status_code == 200
    assert [p["id"] for p in b.get("/api/projects").json()["projects"]] == [pid]

    # Read-only share: guest can read + copy, never sees owner/workspace list.
    share = a.post(f"/api/projects/{pid}/share", json={"expires_days": 7})
    assert share.status_code == 201, share.text
    token = share.json()["share_path"].split("share=", 1)[1]
    got = guest.get(f"/api/shared/{token}")
    assert got.status_code == 200, got.text
    assert got.json()["permission"] == "read"
    assert got.json()["project"]["name"] == "Shared lab"
    assert guest.get("/api/projects").json()["projects"] == []
    copied = guest.post(f"/api/shared/{token}/copy")
    assert copied.status_code == 201, copied.text
    assert copied.json()["name"] == "Shared lab (shared copy)"
    assert [p["id"] for p in guest.get("/api/projects").json()["projects"]] == [
        copied.json()["id"]]
    # Revocation kills the link immediately.
    share_id = share.json()["id"]
    assert a.delete(f"/api/projects/{pid}/shares/{share_id}").status_code == 200
    assert guest.get(f"/api/shared/{token}").status_code == 404

    # Logout returns B to a fresh anonymous workspace.
    assert b.post("/api/account/logout").status_code == 200
    assert b.get("/api/account/me").json()["authenticated"] is False


def test_connected_snapshot_import_is_read_only_and_honest():
    c = TestClient(app)
    snapshot = {"resources": [
        {"name": "vnet-prod", "type": "Microsoft.Network/virtualNetworks",
         "id": "/subscriptions/s/resourceGroups/rg/providers/Microsoft.Network/virtualNetworks/vnet-prod",
         "properties": {
             "addressSpace": {"addressPrefixes": ["10.20.0.0/16"]},
             "subnets": [{
                 "name": "sn-web",
                 "id": "/subscriptions/s/resourceGroups/rg/providers/Microsoft.Network/virtualNetworks/vnet-prod/subnets/sn-web",
                 "properties": {
                     "addressPrefix": "10.20.1.0/24",
                     "networkSecurityGroup": {"id": "/subscriptions/s/resourceGroups/rg/providers/Microsoft.Network/networkSecurityGroups/nsg-web"}}} ]}},
        {"name": "nsg-web", "type": "Microsoft.Network/networkSecurityGroups",
         "id": "/subscriptions/s/resourceGroups/rg/providers/Microsoft.Network/networkSecurityGroups/nsg-web",
         "properties": {"securityRules": [{
             "name": "DenySsh", "properties": {
                 "priority": 100, "direction": "Inbound", "access": "Deny",
                 "protocol": "Tcp", "sourceAddressPrefix": "*",
                 "destinationAddressPrefix": "*", "sourcePortRange": "*",
                 "destinationPortRange": "22"}}]}},
        {"name": "nic-web", "type": "Microsoft.Network/networkInterfaces",
         "properties": {"ipConfigurations": [{"properties": {
             "privateIPAddress": "10.20.1.4",
             "subnet": {"id": "/subscriptions/s/resourceGroups/rg/providers/Microsoft.Network/virtualNetworks/vnet-prod/subnets/sn-web"}}}]}},
        {"name": "vm-web", "type": "Microsoft.Compute/virtualMachines"},
    ]}
    r = c.post("/api/connected/import", json={"snapshot": snapshot})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["read_only"] is True
    assert body["credentials_used"] is False
    assert body["azure_mutated"] is False
    assert body["summary"] == {"input": 4, "mapped": 4, "unsupported": 1}
    by_kind = {x["kind"]: x for x in body["resources"]}
    assert by_kind["vnet"]["addressSpace"] == "10.20.0.0/16"
    assert by_kind["subnet"]["prefix"] == "10.20.1.0/24"
    assert by_kind["subnet"]["nsgId"] == by_kind["nsg"]["id"]
    assert by_kind["nsg"]["rules"][0]["destination_port"] == "22"
    assert by_kind["vm"]["privateIp"] == "10.20.1.4"
    assert by_kind["vm"]["parentId"] == by_kind["subnet"]["id"]
    assert body["unsupported"] == [
        {"type": "Microsoft.Compute/virtualMachines", "name": "vm-web"}]
    assert c.post("/api/connected/import",
                  json={"snapshot": {"nope": []}}).status_code == 422


def test_recovery_codes_reset_passphrase_single_use_and_revoke_sessions():
    import re
    a, b = TestClient(app), TestClient(app)
    handle = "rec-" + uuid.uuid4().hex[:8]
    made = a.post("/api/account/register", json={
        "handle": handle, "passphrase": "correct horse battery"})
    assert made.status_code == 201, made.text
    codes = made.json()["recovery_codes"]
    assert len(codes) == 8 and len(set(codes)) == 8
    assert all(re.fullmatch(r"[A-Z2-9]{4}(-[A-Z2-9]{4}){3}", c) for c in codes)
    # Unknown handle and wrong code are indistinguishable.
    for body in ({"handle": "no-such-" + uuid.uuid4().hex[:6],
                  "recovery_code": codes[0],
                  "new_passphrase": "brand new passphrase"},
                 {"handle": handle, "recovery_code": "AAAA-AAAA-AAAA-AAAA",
                  "new_passphrase": "brand new passphrase"}):
        r = b.post("/api/account/recover", json=body)
        assert r.status_code == 401, r.text
    # Short new passphrase rejected before the code is burned.
    assert b.post("/api/account/recover", json={
        "handle": handle, "recovery_code": codes[0],
        "new_passphrase": "short"}).status_code == 422
    # Correct code (typed lowercase, no dashes) resets + logs b in.
    r = b.post("/api/account/recover", json={
        "handle": handle,
        "recovery_code": codes[0].replace("-", "").lower(),
        "new_passphrase": "brand new passphrase"})
    assert r.status_code == 200, r.text
    assert b.get("/api/account/me").json()["recovery_codes_remaining"] == 7
    # Every pre-recovery session is revoked, including the registrar's.
    assert a.get("/api/account/me").json()["authenticated"] is False
    # Burned code cannot be reused; old passphrase is dead, new one works.
    c = TestClient(app)
    assert c.post("/api/account/recover", json={
        "handle": handle, "recovery_code": codes[0],
        "new_passphrase": "another passphrase ok"}).status_code == 401
    assert c.post("/api/account/login", json={
        "handle": handle,
        "passphrase": "correct horse battery"}).status_code == 401
    assert c.post("/api/account/login", json={
        "handle": handle,
        "passphrase": "brand new passphrase"}).status_code == 200


def test_recovery_code_regeneration_requires_passphrase_and_replaces_set():
    a, guest = TestClient(app), TestClient(app)
    handle = "regen-" + uuid.uuid4().hex[:8]
    creds = {"handle": handle, "passphrase": "correct horse battery"}
    old_codes = a.post("/api/account/register",
                       json=creds).json()["recovery_codes"]
    # Logged-out and wrong-passphrase regeneration are refused.
    assert guest.post("/api/account/recovery-codes", json={
        "passphrase": creds["passphrase"]}).status_code == 401
    assert a.post("/api/account/recovery-codes", json={
        "passphrase": "wrong horse battery"}).status_code == 401
    r = a.post("/api/account/recovery-codes",
               json={"passphrase": creds["passphrase"]})
    assert r.status_code == 200, r.text
    new_codes = r.json()["recovery_codes"]
    assert len(new_codes) == 8 and not set(new_codes) & set(old_codes)
    assert a.get("/api/account/me").json()["recovery_codes_remaining"] == 8
    # Old set is dead immediately; a new code still recovers the account.
    assert guest.post("/api/account/recover", json={
        "handle": handle, "recovery_code": old_codes[0],
        "new_passphrase": "recovered passphrase"}).status_code == 401
    assert guest.post("/api/account/recover", json={
        "handle": handle, "recovery_code": new_codes[0],
        "new_passphrase": "recovered passphrase"}).status_code == 200


def test_auth_rate_limit_is_per_ip_not_per_session_cookie(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_AUTH_PER_MIN", "2")
    codes = []
    for i in range(3):
        c = TestClient(app)
        c.cookies.set("pg_session", f"rotating-cookie-token-{i:08d}")
        codes.append(c.post("/api/account/login", json={
            "handle": "rate-limit-probe",
            "passphrase": "wrong horse battery"}).status_code)
    # Rotating the session cookie must not reset the auth bucket.
    assert codes[-1] == 429, codes
