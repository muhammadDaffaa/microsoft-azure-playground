# Catalog recategorise + arm_type — Phase 2 (28 Dec 2026)

## What changed
- The original 46 catalog-only rows leave the generic category
  `"Catalog"` for an official category. No row remains in `"Catalog"`.
- Every one of the 125 catalog rows now carries `arm_type`:
  **101 filled, 24 null/MISSING**. Catalog stays 125, playable stays
  47; depth, behaviour, AZ model, pricing and claim status untouched.
  `arm_type` is reference metadata — no catalog Bicep/Terraform export
  is implemented, so registry `deployment.status` stays `MISSING` for
  catalog types even where the type is known.
- Source of truth stays `scripts/build_catalog.py` (categories in
  `CATALOG_ONLY`, types in `ARM_TYPES`); `app/catalog.json` is
  regenerated from it. Registry mirrors `catalog.json` exactly.

## Category verification (checked 28 Dec 2026)
Primary: official Azure product directory
https://azure.microsoft.com/en-in/products (crawled 28 Dec 2026).
Where the directory multi-lists a service (e.g. Databricks under
AI + machine learning and Analytics; Sentinel under Hybrid +
multicloud and Security; Static Web Apps under Compute and Web), the
canonical/most-specific listing is recorded, consistent with existing
catalog conventions (Firewall/DDoS = Security, WAF = Networking).
Resulting 46: Management and Governance 8, Analytics 7, Compute 5,
Databases 4, Storage 5, Web 3, Networking 2, Integration 2,
AI + machine learning 1, Developer tools 1, Internet of Things 1,
Containers 1, Mobile 1 (Notification Hubs), Identity 1, DevOps 1,
Migration 1, Virtual desktop infrastructure 1, Security 1.

Six of the 46 have no directory heading; Microsoft Learn placement
was used instead, recorded here so it is not mistaken for a directory
listing: Azure API Center → Integration (API governance alongside
API Management), Azure Compute Gallery → Compute (Learn: Azure
Virtual Machines), Azure Service Fabric → Compute (Learn resource
providers page, Compute section), Azure Ultra Disk Storage → Storage
(Learn managed-disk docs), Azure Migrate → Migration (Learn Azure
Migrate docs), Azure Resource Graph → Management and Governance
(Learn governance docs).

## arm_type verification (checked 28 Dec 2026)
Primary Microsoft Learn references only:
- "Find resource providers by Azure services" (service → provider
  namespace): https://learn.microsoft.com/azure/azure-resource-manager/management/azure-services-resource-providers
- "Azure resource types for move operations" (provider → resource
  type suffixes): https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/move-support-resources
- Bicep/ARM template reference spot checks for types absent from the
  move page (e.g. Microsoft.App/containerApps,
  Microsoft.ApiCenter/services, Microsoft.Dashboard/grafana,
  Microsoft.Chaos/experiments, Microsoft.Network/dnsResolvers,
  Microsoft.Network/networkManagers, Microsoft.SignalRService/webPubSub,
  Microsoft.StorageCache/amlFilesystems,
  Microsoft.FluidRelay/fluidRelayServers, Microsoft.Devices/IotHubs,
  Microsoft.IoTCentral/iotApps, Microsoft.ElasticSan/elasticSans,
  Microsoft.DocumentDB/mongoClusters + cassandraClusters,
  Microsoft.Cache/redisEnterprise) and the Resource Graph supported
  types page for Microsoft.ContainerService/fleets.

Rules applied: fill only a single verified type; shared types are
recorded as shared (Microsoft.Storage/storageAccounts ×5,
Microsoft.Web/sites ×2, Microsoft.Network/virtualNetworkGateways ×2,
Microsoft.RecoveryServices/vaults ×2, Microsoft.Cdn/profiles ×2 —
Front Door Standard/Premium, classic Microsoft.Network/frontDoors
excluded — Microsoft.Compute/disks ×2); child types where the service
resource is a child (Microsoft.Sql/servers/databases,
Microsoft.Compute/hostGroups/hosts,
Microsoft.NotificationHubs/namespaces/notificationHubs).

## Remaining MISSING (24, honest)
No ARM resource / identity-plane: Microsoft Entra ID, Microsoft Entra
Verified ID, Microsoft Entra External ID, Azure Cloud Shell.
Multi-resource service, no single type: Microsoft Defender for Cloud,
Azure Policy, Azure Firewall Manager (manages firewallPolicies),
Azure Resource Manager, Azure Advisor, Azure DevOps, Microsoft
Sentinel, Microsoft Fabric, Azure Arc, Azure IoT Edge, Azure Monitor,
Microsoft Cost Management, Azure Web Application Firewall (App
Gateway vs Front Door policies), Microsoft Dev Box + Azure
Deployment Environments (DevCenter project-scoped).
Not verified in this bounded pass: Azure Container Storage, Azure
Health Data Services, Azure Storage Mover, Azure Cloud HSM, Azure
Lab Services. These stay null until individually docs-validated —
never guessed.

## Remaining catalog debt (unchanged)
93 naive directory headings still not in the catalog (see
CATALOG_EXPANSION_20261228.md); AZ model/scope/pricing for
catalog-only rows still MISSING; the 46 recategorised rows still
carry the generic AZ-support docs link and MISSING purpose.
