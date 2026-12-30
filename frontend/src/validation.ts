import type { LabResource } from './types';
import type { Hierarchy } from './parity';

// Canvas-wide validation summary collector.
//
// Networking rules live in the backend simcore only (see types.ts): the
// server findings come from POST /api/validate-topology, which reuses
// simcore validate_topology + NSG validate_rules. This collector adds only
// the canvas-level gaps the simcore topology cannot see (a missing parent
// or peering endpoint is dropped by toSimcoreTopology, NSG/route-table
// canvas nesting is layout-only, an unassociated NSG/route table has no
// effect) and merges everything into one plain-English list. It never
// changes the design; it only reports.

export type IssueSeverity = 'error' | 'warning';

export interface ValidationIssue {
  code: string;
  severity: IssueSeverity;
  message: string;
  resourceId: string | null;
}

/** One finding as returned by POST /api/validate-topology. */
export interface ServerFinding {
  code: string;
  severity?: string;
  message: string;
  resource_id?: string | null;
}

const KIND_LABEL: Record<LabResource['kind'], string> = {
  vnet: 'virtual network',
  subnet: 'subnet',
  vm: 'virtual machine',
  managedDisk: 'managed disk',
  nsg: 'network security group',
  routeTable: 'route table',
  peering: 'VNet peering',
  vpnGateway: 'VPN gateway',
  localNetworkGateway: 'local network gateway',
  vpnConnection: 'VPN connection',
  nva: 'network virtual appliance',
};

/** Issues only the canvas can see. Pure: reads resources, changes nothing. */
export function collectCanvasIssues(
  resources: LabResource[], hierarchy?: Hierarchy,
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const byId = new Map<string, LabResource>();
  for (const r of resources) {
    if (byId.has(r.id)) {
      issues.push({
        code: 'duplicate-id', severity: 'error', resourceId: r.id,
        message: `${r.name}: another resource already uses this internal id; ` +
          'delete one of them so each resource is unique.',
      });
    } else {
      byId.set(r.id, r);
    }
    if (!r.name.trim()) {
      issues.push({
        code: 'name-missing', severity: 'warning', resourceId: r.id,
        message: `This ${KIND_LABEL[r.kind]} has no name; give it one so ` +
          'issues and exports can refer to it.',
      });
    }
  }

  // Duplicate display names of the same kind confuse the canvas/inspector.
  const seenNames = new Map<string, LabResource>();
  for (const r of resources) {
    const key = `${r.kind}:${r.name.trim().toLowerCase()}`;
    const first = seenNames.get(key);
    if (r.name.trim() && first && first.id !== r.id) {
      issues.push({
        code: 'duplicate-name', severity: 'warning', resourceId: r.id,
        message: `${r.name}: another ${KIND_LABEL[r.kind]} already has this ` +
          'name; rename one so you can tell them apart.',
      });
    } else if (r.name.trim()) {
      seenNames.set(key, r);
    }
  }

  const parentIssue = (
    r: LabResource, wantKind: LabResource['kind'], wantLabel: string,
  ) => {
    if (!r.parentId) {
      issues.push({
        code: 'parent-missing', severity: 'error', resourceId: r.id,
        message: `${r.name}: this ${KIND_LABEL[r.kind]} is not inside any ` +
          `${wantLabel}; pick one in the inspector.`,
      });
      return;
    }
    const parent = byId.get(r.parentId);
    if (!parent) {
      // Subnet/VM dangling parents are also reported by the server with the
      // same code+resource; mergeIssues dedupes. NSG/route-table nesting is
      // canvas-only, so only this collector can see it.
      issues.push({
        code: 'parent-missing', severity: 'error', resourceId: r.id,
        message: `${r.name}: its parent ${wantLabel} no longer exists; ` +
          `pick another ${wantLabel} in the inspector.`,
      });
    } else if (parent.kind !== wantKind) {
      issues.push({
        code: 'parent-wrong-kind', severity: 'error', resourceId: r.id,
        message: `${r.name}: it sits inside ${parent.name}, which is a ` +
          `${KIND_LABEL[parent.kind]}, not a ${wantLabel}.`,
      });
    }
  };

  for (const r of resources) {
    if (r.kind === 'subnet') parentIssue(r, 'vnet', 'virtual network');
    if (r.kind === 'vm') {
      parentIssue(r, 'subnet', 'subnet');
      if (!r.privateIp?.trim()) {
        issues.push({
          code: 'private-ip-missing', severity: 'error', resourceId: r.id,
          message: `${r.name}: no private IP address is set; give the VM ` +
            'an address inside its subnet.',
        });
      }
    }
    if ((r.kind === 'nsg' || r.kind === 'routeTable') && r.parentId) {
      parentIssue(r, 'subnet', 'subnet');
    }
    if (r.kind === 'vpnGateway') parentIssue(r, 'vnet', 'virtual network');
    if (r.kind === 'nva') {
      parentIssue(r, 'subnet', 'subnet');
      if (!r.privateIp?.trim()) {
        issues.push({
          code: 'private-ip-missing', severity: 'error', resourceId: r.id,
          message: `${r.name}: no private IP address is set; routes ` +
            'point at the appliance by this address.',
        });
      }
    }
    if (r.kind === 'vpnConnection') {
      for (const [end, id, wantKind] of [
        ['VPN gateway', r.vpnGatewayId, 'vpnGateway'],
        ['local network gateway', r.localNetworkGatewayId,
          'localNetworkGateway'],
      ] as const) {
        const target = id ? byId.get(id) : undefined;
        if (!id || !target || target.kind !== wantKind) {
          issues.push({
            code: 'vpn-endpoint-missing', severity: 'error',
            resourceId: r.id,
            message: `${r.name}: no ${end} is chosen; a VPN connection ` +
              'joins a VPN gateway to a local network gateway.',
          });
        }
      }
    }
    // Association pointing at the wrong kind (the server only checks that
    // the referenced id exists).
    for (const [ref, wantKind, label] of [
      [r.nsgId, 'nsg', 'network security group'],
      [r.routeTableId, 'routeTable', 'route table'],
    ] as const) {
      if (!ref) continue;
      const target = byId.get(ref);
      if (target && target.kind !== wantKind) {
        issues.push({
          code: 'association-wrong-kind', severity: 'error', resourceId: r.id,
          message: `${r.name}: its associated ${label} is ${target.name}, ` +
            `which is a ${KIND_LABEL[target.kind]}, not a ${label}.`,
        });
      }
    }
    if (r.kind === 'peering') {
      for (const [end, id] of [
        ['local', r.localVnetId], ['remote', r.remoteVnetId],
      ] as const) {
        if (!id) {
          issues.push({
            code: 'peering-endpoint-missing', severity: 'error',
            resourceId: r.id,
            message: `${r.name}: no ${end} virtual network is chosen; ` +
              'peering connects two different VNets.',
          });
        } else {
          const target = byId.get(id);
          if (!target || target.kind !== 'vnet') {
            issues.push({
              code: 'peering-endpoint-missing', severity: 'error',
              resourceId: r.id,
              message: `${r.name}: its ${end} virtual network no longer ` +
                'exists; pick another VNet in the inspector.',
            });
          }
        }
      }
    }
  }

  // Landing Zone scope: an explicit RG binding that no longer exists.
  // Display falls back to the active RG; the issue stays until fixed
  // in the inspector (never silently repaired).
  if (hierarchy) {
    const rgIds = new Set(hierarchy.resource_groups.map((g) => g.id));
    for (const r of resources) {
      if (r.resourceGroupId && !rgIds.has(r.resourceGroupId)) {
        issues.push({
          code: 'resource-group-missing', severity: 'error',
          resourceId: r.id,
          message: `${r.name}: its resource group does not exist; ` +
            'pick one in the inspector.',
        });
      }
    }
  }
  // An NSG / route table nothing references has no effect on traffic.
  // A managed disk attached to no VM is valid in Azure but does nothing
  // (and still exists as a resource): warn, plainly. Attachment errors
  // (disk on two VMs, duplicate LUN, size bounds) are server findings
  // from simcore, merged below — not duplicated here.
  const attachedDisks = new Set(
    resources.flatMap((r) => (r.dataDisks ?? []).map((d) => d.diskId)));
  for (const r of resources) {
    if (r.kind === 'managedDisk' && !attachedDisks.has(r.id)) {
      issues.push({
        code: 'managed-disk-unattached', severity: 'warning',
        resourceId: r.id,
        message: `${r.name}: this managed disk is not attached to any ` +
          'virtual machine, so no VM can use it yet.',
      });
    }
  }
  // Hybrid pieces nothing references yet, and an NVA no route uses.
  const connectedGateways = new Set(
    resources.filter((r) => r.kind === 'vpnConnection')
      .flatMap((r) => [r.vpnGatewayId, r.localNetworkGatewayId])
      .filter(Boolean));
  const routedIps = new Set(resources.flatMap((r) =>
    (r.routes ?? []).filter((x) => x.next_hop_type === 'VirtualAppliance')
      .map((x) => x.next_hop_ip).filter(Boolean)));
  for (const r of resources) {
    if ((r.kind === 'vpnGateway' || r.kind === 'localNetworkGateway')
      && !connectedGateways.has(r.id)) {
      issues.push({
        code: 'vpn-unconnected', severity: 'warning', resourceId: r.id,
        message: `${r.name}: this ${KIND_LABEL[r.kind]} has no VPN ` +
          'connection yet, so no tunnel exists.',
      });
    }
    if (r.kind === 'nva' && r.privateIp && !routedIps.has(r.privateIp)) {
      issues.push({
        code: 'nva-unrouted', severity: 'warning', resourceId: r.id,
        message: `${r.name}: no route points at this appliance yet; ` +
          'add a user-defined route with next hop VirtualAppliance ' +
          `to ${r.privateIp}.`,
      });
    }
  }
  const usedNsg = new Set(resources.map((r) => r.nsgId).filter(Boolean));
  const usedRt = new Set(resources.map((r) => r.routeTableId).filter(Boolean));
  for (const r of resources) {
    if (r.kind === 'nsg' && !usedNsg.has(r.id)) {
      issues.push({
        code: 'nsg-unassociated', severity: 'warning', resourceId: r.id,
        message: `${r.name}: this network security group is not associated ` +
          'with any subnet or VM, so its rules have no effect.',
      });
    }
    if (r.kind === 'routeTable' && !usedRt.has(r.id)) {
      issues.push({
        code: 'route-table-unassociated', severity: 'warning',
        resourceId: r.id,
        message: `${r.name}: this route table is not associated with any ` +
          'subnet, so its routes have no effect.',
      });
    }
  }
  return issues;
}

/** Make a server finding plain English: display names instead of internal
 *  ids, and "MISSING" spelled out. */
export function plainServerMessage(
  finding: ServerFinding, resources: LabResource[],
): string {
  let msg = finding.message;
  // Longest ids first so a short id cannot eat part of a longer one.
  const sorted = [...resources].sort((a, b) => b.id.length - a.id.length);
  for (const r of sorted) {
    if (r.name && r.name !== r.id) {
      msg = msg.split(`'${r.id}'`).join(`“${r.name}”`);
      if (msg.startsWith(`${r.id}:`)) msg = `${r.name}:${msg.slice(r.id.length + 1)}`;
      msg = msg.split(` ${r.id} `).join(` ${r.name} `);
      msg = msg.split(`(${r.id})`).join(`(${r.name})`);
    }
  }
  return msg.replace(/\bMISSING\b/g, 'does not exist');
}

/** Merge canvas issues with server findings into one sorted list.
 *  Duplicates (same code + resource, e.g. a dangling parent both sides
 *  report) keep the canvas wording, which is the plainer one. */
export function mergeIssues(
  canvas: ValidationIssue[],
  server: ServerFinding[],
  resources: LabResource[],
): ValidationIssue[] {
  const out: ValidationIssue[] = [];
  const seen = new Set<string>();
  const push = (issue: ValidationIssue) => {
    const key = `${issue.code}|${issue.resourceId ?? ''}|${issue.message}`;
    const codeKey = `${issue.code}|${issue.resourceId ?? ''}`;
    if (seen.has(key)) return;
    // Same code+resource from both sides = same problem, reported once,
    // except NSG/route rule lists where each rule is its own issue.
    if (issue.code !== 'nsg-rule-invalid' && issue.code !== 'invalid-config'
      && seen.has(codeKey)) return;
    seen.add(key);
    seen.add(codeKey);
    out.push(issue);
  };
  for (const issue of canvas) push(issue);
  for (const f of server) {
    push({
      code: f.code,
      severity: f.severity === 'warning' ? 'warning' : 'error',
      message: plainServerMessage(f, resources),
      resourceId: f.resource_id ?? null,
    });
  }
  const rank = (i: ValidationIssue) => (i.severity === 'error' ? 0 : 1);
  return out.sort((a, b) =>
    rank(a) - rank(b) || a.message.localeCompare(b.message));
}
