# Product Vision — Azure Cloud & Hybrid Infrastructure Playground

Status: PROPOSED, awaiting owner approval (23 Dec 2026). Documentation stage only;
no production code changed by this document set.
Baseline audited: local repository `~/workspace/azure-playground`, branch `master`,
commit `aed67f0`; deployed site https://azureplayground.eastasia.cloudapp.azure.com/

## Positioning

**Azure Cloud Playground — Design, Configure, Simulate, Troubleshoot, and Learn.**

An interactive cloud and hybrid infrastructure simulator. Users build
infrastructure, configure resources, connect components with meaningful
semantics, simulate network traffic hop by hop, introduce failures, diagnose
why a connection succeeded or failed, and learn Azure behaviour by doing.

Inspiration, by layer (pattern only, no copied assets or code):

| Source | Pattern borrowed | Explicitly not borrowed |
|---|---|---|
| Cisco Packet Tracer | Device placement, explicit wiring, simulation mode, packet journey, event timeline, troubleshooting | Cisco device OS/CLI emulation, proprietary protocols |
| AWS Infrastructure Composer | Drag-and-drop composition, dependency awareness, configuration beside canvas, IaC export direction | AWS resource semantics, CloudFormation |
| Azure Portal | Authentic Azure resource names, configuration vocabulary, hierarchy (MG → Subscription → RG → resource) | Live subscription management, billing, deployment by default |

## What this is not

- Not a diagram generator: a picture with no executable semantics is a defect.
- Not a static visualizer or icon dashboard.
- Not a chatbot that draws architectures.
- Not live Azure telemetry and never presented as such. Every simulation result
  is a deterministic educational model with documented scope and limitations.
- Not a deployment tool by default. IaC export comes before any deployment;
  deployment, if ever added, is opt-in, confirmed, and separated from simulation.

## Non-negotiable principles

1. Simulation behaviour outranks visual decoration.
2. Every resource type has a configuration schema, ports, relationships,
   validation rules, and an explicit capability status
   (`VISUAL` / `CONFIGURABLE` / `CONNECTABLE` / `SIMULATABLE` / `DEPLOYABLE`).
   `SIMULATABLE` requires implemented, tested behaviour — never a label of intent.
3. Every connection has semantics. Visual adjacency, containment, association,
   and network connectivity are four different things and are modelled separately.
4. Simulation results are explainable (rule-level reasons) and reproducible
   (same snapshot + same request ⇒ same event sequence; deterministic replay).
5. Azure behaviour is grounded in official Microsoft documentation, cited per
   behaviour with a checked date. Unverified behaviour is `MISSING`, not invented.
6. Works with no Azure subscription and no Azure credentials. Default runtime
   is local/offline; the only current outbound call (Retail Prices estimate)
   stays optional and labelled `ESTIMATE`.
7. Existing working functionality is preserved unless a document here gives a
   reason to replace it (see `docs/audit/EXISTING_PROJECT_AUDIT.md`).
8. Modular monolith first. No microservices, Kubernetes, Redis, or brokers
   without evidence-based need. Azure is provider #1; the simulation core is
   provider-agnostic in structure so hybrid/on-prem and later providers fit.

## Who it serves first

Primary: Azure learners and presales/architect practitioners preparing for
networking-heavy work (AZ-700-class skills: VNet, NSG, routing, peering, hybrid)
who need hands-on cause-and-effect without subscription cost or risk.
Secondary: architects sketching hub-spoke/hybrid topologies and checking
connectivity reasoning before writing Bicep. The current build already serves a
broader architecture what-if audience (AZ failure, attack paths, Landing Zone,
regions, cost estimate); that breadth is retained, but depth of network
simulation is the new centre of gravity.

## Success criteria for the transformation

- A user can build two subnets, place two VMs with NICs and IPs, ping, and see
  each hop with the rule that allowed or denied it.
- Breaking connectivity (NSG deny, missing route, CIDR overlap, non-transitive
  peering) produces a named root cause, not a red line.
- Fixing the configuration and re-running flips the outcome deterministically.
- Every `SIMULATABLE` claim is backed by automated tests mapped to Microsoft
  Learn behaviour (see `docs/engineering/TEST_STRATEGY.md`).
- Phone-readable: canvas first, panels as sheets/tabs, no page overflow at
  390px, text twin of every simulation for accessibility.

## Explicit non-goals (MVP)

Real packet capture, VPN cryptography, BGP protocol simulation beyond route
advertisement effects, IPv6, ExpressRoute circuit provisioning, live Azure
deployment, multi-user collaboration, and per-service depth for the long tail
of the catalog. Each is a later, separately approved increment.
