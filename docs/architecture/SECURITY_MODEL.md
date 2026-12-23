# Security Model

Status: PROPOSED (23 Dec 2026). Builds on verified current behaviour
(anonymous session isolation, MCP read/simulate-only, no Azure credentials).

## Boundaries

1. **Simulation ≠ live infrastructure.** No Azure subscription, credentials, or
   ARM calls in the default product. Any future connected mode is a separate,
   explicitly approved feature: Entra ID sign-in, least-privilege, read-only
   by default (Resource Graph/Policy/Cost), deployment only behind explicit
   per-action confirmation, never automatic, never billable by surprise.
   IaC (Bicep) is export-only until then.
2. **No secrets in client, repo, or project files.** Project JSON contains
   topology/configuration only; fields that would hold secrets (VPN shared
   key, VM password) are modelled as "set/not set" booleans, never values.
3. **Tenant isolation.** Anonymous session cookie (HttpOnly, SameSite=Lax,
   Secure on HTTPS) scopes projects/designs/runs; owner stored hashed.
   Accounts, if added, replace — not weaken — this isolation. Sharing is by
   explicit export/link with its own permission decision, never by guessing ids
   (ids are not authorization; every query is owner-scoped server-side).

## Application security requirements (MVP gate)

- Input validation authoritative server-side against registry schemas;
  bounded payloads (body size, node/connection/rule counts) on REST as on MCP.
- Rate limiting for public deployment (per session/IP) on write + simulate +
  cost endpoints; abuse response documented.
- Output encoding everywhere user text renders (names, descriptions);
  imported JSON treated as untrusted (schema version, type allowlist, size caps).
- Security headers (CSP without unsafe-inline once the modular frontend
  lands, X-Content-Type-Options, Referrer-Policy, frame-ancestors decision),
  HTTPS-only public deployment, cookie flags as above.
- MCP: deliberate exposure decision (private allowlist vs public). If public:
  same rate limits, read/simulate-only tools, no write tools, Host/Origin
  validation retained, wildcards refused.
- Dependencies locked + scanned in CI; container non-root, healthcheck,
  read-only filesystem except data volume where feasible.
- Logs: structured, no PII, no project contents, no tokens; error responses
  name the validation failure without leaking internals.

## Content/licence security

Microsoft Azure icons: unmodified, product name adjacent, diagrams/training
use per Microsoft terms (NOTICE in repo); re-verify terms before commercial
use or redistribution. Product naming must not imply Microsoft endorsement;
"Independent lab — not Microsoft" notice retained in UI. Packet Tracer /
Infrastructure Composer are pattern references only — no copied assets, text,
or trade dress.

## Threats explicitly considered

Anonymous-write abuse/storage exhaustion (caps + rate limits), stored XSS via
project names/import (encoding + CSP), session fixation/guessing (random
token, hashed owner, rotation on privilege change if accounts arrive),
SSRF via pricing/DNS features (fixed outbound allowlist: Retail Prices API
only; simulated DNS never resolves real names), resource exhaustion via
simulation (hop/node/rule bounds, timeout), and model-trust risk (users
mistaking simulation for Azure truth — mitigated by scope labels, citations,
and `MISSING` honesty).
