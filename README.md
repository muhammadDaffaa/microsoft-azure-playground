# Azure Architecture Playground — Phase 1 (Pi)
FastAPI + SQLite + static canvas. LAN/Tailscale only (192.168.1.6:8030, 100.72.191.116:8030), no public/Funnel, no Azure credentials.
Playable = AZ-700 scope first (47), catalog-only rows labelled, simulation behaviour MISSING not invented.
Catalog AZ models verified 22 Dec 2026 vs Microsoft Learn (see scripts/build_catalog.py).
Features: catalog search, 3-AZ canvas, presets, inspector provenance, system-flow simulation,
attack simulation (DDoS/SQLi/credential/exfil/ransomware vs controls), AZ-2-down, validate, saved designs.
Run: docker compose up -d --build · Health: /health · Refresh diff: scripts/catalog_refresh.py (report only)
Phase 2: Retail Prices estimate + cache, WAF rubric, PNG/Markdown export. Pricing currently MISSING by design.
