#!/usr/bin/env python3
"""Diff-only catalog refresh spike: enumerate Retail Prices serviceName values
(public API, no auth) and report names not in catalog.json. Never auto-applies;
human approves diff. Usage: catalog_refresh.py [max_pages]"""
import json, pathlib, sys, urllib.parse, urllib.request
cat = {s["name"].lower() for s in json.loads((pathlib.Path(__file__).parent.parent/"app"/"catalog.json").read_text())}
flt = urllib.parse.quote("armRegionName eq 'indonesiacentral' and priceType eq 'Consumption'")
url, names, pages = f"https://prices.azure.com/api/retail/prices?$filter={flt}", set(), 0
max_pages = int(sys.argv[1]) if len(sys.argv) > 1 else 5
while url and pages < max_pages:
    d = json.load(urllib.request.urlopen(url, timeout=30)); pages += 1
    names |= {i["serviceName"] for i in d.get("Items", [])}
    url = d.get("NextPageLink")
new = sorted(n for n in names if n.lower() not in cat and f"azure {n.lower()}" not in cat)
print(f"pages={pages} retail_service_names={len(names)} not_in_catalog={len(new)}")
print("\n".join(new[:60]))
