// Official Azure architecture icons (Azure_Public_Service_Icons_V25,
// unmodified; see app/static/icons/NOTICE.txt). Served same-origin under
// /static/icons/<slug>.svg. Per Microsoft's icon terms they are used only
// in this architectural-diagram context, always with the product name
// beside the icon, and never as a Microsoft/Azure logo lockup or to
// represent this lab's own product. Services/kinds with no icon in the
// pack fall back to a generic glyph (never a look-alike service icon —
// e.g. Azure Route Server's icon is NOT used for a route table).

/** Slugs present in app/static/icons/manifest.json (kept in sync by
 *  icons.test.ts, which reads the manifest as source of truth). Catalog
 *  service ids are these slugs, except the manifest's
 *  missing_fallback_generic ids (e.g. ms-entra-id, ms-purview), which
 *  have no exact-service icon in the Azure pack and fall back to the
 *  generic glyph — never a sibling/legacy service's icon. */
export const ICON_SLUGS: ReadonlySet<string> = new Set([
  'advisor', 'ai-bot-service', 'api-center', 'api-management',
  'app-configuration', 'app-service', 'application-gateway-v2', 'arc',
  'automation', 'backup', 'bastion', 'batch',
  'blob-storage', 'chaos-studio', 'cloud-shell', 'communication-services',
  'compute-gallery', 'container-apps', 'container-instances', 'container-registry',
  'container-storage', 'content-delivery-network', 'cosmos-db', 'data-box',
  'data-explorer', 'data-factory', 'database-for-mysql', 'database-for-postgresql',
  'database-migration-service', 'databricks', 'ddos-protection', 'dedicated-host',
  'deployment-environments', 'devops', 'devtest-labs', 'digital-twins',
  'disk-storage', 'dns-private-resolver', 'dns-private-zones', 'dns-public-zones',
  'documentdb', 'elastic-san', 'event-grid', 'event-hubs',
  'expressroute-gateway', 'files', 'firewall', 'firewall-manager',
  'front-door', 'functions', 'hdinsight', 'iot-central',
  'iot-edge', 'iot-hub', 'key-vault', 'kubernetes-fleet-manager',
  'kubernetes-service-aks', 'lab-services', 'lighthouse', 'load-balancer',
  'local', 'logic-apps', 'machine-learning', 'managed-applications',
  'managed-grafana', 'managed-instance-for-apache-cassandra', 'managed-redis', 'maps',
  'migrate', 'monitor', 'monitor-application-insights', 'monitor-logs',
  'ms-attestation', 'ms-cost-management', 'ms-defender-for-cloud', 'ms-dev-box',
  'ms-entra-domain-services', 'ms-entra-external-id', 'ms-entra-verified-id', 'ms-sentinel',
  'nat-gateway', 'netapp-files', 'network-watcher', 'notification-hubs',
  'policy', 'power-bi-embedded', 'private-link-service', 'public-ip-address',
  'queue-storage', 'red-hat-openshift', 'resource-graph', 'resource-manager',
  'route-server', 'service-bus', 'service-fabric', 'signalr-service',
  'site-recovery', 'sql-database', 'sql-managed-instance', 'sql-server-on-virtual-machines',
  'static-web-apps', 'storage-mover', 'stream-analytics', 'synapse-analytics',
  'table-storage', 'traffic-manager', 'ultra-disk-storage', 'virtual-desktop',
  'virtual-machine-scale-sets', 'virtual-machines', 'virtual-network', 'virtual-network-manager',
  'virtual-wan', 'vmware-solution', 'vpn-gateway', 'web-application-firewall',
  'web-pubsub',
]);

/** Icon URL for a catalog service slug, or null => generic glyph. */
export function catalogIconUrl(slug: string): string | null {
  return ICON_SLUGS.has(slug) ? `/static/icons/${slug}.svg` : null;
}

export interface KindIcon {
  /** Icon slug in the pack, or null => generic glyph fallback. */
  slug: string | null;
  /** Product name shown beside the icon/glyph (icon-terms requirement). */
  productName: string;
}

/** Canvas/palette kinds -> icon + product name. Kinds the V25 pack has no
 *  icon for (subnet, NSG, route table, peering, ASG) map to the generic
 *  glyph; the extra kinds are listed so future canvas kinds inherit the
 *  same rule instead of borrowing another service's icon. */
export const KIND_ICONS: Record<string, KindIcon> = {
  vnet: { slug: 'virtual-network', productName: 'Virtual Network' },
  subnet: { slug: null, productName: 'Subnet' },
  vm: { slug: 'virtual-machines', productName: 'Virtual Machine' },
  managedDisk: { slug: 'disk-storage', productName: 'Managed Disk' },
  nsg: { slug: null, productName: 'Network Security Group' },
  'route-table': { slug: null, productName: 'Route Table' },
  routeTable: { slug: null, productName: 'Route Table' },
  peering: { slug: null, productName: 'Virtual Network Peering' },
  vnetPeering: { slug: null, productName: 'Virtual Network Peering' },
  'vpn-gateway': { slug: 'vpn-gateway', productName: 'VPN Gateway' },
  vpnGateway: { slug: 'vpn-gateway', productName: 'VPN Gateway' },
  localNetworkGateway: { slug: null, productName: 'Local Network Gateway' },
  vpnConnection: { slug: null, productName: 'VPN Connection' },
  nva: { slug: null, productName: 'Network Virtual Appliance (NVA)' },
  'expressroute-gateway': { slug: 'expressroute-gateway', productName: 'ExpressRoute Gateway' },
  bastion: { slug: 'bastion', productName: 'Azure Bastion' },
  firewall: { slug: 'firewall', productName: 'Azure Firewall' },
  'load-balancer': { slug: 'load-balancer', productName: 'Load Balancer' },
  'application-gateway': { slug: 'application-gateway-v2', productName: 'Application Gateway' },
  'nat-gateway': { slug: 'nat-gateway', productName: 'NAT Gateway' },
  'public-ip': { slug: 'public-ip-address', productName: 'Public IP Address' },
  asg: { slug: null, productName: 'Application Security Group' },
};

/** Icon + product name for a canvas kind; unknown kinds get the generic
 *  glyph and their own kind string as the label (never invented). */
export function kindIcon(kind: string): KindIcon & { url: string | null } {
  const entry = KIND_ICONS[kind] ?? { slug: null, productName: kind };
  return { ...entry, url: entry.slug ? catalogIconUrl(entry.slug) : null };
}

/** Footer attribution/disclaimer for the icon pack + independent lab. */
export const ICON_ATTRIBUTION =
  'Service icons: official Microsoft Azure architecture icons (V25), unmodified, ' +
  'shown in diagram context with product names. Independent lab — not endorsed by Microsoft.';
