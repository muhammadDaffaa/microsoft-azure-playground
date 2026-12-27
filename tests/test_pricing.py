import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.pricing import estimate, BASELINES

BY_ID = {"virtual-machines": {"name": "Azure Virtual Machines"},
         "key-vault": {"name": "Azure Key Vault"},
         "front-door": {"name": "Azure Front Door"}}

def fake(service, region, currency, sku=None):
    assert currency == "USD"
    # Fetch must be narrowed to the baseline SKU (broad fetch 429s).
    assert sku in ("Standard_D2s_v5", "Standard")
    if service == "Virtual Machines":
        return [
            {"productName": "Virtual Machines Dsv5 Series Windows", "skuName": "Standard_D2s_v5",
             "meterName": "D2s v5", "retailPrice": 0.2, "unitOfMeasure": "1 Hour"},
            {"productName": "Virtual Machines Dsv5 Series", "skuName": "Standard_D2s_v5",
             "meterName": "D2s v5", "retailPrice": 0.108, "unitOfMeasure": "1 Hour"}]
    if service == "Azure Front Door Service":
        assert region == "Zone 1"
        return [{"productName": "Azure Front Door", "skuName": "Standard",
                 "meterName": "Standard Base Fees", "retailPrice": 35.0,
                 "unitOfMeasure": "1/Month"}]
    return []

def test_estimate_priced_missing_and_cache():
    db = os.path.join(tempfile.mkdtemp(), "p.db")
    nodes = [{"service": "virtual-machines"}, {"service": "virtual-machines"},
             {"service": "front-door"}, {"service": "key-vault"}]
    r = estimate(nodes, BY_ID, db_path=db, fetcher=fake)
    # 2 x 0.108 x 730 = 157.68 ; Front Door base 35 ; Key Vault MISSING excluded
    assert r["monthly_total"] == 192.68 and r["label"] == "ESTIMATE"
    assert r["priced_nodes"] == 3 and r["total_nodes"] == 4 and not r["complete"]
    kv = next(l for l in r["lines"] if l["service"] == "key-vault")
    assert kv["status"] == "missing" and kv["monthly"] is None
    # second run hits SQLite cache: fetcher must not be called
    def boom(*a): raise AssertionError("cache miss")
    r2 = estimate(nodes, BY_ID, db_path=db, fetcher=boom)
    assert r2["monthly_total"] == 192.68 and r2["fetched_at"]

def test_estimate_empty_and_unpublished_meter():
    r = estimate([], BY_ID, db_path=":memory:", fetcher=fake)
    assert r["monthly_total"] == 0 and r["complete"]
    r = estimate([{"service": "virtual-machines"}], BY_ID,
                 db_path=":memory:", fetcher=lambda *a: [])
    assert r["lines"][0]["status"] == "missing" and r["monthly_total"] == 0

def test_baselines_cover_core_presets():
    for sid in ("front-door", "application-gateway-v2", "app-service",
                "sql-database", "firewall", "vpn-gateway", "bastion"):
        assert sid in BASELINES
