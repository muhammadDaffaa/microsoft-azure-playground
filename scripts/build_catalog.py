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

Phase 2 recategorise + arm_type (28 Dec 2026): the original 46 catalog-only
rows leave the generic "Catalog" category for their official Azure product
directory category (https://azure.microsoft.com/en-in/products, checked
28 Dec 2026; canonical listing where the directory multi-lists a service;
the 6 not directory-listed use Microsoft Learn service placement). Every
row gains arm_type: the Microsoft.* ARM resource type only where verified
28 Dec 2026 against Microsoft Learn primary references (resource-provider
by service, resource-types-for-move-operations, Bicep/ARM template
reference spot checks). Shared types are recorded as shared (storage
accounts, Web/sites, virtualNetworkGateways, RecoveryServices vaults,
Cdn/profiles); child types where the service resource is a child (SQL
database, dedicated host, notification hub). No single verified ARM type
(no ARM resource, multi-resource service, or unverified) stays None =
MISSING, never guessed. Record: docs/architecture/
CATALOG_RECATEGORISE_ARM_20261228.md.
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
CATALOG_ONLY = [  # (name, official directory category; see docstring)
 ("Azure AI Bot Service", "AI + machine learning"), ("Azure API Center", "Integration"),
 ("Azure App Configuration", "Developer tools"), ("Azure Automation", "Management and Governance"),
 ("Azure Batch", "Compute"), ("Azure Chaos Studio", "Management and Governance"),
 ("Azure Compute Gallery", "Compute"), ("Azure Data Explorer", "Analytics"),
 ("Azure Data Factory", "Analytics"), ("Azure Databricks", "Analytics"),
 ("Azure Dedicated Host", "Compute"), ("Azure Disk Storage", "Storage"),
 ("Azure DocumentDB", "Databases"), ("Azure Elastic SAN", "Storage"),
 ("Azure Firewall Manager", "Networking"), ("Azure HDInsight", "Analytics"),
 ("Azure IoT Hub", "Internet of Things"), ("Azure Logic Apps", "Integration"),
 ("Azure Managed Grafana", "Management and Governance"), ("Azure NetApp Files", "Storage"),
 ("Azure Notification Hubs", "Mobile"), ("Azure Queue Storage", "Storage"),
 ("Azure Red Hat OpenShift", "Containers"), ("Azure Resource Manager", "Management and Governance"),
 ("Azure Service Fabric", "Compute"), ("Azure SignalR Service", "Web"),
 ("Azure SQL Managed Instance", "Databases"), ("Azure Stream Analytics", "Analytics"),
 ("Azure Table Storage", "Databases"), ("Azure Ultra Disk Storage", "Storage"),
 ("Azure VMware Solution", "Compute"), ("Azure Web PubSub", "Web"),
 ("Microsoft Entra Domain Services", "Identity"), ("Microsoft Fabric", "Analytics"),
 ("Power BI Embedded", "Analytics"), ("SQL Server on Virtual Machines", "Databases"),
 ("Azure Advisor", "Management and Governance"), ("Azure Cloud Shell", "Management and Governance"),
 ("Azure Content Delivery Network", "Networking"), ("Azure DevOps", "DevOps"),
 ("Azure Lighthouse", "Management and Governance"), ("Azure Migrate", "Migration"),
 ("Azure Resource Graph", "Management and Governance"), ("Azure Static Web Apps", "Web"),
 ("Azure Virtual Desktop", "Virtual desktop infrastructure"), ("Microsoft Sentinel", "Security"),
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

# arm_type by catalog id, verified 28 Dec 2026 (see docstring). Absent
# id = None/MISSING: no single verified ARM resource type. Shared:
# storageAccounts (blob/files/queue/table/data-lake), Web/sites
# (app-service/functions), virtualNetworkGateways (vpn/expressroute
# gateway), RecoveryServices/vaults (backup/site-recovery),
# Cdn/profiles (front-door Std/Premium + CDN; classic frontDoors
# excluded), Compute/disks (disk/ultra-disk). Child types:
# sql-database, dedicated-host, notification-hubs.
ARM_TYPES = {
    "front-door": "Microsoft.Cdn/profiles",
    "traffic-manager": "Microsoft.Network/trafficManagerProfiles",
    "application-gateway-v2": "Microsoft.Network/applicationGateways",
    "load-balancer": "Microsoft.Network/loadBalancers",
    "firewall": "Microsoft.Network/azureFirewalls",
    "bastion": "Microsoft.Network/bastionHosts",
    "vpn-gateway": "Microsoft.Network/virtualNetworkGateways",
    "expressroute-gateway": "Microsoft.Network/virtualNetworkGateways",
    "virtual-wan": "Microsoft.Network/virtualWans",
    "virtual-network": "Microsoft.Network/virtualNetworks",
    "nat-gateway": "Microsoft.Network/natGateways",
    "private-link-service": "Microsoft.Network/privateLinkServices",
    "dns-private-resolver": "Microsoft.Network/dnsResolvers",
    "dns-private-zones": "Microsoft.Network/privateDnsZones",
    "dns-public-zones": "Microsoft.Network/dnsZones",
    "network-watcher": "Microsoft.Network/networkWatchers",
    "ddos-protection": "Microsoft.Network/ddosProtectionPlans",
    "route-server": "Microsoft.Network/virtualRouters",
    "public-ip-address": "Microsoft.Network/publicIPAddresses",
    "virtual-network-manager": "Microsoft.Network/networkManagers",
    "api-management": "Microsoft.ApiManagement/service",
    "app-service": "Microsoft.Web/sites",
    "functions": "Microsoft.Web/sites",
    "kubernetes-service-aks": "Microsoft.ContainerService/managedClusters",
    "virtual-machines": "Microsoft.Compute/virtualMachines",
    "virtual-machine-scale-sets": "Microsoft.Compute/virtualMachineScaleSets",
    "container-apps": "Microsoft.App/containerApps",
    "container-instances": "Microsoft.ContainerInstance/containerGroups",
    "sql-database": "Microsoft.Sql/servers/databases",
    "cosmos-db": "Microsoft.DocumentDB/databaseAccounts",
    "database-for-postgresql": "Microsoft.DBforPostgreSQL/flexibleServers",
    "database-for-mysql": "Microsoft.DBforMySQL/flexibleServers",
    "blob-storage": "Microsoft.Storage/storageAccounts",
    "files": "Microsoft.Storage/storageAccounts",
    "key-vault": "Microsoft.KeyVault/vaults",
    "service-bus": "Microsoft.ServiceBus/namespaces",
    "event-hubs": "Microsoft.EventHub/namespaces",
    "event-grid": "Microsoft.EventGrid/topics",
    "monitor-logs": "Microsoft.OperationalInsights/workspaces",
    "monitor-application-insights": "Microsoft.Insights/components",
    "backup": "Microsoft.RecoveryServices/vaults",
    "site-recovery": "Microsoft.RecoveryServices/vaults",
    "managed-redis": "Microsoft.Cache/redisEnterprise",
    "container-registry": "Microsoft.ContainerRegistry/registries",
    "ai-bot-service": "Microsoft.BotService/botServices",
    "api-center": "Microsoft.ApiCenter/services",
    "app-configuration": "Microsoft.AppConfiguration/configurationStores",
    "automation": "Microsoft.Automation/automationAccounts",
    "batch": "Microsoft.Batch/batchAccounts",
    "chaos-studio": "Microsoft.Chaos/experiments",
    "compute-gallery": "Microsoft.Compute/galleries",
    "data-explorer": "Microsoft.Kusto/clusters",
    "data-factory": "Microsoft.DataFactory/factories",
    "databricks": "Microsoft.Databricks/workspaces",
    "dedicated-host": "Microsoft.Compute/hostGroups/hosts",
    "disk-storage": "Microsoft.Compute/disks",
    "documentdb": "Microsoft.DocumentDB/mongoClusters",
    "elastic-san": "Microsoft.ElasticSan/elasticSans",
    "hdinsight": "Microsoft.HDInsight/clusters",
    "iot-hub": "Microsoft.Devices/IotHubs",
    "logic-apps": "Microsoft.Logic/workflows",
    "managed-grafana": "Microsoft.Dashboard/grafana",
    "netapp-files": "Microsoft.NetApp/netAppAccounts",
    "notification-hubs": "Microsoft.NotificationHubs/namespaces/notificationHubs",
    "queue-storage": "Microsoft.Storage/storageAccounts",
    "red-hat-openshift": "Microsoft.RedHatOpenShift/openShiftClusters",
    "service-fabric": "Microsoft.ServiceFabric/clusters",
    "signalr-service": "Microsoft.SignalRService/signalR",
    "sql-managed-instance": "Microsoft.Sql/managedInstances",
    "stream-analytics": "Microsoft.StreamAnalytics/streamingJobs",
    "table-storage": "Microsoft.Storage/storageAccounts",
    "ultra-disk-storage": "Microsoft.Compute/disks",
    "vmware-solution": "Microsoft.AVS/privateClouds",
    "web-pubsub": "Microsoft.SignalRService/webPubSub",
    "ms-entra-domain-services": "Microsoft.AAD/domainServices",
    "power-bi-embedded": "Microsoft.PowerBIDedicated/capacities",
    "sql-server-on-virtual-machines": "Microsoft.SqlVirtualMachine/sqlVirtualMachines",
    "content-delivery-network": "Microsoft.Cdn/profiles",
    "lighthouse": "Microsoft.ManagedServices/registrationDefinitions",
    "migrate": "Microsoft.Migrate/migrateProjects",
    "resource-graph": "Microsoft.ResourceGraph/queries",
    "static-web-apps": "Microsoft.Web/staticSites",
    "virtual-desktop": "Microsoft.DesktopVirtualization/hostPools",
    "machine-learning": "Microsoft.MachineLearningServices/workspaces",
    "data-lake-storage": "Microsoft.Storage/storageAccounts",
    "synapse-analytics": "Microsoft.Synapse/workspaces",
    "ms-purview": "Microsoft.Purview/accounts",
    "local": "Microsoft.AzureStackHCI/clusters",
    "kubernetes-fleet-manager": "Microsoft.ContainerService/fleets",
    "database-migration-service": "Microsoft.DataMigration/services",
    "managed-instance-for-apache-cassandra": "Microsoft.DocumentDB/cassandraClusters",
    "devtest-labs": "Microsoft.DevTestLab/labs",
    "communication-services": "Microsoft.Communication/communicationServices",
    "digital-twins": "Microsoft.DigitalTwins/digitalTwinsInstances",
    "iot-central": "Microsoft.IoTCentral/iotApps",
    "maps": "Microsoft.Maps/accounts",
    "managed-applications": "Microsoft.Solutions/applications",
    "data-box": "Microsoft.DataBox/jobs",
    "ms-attestation": "Microsoft.Attestation/attestationProviders",
    "managed-lustre": "Microsoft.StorageCache/amlFilesystems",
    "fluid-relay": "Microsoft.FluidRelay/fluidRelayServers",
}

def slug(n): return n.lower().replace("microsoft ","ms-").replace("azure ","").replace("(","").replace(")","").replace(":","").replace(" ","-")
rows=[]
for name,cat,role,az,domain,purpose in PLAYABLE:
    # scope derived from validated az_model only: nonregional -> global, else regional.
    rows.append(dict(id=slug(name),name=name,category=cat,role=role,depth="playable",az_model=az,
        scope="global" if az.startswith("nonregional") else "regional",
        az700_domain=domain,purpose=purpose,docs_url=NR if az.startswith("nonregional") else AZ,
        source_url=NR if az.startswith("nonregional") else AZ,checked_at=CHECKED,claim_status="PASS",
        arm_type=ARM_TYPES.get(slug(name))))
for name,cat in CATALOG_ONLY:
    rows.append(dict(id=slug(name),name=name,category=cat,role="catalog",depth="catalog-only",
        az_model="see-source",scope="missing",az700_domain="",purpose="Catalog row only — simulation behaviour not validated yet (MISSING).",
        docs_url=AZ,source_url=AZ,checked_at=CHECKED,claim_status="UNVERIFIED",
        arm_type=ARM_TYPES.get(slug(name))))
for name,cat,purpose,docs in CATALOG_ONLY_DOCS:
    rows.append(dict(id=slug(name),name=name,category=cat,role="catalog",depth="catalog-only",
        az_model="see-source",scope="missing",az700_domain="",purpose=purpose,
        docs_url=docs,source_url=docs,checked_at="2026-12-28",claim_status="UNVERIFIED",
        arm_type=ARM_TYPES.get(slug(name))))
out=pathlib.Path(__file__).resolve().parent.parent/"app"/"catalog.json"
out.write_text(json.dumps(rows,indent=1))
assert {r["id"] for r in rows} >= set(ARM_TYPES), set(ARM_TYPES) - {r["id"] for r in rows}
print(f"playable={len(PLAYABLE)} catalog-only={len(CATALOG_ONLY)+len(CATALOG_ONLY_DOCS)} total={len(rows)} "
      f"arm_type filled={sum(1 for r in rows if r['arm_type'])} missing={sum(1 for r in rows if not r['arm_type'])} -> {out}")
