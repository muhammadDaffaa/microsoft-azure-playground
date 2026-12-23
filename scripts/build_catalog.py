#!/usr/bin/env python3
"""Build catalog.json seed. AZ models verified 22 Dec 2026 from Microsoft Learn:
- https://learn.microsoft.com/en-us/azure/reliability/availability-zones-service-support
- https://learn.microsoft.com/en-us/azure/reliability/regions-nonregional-services
Purpose lines are original one-liners. Per-service docs_url intentionally points to the
verified source page (no invented deep links); claim_status PASS = AZ model verified there.
"""
import json, pathlib
AZ = "https://learn.microsoft.com/en-us/azure/reliability/availability-zones-service-support"
NR = "https://learn.microsoft.com/en-us/azure/reliability/regions-nonregional-services"
CHECKED = "2026-12-22"
# name, category, role, az_model, az700_domain, purpose
PLAYABLE = [
 ("Azure Front Door","Networking","entry","nonregional-global","Design/implement core networking","Global entry point with routing and WAF for web apps."),
 ("Azure Traffic Manager","Networking","entry","nonregional-global","Design/implement core networking","DNS-based traffic routing across endpoints/regions."),
 ("Azure Application Gateway v2","Networking","entry","zone-redundant+zonal","Design/implement core networking","Regional L7 load balancer with optional WAF."),
 ("Azure Load Balancer","Networking","entry","zone-redundant+zonal","Design/implement core networking","Regional L4 load balancing for VMs/VMSS."),
 ("Azure Firewall","Security","security","zone-redundant+zonal","Secure networking","Managed network firewall for VNet traffic control."),
 ("Azure Bastion","Networking","security","zone-redundant+zonal","Secure networking","Browser-based RDP/SSH without public IPs on VMs."),
 ("Azure VPN Gateway","Networking","entry","zone-redundant","Hybrid networking","Site-to-site / point-to-site VPN into a VNet."),
 ("Azure ExpressRoute gateway","Networking","entry","zone-redundant","Hybrid networking","Private dedicated connectivity into Azure VNets."),
 ("Azure Virtual WAN","Networking","entry","zone-redundant","Hybrid networking","Managed hub for branch/VPN/ExpressRoute connectivity."),
 ("Azure Virtual Network","Networking","network","zone-redundant","Design/implement core networking","Private network boundary; subnets, NSG, routes."),
 ("Azure NAT Gateway","Networking","network","zone-redundant+zonal","Design/implement core networking","Managed outbound SNAT for subnets."),
 ("Azure Private Link service","Networking","network","zone-redundant","Private access","Private endpoint access to PaaS/own services."),
 ("Azure DNS Private Resolver","Networking","network","zone-redundant","Name resolution","Hybrid DNS resolution in/out of VNets."),
 ("Azure DNS private zones","Networking","network","zone-redundant","Name resolution","Private DNS zones linked to VNets."),
 ("Azure DNS public zones","Networking","network","zone-redundant","Name resolution","Public DNS hosting."),
 ("Azure Network Watcher","Networking","ops","zone-redundant","Monitor/troubleshoot networking","Diagnostics: flow logs, packet capture, NSG rules."),
 ("Azure DDoS Protection","Security","security","zone-redundant","Secure networking","DDoS mitigation for public endpoints."),
 ("Azure Route Server","Networking","network","zone-redundant","Hybrid networking","BGP route exchange with NVAs."),
 ("Public IP address","Networking","network","zone-redundant+zonal","Design/implement core networking","Public IP resource for gateways/LBs/VMs."),
 ("Azure Virtual Network Manager","Networking","ops","zone-redundant","Design/implement core networking","Central VNet topology/security policy management."),
 ("Azure API Management","Integration","entry","zone-redundant+zonal","Design/implement core networking","API gateway: publish, secure, observe APIs."),
 ("Azure App Service","Web","compute","zone-redundant","Compute","Managed web app hosting (PaaS)."),
 ("Azure Functions","Compute","compute","zone-redundant","Compute","Event-driven serverless functions."),
 ("Azure Kubernetes Service (AKS)","Containers","compute","zone-redundant+zonal","Compute","Managed Kubernetes."),
 ("Azure Virtual Machines","Compute","compute","zonal","Compute","IaaS VMs pinned to a zone when zonal."),
 ("Azure Virtual Machine Scale Sets","Compute","compute","zone-redundant+zonal","Compute","Autoscaling VM groups across zones."),
 ("Azure Container Apps","Containers","compute","zone-redundant","Compute","Managed container apps with scaling."),
 ("Azure Container Instances","Containers","compute","zonal","Compute","Single containers without orchestration."),
 ("Azure SQL Database","Databases","data","zone-redundant","Data","Managed relational SQL database."),
 ("Azure Cosmos DB","Databases","data","zone-redundant","Data","Globally distributed NoSQL database."),
 ("Azure Database for PostgreSQL","Databases","data","zone-redundant+zonal","Data","Managed PostgreSQL flexible server."),
 ("Azure Database for MySQL","Databases","data","zone-redundant+zonal","Data","Managed MySQL flexible server."),
 ("Azure Blob Storage","Storage","data","zone-redundant","Data","Object storage."),
 ("Azure Files","Storage","data","zone-redundant+zonal","Data","Managed SMB/NFS file shares."),
 ("Azure Key Vault","Security","security","zone-redundant","Secure networking","Secrets, keys, certificates store."),
 ("Azure Service Bus","Integration","messaging","zone-redundant","Integration","Queues/topics enterprise messaging."),
 ("Azure Event Hubs","Integration","messaging","zone-redundant","Integration","Event streaming ingestion."),
 ("Azure Event Grid","Integration","messaging","zone-redundant","Integration","Event routing pub/sub."),
 ("Azure Monitor Logs","Management and Governance","ops","zone-redundant","Monitor/troubleshoot networking","Log Analytics workspace queries/alerts."),
 ("Azure Monitor: Application Insights","Management and Governance","ops","zone-redundant","Monitor/troubleshoot networking","App telemetry/APM."),
 ("Azure Backup","Management and Governance","ops","zone-redundant","Resilience","Managed backup for VMs/data."),
 ("Azure Site Recovery","Management and Governance","ops","zone-redundant","Resilience","DR replication/failover orchestration."),
 ("Microsoft Entra ID","Identity","security","nonregional-global","Identity","Identity, auth, conditional access."),
 ("Microsoft Defender for Cloud","Security","security","nonregional-global","Secure networking","CSPM + workload protection."),
 ("Azure Policy","Management and Governance","ops","nonregional-global","Governance","Guardrails/compliance enforcement."),
 ("Azure Managed Redis","Databases","data","zone-redundant","Data","Managed Redis cache."),
 ("Azure Container Registry","Containers","ops","zone-redundant","Compute","Private container image registry."),
]
CATALOG_ONLY = [
 "Azure AI Bot Service","Azure API Center","Azure App Configuration","Azure Automation","Azure Batch",
 "Azure Chaos Studio","Azure Compute Gallery","Azure Data Explorer","Azure Data Factory","Azure Databricks",
 "Azure Dedicated Host","Azure Disk Storage","Azure DocumentDB","Azure Elastic SAN","Azure Firewall Manager",
 "Azure HDInsight","Azure IoT Hub","Azure Logic Apps","Azure Managed Grafana","Azure NetApp Files",
 "Azure Notification Hubs","Azure Queue Storage","Azure Red Hat OpenShift","Azure Resource Manager",
 "Azure Service Fabric","Azure SignalR Service","Azure SQL Managed Instance","Azure Stream Analytics",
 "Azure Table Storage","Azure Ultra Disk Storage","Azure VMware Solution","Azure Web PubSub",
 "Microsoft Entra Domain Services","Microsoft Fabric","Power BI Embedded","SQL Server on Virtual Machines",
 "Azure Advisor","Azure Cloud Shell","Azure Content Delivery Network","Azure DevOps","Azure Lighthouse",
 "Azure Migrate","Azure Resource Graph","Azure Static Web Apps","Azure Virtual Desktop","Microsoft Sentinel",
]
def slug(n): return n.lower().replace("microsoft ","ms-").replace("azure ","").replace("(","").replace(")","").replace(":","").replace(" ","-")
rows=[]
for name,cat,role,az,domain,purpose in PLAYABLE:
    # scope derived from validated az_model only: nonregional -> global, else regional.
    rows.append(dict(id=slug(name),name=name,category=cat,role=role,depth="playable",az_model=az,
        scope="global" if az.startswith("nonregional") else "regional",
        az700_domain=domain,purpose=purpose,docs_url=NR if az.startswith("nonregional") else AZ,
        source_url=NR if az.startswith("nonregional") else AZ,checked_at=CHECKED,claim_status="PASS"))
for name in CATALOG_ONLY:
    rows.append(dict(id=slug(name),name=name,category="Catalog",role="catalog",depth="catalog-only",
        az_model="see-source",scope="missing",az700_domain="",purpose="Catalog row only — simulation behaviour not validated yet (MISSING).",
        docs_url=AZ,source_url=AZ,checked_at=CHECKED,claim_status="UNVERIFIED"))
out=pathlib.Path(__file__).resolve().parent.parent/"app"/"catalog.json"
out.write_text(json.dumps(rows,indent=1))
print(f"playable={len(PLAYABLE)} catalog-only={len(CATALOG_ONLY)} total={len(rows)} -> {out}")
