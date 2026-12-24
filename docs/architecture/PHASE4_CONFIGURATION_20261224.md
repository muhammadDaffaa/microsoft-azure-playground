# Azure Playground — Phase 4 VM & Network Configuration (24 Dec 2026)

Status: implemented locally, NOT deployed (batch with next approved deploy;
footer/GitHub HEAD rule from Phase 1 sec. 13).

## Already present (verified Phase 0/4)
VNet address space, subnet prefix + parent VNet + subnet NSG association,
VM private IP with reserved-IP hint, subnet picker, NSG custom rules editor
(priority/direction/access/protocol/source/destination/ports) + Azure
default rules read-only, config persistence via schema-v3 topology.

## Shipped Phase 4
1. VM configuration in inspector: operating system (Linux/Windows), VM
   size, power state (running/stopped — simcore already fails stopped
   endpoints), OS disk type + size GB. Region follows project Region A.
2. NIC configuration: private IP allocation (Static/Dynamic) and
   NIC-level NSG association UI (subnet NSG + NIC NSG both evaluated by
   simcore, as in Azure).
3. Persistence: fields serialize to topology config
   (os/size/power_state/os_disk_type/os_disk_size_gb/
   private_ip_allocation/nsg_id) only when set, and round-trip through
   project save/import (topology.test.ts Phase 4 case).
4. Backend validation: validate_topology flags invalid power_state /
   allocation / os / os_disk_type / os_disk_size_gb (1-32767) as
   `invalid-config` findings (tests/test_phase4_configuration.py).
5. Registry config keys updated for azure.virtualMachine +
   azure.networkInterface.

## Not done (honest)
- Managed Disk as separate resource model (still VM OS-disk fields);
  data disks MISSING.
- Route-table association UI in workspace (simcore supports
  route_table_id; no route-table canvas kind yet) — Phase 6 candidate.
- VNet peering configuration UI (simcore supports; canvas kind MISSING).
- Deploy: production still R1 build f32251b until Alex approves.

## Evidence
pytest 150 PASS (148 + 2 new), Vitest 70 PASS (69 + 1 new), build PASS,
Playwright serial run exit 0 (3 passed shown in tail output).
