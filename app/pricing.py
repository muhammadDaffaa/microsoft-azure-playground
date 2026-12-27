"""Azure Retail Prices cost estimate (deterministic, 0-token runtime).

Facts come only from the public Azure Retail Prices API (no auth, no Azure
credentials). Each playable service maps to ONE explicit baseline meter
(assumption labelled in the output); services without a fixed baseline meter
are reported MISSING / usage-only, never priced by guesswork. Responses are
cached in SQLite for 24h; a stale cache is used (and labelled) if the API is
unreachable. Estimate = PAYG Consumption list price, 730 h/month, excluding
usage meters, egress, support, licensing, tax and discounts. ESTIMATE, never
a commitment.
"""
import hashlib, json, sqlite3, time, urllib.parse, urllib.request
from datetime import datetime, timezone

API = "https://prices.azure.com/api/retail/prices"
SOURCE_URL = "https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices"
HOURS_PER_MONTH = 730
CACHE_TTL = 24 * 3600

# service_id -> (retail serviceName, region mode, product contains, skuName,
#                meterName contains, baseline assumption)
# region mode: "region" = selected region, else literal armRegionName
# ("Global" / "Zone 1") for meters Microsoft publishes outside a region.
BASELINES = {
 "front-door": ("Azure Front Door Service", "Zone 1", "Azure Front Door", "Standard", "Base Fees", "Front Door Standard base fee (Zone 1 meter); requests/egress excluded"),
 "application-gateway-v2": ("Application Gateway", "region", "Standard v2", "Standard", "Fixed Cost", "App Gateway Standard v2 fixed cost; capacity units excluded"),
 "load-balancer": ("Load Balancer", "Global", "Load Balancer", "Standard", "Included LB Rules", "Standard LB included rules (Global meter); data processed excluded"),
 "firewall": ("Azure Firewall", "region", "Azure Firewall", "Standard", "Standard Deployment", "Firewall Standard deployment; data processed excluded"),
 "bastion": ("Azure Bastion", "region", "Azure Bastion", "Basic", "Basic Gateway", "Bastion Basic gateway"),
 "vpn-gateway": ("VPN Gateway", "region", "VPN Gateway", "VpnGw1AZ", "VpnGw1AZ", "VPN Gateway VpnGw1AZ (zone-redundant)"),
 "expressroute-gateway": ("ExpressRoute", "region", "ExpressRoute Gateway", "ErGw1AZ", "ErGw1AZ Gateway", "ExpressRoute gateway ErGw1AZ; circuit excluded"),
 "virtual-wan": ("Virtual WAN", "region", "Virtual WAN", "Standard Hub", "Standard Hub Unit", "vWAN Standard hub unit; connection/scale units excluded"),
 "nat-gateway": ("NAT Gateway", "Global", "NAT Gateway", "Standard", "Standard Gateway", "NAT Gateway Standard (Global meter); data processed excluded"),
 "ddos-protection": ("Azure DDOS Protection", "region", "Azure DDOS Protection", "Azure DDoS Protection IP Protection", "IP Protection Resource", "DDoS IP Protection per resource"),
 "route-server": ("Azure Route Server", "Global", "Azure Route Server", "Basic", "Basic Gateway", "Route Server Basic gateway (Global meter)"),
 "public-ip-address": ("Virtual Network", "region", "IP Addresses", "Standard", "Standard IPv4 Static Public IP", "Standard static public IPv4"),
 "api-management": ("API Management", "region", "API Management", "Basic v2", "Basic v2 Unit", "APIM Basic v2 unit"),
 "app-service": ("Azure App Service", "region", "Basic Plan - Linux", "B1", "B1", "App Service B1 Linux plan"),
 "kubernetes-service-aks": ("Azure Kubernetes Service", "region", "Azure Kubernetes Service", "Standard", "Standard Uptime SLA", "AKS Standard Uptime SLA only; node VMs excluded"),
 "virtual-machines": ("Virtual Machines", "region", "Virtual Machines Dsv5 Series", "Standard_D2s_v5", "D2s v5", "VM Standard_D2s_v5 Linux PAYG; disks/egress excluded"),
 "virtual-machine-scale-sets": ("Virtual Machines", "region", "Virtual Machines Dsv5 Series", "Standard_D2s_v5", "D2s v5", "VMSS 1x Standard_D2s_v5 Linux PAYG; disks/egress excluded"),
 "container-apps": ("Azure Container Apps", "region", "Azure Container Apps", "Environment", "Environment Management Hour", "Container Apps environment management only; workload usage excluded"),
 "container-instances": ("Container Instances", "region", "Container Instances", "Standard", "Standard vCPU Duration", "ACI 1 vCPU duration; memory excluded"),
 "sql-database": ("SQL Database", "region", "SQL Database Single Standard", "S0", "S0 DTUs", "SQL Database Single Standard S0 (10 DTU)"),
 "cosmos-db": ("Azure Cosmos DB", "region", "Azure Cosmos DB", "RUs", "100 RU/s", "Cosmos DB 100 RU/s provisioned; storage/requests excluded"),
 "database-for-postgresql": ("Azure Database for PostgreSQL", "region", "Flexible Server Burstable", "B1MS", "B1MS", "PostgreSQL Flexible Burstable B1MS compute; storage excluded"),
 "database-for-mysql": ("Azure Database for MySQL", "region", "Flexible Server Burstable", "B1MS", "B1MS", "MySQL Flexible Burstable B1MS compute; storage excluded"),
 "service-bus": ("Service Bus", "region", "Service Bus", "Standard", "Standard Base Unit", "Service Bus Standard base unit; operations excluded"),
 "event-hubs": ("Event Hubs", "region", "Event Hubs", "Standard", "Standard Throughput Unit", "Event Hubs Standard 1 throughput unit; ingress excluded"),
 "event-grid": ("Event Grid", "region", "Event Grid", "Standard", "Standard Throughput Unit", "Event Grid Standard throughput unit; operations excluded"),
 "backup": ("Backup", "region", "Backup", "Azure VM", "Azure VM Protected Instance", "Backup 1 Azure VM protected instance; storage excluded"),
 "site-recovery": ("Azure Site Recovery", "region", "Azure Site Recovery", "Azure", "VM Replicated to Azure", "Site Recovery 1 VM replicated to Azure; storage/egress excluded"),
 "ms-defender-for-cloud": ("Microsoft Defender for Cloud", "region", "Defender for Servers", "Standard P1", "Standard P1 Node", "Defender for Servers P1 per node; other plans excluded"),
 "policy": ("Azure Policy", "Global", "Azure Policy", "Basic Tier", "Basic Tier Resource", "Azure Policy Basic tier resource (Global meter)"),
 "managed-redis": ("Redis Cache", "region", "Azure Managed Redis - Balanced", "B0", "B0 Cache Instance", "Managed Redis Balanced B0 instance"),
 "container-registry": ("Container Registry", "region", "Container Registry", "Basic", "Basic Registry Unit", "Container Registry Basic unit; storage/egress excluded"),
}
# Playable services with no honest fixed baseline: usage-metered or unpublished.
USAGE_ONLY = {
 "traffic-manager": "DNS query meter only", "virtual-network": "no fixed VNet meter",
 "private-link-service": "no Retail Prices service entry found",
 "dns-private-resolver": "no Retail Prices service entry found",
 "dns-private-zones": "zone/query meters only", "dns-public-zones": "zone/query meters only",
 "network-watcher": "usage meters only", "virtual-network-manager": "no Retail Prices service entry found",
 "functions": "consumption usage meters only", "blob-storage": "GB/transaction meters only",
 "files": "GB/IOPS meters only", "key-vault": "operation meters only (HSM pool excluded)",
 "monitor-logs": "GB ingested meter only", "monitor-application-insights": "GB ingested meter only",
 "ms-entra-id": "per-user licensing, not in Retail Prices baseline",
}

def _monthly(item):
    unit = item.get("unitOfMeasure", "")
    price = float(item.get("retailPrice") or 0)
    if unit in ("1 Hour", "1/Hour"):
        return price * HOURS_PER_MONTH
    if unit == "1/Day":
        return price * HOURS_PER_MONTH / 24
    if unit in ("1/Month", "1 GB/Month"):
        return price
    return None

def _fetch(service_name, arm_region, currency, sku=None):
    # Narrow by baseline skuName: fetching every meter of a service in a
    # region paginates for tens of seconds and hits Retail Prices 429s
    # (found by Playwright rerun 27 Dec 2026, cold cache).
    flt = (f"armRegionName eq '{arm_region}' and priceType eq 'Consumption' "
           f"and serviceName eq '{service_name}'")
    if sku:
        flt += f" and skuName eq '{sku.replace(chr(39), chr(39) * 2)}'"
    url = f"{API}?currencyCode={urllib.parse.quote(currency)}&$filter={urllib.parse.quote(flt)}"
    items = []
    while url:
        with urllib.request.urlopen(url, timeout=20) as r:
            d = json.load(r)
        items += d.get("Items", [])
        url = d.get("NextPageLink")
    return items

def _cache_db(db_path):
    c = sqlite3.connect(db_path)
    c.execute("CREATE TABLE IF NOT EXISTS price_cache(k TEXT PRIMARY KEY, fetched_at REAL, items_json TEXT)")
    return c

def _items(service_name, arm_region, currency, db_path, fetcher, sku=None):
    key = hashlib.sha256(f"{service_name}|{arm_region}|{currency}|{sku}".encode()).hexdigest()
    now = time.time()
    with _cache_db(db_path) as c:
        row = c.execute("SELECT fetched_at, items_json FROM price_cache WHERE k=?", (key,)).fetchone()
    if row and now - row[0] < CACHE_TTL:
        return json.loads(row[1]), row[0], False
    try:
        items = fetcher(service_name, arm_region, currency, sku)
    except Exception:
        if row:  # stale cache beats invented numbers; labelled in output
            return json.loads(row[1]), row[0], True
        raise
    with _cache_db(db_path) as c:
        c.execute("INSERT OR REPLACE INTO price_cache VALUES(?,?,?)", (key, now, json.dumps(items)))
    return items, now, False

def estimate(nodes, by_id, region="indonesiacentral", currency="USD",
             db_path=":memory:", fetcher=_fetch):
    counts = {}
    for n in nodes or []:
        # Per-resource instance count scales the baseline meter honestly:
        # App Service/VMSS instances and AKS nodes are per-instance meters
        # in the baseline assumption; other counts stay 1 per node.
        cfg = n.get("config") or {}
        mult = 1
        if n.get("service") in ("app-service", "virtual-machine-scale-sets"):
            mult = int(cfg.get("instance_count") or 1)
        elif n.get("service") == "kubernetes-service-aks":
            mult = 1  # baseline is Uptime SLA only; node VMs excluded
        counts[n.get("service")] = counts.get(n.get("service"), 0) + max(1, min(mult, 100))
    lines, total, priced_nodes, fetched, stale = [], 0.0, 0, [], False
    for sid, qty in sorted(counts.items(), key=lambda kv: str(kv[0])):
        svc = by_id.get(sid)
        name = svc["name"] if svc else str(sid)
        base = {"service": sid, "name": name, "qty": qty}
        if sid not in BASELINES:
            reason = USAGE_ONLY.get(sid, "no baseline meter mapped (catalog-only/unknown)")
            lines.append({**base, "status": "missing", "monthly": None,
                          "note": f"MISSING — {reason}; excluded from total"})
            continue
        retail, mode, product, sku, meter, assumption = BASELINES[sid]
        arm_region = region if mode == "region" else mode
        try:
            items, at, was_stale = _items(retail, arm_region, currency, db_path, fetcher, sku)
        except Exception as e:
            lines.append({**base, "status": "missing", "monthly": None,
                          "note": f"MISSING — Retail Prices API unreachable ({type(e).__name__}); excluded"})
            continue
        fetched.append(at); stale = stale or was_stale
        match = next((i for i in items
                      if i.get("skuName") == sku and meter in i.get("meterName", "")
                      and product in i.get("productName", "")
                      and "Windows" not in i.get("productName", "")
                      and not i.get("meterName", "").endswith("Free")), None)
        monthly = _monthly(match) if match else None
        if monthly is None:
            lines.append({**base, "status": "missing", "monthly": None,
                          "note": f"MISSING — baseline meter {sku}/{meter} not published for {arm_region}; excluded"})
            continue
        line_total = round(monthly * qty, 2)
        total += line_total; priced_nodes += qty
        lines.append({**base, "status": "priced", "monthly": line_total,
                      "unit_price": match["retailPrice"], "unit": match["unitOfMeasure"],
                      "sku": match["skuName"], "meter": match["meterName"],
                      "meter_region": arm_region, "assumption": assumption})
    total_nodes = sum(counts.values())
    return {
        "label": "ESTIMATE", "currency": currency, "region": region,
        "basis": f"PAYG Consumption list price, {HOURS_PER_MONTH} h/month, baseline meters only",
        "monthly_total": round(total, 2),
        "priced_nodes": priced_nodes, "total_nodes": total_nodes,
        "complete": priced_nodes == total_nodes,
        "lines": lines,
        "excluded": "usage meters, egress/bandwidth, support, licensing, tax, discounts/reservations",
        "source": "Azure Retail Prices API", "source_url": SOURCE_URL,
        "fetched_at": (datetime.fromtimestamp(min(fetched), timezone.utc).isoformat()
                       if fetched else None),
        "stale_cache": stale,
    }
