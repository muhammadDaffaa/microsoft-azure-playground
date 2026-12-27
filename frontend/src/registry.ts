import {
  CATALOG_COPY, CONFIG_FIELDS, MVP_COPY, PRICING_STATUS,
  type RegistryConfigField, type RegistryCopy,
} from './registry.generated';
import type { ResourceKind } from './types';

// Hand-written adapter over the GENERATED registry module
// (registry.generated.ts, from app/registry.py — do not copy registry
// data into this file). The only hand tables left here are the canvas
// kind -> registry type / catalog service mappings: canvas kinds are a
// frontend-only concept with no backend registry entry (listed as
// remaining drift in docs/architecture/REGISTRY_FRONTEND_GENERATION_20261227.md).
// The workspace "vm" kind is a NIC resource; its copy/config span the
// azure.virtualMachine + azure.networkInterface types.

const KIND_COPY_TYPE: Record<ResourceKind, string> = {
  vnet: 'azure.virtualNetwork',
  subnet: 'azure.subnet',
  vm: 'azure.virtualMachine',
  managedDisk: 'azure.managedDisk',
  nsg: 'azure.networkSecurityGroup',
  routeTable: 'azure.routeTable',
  peering: 'azure.virtualNetworkPeering',
  vpnGateway: 'azure.vpnGateway',
  localNetworkGateway: 'azure.localNetworkGateway',
  vpnConnection: 'azure.vpnConnection',
  nva: 'azure.virtualAppliance',
};

const PALETTE_KINDS: ResourceKind[] = [
  'vnet', 'subnet', 'vm', 'managedDisk', 'nsg', 'routeTable', 'peering',
  'vpnGateway', 'localNetworkGateway', 'vpnConnection', 'nva',
];

export interface PaletteItem {
  kind: ResourceKind;
  label: string;
  analogy: string;
}

/** Build-mode palette entries: label + analogy from generated copy. */
export function paletteItems(): PaletteItem[] {
  return PALETTE_KINDS.map((kind) => {
    const copy = MVP_COPY[KIND_COPY_TYPE[kind]];
    return {
      kind,
      label: copy?.palette_label ?? kind,
      analogy: copy?.analogy ?? '',
    };
  });
}

export function kindAnalogy(kind: ResourceKind): string {
  return MVP_COPY[KIND_COPY_TYPE[kind]]?.analogy ?? '';
}

/** Catalog palette copy (purpose + analogy) from generated data;
 *  undefined for a service the registry does not know. */
export function catalogCopy(serviceId: string): RegistryCopy | undefined {
  return CATALOG_COPY[serviceId];
}

/** One inspector config field (label/type/options/default) from the
 *  generated registry projection. Throws on unknown type/key so a
 *  registry rename fails loudly instead of rendering a guessed field. */
export function configField(typeId: string, key: string): RegistryConfigField {
  const field = CONFIG_FIELDS[typeId]?.find((f) => f.key === key);
  if (!field) throw new Error(`registry config field missing: ${typeId}.${key}`);
  return field;
}

// Canvas kind -> catalog service for /api/cost. Only kinds with a
// catalog equivalent are sent; the generated pricing status decides
// whether that service is priced (baseline) or reported MISSING by the
// backend (usage-only). Other kinds stay unpriced locally, never guessed.
const KIND_COST_SERVICE: Partial<Record<ResourceKind, string>> = {
  vm: 'virtual-machines',
  vnet: 'virtual-network',
  // Registry pricing for azure.managedDisk maps to catalog disk-storage
  // with no baseline meter (status MISSING): sent so the estimate shows
  // an explicit MISSING line, never a guessed disk price.
  managedDisk: 'disk-storage',
  // Registry pricing for azure.vpnGateway maps to the catalog
  // vpn-gateway baseline meter (VpnGw1AZ).
  vpnGateway: 'vpn-gateway',
};

export function costServiceForKind(kind: ResourceKind): string | null {
  const service = KIND_COST_SERVICE[kind];
  if (!service) return null;
  const status = PRICING_STATUS[service];
  if (status === 'baseline' || status === 'usage-only') return service;
  // Managed disk: no baseline in the registry pricing mapping; the
  // backend reports it MISSING (see KIND_COST_SERVICE note).
  return kind === 'managedDisk' ? service : null;
}
