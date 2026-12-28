#!/usr/bin/env python3
"""Build catalog.json seed. AZ models verified 22 Dec 2026 from Microsoft Learn:
- https://learn.microsoft.com/en-us/azure/reliability/availability-zones-service-support
- https://learn.microsoft.com/en-us/azure/reliability/regions-nonregional-services
Purpose lines are original one-liners. Per-service docs_url intentionally points to the
verified source page (no invented deep links); claim_status PASS = AZ model verified there.

Phase 2 catalog expansion (28 Dec 2026): CATALOG_ONLY_DOCS rows were diffed
against the official Azure product directory
(https://azure.microsoft.com/en-in/products, checked 28 Dec 2026; 203 unique
product headings) and each docs_url was verified live on Microsoft Learn
(HTTP 200 + matching page title) the same day. Name/category/docs are
verified; AZ model and simulation behaviour stay MISSING (az_model
see-source, scope missing, claim_status UNVERIFIED, depth catalog-only).
See docs/architecture/CATALOG_EXPANSION_20261228.md for the diff + remaining
gap count. Never promote a row to playable without tested simcore behaviour.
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
# Phase 2 batch (28 Dec 2026): name, official directory category, purpose,
# verified Microsoft Learn docs landing page.
CATALOG_ONLY_DOCS = [
 ("Azure Machine Learning","AI + machine learning","Build, train and deploy machine-learning models.","https://learn.microsoft.com/en-us/azure/machine-learning/"),
 ("Azure Data Lake Storage","Analytics","Scalable data lake storage for analytics workloads.","https://learn.microsoft.com/en-us/azure/storage/blobs/data-lake-storage-introduction"),
 ("Azure Synapse Analytics","Analytics","Analytics workspace combining SQL, Spark and pipelines.","https://learn.microsoft.com/en-us/azure/synapse-analytics/"),
 ("Microsoft Purview","Analytics","Data governance, cataloguing and compliance across the data estate.","https://learn.microsoft.com/en-us/purview/"),
 ("Azure Arc","Hybrid + multicloud","Manage servers, Kubernetes and data services outside Azure from Azure.","https://learn.microsoft.com/en-us/azure/azure-arc/"),
 ("Azure Local","Hybrid + multicloud","Run Azure-consistent infrastructure on your own hardware.","https://learn.microsoft.com/en-us/azure/azure-local/"),
 ("Azure IoT Edge","Internet of Things","Run cloud workloads on edge devices close to the data.","https://learn.microsoft.com/en-us/azure/iot-edge/"),
 ("Azure Kubernetes Fleet Manager","Containers","Manage many Kubernetes clusters as one fleet.","https://learn.microsoft.com/en-us/azure/kubernetes-fleet/"),
 ("Azure Container Storage","Containers","Managed persistent volumes for stateful container apps.","https://learn.microsoft.com/en-us/azure/storage/container-storage/"),
 ("Azure Database Migration Service","Databases","Migrate databases to Azure with minimal downtime.","https://learn.microsoft.com/en-us/azure/dms/"),
 ("Azure Managed Instance for Apache Cassandra","Databases","Managed Apache Cassandra clusters in Azure.","https://learn.microsoft.com/en-us/azure/managed-instance-apache-cassandra/"),
 ("Azure DevTest Labs","Developer tools","Self-service dev/test environments with reusable templates.","https://learn.microsoft.com/en-us/azure/devtest-labs/"),
 ("Microsoft Dev Box","Developer tools","Ready-to-code cloud workstations for developers.","https://learn.microsoft.com/en-us/azure/dev-box/"),
 ("Azure Deployment Environments","Developer tools","Project-based, template-driven app infrastructure environments.","https://learn.microsoft.com/en-us/azure/deployment-environments/"),
 ("Microsoft Entra Verified ID","Identity","Decentralised, user-owned verifiable credentials.","https://learn.microsoft.com/en-us/entra/verified-id/"),
 ("Microsoft Entra External ID","Identity","Customer and partner identity for external-facing apps.","https://learn.microsoft.com/en-us/entra/external-id/"),
 ("Azure Health Data Services","Integration","Managed FHIR/DICOM health-data APIs.","https://learn.microsoft.com/en-us/azure/healthcare-apis/"),
 ("Azure Communication Services","Web","Voice, video, chat and SMS APIs for apps.","https://learn.microsoft.com/en-us/azure/communication-services/"),
 ("Azure Digital Twins","Internet of Things","Model physical environments as live digital graphs.","https://learn.microsoft.com/en-us/azure/digital-twins/"),
 ("Azure IoT Central","Internet of Things","Managed IoT application platform, device to dashboard.","https://learn.microsoft.com/en-us/azure/iot-central/"),
 ("Azure Maps","Internet of Things","Location, mapping and geospatial APIs.","https://learn.microsoft.com/en-us/azure/azure-maps/"),
 ("Azure Monitor","Management and Governance","Metrics, logs and alerts across Azure resources.","https://learn.microsoft.com/en-us/azure/azure-monitor/"),
 ("Microsoft Cost Management","Management and Governance","Track, allocate and optimise cloud spend.","https://learn.microsoft.com/en-us/azure/cost-management-billing/"),
 ("Azure Managed Applications","Management and Governance","Package and offer managed app solutions to customers.","https://learn.microsoft.com/en-us/azure/azure-resource-manager/managed-applications/"),
 ("Azure Data Box","Migration","Offline appliance-based data transfer to Azure.","https://learn.microsoft.com/en-us/azure/databox/"),
 ("Azure Storage Mover","Migration","Migrate file data to Azure Storage at scale.","https://learn.microsoft.com/en-us/azure/storage-mover/"),
 ("Azure Web Application Firewall","Networking","Managed WAF rules protecting web apps from common attacks.","https://learn.microsoft.com/en-us/azure/web-application-firewall/"),
 ("Azure Cloud HSM","Security","Single-tenant managed hardware security module in your VNet.","https://learn.microsoft.com/en-us/azure/cloud-hsm/"),
 ("Microsoft Azure Attestation","Security","Verify trustworthiness of platforms and binaries remotely.","https://learn.microsoft.com/en-us/azure/attestation/"),
 ("Azure Managed Lustre","Storage","Managed parallel file system for HPC workloads.","https://learn.microsoft.com/en-us/azure/azure-managed-lustre/"),
 ("Azure Lab Services","Virtual desktop infrastructure","Set up virtual labs for classes and training.","https://learn.microsoft.com/en-us/azure/lab-services/"),
 ("Azure Fluid Relay","Web","Real-time collaborative app experiences via Fluid Framework.","https://learn.microsoft.com/en-us/azure/azure-fluid-relay/"),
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
for name,cat,purpose,docs in CATALOG_ONLY_DOCS:
    rows.append(dict(id=slug(name),name=name,category=cat,role="catalog",depth="catalog-only",
        az_model="see-source",scope="missing",az700_domain="",purpose=purpose,
        docs_url=docs,source_url=docs,checked_at="2026-12-28",claim_status="UNVERIFIED"))
out=pathlib.Path(__file__).resolve().parent.parent/"app"/"catalog.json"
out.write_text(json.dumps(rows,indent=1))
print(f"playable={len(PLAYABLE)} catalog-only={len(CATALOG_ONLY)+len(CATALOG_ONLY_DOCS)} total={len(rows)} -> {out}")
