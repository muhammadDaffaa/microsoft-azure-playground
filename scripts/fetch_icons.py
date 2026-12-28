#!/usr/bin/env python3
"""Fetch official Microsoft Azure architecture icons (V25) for catalog services.

Source: https://learn.microsoft.com/en-us/azure/architecture/icons
Pack:   https://arch-center.azureedge.net/icons/Azure_Public_Service_Icons_V25.zip
Terms (checked 22 Dec 2026): Microsoft permits use in architectural diagrams,
training materials, or documentation; copy/distribute/display only for that
permitted use. Do not crop/flip/rotate/distort; keep product name near icon;
do not use to represent your own product/service.
Icons are written UNMODIFIED to app/static/icons/<catalog-id>.svg.
Services with no icon in the Azure pack (e.g. Microsoft Entra ID, Microsoft
Fabric - separate Microsoft icon packs) are listed in the manifest as missing
and fall back to the generic role glyph in the UI. Nothing is redrawn.
"""
import json, os, re, sys, urllib.request, zipfile, io
from pathlib import Path

PACK = "Azure_Public_Service_Icons_V25.zip"
URL = f"https://arch-center.azureedge.net/icons/{PACK}"
BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "app" / "static" / "icons"

# catalog id -> icon display name in the pack (only where auto-match fails)
ALIAS = {
 "front-door": "Front-Door-and-CDN-Profiles",
 "traffic-manager": "Traffic-Manager-Profiles",
 "application-gateway-v2": "Application-Gateways",
 "load-balancer": "Load-Balancers", "firewall": "Firewalls", "bastion": "Bastions",
 "vpn-gateway": "Virtual-Network-Gateways", "expressroute-gateway": "ExpressRoute-Circuits",
 "virtual-wan": "Virtual-WANs", "virtual-network": "Virtual-Networks",
 "nat-gateway": "NAT", "dns-private-zones": "DNS-Zones", "dns-public-zones": "DNS-Zones",
 "ddos-protection": "DDoS-Protection-Plans", "route-server": "Virtual-Router",
 "public-ip-address": "Public-IP-Addresses", "virtual-network-manager": "Network-Managers",
 "api-management": "API-Management-Services", "app-service": "App-Services",
 "functions": "Function-Apps", "kubernetes-service-aks": "Kubernetes-Services",
 "virtual-machines": "Virtual-Machine", "virtual-machine-scale-sets": "VM-Scale-Sets",
 "container-apps": "Container-Apps-Environments", "blob-storage": "Storage-Accounts",
 "files": "Storage-Accounts", "key-vault": "Key-Vaults",
 "event-grid": "Event-Grid-Topics", "monitor-logs": "Log-Analytics-Workspaces",
 "monitor-application-insights": "Application-Insights",
 "backup": "Recovery-Services-Vaults", "site-recovery": "Recovery-Services-Vaults",
 "managed-redis": "Cache-Redis", "container-registry": "Container-Registries",
 "ai-bot-service": "Bot-Services", "automation": "Automation-Accounts",
 "batch": "Batch-Accounts", "compute-gallery": "Shared-Image-Galleries",
 "data-explorer": "Azure-Data-Explorer-Clusters", "data-factory": "Data-Factories",
 "dedicated-host": "Hosts", "disk-storage": "Disks", "hdinsight": "HD-Insight-Clusters",
 "queue-storage": "Storage-Queue", "resource-manager": "Resources-Provider",
 "service-fabric": "Service-Fabric-Clusters", "signalr-service": "SignalR",
 "stream-analytics": "Stream-Analytics-Jobs", "table-storage": "Table",
 "ultra-disk-storage": "Disks", "web-pubsub": "pubsub",
 "ms-entra-domain-services": "Entra-Domain-Services",
 "sql-server-on-virtual-machines": "SQL-Server",
 "content-delivery-network": "CDN-Profiles", "resource-graph": "Resource-Graph-Explorer",
 "static-web-apps": "Static-Apps", "ms-sentinel": "Azure-Sentinel",
 # No icon in the Azure pack (separate Microsoft packs) -> generic fallback:
 "database-for-postgresql": "Azure-Database-PostgreSQL-Server",
 "database-for-mysql": "Azure-Database-MySQL-Server",
 "ms-entra-id": None, "ms-fabric": None,
 # Phase 2 batch (28 Dec 2026): only exact-service icons from the pack.
 "machine-learning": "Azure-Machine-Learning",
 "synapse-analytics": "Azure-Synapse-Analytics",
 "arc": "Azure-Arc", "local": "Azure-Local", "iot-edge": "IoT-Edge",
 "kubernetes-fleet-manager": "Kubernetes-Fleet-Manager",
 "container-storage": "Azure-Container-Storage",
 "database-migration-service": "Azure-Database-Migration-Services",
 "managed-instance-for-apache-cassandra": "Managed-Instance-Apache-Cassandra",
 "devtest-labs": "DevTest-Labs", "ms-dev-box": "Microsoft-Dev-Box",
 "deployment-environments": "Azure-Deployment-Environments",
 "ms-entra-verified-id": "Entra-Verified-ID",
 "ms-entra-external-id": "external-id",
 "communication-services": "Azure-Communication-Services",
 "digital-twins": "Digital-Twins", "iot-central": "IoT-Central-Applications",
 "maps": "Azure-Maps-Accounts", "monitor": "Monitor",
 "ms-cost-management": "Cost-Management",
 "managed-applications": "Managed-Applications-Center",
 "data-box": "Data-Box", "storage-mover": "Azure-Storage-Mover",
 "web-application-firewall": "Web-Application-Firewall-Policies(WAF)",
 "ms-attestation": "AzureAttestation", "lab-services": "Lab-Services",
 # No exact-service icon in the V25 pack -> generic glyph (never borrow a
 # sibling/legacy icon: Data Lake Storage Gen1, Dedicated HSM, FHIR are
 # different services from Data Lake Storage, Cloud HSM, Health Data
 # Services; Purview/Managed Lustre/Fluid Relay have no pack icon).
 "data-lake-storage": None, "ms-purview": None,
 "health-data-services": None, "cloud-hsm": None,
 "managed-lustre": None, "fluid-relay": None,
}

def norm(s): return re.sub(r"[^a-z0-9]", "", s.lower())

def main():
    src = sys.argv[1] if len(sys.argv) > 1 else None
    data = Path(src).read_bytes() if src else urllib.request.urlopen(URL, timeout=120).read()
    z = zipfile.ZipFile(io.BytesIO(data))
    index = {}
    for n in z.namelist():
        if n.endswith(".svg"):
            name = re.sub(r"^\d+-icon-service-", "", os.path.basename(n)[:-4])
            index.setdefault(norm(name), n)
    catalog = json.loads((BASE / "app" / "catalog.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    manifest, missing = {}, []
    for s in catalog:
        cand = ALIAS.get(s["id"], "__auto__")
        if cand is None:
            missing.append(s["id"]); continue
        names = [cand] if cand != "__auto__" else [
            re.sub(r"^(Azure|Microsoft)\s+", "", s["name"]), s["name"]]
        hit = next((index[norm(c)] for c in names if norm(c) in index), None)
        if not hit:
            missing.append(s["id"]); continue
        (OUT / f"{s['id']}.svg").write_bytes(z.read(hit))  # unmodified
        manifest[s["id"]] = os.path.basename(hit)
    (OUT / "manifest.json").write_text(json.dumps(
        {"pack": PACK, "source": "https://learn.microsoft.com/en-us/azure/architecture/icons",
         "terms": "Microsoft permits use in architectural diagrams, training materials, or "
                  "documentation only; unmodified; product name near icon; not to represent "
                  "your own product/service. Checked 22 Dec 2026.",
         "icons": manifest, "missing_fallback_generic": missing}, indent=1))
    print(f"icons={len(manifest)} missing={missing}")

if __name__ == "__main__":
    main()
