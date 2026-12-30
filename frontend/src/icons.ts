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
 *  service ids are these slugs, except ms-entra-id / ms-fabric, which
 *  have no icon in the Azure pack and fall back to the generic glyph. */
export const ICON_SLUGS: ReadonlySet<string> = new Set([
  'advisor', 'ai-bot-service', 'api-center', 'api-management',
  'app-configuration', 'app-service', 'application-gateway-v2', 'automation',
  'backup', 'bastion', 'batch', 'blob-storage',
  'chaos-studio', 'cloud-shell', 'compute-gallery', 'container-apps',
  'container-instances', 'container-registry', 'content-delivery-network', 'cosmos-db',
  'data-explorer', 'data-factory', 'database-for-mysql', 'database-for-postgresql',
  'databricks', 'ddos-protection', 'dedicated-host', 'devops',
  'disk-storage', 'dns-private-resolver', 'dns-private-zones', 'dns-public-zones',
  'documentdb', 'elastic-san', 'event-grid', 'event-hubs',
  'expressroute-gateway', 'files', 'firewall', 'firewall-manager',
  'front-door', 'functions', 'hdinsight', 'iot-hub',
  'key-vault', 'kubernetes-service-aks', 'lighthouse', 'load-balancer',
  'logic-apps', 'managed-grafana', 'managed-redis', 'migrate',
  'monitor-application-insights', 'monitor-logs', 'ms-defender-for-cloud', 'ms-entra-domain-services',
  'ms-sentinel', 'nat-gateway', 'netapp-files', 'network-watcher',
  'notification-hubs', 'policy', 'power-bi-embedded', 'private-link-service',
  'public-ip-address', 'queue-storage', 'red-hat-openshift', 'resource-graph',
  'resource-manager', 'route-server', 'service-bus', 'service-fabric',
  'signalr-service', 'site-recovery', 'sql-database', 'sql-managed-instance',
  'sql-server-on-virtual-machines', 'static-web-apps', 'stream-analytics', 'table-storage',
  'traffic-manager', 'ultra-disk-storage', 'virtual-desktop', 'virtual-machine-scale-sets',
  'virtual-machines', 'virtual-network', 'virtual-network-manager', 'virtual-wan',
  'vmware-solution', 'vpn-gateway', 'web-pubsub',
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
