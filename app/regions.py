"""World regions + service-availability model (snapshot, runtime = local only).

Region rows verified 22 Dec 2026 vs Microsoft Learn "List of Azure Regions"
(public cloud): AZ count, paired region, physical location, geography.
Availability is a MODEL from Learn "Available Azure services by region types
and categories": foundational = all GA regions, mainstream = recommended
(AZ) regions, strategic = demand-driven, nonregional = global. It is NOT a
per-product guarantee — exact status lives on Products available by region.
Anything unmapped stays MISSING. No network, no LLM: 0-token runtime.
"""
from __future__ import annotations

CHECKED_AT = "2026-12-22"
REGIONS_SOURCE = "https://learn.microsoft.com/en-us/azure/reliability/regions-list"
CATEGORY_SOURCE = ("https://learn.microsoft.com/en-us/azure/reliability/"
                   "availability-service-by-category")
PRODUCTS_BY_REGION = "https://azure.microsoft.com/global-infrastructure/services/"
MULTI_REGION_SOURCE = ("https://learn.microsoft.com/en-us/azure/networking/"
                       "design-guide/multi-region?pivots=lift-shift")

# id, name, az_count (0 = N/A in source), paired name or None, location,
# geography, macro area, flags (restricted / preview per source icons)
_ROWS = [
 ("australiacentral","Australia Central",0,"Australia Central 2","Canberra","Australia","Asia Pacific",""),
 ("australiacentral2","Australia Central 2",0,"Australia Central","Canberra","Australia","Asia Pacific","restricted"),
 ("australiaeast","Australia East",3,"Australia Southeast","New South Wales","Australia","Asia Pacific",""),
 ("australiasoutheast","Australia Southeast",0,"Australia East","Victoria","Australia","Asia Pacific",""),
 ("austriaeast","Austria East",3,None,"Vienna","Austria","Europe",""),
 ("belgiumcentral","Belgium Central",3,None,"Brussels","Belgium","Europe",""),
 ("brazilsouth","Brazil South",3,"South Central US","Sao Paulo State","Brazil","Americas",""),
 ("brazilsoutheast","Brazil Southeast",0,"Brazil South","Rio","Brazil","Americas","restricted"),
 ("canadacentral","Canada Central",3,"Canada East","Toronto","Canada","Americas",""),
 ("canadaeast","Canada East",0,"Canada Central","Quebec","Canada","Americas",""),
 ("centralindia","Central India",3,"South India","Pune","India","Asia Pacific",""),
 ("centralus","Central US",3,"East US 2","Iowa","United States","Americas",""),
 ("chilecentral","Chile Central",3,None,"Santiago","Chile","Americas",""),
 ("denmarkeast","Denmark East",3,None,"Copenhagen","Denmark","Europe",""),
 ("eastasia","East Asia",3,"Southeast Asia","Hong Kong","Asia Pacific","Asia Pacific",""),
 ("eastus","East US",3,"West US","Virginia","United States","Americas",""),
 ("eastus2","East US 2",4,"Central US","Virginia","United States","Americas",""),
 ("francecentral","France Central",3,"France South","Paris","France","Europe",""),
 ("francesouth","France South",0,"France Central","Marseille","France","Europe","restricted"),
 ("germanynorth","Germany North",0,"Germany West Central","Berlin","Germany","Europe","restricted"),
 ("germanywestcentral","Germany West Central",3,"Germany North","Frankfurt","Germany","Europe",""),
 ("indiasouthcentral","India South Central",3,"Central India","Hyderabad","India","Asia Pacific",""),
 ("indonesiacentral","Indonesia Central",3,None,"Jakarta","Indonesia","Asia Pacific",""),
 ("israelcentral","Israel Central",3,None,"Israel","Israel","Middle East",""),
 ("italynorth","Italy North",3,None,"Milan","Italy","Europe",""),
 ("japaneast","Japan East",3,"Japan West","Tokyo, Saitama","Japan","Asia Pacific",""),
 ("japanwest","Japan West",3,"Japan East","Osaka","Japan","Asia Pacific",""),
 ("koreacentral","Korea Central",3,"Korea South","Seoul","Korea","Asia Pacific",""),
 ("koreasouth","Korea South",0,"Korea Central","Busan","Korea","Asia Pacific",""),
 ("malaysiawest","Malaysia West",3,None,"Kuala Lumpur","Malaysia","Asia Pacific",""),
 ("mexicocentral","Mexico Central",3,None,"Querétaro State","Mexico","Americas",""),
 ("newzealandnorth","New Zealand North",3,None,"Auckland","New Zealand","Asia Pacific",""),
 ("northcentralus","North Central US",3,"South Central US","Illinois","United States","Americas","az-preview"),
 ("northeurope","North Europe",3,"West Europe","Ireland","Europe","Europe",""),
 ("norwayeast","Norway East",3,"Norway West","Norway","Norway","Europe",""),
 ("norwaywest","Norway West",0,"Norway East","Norway","Norway","Europe","restricted"),
 ("polandcentral","Poland Central",3,None,"Warsaw","Poland","Europe",""),
 ("qatarcentral","Qatar Central",3,None,"Doha","Qatar","Middle East",""),
 ("saudiarabiaeast","Saudi Arabia East",3,None,"Dammam","Saudi Arabia","Middle East","preview"),
 ("southafricanorth","South Africa North",3,"South Africa West","Johannesburg","South Africa","Africa",""),
 ("southafricawest","South Africa West",0,"South Africa North","Cape Town","South Africa","Africa","restricted"),
 ("southcentralus","South Central US",3,"North Central US","Texas","United States","Americas",""),
 ("southindia","South India",0,"Central India","Chennai","India","Asia Pacific",""),
 ("southeastasia","Southeast Asia",3,"East Asia","Singapore","Asia Pacific","Asia Pacific",""),
 ("southeastasia3","Southeast Asia 3",3,"Malaysia West","Senai","Malaysia","Asia Pacific","preview"),
 ("spaincentral","Spain Central",3,None,"Madrid","Spain","Europe",""),
 ("swedencentral","Sweden Central",3,"Sweden South","Gävle","Sweden","Europe",""),
 ("switzerlandnorth","Switzerland North",3,"Switzerland West","Zurich","Switzerland","Europe",""),
 ("switzerlandwest","Switzerland West",0,"Switzerland North","Geneva","Switzerland","Europe","restricted"),
 ("taiwannorth","Taiwan North",3,"Taiwan Northwest","Taipei","Taiwan","Asia Pacific",""),
 ("uaecentral","UAE Central",0,"UAE North","Abu Dhabi","UAE","Middle East","restricted"),
 ("uaenorth","UAE North",3,"UAE Central","Dubai","UAE","Middle East",""),
 ("uksouth","UK South",3,"UK West","London","United Kingdom","Europe",""),
 ("ukwest","UK West",0,"UK South","Cardiff","United Kingdom","Europe",""),
 ("westcentralus","West Central US",0,"West US 2","Wyoming","United States","Americas",""),
 ("westeurope","West Europe",3,"North Europe","Netherlands","Europe","Europe",""),
 ("westindia","West India",0,"South India","Mumbai","India","Asia Pacific",""),
 ("westus","West US",0,"East US","California","United States","Americas",""),
 ("westus2","West US 2",3,"West Central US","Washington","United States","Americas",""),
 ("westus3","West US 3",3,"East US","Phoenix","United States","Americas",""),
]

REGIONS = [{
    "id": r[0], "name": r[1], "az_count": r[2], "paired": r[3],
    "location": r[4], "geography": r[5], "area": r[6],
    "flags": [f for f in r[7].split(",") if f],
    # Derived model: recommended regions support AZs, alternate do not.
    "type_model": "recommended" if r[2] > 0 else "alternate",
    "source_url": REGIONS_SOURCE, "checked_at": CHECKED_AT,
} for r in _ROWS]
BY_REGION = {r["id"]: r for r in REGIONS}

# Service category per Learn availability-by-category lists (checked above).
# Only ids present in catalog.json; unlisted = category MISSING, never guessed.
CATEGORY = {}
for _cat, _ids in {
 "foundational": """application-gateway-v2 backup blob-storage cosmos-db
   event-hubs expressroute-gateway files key-vault kubernetes-service-aks
   load-balancer nat-gateway service-bus site-recovery sql-database
   virtual-machine-scale-sets virtual-machines virtual-network vpn-gateway
   public-ip-address disk-storage service-fabric sql-managed-instance
   stream-analytics""",
 "mainstream": """api-management app-service bastion container-instances
   container-registry database-for-mysql database-for-postgresql
   ddos-protection dns-private-resolver event-grid firewall functions
   managed-redis monitor-logs monitor-application-insights network-watcher
   private-link-service virtual-wan app-configuration batch data-explorer
   data-factory firewall-manager hdinsight iot-hub logic-apps
   ms-entra-domain-services""",
 "strategic": """container-apps virtual-network-manager automation databricks
   managed-grafana netapp-files signalr-service ultra-disk-storage
   dedicated-host elastic-san red-hat-openshift vmware-solution""",
}.items():
    for _i in _ids.split():
        CATEGORY[_i] = _cat


def availability(service: dict, region: dict) -> dict:
    """Model status for one service in one region. Honest labels only."""
    cat = CATEGORY.get(service["id"])
    base = {"service": service["id"], "category": cat or "MISSING",
            "source_url": CATEGORY_SOURCE, "checked_at": CHECKED_AT,
            "exact_url": PRODUCTS_BY_REGION}
    if service.get("scope") == "global":
        return {**base, "status": "global", "label": "🌐 Global",
                "why": "Nonregional — not deployed into one region."}
    if "preview" in region["flags"]:
        return {**base, "status": "check", "label": "◐ Preview region — check",
                "why": "Region in preview per Learn list; verify product status."}
    if cat == "foundational":
        st, why = "available", "Foundational: all GA recommended + alternate regions."
    elif cat == "mainstream" and region["type_model"] == "recommended":
        st, why = "available", "Mainstream: all recommended (AZ) regions."
    elif cat == "mainstream":
        st, why = "demand", "Mainstream in alternate region: demand-driven."
    elif cat == "strategic":
        st, why = "demand", "Strategic: demand-driven in every region."
    else:
        st, why = "missing", "Category not in verified list — exact status MISSING."
    if "restricted" in region["flags"] and st == "available":
        st, why = "check", why + " Region access restricted — request may be needed."
    label = {"available": "✓ Available (model)", "demand": "◐ Demand-driven — check",
             "check": "◐ Check access", "missing": "? MISSING — check"}[st]
    return {**base, "status": st, "label": label, "why": why}


def region_availability(region_id: str, catalog: list) -> dict | None:
    region = BY_REGION.get(region_id)
    if not region:
        return None
    rows = [availability(s, region) for s in catalog]
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"region": region, "counts": counts, "services": rows,
            "model": "category-policy model, not per-product guarantee",
            "exact_url": PRODUCTS_BY_REGION, "checked_at": CHECKED_AT}


def communication(primary_id: str, secondary_id: str) -> dict | None:
    """How two regions talk — deterministic educational model, docs-cited."""
    a, b = BY_REGION.get(primary_id), BY_REGION.get(secondary_id)
    if not a or not b:
        return None
    same = a["id"] == b["id"]
    return {
        "primary": a, "secondary": b, "same_region": same,
        "paired": (a["paired"] == b["name"] or b["paired"] == a["name"]),
        "paths": [] if same else [
            {"id": "front-door", "label": "Users → Front Door (global) → either region",
             "kind": "global-entry"},
            {"id": "global-peering", "label": "VNet A ⇄ Global VNet Peering ⇄ VNet B",
             "kind": "private-backbone"},
            {"id": "vwan", "label": "Hub A ⇄ Virtual WAN inter-hub ⇄ Hub B",
             "kind": "private-backbone"},
            {"id": "replication", "label": "Data replication / failover is per-service — configure it",
             "kind": "data"},
        ],
        "facts": [
            "A VNet spans one region; multi-region = one VNet per region + explicit connectivity.",
            "Global VNet Peering / Virtual WAN inter-hub traffic stays on the Microsoft backbone, not public internet.",
            "Paired region alone gives no automatic HA/DR/failover — design + configure per service.",
            "Cross-region transfer can incur per-GB charges; latency is not zero.",
        ],
        "source_url": MULTI_REGION_SOURCE, "checked_at": CHECKED_AT,
    }
